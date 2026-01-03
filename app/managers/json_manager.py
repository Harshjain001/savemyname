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

def _save_users(users: dict):
    """Helper to save users dict safely."""
    with file_lock:
        with open(USERS_FILE, "w", encoding="utf-8") as f:
            json.dump(users, f, indent=2, ensure_ascii=False)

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