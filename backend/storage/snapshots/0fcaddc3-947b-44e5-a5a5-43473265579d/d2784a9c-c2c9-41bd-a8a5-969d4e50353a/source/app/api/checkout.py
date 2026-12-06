from fastapi import APIRouter
from app.services.invoice_service import create_invoice

router = APIRouter()

@router.post('/checkout')
def checkout_endpoint(order_id: int, amount: float):
    return create_invoice(order_id, amount)
