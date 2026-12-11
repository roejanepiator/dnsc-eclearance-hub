"""DNSC e-Clearance Hub API application entry point."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .db import init_db
from .routes import (audit, auth, affairs, clearance, deadline, imports, reports, slips, students, users)

@asynccontextmanager
async def lifespan(_app):
    init_db()
    yield


app = FastAPI(title="DNSC e-Clearance Hub", version="1.0.0", lifespan=lifespan)
CLIENT_DIR = Path(__file__).resolve().parent.parent / "client"


# All client access to project data goes through the Hub REST API.
app.include_router(students.router, prefix="/api/v1/students", tags=["Students"])
app.include_router(clearance.router)
app.include_router(auth.router)
app.include_router(affairs.router)
app.include_router(slips.router)
app.include_router(deadline.router)
app.include_router(imports.router)
app.include_router(reports.router)
app.include_router(audit.router)
app.include_router(users.router)

app.mount("/client", StaticFiles(directory=CLIENT_DIR, html=True), name="client")


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/client/index.html")


@app.get("/health", tags=["System"])
def health_check():
    return {"status": "ok"}


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail},
                        headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc):
    errors = [{"loc": list(err["loc"]), "msg": err["msg"], "type": err["type"]}
              for err in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})
