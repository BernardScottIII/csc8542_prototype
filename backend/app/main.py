import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from dotenv import load_dotenv
from fastapi import FastAPI

from app.core.config import CoreSettings
from app.core.router import router as core_router
from app.core.service import get_core
from app.data import deps
from app.data.poller import initial_delay, poll_forever
from app.data.router import router as data_router

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Data: background poller (POLL_INTERVAL_SECONDS=0 turns it off).
    settings = deps.get_settings()
    poller = None
    if settings.poll_interval_seconds > 0:
        meta = deps.get_snapshot_store(settings).meta()
        poller = asyncio.create_task(
            poll_forever(
                lambda: deps.run_ingestion_once(settings),
                settings.poll_interval_seconds,
                initial_delay=initial_delay(meta, settings.poll_interval_seconds, datetime.now(UTC)),
            )
        )
    # Core: stream dispatcher and email workers (CORE_ENABLED=false turns it off).
    core = get_core() if CoreSettings.from_env().enabled else None
    if core:
        core.start()
    yield
    if core:
        core.stop()
    if poller is not None:
        poller.cancel()


app = FastAPI(lifespan=lifespan)
app.include_router(data_router)
app.include_router(core_router)


@app.get("/")
def root():
    return {"message": "Fantasy Football API"}
