# app/routers/contact_router.py
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, status
from fastapi.responses import JSONResponse
from typing import List, Optional
import tempfile
import os
import shutil
import logging
from datetime import datetime

from ..dependencies.auth import get_current_user
from ..managers.gsheet_manager import append_row, get_rows, get_sheet_url
from ..managers.llm_manager import extract_with_llm, run_ocr_with_timeout  # Assuming your OCR + LLM logic is here
from ..schemas.contact import ExtractResponse, ContactAppendRequest, ContactRow

logger = logging.getLogger(__name__)

router = APIRouter()

@router.get("/auth/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    """
    Return authenticated user profile and sheet URL.
    """
    email = current_user["email"]
    display_name = current_user.get("display_name", email.split("@")[0])
    sheet_id = current_user.get("sheet_id")
    sheet_url = get_sheet_url(sheet_id) if sheet_id else None

    return {
        "email": email,
        "display_name": display_name,
        "sheet_id": sheet_id,
        "sheet_url": sheet_url,
    }

@router.post("/extract-contact", response_model=ExtractResponse)
async def extract_contact(
    image: UploadFile = File(..., description="Business card image"),
    current_user: dict = Depends(get_current_user),
):
    """
    Extract contact details from uploaded business card image.
    - Saves image temporarily.
    - Runs OCR (EasyOCR + Tesseract fallback).
    - Uses Groq LLM for structured extraction.
    - Returns cleaned contact data.
    Does NOT append to sheet yet (client confirms first).
    """
    email = current_user["email"]
    logger.info(f"Extraction request for {email}")

    if not image.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="File must be an image")

    # Create secure temp directory
    temp_dir = tempfile.mkdtemp()
    temp_path = os.path.join(temp_dir, "uploaded_card.jpg")

    try:
        # Save uploaded file
        with open(temp_path, "wb") as f:
            shutil.copyfileobj(image.file, f)

        # Run OCR (your exact logic from llm_manager / bot.py)
        raw_text = run_ocr_with_timeout(temp_path, timeout=20)
        if not raw_text.strip():
            raise HTTPException(status_code=500, detail="OCR failed to extract any text")

        # Run LLM extraction (your exact algorithm)
        extracted = extract_with_llm(raw_text, raw_text)

        logger.info(f"Extraction successful for {email}: {extracted}")
        return ExtractResponse(**extracted)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Extraction error for {email}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Failed to process image")
    finally:
        # Clean up temp files
        if os.path.exists(temp_path):
            os.remove(temp_path)
        if os.path.exists(temp_dir):
            os.rmdir(temp_dir)

@router.post("/append-contact")
async def append_contact(
    contact: ContactAppendRequest,
    current_user: dict = Depends(get_current_user),
):
    """
    Append confirmed contact to user's Google Sheet.
    Adds timestamp automatically.
    """
    email = current_user["email"]
    logger.info(f"Append request for {email}: {contact.dict()}")

    # Prepare row: Timestamp + contact fields (N/A preserved)
    row = [
        datetime.now().isoformat(),
        contact.name or "N/A",
        contact.company or "N/A",
        contact.description or "N/A",
        contact.phone or "N/A",
        contact.email or "N/A",
    ]

    success = append_row(email, row)
    if not success:
        raise HTTPException(status_code=500, detail="Failed to append to sheet")

    return {"status": "success", "message": "Contact added to sheet"}

@router.get("/contacts", response_model=List[ContactRow])
async def list_contacts(
    limit: Optional[int] = 50,
    current_user: dict = Depends(get_current_user),
):
    """
    Fetch recent contacts from user's sheet.
    """
    email = current_user["email"]
    rows = get_rows(email, num_rows=limit or 50)

    # Convert to list of ContactRow models (skip any malformed rows)
    contacts = []
    for row in rows:
        if len(row) >= 6:
            contacts.append(ContactRow(
                timestamp=row[0],
                name=row[1],
                company=row[2],
                description=row[3],
                phone=row[4],
                email=row[5],
            ))

    return contacts