from contextlib import asynccontextmanager                 # NEW
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from .routes import students, clearance, auth, slips, reports, audit
from .db import init_db


@asynccontextmanager                                       # NEW
async def lifespan(app: FastAPI):                          # NEW
    init_db()  # ✅ Creates tables on first run (was the startup handler)
    yield


app = FastAPI(title="DNSC e-Clearance Hub", lifespan=lifespan)   # CHANGED: added lifespan

CLIENT_DIR = Path(__file__).resolve().parent.parent / "client"


# ─────────────────────────────────────────────
# 📍 API Routes
# ─────────────────────────────────────────────

# Every router now lives under /api/v1 (the clearance router already carries that prefix itself).
app.include_router(students.router, prefix="/api/v1/students", tags=["Students"])
app.include_router(clearance.router)
app.include_router(auth.router)
app.include_router(slips.router)
app.include_router(reports.router)
app.include_router(audit.router)


# ─────────────────────────────────────────────
# 🖥️ Front end (serves the client/ folder)
# ─────────────────────────────────────────────

app.mount("/client", StaticFiles(directory=CLIENT_DIR, html=True), name="client")


@app.get("/", include_in_schema=False)
def home():
    return RedirectResponse("/client/index.html")


@app.get("/health", tags=["System"])
def health_check():
    return {"status": "ok"}


# ─────────────────────────────────────────────
# 🔒 Global Error Handlers
# ─────────────────────────────────────────────

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": [{
                "loc": [],
                "msg": exc.detail,
                "type": f"HTTP_{exc.status_code}"
            }]
        }
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc):
    errors = []
    for err in exc.errors():
        errors.append({
            "loc": list(err["loc"]),
            "msg": err["msg"],
            "type": err["type"]
        })
    return JSONResponse(
        status_code=422,
        content={"detail": errors}
    )