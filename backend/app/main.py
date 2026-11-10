import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime

from dotenv import load_dotenv
from fastapi import FastAPI

from app.data import deps
from app.data.poller import initial_delay, poll_forever
from app.data.router import router as data_router

load_dotenv()

@asynccontextmanager
async def lifespan(app: FastAPI):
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
    yield
    if poller is not None:
        poller.cancel()


app = FastAPI(lifespan=lifespan)
app.include_router(data_router)

@app.get("/")
def root():
    return {"message": "Fantasy Football API"}