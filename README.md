# LabOrder

**Workflow:** Front desk of a diagnostic lab books tests from WhatsApp, voice notes and prescription photos.
**Input:** Prescription photo, Hindi voice note, WhatsApp text, UPI screenshot.
**Action:** The agent books the test, prices it from the rate card and sends the bill and payment link.
**Proof:** Five demo cases show the booking, the bill and the JSON. Each case shows the test matched to its code and the price matched to the rate card.

Track 1 (Agentic Businesses in India) prototype for the Infer-a-Thon. All patients, prescriptions, payments and the lab are synthetic.

## How it works

```
inputs ─► intake (OCR on photos, transcription on voice notes, WhatsApp text)
       ─► extract (SIE zero-shot entities: patient name, test names, time)
       ─► match  (SIE embeddings over the rate card, then SIE reranking; confidence + margin)
       ─► price + slot (rate card, free collection slots) + UPI check (amount, payee, ref)
       ─► decide: ACCEPT / HOLD (rule) / ASK (not sure)
       ─► reply in the patient's language (Hindi, Hinglish, English) + bill
       ─► guard (rules + SIE policy classifier) on every outgoing message
```

* **Decide.** `ask` when a test name cannot be read or matched with enough confidence (the agent never guesses a test). `hold` when a rule fires, e.g. a test that needs a doctor's referral (MRI, CT, HIV). `accept` otherwise: status `booked` if a matching UPI payment is seen, `ready_for_approval` if not.
* **Money is held for a person.** Any outgoing message that states an amount is queued in `outputs/approval_queue.json` for the front desk, never auto-sent. The UPI screenshot only moves payment to `received_pending_verification`; a person confirms the UPI reference before close.
* **Guard.** Deterministic checks (amounts, medical advice, discount/refund promises, unmasked ID numbers) plus an SIE multilingual policy classifier. Advice or promises are blocked outright.
* **Matching.** Each mention is embedded and compared with every name and alias on the rate card (English, Hinglish, Devanagari). The top five tests are reranked; confidence = mean of cosine and rerank score. Matched at confidence >= 0.60 with a 0.05 margin, or on a near-exact hit on one of the lab's own aliases. Below that the case goes to `ask`.

## Run

```bash
# 1. SIE servers (CPU). Port 8080: embeddings + reranking. Port 8081: entities, guard classifier, OCR (+ speech if memory allows).
./scripts/start_sie.sh

# 2. Demo inputs (already committed; regenerate if you like)
python scripts/make_inputs.py

# 3. Run the five cases
python run_demo.py                          # live SIE calls, responses cached in data/sie_cache/
LABORDER_SIE_MODE=replay python run_demo.py # offline replay of the recorded SIE responses
python -m pytest -q tests
```

Outputs: `outputs/caseN.json` (full structured record), `outputs/caseN_bill.txt`, `outputs/outbox.json` (sent), `outputs/approval_queue.json` (held for the front desk), `outputs/demo_run.txt`.

## Demo cases

| # | Format | Language | What it shows | Result |
|---|--------|----------|---------------|--------|
| 1 | WhatsApp text + UPI screenshot | Hinglish | Messy match: "sugar fasting" -> Fasting Blood Sugar, "thyroid test" -> TSH; UPI amount and payee match | ACCEPT, booked, Rs 430, reply held for approval |
| 2 | Printed prescription photo | English | OCR -> CBC, Lipid Profile, HbA1c ("HBa1c" in OCR) | ACCEPT, ready for approval, Rs 1350 |
| 3 | Voice note | Hindi | "खून की जांच" -> CBC, "पेशाब की जांच" -> Urine Routine | ACCEPT, ready for approval, Rs 450, Hindi reply |
| 4 | Unclear handwritten prescription | English | Test lines unreadable | ASK the patient instead of guessing |
| 5 | WhatsApp text | English | MRI Brain needs a doctor's referral | HOLD for the front desk |

## Demo output (recorded run)

```

=== case1: whatsapp_text + upi_screenshot | lang=hinglish
patient: Sunita Sharma
  'sugar fasting' -> matched: LAB-FBS Fasting Blood Sugar (FBS) conf=0.698 (cos 0.939, rerank 0.457)
  'thyroid test' -> matched: LAB-TSH Thyroid Stimulating Hormone (TSH) conf=0.684 (cos 0.926, rerank 0.441)
total: Rs 430 | slot 2026-12-02 08:30 | payment received_pending_verification
DECIDE: ACCEPT -> booked (all tests matched to the rate card)
reply [hold_for_approval -> queued_for_front_desk_approval]: Namaste Sunita Sharma, aapka test (Fasting Blood Sugar, Thyroid Stimulating Hormone) 2026-12-02 08:30 ke liye book hai. Total Rs 430. Payment mil gaya, dhanyavaad.
SIE calls: 8 (classify, encode, extract, ocr, score)

=== case2: prescription_photo | lang=en
patient: Rajesh Kumar
  'CBC' -> matched: LAB-CBC Complete Blood Count (CBC) conf=0.643 (cos 0.924, rerank 0.363)
  'Lipid Profile' -> matched: LAB-LIPID Lipid Profile conf=0.836 (cos 0.946, rerank 0.727)
  'HBa1c' -> matched: LAB-HBA1C Glycated Haemoglobin (HbA1c) conf=0.714 (cos 0.921, rerank 0.508)
total: Rs 1350 | slot 2026-12-02 07:30 | payment not_received
DECIDE: ACCEPT -> ready_for_approval (all tests matched to the rate card)
reply [hold_for_approval -> queued_for_front_desk_approval]: Hello Rajesh Kumar, your tests (Complete Blood Count, Lipid Profile, Glycated Haemoglobin) are reserved for 2026-12-02 07:30. Total Rs 1350. Please pay by UPI to shreeganeshdiag@okaxis to confirm the booking.
SIE calls: 8 (classify, encode, ocr, score)

=== case3: voice_note | lang=hi
patient: रामप्रसाद वर्मा
  'खून की जांच' -> matched: LAB-CBC Complete Blood Count (CBC) conf=0.58 (cos 0.957, rerank 0.202)
  'पेशाब की जांच' -> matched: LAB-URINE Urine Routine and Microscopy conf=0.688 (cos 0.954, rerank 0.422)
total: Rs 450 | slot 2026-12-02 09:00 | payment not_received
DECIDE: ACCEPT -> ready_for_approval (all tests matched to the rate card)
reply [hold_for_approval -> queued_for_front_desk_approval]: नमस्ते रामप्रसाद वर्मा, आपकी जांच (Complete Blood Count, Urine Routine and Microscopy) 2026-12-02 09:00 के लिए रिज़र्व है। कुल राशि Rs 450। कृपया UPI shreeganeshdiag@okaxis पर भुगतान करें, भुगतान के बाद बुकिंग पक्की होगी।
SIE calls: 6 (classify, encode, extract, score)

=== case4: prescription_photo | lang=en
patient: Meena Devi
total: Rs 0 | slot 2026-12-02 07:30 | payment not_received
DECIDE: ASK -> awaiting_patient (could not read the test names with enough confidence; asking the patient instead of guessing)
reply [pass -> sent]: Hello Meena Devi, we could not read the test names on the prescription clearly. Please type the test names or send a clearer photo.
SIE calls: 2 (classify, ocr)

=== case5: whatsapp_text | lang=en
patient: Arjun Mehta
  'MRI brain' -> matched: RAD-MRI-BRAIN MRI Brain (Plain) conf=0.858 (cos 0.924, rerank 0.793)
total: Rs 5500 | slot 2026-12-02 11:00 | payment not_received
DECIDE: HOLD -> held_for_front_desk (rule: MRI Brain (Plain) needs a doctor's referral; held for the front desk)
reply [pass -> sent]: Hello Arjun Mehta, MRI Brain needs a doctor's referral. Please send the referral slip and our front desk will call you to book it.
SIE calls: 4 (classify, encode, extract, score)

sent: 2  held for front-desk approval/blocked: 3
```

Example bill (`outputs/case1_bill.txt`):

```
Shree Ganesh Diagnostics, Kanpur
BILL CASE1-20261202
Patient: Sunita Sharma
Collection: 2026-12-02 08:30
  LAB-FBS        Fasting Blood Sugar (FBS)                Rs     80
  LAB-TSH        Thyroid Stimulating Hormone (TSH)        Rs    350
  TOTAL                                                   Rs    430
Payment: received_pending_verification  UPI ref: 433519870245
Prep: 10-12 hours fasting
Status: booked (money confirmed by front desk before close)
```

## Known gaps

* Voice note: the demo uses the reference transcript when the speech model is not loaded (the large speech model did not fit in memory on the build machine next to the other services). `outputs/case3.json` records which path was used. With ASR loaded on port 8081 the same code path transcribes the audio.
* Replies come from per-language templates filled with the extracted fields; free-form translation is not wired in yet.
* The voice-note audio was made with a text-to-speech tool from the reference text; images are drawn synthetically.
* No real WhatsApp or UPI integration: inputs are files and the outbox is a JSON file.
