from fastapi import APIRouter, Depends
from ..dependencies.auth import get_current_user
from ..managers.json_manager import check_and_reset_scans

router = APIRouter(prefix="/user")

@router.get("/scan-usage")
async def scan_usage(current_user: dict = Depends(get_current_user)):
    check_and_reset_scans(current_user["email"])
    user = get_user(current_user["email"])  # Reload
    return {
        "used": user.get("scans_used", 0),
        "limit": user.get("scans_limit", 10),
        "remaining": user.get("scans_limit", 10) - user.get("scans_used", 0)
    }

@router.get("/plan-limits")
async def plan_limits(current_user: dict = Depends(get_current_user)):
    plan = current_user.get("plan", "free")
    limits = {
        "free": {"scans": 10, "reprocess": False, "tags": False},
        "starter": {"scans": 25, "reprocess": False, "tags": False},
        "pro": {"scans": 100, "reprocess": True, "tags": True}
    }
    return {"plan": plan, "limits": limits.get(plan, limits["free"])}