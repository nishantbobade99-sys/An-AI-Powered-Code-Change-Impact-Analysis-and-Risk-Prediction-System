from app.models.order import Order

def process_payment(order_id: int, amount: float) -> dict:
    return {'order_id': order_id, 'paid': amount}

def refund_payment(order_id: int) -> bool:
    return True
