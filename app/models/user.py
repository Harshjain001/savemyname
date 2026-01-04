# app/models/user.py
from sqlalchemy import Column, String, Integer, DateTime, JSON
from sqlalchemy.sql import func
from ..database import Base
from datetime import datetime

class User(Base):
    __tablename__ = "users"

    # Primary key: Google email (unique)
    email = Column(String, primary_key=True, index=True)

    # OAuth tokens
    access_token = Column(String, nullable=False)
    refresh_token = Column(String, nullable=True)

    # Sheet
    sheet_id = Column(String, nullable=True)

    # Profile
    display_name = Column(String, nullable=True)

    # Premium / Subscription
    plan = Column(String, default="free")  # free, starter, pro
    scans_used = Column(Integer, default=0)
    scans_limit = Column(Integer, default=10)  # Updated on plan change
    last_scan_reset = Column(DateTime, default=func.now())
    subscription_id = Column(String, nullable=True)  # Razorpay sub_

    # Timestamps
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())

    # Future extensions (tags, etc.)
    extra_data = Column(JSON, default=dict)  # For tags, preferences