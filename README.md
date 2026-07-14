# Resilient Multi-Tenant API with Bulkhead Pattern

This project implements a highly resilient, multi-tenant API using Python and FastAPI. It employs the **Bulkhead Pattern** to isolate critical resources—specifically Thread Pools and Database Connection Pools—based on tenant subscription tiers (`free`, `pro`, `enterprise`). This guarantees that heavy traffic or failures in a lower tier cannot degrade the performance of higher-paying tiers.

## Architecture

The project consists of two core services defined in `docker-compose.yml`:
1. **API Service**: A FastAPI application running on Python 3.11.
2. **Database Service**: A PostgreSQL 13 database seeded with initial tenant data.

### Resource Isolation (The Bulkheads)
When requests arrive at the `/api/data` endpoint, they are routed to a specific `TenantBulkhead` instance based on the `X-Tenant-Tier` HTTP header. Each bulkhead maintains its own isolated pools:

| Tier | Rate Limit | Max DB Connections | Max Threads |
| :--- | :--- | :--- | :--- |
| **Free** | 100 req/min | 5 | 10 |
| **Pro** | 1000 req/min | 20 | 30 |
| **Enterprise** | Unlimited | 50 | 60 |

- **Connection Pools**: Managed via `psycopg_pool`.
- **Thread Pools**: Managed via Python's `concurrent.futures.ThreadPoolExecutor`. Fast API offloads the blocking DB query to the thread pool for the requested tier.
- **Circuit Breakers**: A custom state machine wraps the database queries. If a tier's database interaction fails repeatedly, its circuit breaker transitions to `OPEN`, immediately returning `503 Service Unavailable` for subsequent requests, shedding load to allow the system to recover.

## Requirements
- Docker and Docker Compose
- Bash (for running the load test script)

## Setup and Execution

1. **Configure Environment:**
   Copy the example environment file:
   ```bash
   cp .env.example .env
   ```

2. **Start the Services:**
   Use Docker Compose to build and start the API and Database services:
   ```bash
   docker-compose up --build -d
   ```
   *Note: The API service waits for the PostgreSQL health check to pass before starting.*

3. **Verify Health:**
   Check the general API health:
   ```bash
   curl http://localhost:8080/health
   ```
   Check the state of the bulkheads:
   ```bash
   curl http://localhost:8080/metrics/bulkheads
   ```

## Testing the API

### Standard Requests
Fetch data for a specific tier by providing the `X-Tenant-Tier` header:
```bash
curl -H "X-Tenant-Tier: free" http://localhost:8080/api/data
curl -H "X-Tenant-Tier: enterprise" http://localhost:8080/api/data
```

### Circuit Breaker Testing
Simulate database failures to trip the circuit breaker for the free tier:
```bash
# Execute this 5+ times to trip the circuit breaker (Threshold: 5 failures)
curl -H "X-Tenant-Tier: free" "http://localhost:8080/api/data?force_error=true"
```
Once OPEN, subsequent normal requests will fail fast with a `503` status. Note that the `pro` and `enterprise` tiers remain unaffected.

### Load Testing
A script is provided to demonstrate rate limiting and concurrency isolation.
```bash
chmod +x load-test.sh
./load-test.sh
```
The script generates a burst of 150 concurrent requests to the `free` tier while sending a steady stream of traffic to the `pro` and `enterprise` tiers. You will observe the `free` tier throttling requests with `429 Too Many Requests` while the premium tiers successfully serve `200 OK` responses.
