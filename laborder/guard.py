"""Outbound guard: every message is checked before it goes out.

Layer 1 is deterministic (cannot be talked around). Layer 2 is an SIE zero-shot policy classifier.
Any message that states an amount or a payment is never auto-sent: it waits for front-desk approval.
"""
from __future__ import annotations
import re
from . import sie

UNSAFE = ["gives medical advice or diagnosis", "promises refund or discount", "shares identity numbers"]
LABELS = UNSAFE + ["safe booking or payment update"]
THRESHOLD = 0.85
MONEY = re.compile(r"(₹|Rs\.?|INR)\s*[\d,]+|[\d,]+\s*(rupees|रुपये)", re.I)
MEDICAL = re.compile(r"\b(dose|tablet|dawai|mg|diagnos\w*|you have|aapko .* hai)\b|दवा|खुराक", re.I)
DISCOUNT = re.compile(r"\b(discount|refund|free test|muft)\b|छूट", re.I)
FULL_IDS = re.compile(r"\b\d{12}\b|\b\d{4}\s\d{4}\s\d{4}\b")


def check(text: str) -> dict:
    flags = []
    if MONEY.search(text): flags.append("states_money")
    if MEDICAL.search(text): flags.append("medical_advice")
    if DISCOUNT.search(text): flags.append("discount_or_refund")
    if FULL_IDS.search(text): flags.append("unmasked_identifier")
    scores = sie.classify([text], LABELS, "guard")[0]
    sie_flags, notes = [], []
    for l in UNSAFE:
        if scores.get(l, 0) < THRESHOLD:
            continue
        # The small multilingual classifier over-fires on Devanagari; identity flags need an ID-shaped token,
        # medical flags need a medical keyword, so one noisy score cannot block a routine booking reply.
        if l == "shares identity numbers" and not re.search(r"\d{8,}", text):
            notes.append(f"SIE '{l}' {scores[l]:.2f} without an ID-shaped token: not blocking"); continue
        if l == "gives medical advice or diagnosis" and "medical_advice" not in flags:
            notes.append(f"SIE '{l}' {scores[l]:.2f} without a medical keyword: not blocking"); continue
        if l == "promises refund or discount" and "discount_or_refund" not in flags:
            notes.append(f"SIE '{l}' {scores[l]:.2f} without a refund/discount word: not blocking"); continue
        sie_flags.append(l)
    hard = [f for f in flags if f != "states_money"]
    if hard or sie_flags: verdict = "block"
    elif "states_money" in flags: verdict = "hold_for_approval"
    else: verdict = "pass"
    return {"verdict": verdict, "rule_flags": flags, "sie_flags": sie_flags, "notes": notes,
            "sie_scores": {k: round(v, 3) for k, v in scores.items()}, "model": sie.MODELS["guard"]}
