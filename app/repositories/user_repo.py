# app/repositories/user_repo.py
from sqlalchemy.orm import Session
from ..models.user import User
from datetime import datetime
from typing import Optional

PLAN_LIMITS = {
    "free": 10,
    "starter": 25,
    "pro": 100
}

def get_user_by_email(db: Session, email: str) -> Optional[User]:
    return db.query(User).filter(User.email == email).first()

def create_or_update_user(
    db: Session,
    email: str,
    access_token: str,
    refresh_token: Optional[str],
    sheet_id: Optional[str],
    display_name: Optional[str] = None,
):
    user = get_user_by_email(db, email)
    if not user:
        user = User(email=email)
        db.add(user)

    user.access_token = access_token
    user.refresh_token = refresh_token or user.refresh_token
    user.sheet_id = sheet_id or user.sheet_id
    user.display_name = display_name or user.display_name or email.split("@")[0]

    # Plan defaults (free if new)
    if not hasattr(user, "plan"):
        user.plan = "free"
        user.scans_used = 0
        user.scans_limit = 10
        user.last_scan_reset = datetime.now()

    db.commit()
    db.refresh(user)
    return user

def increment_scan_count(db: Session, email: str):
    user = get_user_by_email(db, email)
    if user:
        # Monthly reset
        today = datetime.now().date()
        last_reset = user.last_scan_reset.date() if user.last_scan_reset else today
        if last_reset.month != today.month or last_reset.year != today.year:
            user.scans_used = 0
            user.last_scan_reset = datetime.now()

        user.scans_used += 1
        user.scans_limit = PLAN_LIMITS.get(user.plan, 10)
        db.commit()

def check_scan_limit(db: Session, email: str) -> bool:
    user = get_user_by_email(db, email)
    if not user:
        return False
    # Reset if needed
    today = datetime.now().date()
    last_reset = user.last_scan_reset.date() if user.last_scan_reset else today
    if last_reset.month != today.month or last_reset.year != today.year:
        user.scans_used = 0
        user.last_scan_reset = datetime.now()
        user.scans_limit = PLAN_LIMITS.get(user.plan, 10)
        db.commit()
    return user.scans_used < user.scans_limit

def update_user_plan(db: Session, email: str, plan: str, subscription_id: Optional[str] = None):
    user = get_user_by_email(db, email)
    if user:
        user.plan = plan
        user.scans_limit = PLAN_LIMITS.get(plan, 10)
        user.subscription_id = subscription_id
        # Reset scans on upgrade
        user.scans_used = 0
        user.last_scan_reset = datetime.now()
        db.commit()