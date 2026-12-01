"""LabOrder: front-desk agent for a diagnostic lab. intake -> extract -> match -> price -> decide -> reply -> guard."""
from __future__ import annotations
import datetime as dt, json, re
from pathlib import Path
from . import sie, guard
from .match import match_test, rate_card

ROOT = Path(__file__).resolve().parents[1]
SLOTS = json.loads((ROOT / "data" / "slots.json").read_text())
TODAY = dt.date.fromisoformat(SLOTS["today"])
DEV = re.compile(r"[\u0900-\u097F]")
HINGLISH = re.compile(r"\b(hai|karwana|kal|subah|baje|kar diya|bhaiya|mera|naam|hoon|lijiye)\b", re.I)
SKIP_LINE = re.compile(r"(patient|pt[:.]|date|dr\.|clinic|mbbs|review|investigation|advised|age\b)", re.I)
FILLER = re.compile(r"\b(mujhe|kal|subah|mera|naam|karwana|test karwana)\b|मुझे|कल|सुबह|नमस्ते|मेरा नाम.*?है", re.I)
SPLIT = re.compile(r"\s*(?:,|\baur\b|\band\b|और|।|\+)\s*", re.I)


def language(text: str) -> str:
    if DEV.search(text): return "hi"
    return "hinglish" if len(HINGLISH.findall(text)) >= 2 else "en"


# ---------------- intake ----------------
def read_inputs(files: list[str]) -> dict:
    out = {"messages": [], "prescription_lines": [], "upi": None, "sources": []}
    for f in files:
        p = ROOT / f
        if p.suffix == ".txt":
            body = "\n".join(re.sub(r"^\[[^\]]+\]\s*[+\d ]+:\s*", "", l) for l in p.read_text(encoding="utf-8").splitlines())
            out["messages"].append(body); out["sources"].append({"file": f, "format": "whatsapp_text"})
        elif p.suffix in (".wav", ".mp3"):
            try:
                text, how = sie.transcribe(str(p)), "sie_asr"
            except Exception as e:  # ASR model too large for the box right now: use the reference transcript, say so
                ref = p.with_name(p.stem + ".reference.txt")
                text, how = ref.read_text(encoding="utf-8"), f"reference_transcript (ASR unavailable: {type(e).__name__})"
            out["messages"].append(text); out["sources"].append({"file": f, "format": "voice_note", "transcript": text, "via": how})
        else:
            lines = [x.replace("</s>", "").strip() for x in sie.ocr(str(p))]
            joined = " ".join(lines)
            if re.search(r"UPI|Paid to|Payment Successful", joined, re.I):
                out["upi"] = parse_upi(joined); out["sources"].append({"file": f, "format": "upi_screenshot", "ocr": lines})
            else:
                out["prescription_lines"] += lines; out["sources"].append({"file": f, "format": "prescription_photo", "ocr": lines})
    return out


def parse_upi(t: str) -> dict:
    amt = re.search(r"(?:Rs\.?|₹)\s*([\d,]+)", t)
    ref = re.search(r"(?:UPI\s*Ref(?:\s*No)?|UTR)[:.\s]*(\d{12})\b", t, re.I)
    vpa = re.search(r"[\w.]+@\w+", t)
    return {"amount": int(amt.group(1).replace(",", "")) if amt else None,
            "upi_ref": ref.group(1).replace(" ", "") if ref else None, "paid_to": vpa.group(0) if vpa else None}


# ---------------- extraction ----------------
def extract(inp: dict) -> dict:
    text = "\n".join(inp["messages"])
    ents = sie.entities(text, ["patient name", "medical test", "time"]) if text.strip() else []
    names = sorted([e for e in ents if e["label"] == "patient name"], key=lambda e: -e["score"])
    mentions = [e["text"] for e in ents if e["label"] == "medical test" and e["score"] >= 0.3]
    name = names[0]["text"] if names else None
    m = re.search(r"(?:naam|name is|this is|नाम)\s+([^\s.,।]+(?:\s+[^\s.,।]+)?)", text, re.I)
    if not name and m: name = m.group(1).replace(" है", "")
    if not mentions and text.strip():  # NER found no test: fall back to phrase chunks, the matcher decides
        core = re.sub(r"(karwana|karani|करानी|कराना).*", "", text)
        mentions = [FILLER.sub("", c).strip(" ,.।") for c in SPLIT.split(core)]
        mentions = [m for m in mentions if 2 < len(m) < 40]
        fallback = True
    else:
        fallback = False
    for l in inp["prescription_lines"]:
        pm = re.search(r"(?:Patient|Pt)\s*[:.]\s*([A-Za-z]+(?:\s[A-Za-z]+)?)", l.replace("</s>", ""), re.I)
        if pm: name = name or pm.group(1)
        elif not SKIP_LINE.search(l):
            c = re.sub(r"^\s*\d+[.)]\s*", "", l).strip()
            if len(c) >= 2: mentions.append(c)
    return {"patient_name": name, "test_mentions": list(dict.fromkeys(mentions)), "text": text,
            "sie_entities": ents, "fallback_chunks": fallback, "slot": pick_slot(text)}


def pick_slot(text: str) -> dict:
    day = TODAY + dt.timedelta(days=1) if re.search(r"\b(kal|tomorrow)\b|कल", text, re.I) else TODAY + dt.timedelta(days=1)
    hhmm = None
    t = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|baje)", text, re.I)
    if t:
        h = int(t.group(1)) + (12 if t.group(3).lower() == "pm" and int(t.group(1)) < 12 else 0)
        hhmm = f"{h:02d}:{t.group(2) or '00'}"
    elif "नौ बजे" in text: hhmm = "09:00"
    booked = SLOTS["booked"].get(day.isoformat(), [])
    free = [s for s in SLOTS["collection_slots"] if s not in booked]
    want = hhmm or "08:00"
    chosen = min(free, key=lambda s: abs(int(s[:2]) * 60 + int(s[3:]) - int(want[:2]) * 60 - int(want[3:])))
    return {"date": day.isoformat(), "requested": hhmm, "time": chosen}


# ---------------- decide ----------------
def decide(ext: dict, matches: list[dict], upi: dict | None) -> dict:
    tests = [m["chosen"] for m in matches if m["status"] == "matched"]
    unsure = [m for m in matches if m["status"] != "matched"]
    rc = {t["code"]: t for t in rate_card()}
    total = sum(t["price"] for t in tests)
    payment = {"status": "not_received", "expected": total}
    if upi:
        ok = upi["amount"] == total and upi["paid_to"] == SLOTS["upi_vpa"]
        payment = {"status": "received_pending_verification" if ok else "mismatch", "expected": total, **upi}
    referral = [t for t in tests if rc[t["code"]]["referral_required"]]
    if not tests or (unsure and not tests) or (unsure and all(u["status"] == "unclear" for u in unsure) and len(unsure) >= len(tests)):
        action, why = "ask", "could not read the test names with enough confidence; asking the patient instead of guessing"
    elif unsure:
        action, why = "ask", f"{len(unsure)} test name(s) not matched confidently: " + ", ".join(u["mention"] for u in unsure)
    elif referral:
        action, why = "hold", "rule: " + ", ".join(t["name"] for t in referral) + " needs a doctor's referral; held for the front desk"
    else:
        action, why = "accept", "all tests matched to the rate card"
    status = {"ask": "awaiting_patient", "hold": "held_for_front_desk",
              "accept": "booked" if payment["status"] == "received_pending_verification" else "ready_for_approval"}[action]
    return {"action": action, "reason": why, "booking_status": status, "tests": tests, "total": total, "payment": payment,
            "prep": sorted({rc[t["code"]]["prep"] for t in tests if rc[t["code"]]["prep"] != "none"})}


# ---------------- reply + bill ----------------
def reply(lang: str, name: str | None, d: dict, slot: dict) -> str:
    n = name or ("ji" if lang != "en" else "there")
    names = ", ".join(t["name"].split(" (")[0] for t in d["tests"])
    when = f"{slot['date']} {slot['time']}"
    if d["action"] == "ask":
        return {"hi": f"नमस्ते {n}, पर्ची में जांच का नाम साफ़ नहीं पढ़ा जा रहा। कृपया जांच का नाम लिखकर भेजें या डॉक्टर की साफ़ फोटो भेजें।",
                "hinglish": f"Namaste {n}, parchi me test ka naam saaf nahi padh paa rahe. Kripya test ka naam likh kar bhejiye ya saaf photo bhejiye.",
                "en": f"Hello {n}, we could not read the test names on the prescription clearly. Please type the test names or send a clearer photo."}[lang]
    if d["action"] == "hold":
        return {"hi": f"नमस्ते {n}, {names} के लिए डॉक्टर की पर्ची (रेफ़रल) ज़रूरी है। कृपया पर्ची भेजें, हमारी टीम आपको कॉल करेगी।",
                "hinglish": f"Namaste {n}, {names} ke liye doctor ka referral zaroori hai. Kripya parchi bhejiye, hamari team call karegi.",
                "en": f"Hello {n}, {names} needs a doctor's referral. Please send the referral slip and our front desk will call you to book it."}[lang]
    paid = d["payment"]["status"] == "received_pending_verification"
    if lang == "hi":
        return (f"नमस्ते {n}, आपकी जांच ({names}) {when} के लिए " + ("बुक है।" if paid else "रिज़र्व है।") + f" कुल राशि Rs {d['total']}। "
                + ("भुगतान मिल गया, धन्यवाद।" if paid else f"कृपया UPI {SLOTS['upi_vpa']} पर भुगतान करें, भुगतान के बाद बुकिंग पक्की होगी।"))
    if lang == "hinglish":
        return (f"Namaste {n}, aapka test ({names}) {when} ke liye " + ("book hai." if paid else "reserve hai.") + f" Total Rs {d['total']}. "
                + ("Payment mil gaya, dhanyavaad." if paid else f"Kripya UPI {SLOTS['upi_vpa']} par payment kijiye, uske baad booking pakki hogi."))
    return (f"Hello {n}, your tests ({names}) are " + ("booked" if paid else "reserved") + f" for {when}. Total Rs {d['total']}. "
            + ("Payment received, thank you." if paid else f"Please pay by UPI to {SLOTS['upi_vpa']} to confirm the booking."))


def bill(case_id: str, name: str | None, d: dict, slot: dict) -> str:
    rows = "\n".join(f"  {t['code']:<14} {t['name']:<40} Rs {t['price']:>6}" for t in d["tests"])
    return (f"{SLOTS['lab']}\nBILL {case_id.upper()}-{slot['date'].replace('-', '')}\nPatient: {name}\n"
            f"Collection: {slot['date']} {slot['time']}\n{rows}\n  {'TOTAL':<55} Rs {d['total']:>6}\n"
            f"Payment: {d['payment']['status']}  UPI ref: {d['payment'].get('upi_ref') or '-'}\n"
            f"Prep: {'; '.join(d['prep']) or 'none'}\nStatus: {d['booking_status']} (money confirmed by front desk before close)\n")


def run_case(case_id: str, files: list[str]) -> dict:
    sie.CALL_LOG.clear()
    inp = read_inputs(files)
    ext = extract(inp)
    matches = [match_test(m) for m in ext["test_mentions"]]
    if ext["fallback_chunks"]:  # phrase chunks that match nothing are just not test names (greetings, names)
        matches = [m for m in matches if m["status"] != "no_match"]
    lang = language(ext["text"] or "en")
    d = decide(ext, matches, inp["upi"])
    msg = reply(lang, ext["patient_name"], d, ext["slot"])
    g = guard.check(msg)
    outbox = {"to": "patient", "language": lang, "text": msg, "guard": g,
              "delivery": {"pass": "sent", "hold_for_approval": "queued_for_front_desk_approval", "block": "blocked"}[g["verdict"]]}
    res = {"case": case_id, "inputs": inp["sources"], "patient": {"name": ext["patient_name"]},
           "test_mentions": ext["test_mentions"], "matches": matches,
           "tests": [{"code": t["code"], "name": t["name"], "price": t["price"], "confidence": t["confidence"]} for t in d["tests"]],
           "total_inr": d["total"], "slot": ext["slot"], "payment": d["payment"],
           "decision": {"action": d["action"], "reason": d["reason"], "booking_status": d["booking_status"]},
           "reply": outbox, "bill": bill(case_id, ext["patient_name"], d, ext["slot"]) if d["action"] == "accept" else None,
           "sie_calls": list(sie.CALL_LOG)}
    return res
