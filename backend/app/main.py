from __future__ import annotations

import logging
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api.routes import router
from .config import settings
from .db import SessionLocal, init_db
from .seed import seed_if_empty

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("family-ai")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        seed_if_empty(db)
    finally:
        db.close()
    log.info(
        "GFM backend ready (env=%s, llm=%s, tbc=%s, mcp=%s)",
        settings.environment,
        "configured" if settings.llm_configured else "not configured",
        "configured" if settings.tbc_configured else "not configured",
        settings.mcp_transport,
    )
    async def scheduler():
        from .services.auto_shopping import tick
        def check():
            with SessionLocal() as db:
                tick(db)
        while True:
            await asyncio.sleep(60)
            try:
                await asyncio.to_thread(check)
            except Exception:
                log.exception('Automatic shopping check failed')
    task = asyncio.create_task(scheduler()) if settings.auto_shopping_enabled else None
    try:
        yield
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)


app = FastAPI(
    title="GFM — Georgian family shopping agent",
    version="1.0.0",
    description=(
        "Hackathon MVP. Sandbox/demo only: no real money moves, no real card data, "
        "all merchant prices are demo data."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)


@app.get("/health")
def health() -> dict:
    return {
        "ok": True,
        "app": settings.app_name,
        "environment": settings.environment,
        "llm_configured": settings.llm_configured,
        "tbc_configured": settings.tbc_configured,
        "mcp_transport": settings.mcp_transport,
        "sandbox": True,
    }


@app.exception_handler(Exception)
async def unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": {"code": "internal_error", "message_ka": "სერვერის შიდა შეცდომა.", "message": str(exc)}},
    )
