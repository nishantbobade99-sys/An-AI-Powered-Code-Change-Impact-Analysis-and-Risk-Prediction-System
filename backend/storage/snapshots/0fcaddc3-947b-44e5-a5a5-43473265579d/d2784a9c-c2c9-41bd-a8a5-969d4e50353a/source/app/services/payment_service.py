from app.models.order import Order

def process_payment(order_id: int, amount: float, currency: str = 'USD') -> dict:
    if amount <= 0:
        raise ValueError('Amount must be positive')
    return {'order_id': order_id, 'paid': amount, 'currency': currency}

def refund_payment(order_id: int) -> bool:
    return True
