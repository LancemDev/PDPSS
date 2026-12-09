"""FastAPI application entrypoint: uvicorn app.main:app"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database import init_db
from app.routes import router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Creates tables if missing (Alembic migrations are the formal path;
    # create_all is a no-op for tables that already exist).
    init_db()
    yield


app = FastAPI(title="PDPSS — Payroll Data Pipeline and Submission Service", lifespan=lifespan)
app.include_router(router)
