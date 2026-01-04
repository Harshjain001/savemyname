# app/routers/payment_router.py
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
import razorpay
import logging

from ..dependencies.auth import get_current_user
from config import RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET  # Add to .env

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/payment")

client = razorpay.Client(auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET))

class OrderRequest(BaseModel):
    amount: int  # in paise (e.g., 99900 for ₹999)
    currency: str = "INR"
    receipt: str

class VerifyRequest(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str

@router.post("/create-order")
async def create_order(request: OrderRequest, current_user: dict = Depends(get_current_user)):
    try:
        order = client.order.create({
            "amount": request.amount,
            "currency": request.currency,
            "receipt": request.receipt,
        })
        return {"order_id": order["id"], "amount": order["amount"]}
    except Exception as e:
        logger.error(f"Order creation failed: {e}")
        raise HTTPException(status_code=500, detail="Payment order creation failed")

@router.post("/verify")
async def verify_payment(payload: VerifyRequest, current_user: dict = Depends(get_current_user)):
    try:
        client.utility.verify_payment_signature({
            "razorpay_order_id": payload.razorpay_order_id,
            "razorpay_payment_id": payload.razorpay_payment_id,
            "razorpay_signature": payload.razorpay_signature,
        })
        # TODO: Mark user as premium in users.json (e.g., update_user_field(email, "premium", True))
        return {"status": "success"}
    except razorpay.errors.SignatureVerificationError:
        raise HTTPException(status_code=400, detail="Invalid signature")
    except Exception as e:
        logger.error(f"Verification failed: {e}")
        raise HTTPException(status_code=500, detail="Verification failed")

@router.get("/status")
async def payment_status(current_user: dict = Depends(get_current_user)):
    # TODO: Return premium status from user data
    return {"premium": current_user.get("premium", False)}