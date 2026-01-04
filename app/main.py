# app/main.py
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware
import logging
import os

from .routers.auth_router import router as auth_router
from .routers.contact_router import router as contact_router
from .database import init_db
from config import REDIRECT_URI, SESSION_SECRET_KEY

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="SaveMyName.in Backend",
    description="Backend API for SaveMyName.in – Business card scanner to Google Sheets",
    version="1.0.0"
)

# Secure session middleware
app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET_KEY,
    session_cookie="savemyname_session",
    max_age=60 * 60 * 24 * 30,  # 30 days
    same_site="lax",
    https_only=True  # Set to False in local dev if not using HTTPS
)

# Include API routers
app.include_router(auth_router, prefix="/auth")
app.include_router(contact_router, prefix="/api")

# Serve built frontend (PWA static files) from / (root)
# Assumes frontend/dist exists (from Docker multi-stage build)
frontend_dist = os.path.join(os.path.dirname(__file__), "..", "frontend", "dist")
if os.path.exists(frontend_dist):
    app.mount("/", StaticFiles(directory=frontend_dist, html=True), name="frontend")
    logger.info("Frontend static files mounted from frontend/dist")
else:
    logger.warning("frontend/dist not found – frontend will not be served (OK for API-only testing)")

@app.on_event("startup")
async def startup_event():
    init_db()  # Initialize SQLite database and create tables
    logger.info("Database initialized (SQLite)")
    logger.info(f"OAuth Redirect URI configured: {REDIRECT_URI}")
    logger.info("⚠️  Make sure this URL is added to Google Cloud Console OAuth credentials!")

@app.get("/health", tags=["health"])
async def health_check():
    """Simple health endpoint for monitoring/Docker"""
    return {"status": "healthy", "service": "SaveMyName.in Backend"}

@app.get("/api-root", response_class=HTMLResponse)
async def api_root():
    """Fallback root for API (if no frontend mounted)"""
    return """
    <html>
        <head><title>SaveMyName.in Backend</title></head>
        <body style="font-family: Arial; text-align: center; padding: 50px; background: #111111; color: #ffffff;">
            <h1>📸 SaveMyName.in Backend API</h1>
            <p>Server running! API endpoints available under /api and /auth.</p>
            <p><a href="https://savemyname.in" style="background: #0088cc; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px;">← Open SaveMyName.in App</a></p>
        </body>
    </html>
    """

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Custom handler for 404 and other HTTP errors"""
    if exc.status_code == 404:
        return HTMLResponse(f"""
        <html><body style="font-family: Arial; text-align: center; padding: 50px; background: #111111; color: #ffffff;">
            <h2>❌ Page Not Found (404)</h2>
            <p>The requested URL was not found.</p>
            <p><strong>Requested:</strong> {request.url.path}</p>
            <p>If you're trying to sign in, check your REDIRECT_URI and Google Console setup.</p>
            <a href="https://savemyname.in" style="background: #0088cc; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px;">← Back to SaveMyName.in</a>
        </body></html>
        """, status_code=404)
    return HTMLResponse(f"<h1>{exc.status_code} Error</h1><p>{exc.detail}</p>", status_code=exc.status_code)