"""Generate the synthetic demo inputs (no real patients). Run once: python scripts/make_inputs.py"""
import random, subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
INP = ROOT / "inputs"; INP.mkdir(exist_ok=True)
G = "/usr/share/fonts/truetype/sand-box/google"
font = lambda n, s: ImageFont.truetype(f"{G}/{n}", s)

def noisy(img, seed, blur=0.6, rot=-1.5, n=6000):
    img = img.rotate(rot, expand=True, fillcolor=(90, 80, 70)).filter(ImageFilter.GaussianBlur(blur))
    random.seed(seed); px = img.load()
    for _ in range(n):
        x, y = random.randrange(img.width), random.randrange(img.height)
        r, g, b = px[x, y]; k = random.randint(-25, 25)
        px[x, y] = tuple(max(0, min(255, c + k)) for c in (r, g, b))
    return img

# case 1: WhatsApp Hinglish + UPI screenshot (messy test names)
(INP / "case1_whatsapp_hinglish.txt").write_text(
    "[01/12/26, 7:41 pm] +91 98390 11223: Namaste bhaiya 🙏\n"
    "[01/12/26, 7:42 pm] +91 98390 11223: Mera naam Sunita Sharma hai. Kal subah sugar fasting aur thyroid test karwana hai, ghar pe sample le lijiye\n"
    "[01/12/26, 7:42 pm] +91 98390 11223: 8:30 baje theek rahega. Payment UPI se kar diya, screenshot bhej rahi hoon\n",
    encoding="utf-8")
img = Image.new("RGB", (720, 1100), (255, 255, 255)); d = ImageDraw.Draw(img)
d.rectangle((0, 0, 720, 160), fill=(95, 37, 159))
d.text((40, 50), "Payment Successful", fill="white", font=font("Hind/Hind-SemiBold.ttf", 52))
lines = [("Rs 430", 72), ("Paid to", 34), ("SHREE GANESH DIAGNOSTICS", 36), ("shreeganeshdiag@okaxis", 32),
         ("From: Sunita Sharma", 32), ("UPI Ref No: 433519870245", 32), ("01 Dec 2026, 7:44 PM", 32)]
y = 230
for t, s in lines:
    d.text((60, y), t, fill=(30, 30, 30), font=font("Hind/Hind-SemiBold.ttf", s)); y += s + 55
img.save(INP / "case1_upi_screenshot.png")

# case 2: printed prescription photo, English
img = Image.new("RGB", (1000, 760), (250, 248, 240)); d = ImageDraw.Draw(img)
d.text((40, 30), "DR. A. K. MISHRA CLINIC, KANPUR", fill=(20, 40, 120), font=font("Hind/Hind-SemiBold.ttf", 38))
d.line((40, 90, 960, 90), fill=(20, 40, 120), width=3)
for i, t in enumerate(["Patient: Rajesh Kumar   Age 52 / M", "Date: 01/12/2026", "Investigations advised:",
                       "1. CBC", "2. Lipid Profile", "3. HbA1c", "Review with reports"]):
    d.text((60, 120 + i * 85), t, fill=(25, 25, 60), font=font("Hind/Hind-Regular.ttf", 36))
noisy(img, 3).save(INP / "case2_prescription_printed.jpg", quality=80)

# case 3: Hindi voice note
VOICE = ("नमस्ते, मेरा नाम रामप्रसाद वर्मा है। मुझे कल सुबह खून की जांच और पेशाब की जांच करानी है। "
         "सुबह नौ बजे आ जाऊंगा।")
(INP / "case3_voice_hindi.reference.txt").write_text(VOICE, encoding="utf-8")
try:
    from gtts import gTTS
    mp3 = INP / "case3_voice_hindi.mp3"; gTTS(VOICE, lang="hi").save(str(mp3))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(mp3), "-ar", "16000", "-ac", "1",
                    str(INP / "case3_voice_hindi.wav")], check=True)
except Exception as e:
    print("voice note not generated:", e)

# case 4: unclear handwriting (ask instead of guess)
img = Image.new("RGB", (1000, 700), (246, 242, 228)); d = ImageDraw.Draw(img)
d.text((40, 30), "Dr. S. Gupta  MBBS", fill=(20, 40, 120), font=font("Hind/Hind-SemiBold.ttf", 36))
d.text((60, 140), "Pt: Meena Devi", fill=(40, 40, 70), font=font("Kalam/Kalam-Regular.ttf", 40))
random.seed(11)
for row in range(3):  # scribbled test lines
    x, y = 70, 260 + row * 120
    pts = [(x + i * 14, y + random.randint(-22, 22)) for i in range(50)]
    d.line(pts, fill=(30, 30, 90), width=4)
noisy(img, 5, blur=2.2, rot=-4, n=12000).save(INP / "case4_prescription_unclear.jpg", quality=60)

# case 5: WhatsApp English, test needs a referral (rule hold)
(INP / "case5_whatsapp_english.txt").write_text(
    "[01/12/26, 9:10 pm] +91 94150 66778: Hi, this is Arjun Mehta. I have had headaches for a week. "
    "Can I book an MRI brain for tomorrow at 11 am? How much will it cost?\n", encoding="utf-8")
print("inputs written to", INP)
