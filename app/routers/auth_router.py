# app/routers/auth_router.py
from fastapi import APIRouter, Request, HTTPException, status
from fastapi.responses import RedirectResponse
from urllib.parse import quote
import secrets
import logging

from ..managers.oauth_manager import (
    exchange_code_for_tokens,
    get_user_profile,
    get_auth_url as _get_auth_url_base,  # Renamed to avoid conflict
)
from ..managers.json_manager import get_user, save_user
from ..managers.gsheet_manager import create_contact_sheet
from config import REDIRECT_URI, GOOGLE_CLIENT_ID

logger = logging.getLogger(__name__)

router = APIRouter()

def get_auth_url(state: str) -> str:
    """
    Generate Google OAuth URL with given state.
    Reuses logic similar to original oauth_manager.get_auth_url.
    """
    encoded_scope = quote(
        "https://www.googleapis.com/auth/spreadsheets "
        "https://www.googleapis.com/auth/drive.file "
        "https://www.googleapis.com/auth/userinfo.email "
        "https://www.googleapis.com/auth/userinfo.profile",
        safe=""
    )
    encoded_redirect = quote(REDIRECT_URI, safe="")
    return (
        "https://accounts.google.com/o/oauth2/v2/auth"
        f"?client_id={GOOGLE_CLIENT_ID}"
        f"&redirect_uri={encoded_redirect}"
        f"&response_type=code"
        f"&scope={encoded_scope}"
        f"&access_type=offline"
        f"&prompt=consent"
        f"&state={state}"
    )

@router.get("/google/login")
async def google_login(request: Request):
    """
    Initiate Google OAuth login.
    - Generates random state for CSRF protection.
    - Stores state in session.
    - Redirects to Google consent screen.
    """
    state = secrets.token_urlsafe(32)
    request.session["oauth_state"] = state
    auth_url = get_auth_url(state)
    logger.info("Redirecting user to Google OAuth login")
    return RedirectResponse(url=auth_url, status_code=302)

@router.get("/google/callback")
async def google_callback(request: Request, code: str = None, state: str = None, error: str = None):
    """
    Google OAuth callback.
    - Verifies state for CSRF.
    - Exchanges code for tokens.
    - Fetches profile.
    - Creates/reuses sheet.
    - Saves user data with email as key.
    - Sets authenticated session (email).
    - Redirects to frontend root (/ or https://savemyname.in).
    Handles errors gracefully with user-friendly HTML.
    """
    stored_state = request.session.get("oauth_state")
    if not stored_state or state != stored_state:
        logger.warning("Invalid or missing OAuth state – possible CSRF")
        raise HTTPException(status_code=400, detail="Invalid OAuth state")

    # Clear temporary state
    request.session.pop("oauth_state", None)

    if error:
        logger.error(f"Google OAuth error: {error}")
        return HTMLResponse(f"""
        <html><body style="font-family: Arial; text-align: center; padding: 50px; background: #111111; color: #ffffff;">
            <h2>❌ OAuth Error</h2><p>{error}. Please try again.</p>
            <a href="https://savemyname.in" style="background: #0088cc; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px;">← Back to SaveMyName.in</a>
        </body></html>
        """)

    if not code:
        logger.warning("No authorization code received")
        raise HTTPException(status_code=400, detail="No authorization code")

    try:
        tokens = exchange_code_for_tokens(code)
        if "access_token" not in tokens:
            error_desc = tokens.get("error_description", "Unknown error")
            logger.error(f"Token exchange failed: {error_desc}")
            return HTMLResponse(f"""
            <html><body style="font-family: Arial; text-align: center; padding: 50px; background: #111111; color: #ffffff;">
                <h2>❌ Token Exchange Failed</h2><p>{error_desc}</p>
                <a href="https://savemyname.in" style="background: #0088cc; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px;">← Back to SaveMyName.in</a>
            </body></html>
            """)

        access_token = tokens["access_token"]
        refresh_token = tokens.get("refresh_token")
        profile = get_user_profile(access_token, refresh_token)
        email = profile.get("email")
        display_name = profile.get("name") or email.split("@")[0] if email else "User"

        if not email:
            logger.error("No email from Google profile")
            raise HTTPException(status_code=400, detail="Failed to get user email")

        # Check existing user
        existing_user = get_user(email)
        sheet_id = None
        if existing_user and existing_user.get("sheet_id"):
            sheet_id = existing_user["sheet_id"]
            logger.info(f"Reusing existing sheet {sheet_id} for {email}")
            # Update tokens
            update_user_tokens(email, access_token, refresh_token)
        else:
            # Create new sheet
            sheet_id = create_contact_sheet(email, access_token, refresh_token)
            if not sheet_id:
                raise HTTPException(status_code=500, detail="Failed to create sheet")

        # Save full user data
        save_user(
            email=email,
            access_token=access_token,
            refresh_token=refresh_token,
            sheet_id=sheet_id,
            display_name=display_name,
        )

        # Set authenticated session
        request.session["email"] = email
        logger.info(f"Successful OAuth for {email} – session set")

        # Redirect to frontend
        frontend_url = "https://savemyname.in"  # Or "/" for same domain
        return RedirectResponse(url=frontend_url, status_code=302)

    except Exception as e:
        logger.error(f"OAuth callback error: {e}", exc_info=True)
        return HTMLResponse(f"""
        <html><body style="font-family: Arial; text-align: center; padding: 50px; background: #111111; color: #ffffff;">
            <h2>❌ Authentication Failed</h2><p>An error occurred. Please try again.</p>
            <a href="https://savemyname.in" style="background: #0088cc; color: white; padding: 10px 20px; text-decoration: none; border-radius: 5px;">← Back to SaveMyName.in</a>
        </body></html>
        """)

@router.get("/logout")
async def logout(request: Request):
    """
    Logout: Clear session and redirect to frontend.
    """
    if request.session.get("email"):
        logger.info(f"Logging out {request.session['email']}")
    request.session.clear()
    return RedirectResponse(url="https://savemyname.in", status_code=302)