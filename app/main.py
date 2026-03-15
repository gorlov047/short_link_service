from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.links import router as links_router
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import AsyncSessionLocal, engine, redis_client
from app.services.links import cleanup_expired_links, cleanup_stale_links

settings = get_settings()
scheduler = AsyncIOScheduler(timezone="UTC")


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async def scheduled_cleanup() -> None:
        async with AsyncSessionLocal() as session:
            await cleanup_expired_links(session, redis_client)
            await cleanup_stale_links(session, redis_client)

    scheduler.add_job(scheduled_cleanup, "interval", minutes=1, id="link_cleanup", replace_existing=True)
    scheduler.start()
    yield
    scheduler.shutdown(wait=False)
    await redis_client.aclose()
    await engine.dispose()


app = FastAPI(title=settings.app_name, lifespan=lifespan)
app.include_router(auth_router, prefix=settings.api_prefix)
app.include_router(links_router, prefix=settings.api_prefix)


@app.get("/health")
async def healthcheck() -> dict[str, str]:
    return {"status": "ok"}
