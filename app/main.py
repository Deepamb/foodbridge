from contextlib import asynccontextmanager

from fastapi import FastAPI

from . import models  # noqa: F401
from .database import Base, engine
from .routers import auth_routes


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="FoodBridge", description="Surplus food sharing", lifespan=lifespan)
app.include_router(auth_routes.router)


@app.get("/health")
def health():
    return {"status": "FoodBridge is running"}
