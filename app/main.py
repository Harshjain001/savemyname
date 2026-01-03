# app/main.py
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware
import logging

from .routers.auth_router import router as auth_router
from .routers.contact_router import router as contact_router
from .managers.json_manager import init_json
from config import REDIRECT_URI, SESSION_SECRET_KEY  # Add SESSION_SECRET_KEY to your .env

# Configure structured logging (replaces print statements for production readiness)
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

# Secure session middleware (HTTP-only, SameSite=Lax, Secure in production)
app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET_KEY,  # Strong random secret in .env
    session_cookie="savemyname_session",
    max_age=60 * 60 * 24 * 30,  # 30 days
    same_site="lax",
    https_only=True  # Set to False for local dev if needed
)

# Include routers
app.include_router(auth_router, prefix="/auth")
app.include_router(contact_router, prefix="/api")

@app.on_event("startup")
async def startup_event():
    init_json()
    logger.info("FastAPI startup: JSON initialized")
    logger.info(f"OAuth Redirect URI configured: {REDIRECT_URI}")
    logger.info("⚠️  Make sure this URL is added to Google Cloud Console OAuth credentials!")

@app.get("/", response_class=HTMLResponse)
async def root():
    return """
    <html>
        <head><title>SaveMyName.in Backend</title></head>
        <body style="font-family: Arial; text-align: center; padding: 50px; background: #111111; color: #ffffff;">
            <h1>📸 SaveMyName.in Backend</h1>
            <p>Server running! Ready for authentication and API calls.</p>
            <p><a href="https://savemyname.in" style="background: #0088cc; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px;">← Open SaveMyName.in App</a></p>
        </body>
    </html>
    """

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Handle 404 and other HTTP errors with helpful message"""
    if exc.status_code == 404:
        return HTMLResponse(f"""
        <html><body style="font-family: Arial; text-align: center; padding: 50px; background: #111111; color: #ffffff;">
            <h2>❌ Page Not Found (404)</h2>
            <p>The requested URL was not found on this server.</p>
            <p><strong>Requested:</strong> {request.url.path}</p>
            <p>If you're trying to sign in, make sure:</p>
            <ul style="text-align: left; display: inline-block;">
                <li>The FastAPI server is running</li>
                <li>The REDIRECT_URI in your .env matches this server's URL</li>
                <li>The same URI is added to Google Cloud Console OAuth credentials</li>
            </ul>
            <a href="https://savemyname.in" style="background: #0088cc; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px; margin-top: 20px; display: inline-block;">← Back to SaveMyName.in</a>
        </body></html>
        """, status_code=404)
    return HTMLResponse(f"<h1>{exc.status_code} Error</h1><p>{exc.detail}</p>", status_code=exc.status_code)