
import os, re, json, random, asyncio, requests, edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# Fix for Pillow 10+ compatibility with MoviePy 1.0.3
if not hasattr(Image, "ANTIALIAS"):
    Image.ANTIALIAS = Image.Resampling.LANCZOS

from moviepy.editor import (
    VideoFileClip, ImageClip, AudioFileClip, ColorClip,
    CompositeVideoClip, CompositeAudioClip, concatenate_videoclips,
    concatenate_audioclips
)
from moviepy.audio.AudioClip import AudioArrayClip
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

HISTORY_FILE = "used_topics.json"

def load_history():
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
        except Exception:
            pass
    return []

def save_history(history_list):
    try:
        with open(HISTORY_FILE, "w", encoding="utf-8") as f:
            json.dump(history_list[-200:], f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("History save warning:", e)

backup_data = [
    {
        "topic": "20 percent savings rule before spending",
        "search": "money finance business",
        "script": (
            "निन्यानवे प्रतिशत लोग, पैसा कमाने के बाद भी, जीवन भर गरीब क्यों रह जाते हैं?\n"
            "क्योंकि वे पहले अपने शौक और दिखावे पर खर्च करते हैं, और जो बचता है, उसे बचाने की सोचते हैं।\n"
            "लेकिन अमीर लोग, कमाई आते ही सबसे पहले बीस प्रतिशत हिस्सा निवेश करते हैं, और बाकी में खर्च चलाते हैं।\n"
            "यही वजह है कि समय के साथ अमीर और अमीर होता जाता है, जबकि बाकी लोग वही गलती दोहराते रहते हैं।"
        )
    },
    {
        "topic": "Silent confidence and respect psychology",
        "search": "businessman suit office",
        "script": (
            "कम बोलने वाले लोग, समाज में सबसे ज्यादा ताकतवर और समझदार क्यों माने जाते हैं?\n"
            "जब आप हर बात पर तुरंत प्रतिक्रिया नहीं देते, तो सामने वाला आपकी हर बात को गंभीरता से लेता है।\n"
            "ज्यादा बोलने से, अक्सर आपकी योजनाएं और कमजोरियां दूसरों के सामने खुल जाती हैं।\n"
            "इसलिए अगली बार बोलने से पहले दो सेकंड रुकें, क्योंकि आपकी चुप्पी ही आपकी सबसे बड़ी ताकत बनेगी।"
        )
    },
    {
        "topic": "Why rich people buy assets not liabilities",
        "search": "luxury city investment",
        "script": (
            "अमीर और गरीब की सोच में, वह कौन सा एक अंतर है जो उनकी पूरी जिंदगी बदल देता है?\n"
            "गरीब व्यक्ति कमाते ही महंगे फोन और दिखावे की चीजें खरीदता है, जो उसकी जेब से पैसा निकालती हैं।\n"
            "वहीं अमीर व्यक्ति पहले ऐसी संपत्ति बनाता है, जो सोते समय भी उसकी जेब में पैसा डालती रहे।\n"
            "अब अगली बार कुछ भी खरीदने से पहले खुद से पूछें, कि यह आपकी कमाई बढ़ाएगा या फिर जेब खाली करेगा।"
        )
    },
    {
        "topic": "Power of compounding small daily habits",
        "search": "clock time success",
        "script": (
            "हर दिन सिर्फ एक प्रतिशत सुधार करने से, एक साल में आपकी जिंदगी कितनी बदल सकती है?\n"
            "ज्यादातर लोग एक ही दिन में बड़ा बदलाव चाहते हैं, और दो दिन बाद हार मान लेते हैं।\n"
            "लेकिन जब आप रोज थोड़ा सीखते और बचत करते हैं, तो चक्रवृद्धि का नियम आपको सबसे आगे ले जाता है।\n"
            "छोटे कदमों को कभी कम मत आंकिए, क्योंकि यही रोज के छोटे कदम एक दिन बड़ी कामयाबी बनते हैं।"
        )
    },
    {
        "topic": "24 hour rule before impulsive buying",
        "search": "shopping wallet money",
        "script": (
            "फिजूलखर्ची रोकने का एक ऐसा मनोवैज्ञानिक नियम, जो आपका हजारों रुपया बचा सकता है।\n"
            "जब भी ऑनलाइन या बाजार में कोई महंगी चीज खरीदने का मन करे, तो उसे तुरंत मत खरीदिए।\n"
            "पूरे चौबीस घंटे रुकिए और सोचिए, कि क्या आपको सच में इसकी जरूरत है या यह सिर्फ दिखावा है।\n"
            "अस्सी प्रतिशत मामलों में अगले दिन आपकी इच्छा खुद खत्म हो जाएगी, और आपका कीमती पैसा बच जाएगा।"
        )
    },
    {
        "topic": "Never depend on a single income source",
        "search": "laptop work finance",
        "script": (
            "सिर्फ एक नौकरी या एक कमाई के भरोसे रहना, आज के समय में सबसे बड़ा खतरा क्यों है?\n"
            "अगर किसी वजह से वह एक रास्ता बंद हो जाए, तो पूरा परिवार आर्थिक संकट में आ जाता है।\n"
            "समझदार लोग अपनी मुख्य कमाई के साथ-साथ, एक स्किल या निवेश से दूसरी आय तैयार करते हैं।\n"
            "अगर आप भी आर्थिक आजादी चाहते हैं, तो आज ही अपनी कमाई का दूसरा रास्ता बनाना शुरू करें।"
        )
    }
]

def extract_json_object(text):
    cleaned = text.replace("```json", "").replace("```", "").strip()
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if match:
        cleaned = match.group(0)
    return json.loads(cleaned, strict=False)

def get_ai_content(used_topics):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("GEMINI_API_KEY missing in Secrets")
        available = [b for b in backup_data if b["topic"] not in used_topics]
        return random.choice(available or backup_data)

    avoid_text = ", ".join(used_topics[-40:]) if used_topics else "none"
    prompt = (
        "You are a viral Hindi YouTube Shorts scriptwriter for 'Money Mind Hindi'. "
        "Generate a fresh, high-retention topic on personal finance, money psychology, wealth habits, or business mindset. "
        f"Do NOT repeat any of these previous topics: [{avoid_text}]. "
        "Return ONLY a valid JSON object with exactly 3 keys: "
        '"topic" (short English topic name, 4-6 words), '
        '"search" (2-3 English keywords for stock video search like "money finance", "businessman office", "luxury city", "stock market chart"), '
        '"script" (4 short Hindi paragraphs separated by \\n, total 70 to 82 Hindi words in Devanagari only so the video stays 28-36 seconds. '
        "Paragraph 1 MUST be a scroll-stopping curiosity hook question. "
        "Paragraph 4 MUST connect back to Paragraph 1 to create a seamless rewatch loop. "
        "CRITICAL FOR HUMAN VOICE: Use natural commas (,) where a human storyteller pauses for breath, short punchy sentences, and conversational Hindi. "
        "No emojis, no English words inside script)."
    )

    models = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        try:
            r = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=25)
            res_json = r.json()
            if "candidates" not in res_json:
                print(f"{model} error:", res_json)
                continue
            raw_text = res_json["candidates"][0]["content"]["parts"][0]["text"].strip()
            parsed = extract_json_object(raw_text)
            script = parsed.get("script", "").replace("*", "").strip()
            lines = [l.strip() for l in script.split("\n") if l.strip()]
            if len(lines) >= 3 and len(script.split()) >= 45:
                print("AI Script generated successfully using:", model)
                return {
                    "topic": parsed.get("topic", "Wealth mindset secret"),
                    "search": parsed.get("search", "money business success"),
                    "script": "\n".join(lines[:4])
                }
        except Exception as e:
            print(f"{model} parse/network error:", e)

    available = [b for b in backup_data if b["topic"] not in used_topics]
    return random.choice(available or backup_data)

async def generate_expressive_voice(paragraphs):
    # Varying rate and pitch per paragraph creates human-like intonation and pacing
    styles = [
        {"rate": "+5%", "pitch": "+3Hz"},   # Engaging curiosity hook
        {"rate": "+1%", "pitch": "+0Hz"},   # Clear explanation
        {"rate": "+2%", "pitch": "+1Hz"},   # Insightful contrast
        {"rate": "-2%", "pitch": "-2Hz"}    # Thoughtful, impactful takeaway
    ]
    part_files = []
    for idx, text in enumerate(paragraphs):
        st = styles[min(idx, len(styles) - 1)]
        fname = f"voice_part_{idx}.mp3"
        communicate = edge_tts.Communicate(text, "hi-IN-SwaraNeural", rate=st["rate"], pitch=st["pitch"])
        await communicate.save(fname)
        part_files.append(fname)
    return part_files

def make_silence_clip(duration=0.28, fps=44100):
    samples = int(fps * duration)
    zeros = np.zeros((samples, 2), dtype=np.float32)
    return AudioArrayClip(zeros, fps=fps).set_duration(duration)

def generate_ambient_bgm(duration, fps=44100):
    total_samples = int(fps * duration)
    t = np.linspace(0, duration, total_samples, endpoint=False)
    freqs = [110.0, 130.81, 164.81, 220.0, 261.63]
    wave = np.zeros_like(t)
    for f in freqs:
        wave += np.sin(2 * np.pi * f * t)
    swell = 0.65 + 0.35 * np.sin(2 * np.pi * 0.15 * t)
    wave = (wave / len(freqs)) * swell * 0.038
    fade_len = min(int(fps * 1.5), total_samples // 4)
    if fade_len > 0:
        wave[:fade_len] *= np.linspace(0, 1, fade_len)
        wave[-fade_len:] *= np.linspace(1, 0, fade_len)
    stereo = np.column_stack([wave, wave])
    return AudioArrayClip(stereo, fps=fps).set_duration(duration)

def download_pixabay_clips(api_key, primary_query, count=8):
    queries = [primary_query, "money finance business", "city night lights", "businessman working office", "luxury lifestyle success", "gold coins wealth"]
    downloaded = []
    used_ids = set()
    if not api_key:
        return downloaded
    for q in queries:
        if len(downloaded) >= count:
            break
        try:
            page = random.randint(1, 2)
            url = f"https://pixabay.com/api/videos/?key={api_key}&q={requests.utils.quote(q)}&per_page=15&page={page}&safesearch=true"
            res = requests.get(url, timeout=20).json()
            hits = res.get("hits", [])
            random.shuffle(hits)
            for hit in hits:
                vid_id = hit.get("id")
                if vid_id in used_ids:
                    continue
                videos = hit.get("videos", {})
                vid_info = videos.get("medium") or videos.get("small") or videos.get("large")
                if vid_info and vid_info.get("url"):
                    fname = f"clip_{len(downloaded)}.mp4"
                    with open(fname, "wb") as f:
                        f.write(requests.get(vid_info["url"], timeout=35).content)
                    if os.path.getsize(fname) > 50000:
                        used_ids.add(vid_id)
                        downloaded.append(fname)
                    if len(downloaded) >= count:
                        break
        except Exception as e:
            print("Pixabay video error:", e)
    return downloaded

def format_vertical_clip(clip_path, target_duration):
    vc = VideoFileClip(clip_path).without_audio()
    if not vc.duration or vc.duration <= 0.2:
        raise ValueError("Invalid video duration")
    if vc.duration < target_duration:
        loops = int(target_duration // vc.duration) + 1
        vc = concatenate_videoclips([vc] * loops)
    vc = vc.subclip(0, target_duration)
    w, h = vc.size
    target_ratio = 1080 / 1920
    current_ratio = w / h
    if current_ratio > target_ratio:
        new_w = int(h * target_ratio)
        vc = vc.crop(x_center=w / 2, width=new_w, y_center=h / 2, height=h)
    else:
        new_h = int(w / target_ratio)
        vc = vc.crop(x_center=w / 2, width=w, y_center=h / 2, height=new_h)
    return vc.resize((1080, 1920))

def make_header_badge():
    img = Image.new("RGBA", (1080, 140), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    try:
        badge_font = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", 34)
    except Exception:
        badge_font = ImageFont.load_default()
    draw.rounded_rectangle([320, 30, 760, 96], radius=32, fill=(15, 15, 22, 185), outline=(255, 215, 0, 200), width=2)
    draw.text((540, 63), "MONEY MIND HINDI", fill="#FFD700", font=badge_font, anchor="mm")
    return np.array(img)

def make_subtitle_frame(phrase, font, highlight=True):
    img = Image.new("RGBA", (1080, 340), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    bbox = draw.textbbox((0, 0), phrase, font=font, stroke_width=4)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad_x, pad_y = 46, 28
    x1 = max(30, 540 - tw // 2 - pad_x)
    x2 = min(1050, 540 + tw // 2 + pad_x)
    y1 = max(20, 170
