from app.services.payment_service import process_payment

def test_process_payment():
    res = process_payment(1, 20.0)
    assert res['paid'] == 20.0
