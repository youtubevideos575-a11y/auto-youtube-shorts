
import os, re, json, random, asyncio, requests, edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFont

if not hasattr(Image, "ANTIALIAS"):
    Image.ANTIALIAS = Image.Resampling.LANCZOS

from moviepy.editor import (
    VideoFileClip,
    ImageClip,
    AudioFileClip,
    ColorClip,
    CompositeVideoClip,
    CompositeAudioClip,
    concatenate_videoclips,
    concatenate_audioclips,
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
        "search": "3d gold coins finance",
        "script": (
            "निन्यानवे प्रतिशत लोग, पैसा कमाने के बाद भी, "
            "जीवन भर गरीब क्यों रह जाते हैं?\n"
            "क्योंकि वे पहले अपने शौक और दिखावे पर खर्च करते हैं, "
            "और जो बचता है, उसे बचाने की सोचते हैं।\n"
            "लेकिन अमीर लोग, कमाई आते ही सबसे पहले 20% हिस्सा "
            "निवेश करते हैं, और बाकी में खर्च चलाते हैं।\n"
            "यही वजह है कि समय के साथ अमीर और अमीर होता जाता है, "
            "जबकि बाकी लोग वही गलती दोहराते रहते हैं।"
        ),
    },
    {
        "topic": "Silent confidence and respect psychology",
        "search": "3d abstract dark luxury",
        "script": (
            "कम बोलने वाले लोग, समाज में सबसे ज्यादा ताकतवर "
            "और समझदार क्यों माने जाते हैं?\n"
            "जब आप हर बात पर तुरंत प्रतिक्रिया नहीं देते, "
            "तो सामने वाला आपकी हर बात को गंभीरता से लेता है।\n"
            "ज्यादा बोलने से, अक्सर आपकी 90% योजनाएं "
            "और कमजोरियां दूसरों के सामने खुल जाती हैं।\n"
            "इसलिए अगली बार बोलने से पहले 2 सेकंड रुकें, "
            "क्योंकि आपकी चुप्पी ही आपकी सबसे बड़ी ताकत बनेगी।"
        ),
    },
    {
        "topic": "Why rich people buy assets not liabilities",
        "search": "3d render wealth investment",
        "script": (
            "अमीर और गरीब की सोच में, वह कौन सा एक अंतर है "
            "जो उनकी पूरी जिंदगी बदल देता है?\n"
            "गरीब व्यक्ति कमाते ही महंगे फोन और दिखावे की चीजें "
            "खरीदता है, जो उसकी जेब से पैसा निकालती हैं।\n"
            "वहीं अमीर व्यक्ति पहले ऐसी संपत्ति बनाता है, "
            "जो सोते समय भी उसकी जेब में पैसा डालती रहे।\n"
            "अब अगली बार कुछ भी खरीदने से पहले खुद से पूछें, "
            "कि यह आपकी कमाई बढ़ाएगा या फिर जेब खाली करेगा।"
        ),
    },
    {
        "topic": "Power of compounding small daily habits",
        "search": "3d geometric growth chart",
        "script": (
            "हर दिन सिर्फ 1% सुधार करने से, "
            "एक साल में आपकी जिंदगी कितनी बदल सकती है?\n"
            "ज्यादातर लोग एक ही दिन में बड़ा बदलाव चाहते हैं, "
            "और दो दिन बाद हार मान लेते हैं।\n"
            "लेकिन जब आप रोज थोड़ा सीखते और बचत करते हैं, "
            "तो चक्रवृद्धि का नियम आपको सबसे आगे ले जाता है।\n"
            "छोटे कदमों को कभी कम मत आंकिए, "
            "क्योंकि यही रोज के छोटे कदम एक दिन बड़ी कामयाबी बनते हैं।"
        ),
    },
    {
        "topic": "24 hour rule before impulsive buying",
        "search": "3d render money wallet",
        "script": (
            "फिजूलखर्ची रोकने का एक ऐसा मनोवैज्ञानिक नियम, "
            "जो आपका हजारों रुपया बचा सकता है।\n"
            "जब भी ऑनलाइन या बाजार में कोई महंगी चीज खरीदने "
            "का मन करे, तो उसे तुरंत मत खरीदिए।\n"
            "पूरे 24 घंटे रुकिए और सोचिए, "
            "कि क्या आपको सच में इसकी जरूरत है या यह सिर्फ दिखावा है।\n"
            "अस्सी प्रतिशत मामलों में अगले दिन आपकी इच्छा "
            "खुद खत्म हो जाएगी, और आपका कीमती पैसा बच जाएगा।"
        ),
    },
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
        avail = [b for b in backup_data if b["topic"] not in used_topics]
        return random.choice(avail or backup_data)

    avoid_text = ", ".join(used_topics[-40:]) if used_topics else "none"
    prompt = (
        "You are a viral Hindi YouTube Shorts scriptwriter for "
        "'Money Mind Hindi'. Generate a fresh, high-retention topic on "
        "personal finance, money psychology, wealth habits, or business. "
        f"Do NOT repeat these topics: [{avoid_text}]. "
        "Return ONLY valid JSON with 3 keys: "
        '"topic" (4-6 English words), '
        '"search" (3 English keywords starting with 3d render, e.g. '
        '"3d render gold coins"), '
        '"script" (4 short Hindi paragraphs separated by \\n, '
        "70 to 82 Hindi words in Devanagari, include 1-2 digits like "
        "20%, 80%, 1%, or 24 for visual popups). "
        "Paragraph 1 MUST be a curiosity hook question. "
        "Paragraph 4 MUST loop back to Paragraph 1. "
        "Use commas (,) for natural pauses. No emojis."
    )

    models = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
    base = "https://generativelanguage.googleapis.com/v1beta/models"
    for model in models:
        url = f"{base}/{model}:generateContent?key={api_key}"
        payload = {"contents": [{"parts": [{"text": prompt}]}]}
        try:
            r = requests.post(url, json=payload, timeout=25)
            res_json = r.json()
            if "candidates" not in res_json:
                continue
            cand = res_json["candidates"][0]["content"]["parts"][0]
            parsed = extract_json_object(cand["text"].strip())
            script = parsed.get("script", "").replace("*", "").strip()
            lines = [l.strip() for l in script.split("\n") if l.strip()]
            if len(lines) >= 3 and len(script.split()) >= 45:
                print("AI Script generated using:", model)
                return {
                    "topic": parsed.get("topic", "Wealth mindset secret"),
                    "search": parsed.get("search", "3d render finance"),
                    "script": "\n".join(lines[:4]),
                }
        except Exception as e:
            print(f"{model} error:", e)

    avail = [b for b in backup_data if b["topic"] not in used_topics]
    return random.choice(avail or backup_data)


async def generate_expressive_voice(paragraphs):
    styles = [
        {"rate": "+5%", "pitch": "+3Hz"},
        {"rate": "+1%", "pitch": "+0Hz"},
        {"rate": "+2%", "pitch": "+1Hz"},
        {"rate": "-2%", "pitch": "-2Hz"},
    ]
    part_files = []
    for idx, text in enumerate(paragraphs):
        st = styles[min(idx, len(styles) - 1)]
        fname = f"voice_part_{idx}.mp3"
        comm = edge_tts.Communicate(
            text,
            "hi-IN-SwaraNeural",
            rate=st["rate"],
            pitch=st["pitch"],
        )
        await comm.save(fname)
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
    queries = [
        primary_query,
        "3d render gold coins",
        "abstract 3d dark geometric",
        "3d finance chart graph",
        "3d animation technology dark",
        "money finance business",
    ]
    downloaded = []
    used_ids = set()
    if not api_key:
        return downloaded
    for q in queries:
        if len(downloaded) >= count:
            break
        try:
            page = random.randint(1, 2)
            eq = requests.utils.quote(q)
            url = (
                f"https://pixabay.com/api/videos/?key={api_key}"
                f"&q={eq}&per_page=15&page={page}&safesearch=true"
            )
            res = requests.get(url, timeout=20).json()
            hits = res.get("hits", [])
            random.shuffle(hits)
            for hit in hits:
                vid_id = hit.get("id")
                if vid_id in used_ids:
                    continue
                videos = hit.get("videos", {})
                v_info = (
                    videos.get("medium")
                    or videos.get("small")
                    or videos.get("large")
                )
                if v_info and v_info.get("url"):
                    fname = f"clip_{len(downloaded)}.mp4"
                    data = requests.get(v_info["url"], timeout=35).content
                    with open(fname, "wb") as f:
                        f.write(data)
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
        vc = vc.crop(
            x_center=w / 2,
            width=new_w,
            y_center=h / 2,
            height=h,
        )
    else:
        new_h = int(w / target_ratio)
        vc = vc.crop(
            x_center=w / 2,
            width=w,
            y_center=h / 2,
            height=new_h,
        )
    vc = vc.resize((1080, 1920))
    # Subtle 3D-style smooth zoom-in motion
    return vc.resize(lambda t: 1.0 + 0.06 * (t / max(0.1, target_duration)))


def make_header_badge():
    img = Image.new("RGBA", (1080, 140), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font_path = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
    try:
        badge_font = ImageFont.truetype(font_path, 34)
    except Exception:
        badge_font = ImageFont.load_default()
    draw.rounded_rectangle(
        [320, 30, 760, 96],
        radius=32,
        fill=(15, 15, 22, 195),
        outline=(255, 215, 0, 210),
        width=2,
    )
    draw.text(
        (540, 63),
        "MONEY MIND HINDI",
        fill="#FFD700",
        font=badge_font,
        anchor="mm",
    )
    return np.array(img)


def make_stat_card(stat_label):
    img = Image.new("RGBA", (1080, 320), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font_path = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
    try:
        big_font = ImageFont.truetype(font_path, 118)
        sub_font = ImageFont.truetype(font_path, 28)
    except Exception:
        big_font = ImageFont.load_default()
        sub_font = big_font
    # 3D layered shadow + glowing gold card
    draw.rounded_rectangle(
        [278, 48, 818, 278],
        radius=42,
        fill=(0, 0, 0, 160),
    )
    draw.rounded_rectangle(
        [265, 35, 805, 265],
        radius=42,
        fill=(22, 26, 42, 225),
        outline=(255, 215, 0, 240),
        width=4,
    )
    draw.text(
        (535, 135),
        stat_label,
        fill="#FFD700",
        font=big_font,
        anchor="mm",
    )
    draw.text(
        (535, 222),
        "KEY NUMBER",
        fill="#A5B4FC",
        font=sub_font,
        anchor="mm",
    )
    return np.array(img)


def make_subtitle_frame(phrase, font, highlight=True):
    img = Image.new("RGBA", (1080, 340), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    bbox = draw.textbbox((0, 0), phrase, font=font, stroke_width=4)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad_x = 46
    pad_y = 28
    x1 = max(30, 540 - tw // 2 - pad_x)
    x2 = min(1050, 540 + tw // 2 + pad_x)
    y1 = max(20, 170 - th // 2 - pad_y)
    y2 = min(320, 170 + th // 2 + pad_y)
    draw.rounded_rectangle(
        [x1, y1, x2, y2],
        radius=24,
        fill=(8, 8, 14, 215),
    )
    text_color = "#FFD700" if highlight else "#FFFFFF"
    draw.text(
        (540, 170),
        phrase,
        fill=text_color,
        font=font,
        anchor="mm",
        stroke_width=4,
        stroke_fill="#000000",
    )
    return np.array(img)


used_topics = load_history()
content = get_ai_content(used_topics)
full_script = content["script"]
paragraphs = [p.strip() for p in full_script.split("\n") if p.strip()]
voice_text = " ".join(paragraphs)

part_files = asyncio.run(generate_expressive_voice(paragraphs))

audio_segments = []
timed_subs = []
stat_popups = []
cursor = 0.0
pause_dur = 0.28

for idx, (p_text, p_file) in enumerate(zip(paragraphs, part_files)):
    seg_clip = AudioFileClip(p_file)
    seg_dur = seg_clip.duration
    audio_segments.append(seg_clip)

    num_match = re.search(r"\b\d+%?", p_text)
    if num_match:
        stat_popups.append((num_match.group(0), cursor + 0.15, seg_dur * 0.85))

    words = p_text.split()
    chunks = [" ".join(words[i : i + 3]) for i in range(0, len(words), 3)]
    weights = [max(4, len(c.replace(" ", ""))) for c in chunks]
    total_w = sum(weights)
    for c, w in zip(chunks, weights):
        c_dur = (w / total_w) * seg_dur
        timed_subs.append((c, cursor, max(0.2, c_dur)))
        cursor += c_dur

    if idx < len(paragraphs) - 1:
        audio_segments.append(make_silence_clip(pause_dur))
        cursor += pause_dur

voice_audio = concatenate_audioclips(audio_segments)
total_duration = voice_audio.duration + 0.3

num_scenes = 8
scene_duration = total_duration / num_scenes

pixabay_key = os.environ.get("PIXABAY_API_KEY", "").strip()
raw
