"""Run the five LabOrder demo cases and write outputs/ (JSON, bills, outbox, approval queue)."""
import json, sys
from pathlib import Path
from laborder.agent import run_case

CASES = {
    "case1": ["inputs/case1_whatsapp_hinglish.txt", "inputs/case1_upi_screenshot.png"],
    "case2": ["inputs/case2_prescription_printed.jpg"],
    "case3": ["inputs/case3_voice_hindi.wav"],
    "case4": ["inputs/case4_prescription_unclear.jpg"],
    "case5": ["inputs/case5_whatsapp_english.txt"],
}
OUT = Path(__file__).parent / "outputs"; OUT.mkdir(exist_ok=True)
pick = sys.argv[1:] or list(CASES)
outbox, queue = [], []
for cid in pick:
    r = run_case(cid, CASES[cid])
    (OUT / f"{cid}.json").write_text(json.dumps(r, ensure_ascii=False, indent=2))
    if r["bill"]: (OUT / f"{cid}_bill.txt").write_text(r["bill"])
    (queue if r["reply"]["delivery"] != "sent" else outbox).append({"case": cid, **r["reply"]})
    print(f"\n=== {cid}: {' + '.join(s['format'] for s in r['inputs'])} | lang={r['reply']['language']}")
    print(f"patient: {r['patient']['name']}")
    for m in r["matches"]:
        c = m["candidates"][0]
        print(f"  '{m['mention']}' -> {m['status']}: {c['code']} {c['name']} conf={c['confidence']} (cos {c['embed_cosine']}, rerank {c['rerank_score']})")
    print(f"total: Rs {r['total_inr']} | slot {r['slot']['date']} {r['slot']['time']} | payment {r['payment']['status']}")
    print(f"DECIDE: {r['decision']['action'].upper()} -> {r['decision']['booking_status']} ({r['decision']['reason']})")
    print(f"reply [{r['reply']['guard']['verdict']} -> {r['reply']['delivery']}]: {r['reply']['text']}")
    print(f"SIE calls: {len(r['sie_calls'])} ({', '.join(sorted({c['task'] for c in r['sie_calls']}))})")
(OUT / "outbox.json").write_text(json.dumps(outbox, ensure_ascii=False, indent=2))
(OUT / "approval_queue.json").write_text(json.dumps(queue, ensure_ascii=False, indent=2))
print(f"\nsent: {len(outbox)}  held for front-desk approval/blocked: {len(queue)}")
