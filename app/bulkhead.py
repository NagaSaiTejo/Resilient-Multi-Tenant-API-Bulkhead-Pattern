import time
import threading
from enum import Enum
from concurrent.futures import ThreadPoolExecutor
from psycopg_pool import ConnectionPool

class CircuitBreakerOpenError(Exception):
    pass

class CircuitState(Enum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"

class CircuitBreaker:
    def __init__(self, failure_threshold=5, reset_timeout=30):
        self.failure_threshold = failure_threshold
        self.reset_timeout = reset_timeout
        self.state = CircuitState.CLOSED
        self.failures = 0
        self.last_failure_time = 0
        self.lock = threading.Lock()

    def before_request(self):
        with self.lock:
            if self.state == CircuitState.OPEN:
                if time.time() - self.last_failure_time > self.reset_timeout:
                    self.state = CircuitState.HALF_OPEN
                else:
                    raise CircuitBreakerOpenError("Circuit Breaker is OPEN")

    def on_success(self):
        with self.lock:
            self.failures = 0
            self.state = CircuitState.CLOSED

    def on_failure(self):
        with self.lock:
            self.failures += 1
            self.last_failure_time = time.time()
            if self.failures >= self.failure_threshold:
                self.state = CircuitState.OPEN

class RateLimiter:
    def __init__(self, limit: int):
        self.limit = limit
        self.current_minute = 0
        self.request_count = 0
        self.lock = threading.Lock()

    def allow_request(self) -> bool:
        if self.limit == -1:  # -1 means unlimited
            return True
            
        now = int(time.time())
        current_minute = now // 60
        
        with self.lock:
            if current_minute != self.current_minute:
                self.current_minute = current_minute
                self.request_count = 0
                
            if self.request_count >= self.limit:
                return False
                
            self.request_count += 1
            return True

class TenantBulkhead:
    def __init__(self, name: str, db_url: str, max_connections: int, max_threads: int, rate_limit: int):
        self.name = name
        self.max_connections = max_connections
        self.max_threads = max_threads
        
        self.connection_pool = ConnectionPool(db_url, min_size=1, max_size=max_connections, kwargs={"autocommit": True})
        self.thread_pool = ThreadPoolExecutor(max_workers=max_threads)
        self.rate_limiter = RateLimiter(rate_limit)
        self.circuit_breaker = CircuitBreaker()
        
        self.lock = threading.Lock()
        self.active_connections = 0
        self.pending_connections = 0
        self.active_threads = 0

    def execute_task(self, force_error: bool):
        with self.lock:
            self.active_threads += 1
        try:
            self.circuit_breaker.before_request()
            return self.execute_query(force_error)
        finally:
            with self.lock:
                self.active_threads -= 1

    def execute_query(self, force_error: bool):
        with self.lock:
            self.pending_connections += 1
            
        try:
            conn = self.connection_pool.getconn(timeout=5.0)
        except Exception as e:
            with self.lock:
                self.pending_connections -= 1
            self.circuit_breaker.on_failure()
            raise e
            
        with self.lock:
            self.pending_connections -= 1
            self.active_connections += 1
            
        try:
            if force_error:
                raise Exception("Forced error for testing")
                
            with conn.cursor() as cur:
                cur.execute("SELECT id, tier, payload, created_at FROM tenant_data WHERE tier = %s", (self.name,))
                rows = cur.fetchall()
                res = []
                for r in rows:
                    res.append({
                        "id": r[0],
                        "tier": r[1],
                        "payload": r[2],
                        "created_at": r[3].isoformat() if r[3] else None
                    })
            self.circuit_breaker.on_success()
            return res
        except Exception as e:
            self.circuit_breaker.on_failure()
            raise e
        finally:
            self.connection_pool.putconn(conn)
            with self.lock:
                self.active_connections -= 1

    def get_metrics(self):
        return {
            "connectionPool": {
                "active": self.active_connections,
                "idle": self.max_connections - self.active_connections,
                "pending": self.pending_connections,
                "max": self.max_connections
            },
            "threadPool": {
                "active": self.active_threads,
                "queued": self.thread_pool._work_queue.qsize(),
                "poolSize": self.max_threads
            },
            "circuitBreaker": {
                "state": self.circuit_breaker.state.value,
                "failures": self.circuit_breaker.failures
            }
        }
