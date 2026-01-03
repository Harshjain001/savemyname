# app/dependencies/auth.py
from fastapi import Depends, HTTPException, Request, status
from typing import Dict, Optional
import logging

from ..managers.json_manager import get_user, update_user_tokens
from ..managers.oauth_manager import refresh_and_get_access

logger = logging.getLogger(__name__)

async def get_current_user(request: Request) -> Dict:
    """
    FastAPI dependency: Retrieves the current authenticated user from session.
    - Validates session cookie.
    - Loads user data by email.
    - Automatically refreshes expired access token if refresh_token exists.
    - Updates stored tokens on refresh.
    - Returns full user dict with valid access_token.
    Raises HTTPException(401) if not authenticated or credentials invalid.
    """
    # Get email from secure session cookie
    email: Optional[str] = request.session.get("email")
    if not email:
        logger.debug("No session email found – unauthorized")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Load user data
    user = get_user(email)
    if not user:
        logger.warning(f"Session email {email} not found in users.json – clearing session")
        request.session.clear()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid session",
        )

    # Check if access_token is present
    access_token = user.get("access_token")
    refresh_token = user.get("refresh_token")
    if not access_token:
        logger.warning(f"No access_token for {email} – requires re-auth")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing credentials – please sign in again",
        )

    # Attempt lightweight validation + auto-refresh if needed
    try:
        # Use userinfo endpoint as lightweight token validity check
        test_url = "https://www.googleapis.com/oauth2/v2/userinfo"
        headers = {"Authorization": f"Bearer {access_token}"}
        import requests
        response = requests.get(test_url, headers=headers, timeout=8)
        if response.status_code == 200:
            # Token valid – return user with current access_token
            user["access_token"] = access_token  # Ensure it's in returned dict
            return user
    except Exception as e:
        logger.debug(f"Token validation request failed (may be expired): {e}")

    # If validation failed and we have refresh_token, refresh it
    if refresh_token:
        try:
            logger.info(f"Refreshing access token for {email}")
            new_tokens = refresh_and_get_access(refresh_token)
            new_access = new_tokens.get("access_token")
            if new_access:
                # Update storage (refresh_token usually stays the same unless new one issued)
                new_refresh = new_tokens.get("refresh_token", refresh_token)
                update_user_tokens(email, new_access, new_refresh)
                user["access_token"] = new_access
                user["refresh_token"] = new_refresh
                logger.info(f"Token refreshed successfully for {email}")
                return user
        except Exception as e:
            logger.error(f"Token refresh failed for {email}: {e}")

    # If we reach here: token invalid and no refresh possible
    logger.warning(f"Invalid/expired credentials for {email} – forcing re-auth")
    request.session.clear()
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Credentials expired – please sign in again",
    )