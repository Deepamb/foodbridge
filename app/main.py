from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from . import models  # noqa: F401
from .database import Base, engine
from .routers import admin, auth_routes, listings, ngo

STATIC = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(title="FoodBridge", description="Surplus food sharing", lifespan=lifespan)
app.include_router(auth_routes.router)
app.include_router(listings.router)
app.include_router(ngo.router)
app.include_router(admin.router)


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/health")
def health():
    return {"status": "FoodBridge is running"}