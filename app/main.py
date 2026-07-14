import asyncio
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from .config import settings
from .bulkhead import TenantBulkhead, CircuitBreakerOpenError

app = FastAPI()

bulkheads = {}

@app.on_event("startup")
async def startup_event():
    db_url = settings.DATABASE_URL
    bulkheads["free"] = TenantBulkhead("free", db_url, max_connections=5, max_threads=10, rate_limit=100)
    bulkheads["pro"] = TenantBulkhead("pro", db_url, max_connections=20, max_threads=30, rate_limit=1000)
    bulkheads["enterprise"] = TenantBulkhead("enterprise", db_url, max_connections=50, max_threads=60, rate_limit=-1)

@app.on_event("shutdown")
async def shutdown_event():
    for bulkhead in bulkheads.values():
        bulkhead.connection_pool.close()
        bulkhead.thread_pool.shutdown(wait=False)

@app.get("/health")
async def health():
    return {"status": "healthy"}

@app.get("/metrics/bulkheads")
async def metrics():
    return {tier: bulkhead.get_metrics() for tier, bulkhead in bulkheads.items()}

@app.get("/api/data")
async def get_data(request: Request, force_error: bool = False):
    tier = request.headers.get("X-Tenant-Tier")
    
    if not tier or tier not in bulkheads:
        return JSONResponse(status_code=400, content={"detail": "Missing or invalid X-Tenant-Tier header"})
        
    bulkhead = bulkheads[tier]
    
    if not bulkhead.rate_limiter.allow_request():
        return JSONResponse(status_code=429, content={"detail": "Too Many Requests"})
        
    loop = asyncio.get_running_loop()
    
    try:
        result = await loop.run_in_executor(bulkhead.thread_pool, bulkhead.execute_task, force_error)
        return result
    except CircuitBreakerOpenError:
        return JSONResponse(status_code=503, content={"detail": "Service Unavailable - Circuit Breaker OPEN"})
    except Exception as e:
        return JSONResponse(status_code=500, content={"detail": str(e)})
