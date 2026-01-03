# app/schemas/contact.py
from pydantic import BaseModel, Field
from typing import Optional

class ExtractResponse(BaseModel):
    """
    Response model for /api/extract-contact
    Structured contact extracted from business card.
    """
    name: Optional[str] = Field(default="N/A", description="Person's full name")
    company: Optional[str] = Field(default="N/A", description="Company name")
    description: Optional[str] = Field(default="N/A", description="Role/title")
    phone: Optional[str] = Field(default="N/A", description="Phone number (normalized)")
    email: Optional[str] = Field(default="N/A", description="Email address")

class ContactAppendRequest(BaseModel):
    """
    Request model for /api/append-contact
    Client-confirmed contact to add to sheet.
    """
    name: Optional[str] = Field(default="N/A")
    company: Optional[str] = Field(default="N/A")
    description: Optional[str] = Field(default="N/A")
    phone: Optional[str] = Field(default="N/A")
    email: Optional[str] = Field(default="N/A")

class ContactRow(BaseModel):
    """
    Model for individual row in /api/contacts list response.
    Matches Google Sheet columns.
    """
    timestamp: str
    name: str
    company: str
    description: str
    phone: str
    email: str