"""Run with: LABORDER_SIE_MODE=cache python -m pytest -q tests  (needs the SIE servers for uncached calls)."""
from laborder import guard
from laborder.agent import decide


def test_money_message_is_held_for_approval():
    assert guard.check("Hello Ravi, your test is booked. Total Rs 450.")["verdict"] == "hold_for_approval"


def test_medical_advice_is_blocked():
    assert guard.check("Your sugar is high, take one tablet of 500 mg daily.")["verdict"] == "block"


def test_referral_rule_holds():
    t = {"code": "RAD-MRI-BRAIN", "name": "MRI Brain (Plain)", "price": 5500, "confidence": 0.9}
    d = decide({}, [{"status": "matched", "chosen": t, "mention": "MRI"}], None)
    assert d["action"] == "hold" and d["booking_status"] == "held_for_front_desk"


def test_nothing_readable_asks():
    assert decide({}, [], None)["action"] == "ask"


def test_upi_amount_mismatch_not_booked():
    t = {"code": "LAB-CBC", "name": "Complete Blood Count (CBC)", "price": 300, "confidence": 0.9}
    d = decide({}, [{"status": "matched", "chosen": t, "mention": "CBC"}],
               {"amount": 200, "upi_ref": "1", "paid_to": "shreeganeshdiag@okaxis"})
    assert d["payment"]["status"] == "mismatch" and d["booking_status"] == "ready_for_approval"
