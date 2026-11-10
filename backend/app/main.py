import logging
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI

from app.core.config import CoreSettings
from app.core.router import router as core_router
from app.core.service import get_core

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    core = get_core() if CoreSettings.from_env().enabled else None
    if core:
        core.start()
    yield
    if core:
        core.stop()


app = FastAPI(lifespan=lifespan)
app.include_router(core_router)


@app.get("/")
def root():
    return {"message": "Fantasy Football API"}
