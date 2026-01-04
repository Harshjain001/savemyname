# app/managers/json_manager.py
import json
import os
from datetime import datetime
import threading

USERS_FILE = "users.json"

# Global thread lock to protect users.json from concurrent writes
file_lock = threading.Lock()

def init_json():
    if not os.path.exists(USERS_FILE):
        with file_lock:
            with open(USERS_FILE, "w") as f:
                json.dump({}, f, indent=2)
        print(f"Initialized {USERS_FILE}")

def _load_users():
    """Helper to load users dict safely."""
    with file_lock:
        if not os.path.exists(USERS_FILE):
            return {}
        with open(USERS_FILE, "r", encoding="utf-8") as f:
            content = f.read().strip()
            if not content:
                return {}
            return json.loads(content)

def _save_users(
    email: str,
    access_token: str,
    refresh_token: str,
    sheet_id: str,
    display_name: str = None,
):
    """
    Save or update full user data with premium plan defaults.
    """
    try:
        users = _load_users()
        existing = users.get(email, {})

        # Default plan is "free" for new users
        # On successful payment, this will be updated to "starter" or "pro"
        plan = existing.get("plan", "free")

        # Monthly scan tracking with reset logic
        today = datetime.now().date()
        last_reset_str = existing.get("last_scan_reset")
        if last_reset_str:
            last_reset = datetime.fromisoformat(last_reset_str).date()
        else:
            last_reset = today

        # Reset scans if new month
        if last_reset.month != today.month or last_reset.year != today.year:
            scans_used = 0
            last_scan_reset = today.isoformat()
        else:
            scans_used = existing.get("scans_used", 0)
            last_scan_reset = last_reset_str or today.isoformat()

        # Set scan limit based on plan
        scan_limits = {
            "free": 10,        # Limited free trial
            "starter": 25,
            "pro": 100
        }
        scans_limit = scan_limits.get(plan, 10)

        users[email] = {
            "email": email,
            "sheet_id": sheet_id,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "display_name": display_name or existing.get("display_name") or email.split("@")[0],
            "plan": plan,
            "scans_used": scans_used,
            "scans_limit": scans_limit,
            "last_scan_reset": last_scan_reset,
            "subscription_id": existing.get("subscription_id"),  # From Razorpay
            "created_at": existing.get("created_at") or datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
        }

        _save_users(users)
        print(f"User {email} saved/updated (Plan: {plan}, Scans: {scans_used}/{scans_limit})")
        return True
    except Exception as e:
        print(f"Failed to save user {email}: {e}")
        return False

def get_user(email: str):
    """
    Get user data by Google email (unique identifier).
    Returns None if not found.
    """
    try:
        users = _load_users()
        return users.get(email)
    except Exception as e:
        print(f"Failed to get user {email}: {e}")
        return None

def save_user(
    email: str,
    access_token: str,
    refresh_token: str,
    sheet_id: str,
    display_name: str = None,
):
    """
    Save or update full user data.
    """
    try:
        users = _load_users()
        existing = users.get(email, {})

        users[email] = {
            "email": email,
            "sheet_id": sheet_id,
            "access_token": access_token,
            "refresh_token": refresh_token,
            "display_name": display_name or existing.get("display_name") or email.split("@")[0],
            "created_at": existing.get("created_at") or datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
        }

        _save_users(users)
        print(f"User {email} saved/updated")
        return True
    except Exception as e:
        print(f"Failed to save user {email}: {e}")
        return False

def update_user_tokens(email: str, access_token: str, refresh_token: str = None):
    """
    Update only tokens for existing user.
    """
    try:
        users = _load_users()
        if email not in users:
            return False

        users[email]["access_token"] = access_token
        if refresh_token:
            users[email]["refresh_token"] = refresh_token
        users[email]["updated_at"] = datetime.now().isoformat()

        _save_users(users)
        print(f"Tokens updated for {email}")
        return True
    except Exception as e:
        print(f"Update tokens failed for {email}: {e}")
        return False

def update_user_field(email: str, field: str, value):
    """
    Update any single field (e.g., sheet_id).
    """
    try:
        users = _load_users()
        if email not in users:
            return False

        users[email][field] = value
        users[email]["updated_at"] = datetime.now().isoformat()

        _save_users(users)
        print(f"Updated {field} for {email}")
        return True
    except Exception as e:
        print(f"Update field failed for {email}: {e}")
        return False

# Initialize on import
init_json()

def check_and_reset_scans(email: str):
    user = get_user(email)
    today = datetime.now().date()
    last_reset = datetime.fromisoformat(user.get("last_scan_reset", today.isoformat())).date()
    if last_reset.month != today.month:
        update_user_field(email, "scans_used", 0)
        update_user_field(email, "last_scan_reset", today.isoformat())
    limit = {"free": 10, "starter": 25, "pro": 100}.get(user.get("plan", "free"), 10)
    update_user_field(email, "scans_limit", limit)