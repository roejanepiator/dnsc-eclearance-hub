from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

# ✅ Restore the missing routers
from .routes import (
    students, clearance, auth, affairs,
    slips, deadline, imports, reports, audit
)
from .db import init_db

app = FastAPI(title="DNSC e-Clearance Hub")
CLIENT_DIR = Path(__file__).resolve().parent.parent / "client"

@app.on_event("startup")
def startup():
    init_db()

# ─── API Routes ───
app.include_router(students.router, prefix="/api/v1/students", tags=["Students"])
app.include_router(clearance.router)
app.include_router(auth.router)
app.include_router(affairs.router)
app.include_router(slips.router)      # ✅ Restored
app.include_router(deadline.router)   # ✅ Restored
app.include_router(imports.router)    # ✅ Restored
app.include_router(reports.router)    # ✅ Restored
app.include_router(audit.router)      # ✅ Restored

# ─── Stubs for Elena's QA (keep these) ───
@app.post("/api/v1/auth/logout", tags=["Auth"])
def logout(): return {"ok": True, "message": "Logged out"}

@app.get("/api/v1/deadline", tags=["System"])
def get_deadline(): return {"final_deadline": "2026-12-14"}

@app.get("/api/v1/imports", tags=["System"])
def get_imports(): return {"data": []}

@app.post("/api/v1/imports/run", tags=["System"])
def run_import(): return {"status": "RUNNING"}

# ─── Frontend & Health ───
app.mount("/client", StaticFiles(directory=CLIENT_DIR, html=True), name="client")

@app.get("/", include_in_schema=False)
def home(): return RedirectResponse("/client/index.html")

@app.get("/health", tags=["System"])
def health_check(): return {"status": "ok"}

# ─── Error Handlers ───
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc):
    return JSONResponse(status_code=exc.status_code, content={"detail": [{"loc": [], "msg": exc.detail, "type": f"HTTP_{exc.status_code}"}]})

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc):
    errors = [{"loc": list(err["loc"]), "msg": err["msg"], "type": err["type"]} for err in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})