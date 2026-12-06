from app.services.payment_service import process_payment

def create_invoice(order_id: int, amount: float) -> dict:
    receipt = process_payment(order_id, amount)
    return {'invoice': receipt}
