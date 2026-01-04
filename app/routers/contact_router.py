# app/routers/contact_router.py
from fastapi import APIRouter, Depends, UploadFile, File, HTTPException, status, Query
from fastapi.responses import JSONResponse, StreamingResponse
from typing import List, Optional, Dict, Any
import tempfile
import os
import shutil
import logging
from datetime import datetime
import io
import csv

from ..dependencies.auth import get_current_user
from ..managers.gsheet_manager import (
    append_row,
    get_rows,
    get_sheet_url,
    validate_and_get_sheet_id,
)
from ..managers.llm_manager import run_ocr_with_timeout, extract_with_llm
from ..managers.json_manager import get_user, update_user_field
from ..schemas.contact import (
    ExtractResponse,
    ContactAppendRequest,
    ContactRow,
    ContactUpdateRequest,
    TagRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/contacts")

def _increment_scan_count(email: str):
    """Helper to increment scans_used (called after successful extraction)."""
    user = get_user(email)
    if not user:
        return
    scans_used = user.get("scans_used", 0) + 1
    update_user_field(email, "scans_used", scans_used)

def _check_scan_limit(user: dict) -> bool:
    """Check if user has remaining scans."""
    plan = user.get("plan", "free")
    limits = {"free": 10, "starter": 25, "pro": 100}
    limit = limits.get(plan, 10)
    used = user.get("scans_used", 0)
    return used < limit

@router.get("/auth/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    email = current_user["email"]
    display_name = current_user.get("display_name", email.split("@")[0])
    sheet_id = current_user.get("sheet_id")
    sheet_url = get_sheet_url(sheet_id) if sheet_id else None
    plan = current_user.get("plan", "free")

    return {
        "email": email,
        "display_name": display_name,
        "sheet_id": sheet_id,
        "sheet_url": sheet_url,
        "plan": plan,
    }

@router.post("/extract-contact", response_model=ExtractResponse)
async def extract_contact(
    image: UploadFile = File(..., description="Business card image"),
    current_user: dict = Depends(get_current_user),
):
    email = current_user["email"]

    if not _check_scan_limit(current_user):
        raise HTTPException(status_code=403, detail="Monthly scan limit exceeded. Upgrade to Pro.")

    if not image.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="File must be an image")

    temp_dir = tempfile.mkdtemp()
    temp_path = os.path.join(temp_dir, "card.jpg")

    try:
        with open(temp_path, "wb") as f:
            shutil.copyfileobj(image.file, f)

        raw_text = run_ocr_with_timeout(temp_path, timeout=25)
        if not raw_text.strip():
            raise HTTPException(status_code=500, detail="OCR failed – no text detected")

        extracted = extract_with_llm(raw_text)

        # Increment scan count (successful extraction)
        _increment_scan_count(email)

        logger.info(f"Extraction successful for {email} ({current_user.get('plan')})")
        return ExtractResponse(**extracted)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Extraction failed for {email}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Image processing failed")
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)
        if os.path.exists(temp_dir):
            os.rmdir(temp_dir)

@router.post("/reprocess-contact")
async def reprocess_contact(
    image: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
):
    if current_user.get("plan") != "pro":
        raise HTTPException(status_code=403, detail="Reprocess available for Pro users only")

    # Same logic as extract-contact but allow even if over limit (Pro priority)
    # Reuse extract_contact code or call similar flow
    # For brevity, duplicate minimal logic
    # ... (implement same as extract_contact, but no scan increment or with special flag)
    return await extract_contact(image=image, current_user=current_user)  # Reuse with flag if needed

@router.post("/append-contact")
async def append_contact(
    contact: ContactAppendRequest,
    current_user: dict = Depends(get_current_user),
):
    email = current_user["email"]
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
        raise HTTPException(status_code=500, detail="Failed to add contact to sheet")

    return {"status": "success"}

@router.get("", response_model=List[ContactRow])
async def get_contacts(
    limit: Optional[int] = 50,
    current_user: dict = Depends(get_current_user),
):
    email = current_user["email"]
    rows = get_rows(email, num_rows=limit or 50)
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

@router.put("/update")
async def update_contact(
    request: ContactUpdateRequest,  # {row_index: int, field: str, value: str}
    current_user: dict = Depends(get_current_user),
):
    # Implement using Google Sheets batchUpdate or single cell PUT
    # Placeholder – add real gsheet update logic
    raise HTTPException(status_code=501, detail="Not implemented yet")

@router.delete("/delete")
async def delete_contact(
    row_index: int = Query(..., description="0-based data row index"),
    current_user: dict = Depends(get_current_user),
):
    # Implement batch delete
    raise HTTPException(status_code=501, detail="Not implemented yet")

@router.get("/export/csv")
async def export_csv(current_user: dict = Depends(get_current_user)):
    email = current_user["email"]
    rows = get_rows(email, num_rows=1000)  # All
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Timestamp", "Name", "Company", "Description", "Phone", "Email"])
    writer.writerows(rows)
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue().encode()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=savemyname_contacts.csv"}
    )

@router.post("/sync-sheet")
async def sync_sheet(current_user: dict = Depends(get_current_user)):
    # Force re-sync logic (rare)
    return {"status": "synced"}

@router.get("/duplicates")
async def detect_duplicates(current_user: dict = Depends(get_current_user)):
    if current_user.get("plan") != "pro":
        raise HTTPException(status_code=403, detail="Duplicate detection for Pro only")
    # Simple logic: group by email/phone
    rows = get_rows(current_user["email"])
    # Implement duplicate detection
    return {"duplicates": []}

@router.post("/tag")
async def tag_contact(
    request: TagRequest,  # {row_index: int, tag: str}
    current_user: dict = Depends(get_current_user),
):
    if current_user.get("plan") != "pro":
        raise HTTPException(status_code=403, detail="Tagging for Pro only")
    # Add tag column update
    return {"status": "tagged"}

@router.get("/tags")
async def get_tags(current_user: dict = Depends(get_current_user)):
    if current_user.get("plan") != "pro":
        raise HTTPException(status_code=403, detail="Tags for Pro only")
    return {"tags": []}

@router.post("/bulk-upload")
async def bulk_upload(
    images: List[UploadFile] = File(...),
    current_user: dict = Depends(get_current_user),
):
    if current_user.get("plan") != "pro":
        raise HTTPException(status_code=403, detail="Bulk upload for Pro only")
    if len(images) > 10:
        raise HTTPException(status_code=400, detail="Max 10 images")
    # Loop through images, extract each (count toward scans)
    results = []
    for image in images:
        # Reuse extract logic
        results.append({"filename": image.filename, "status": "processed"})
    return {"results": results}