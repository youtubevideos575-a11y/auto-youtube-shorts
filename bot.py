import os
import re
import json
import time
import random
import asyncio
import requests
import edge_tts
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
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

HISTORY_FILE = "used_topics.json"

# Ek hi consistent aur confident awaaz pure video mein (behtar trust aur retention ke liye)
DEFAULT_VOICE = "hi-IN-MadhurNeural"

# "private" rakhein test ke liye, ya live upload ke liye "public" kar dein
UPLOAD_PRIVACY = "public"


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
            json.dump(
                history_list[-300:],
                f,
                ensure_ascii=False,
                indent=2,
            )
    except Exception as e:
        print("History save warning:", e)


backup_data = [
    {
        "topic": "Daily 50 rupee SIP compounding rule India",
        "search": "money saving coins calculator",
        "script": (
            "रोज़ सिर्फ़ पचास रुपये की बचत आपकी पूरी ज़िंदगी कैसे बदल सकती है?\n"
            "अगर आप चाय-नाश्ते से रोज़ पचास रुपये बचाते हैं, तो महीने के पंद्रह सौ रुपये होते हैं।\n"
            "बैंक में रखने पर महंगाई इसकी कीमत घटाती है, लेकिन अगर यही पैसा पंद्रह साल के लिए एसआईपी में लगे, तो आपका जमा पैसा करीब ढाई गुना से ज़्यादा बढ़ सकता है।\n"
            "तो अगली बार पचास रुपये फिजूल खर्च करने से पहले खुद से पूछें, क्या आपको आज का शौक चाहिए या कल की आज़ादी?"
        ),
    },
    {
        "topic": "50 30 20 salary budgeting rule India",
        "search": "wallet budget office finance",
        "script": (
            "सैलरी आते ही दस तारीख़ तक पूरा पैसा ख़त्म क्यों हो जाता है?\n"
            "क्योंकि नब्बे प्रतिशत लोग बिना किसी हिसाब के पहले शौक पर खर्च करते हैं।\n"
            "अमीर बनने का सबसे आसान नियम है पचास-तीस-बीस फॉर्मूला, यानी पचास प्रतिशत ज़रूरत, तीस प्रतिशत इच्छा, और कम से कम बीस प्रतिशत सीधे बचत व निवेश में डालें।\n"
            "यह एक छोटा सा नियम अपनाकर देखिए, अगले महीने से ही आपका बैंक बैलेंस खाली नहीं रहेगा।"
        ),
    },
    {
        "topic": "No cost EMI hidden truth shopping trap",
        "search": "credit card online shopping",
        "script": (
            "क्या नो-कॉस्ट ईएमआई वाकई बिल्कुल मुफ्त होती है?\n"
            "जब आप बिना ब्याज के फोन या टीवी लेते हैं, तो बैंक प्रोसेसिंग फीस और जीएसटी के नाम पर धीरे से पैसा काटता है।\n"
            "ऊपर से आसान किश्तों के चक्कर में लोग अपनी औकात से ज़्यादा महंगी चीज़ें खरीदकर कर्ज में फंस जाते हैं।\n"
            "इसलिए अगली बार नो-कॉस्ट ईएमआई पर क्लिक करने से पहले उसकी असली कीमत जरूर जोड़ लेना।"
        ),
    },
    {
        "topic": "24 hour rule before impulsive buying",
        "search": "shopping wallet money",
        "script": (
            "फिजूलखर्ची रोकने का यह एक नियम आपका हर साल हजारों रुपया बचा सकता है।\n"
            "जब भी ऑनलाइन या बाज़ार में कोई महंगी चीज़ खरीदने का मन करे, तो उसे तुरंत मत खरीदिए।\n"
            "पूरे चौबीस घंटे रुकिए और सोचिए, कि क्या आपको सच में इसकी ज़रूरत है या यह सिर्फ़ दिखावा है।\n"
            "अस्सी प्रतिशत मामलों में अगले दिन आपकी इच्छा खुद खत्म हो जाएगी, और आपका कीमती पैसा बच जाएगा।"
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
        print("GEMINI_API_KEY missing, using backup.")
        avail = [b for b in backup_data if b["topic"] not in used_topics]
        return random.choice(avail or backup_data)

    avoid_text = ", ".join(used_topics[-60:]) if used_topics else "none"
    seed_angle = random.choice([
        "practical SIP and compounding calculation with Indian rupees",
        "salary management and 50-30-20 budgeting rule",
        "hidden credit card minimum due and no-cost EMI traps",
        "emergency fund and where to keep savings safely",
        "middle class money mistakes and lifestyle inflation",
        "how to build a second income stream from zero",
        "psychology of smart spending and 24-hour rule",
        "difference between assets and liabilities with everyday examples",
    ])

    prompt = (
        "You are a viral Hindi YouTube Shorts scriptwriter for 'Money Mind Hindi'. "
        f"Generate ONE unique, super-practical personal finance topic focused on: {seed_angle}. "
        f"Strictly DO NOT repeat or resemble any of these past topics: [{avoid_text}]. "
        "Return ONLY valid JSON with 3 keys:\n"
        '- "topic" (5-7 unique English words)\n'
        '- "search" (2-3 English stock video keywords like "money calculator bank")\n'
        '- "script" (EXACTLY 4 short Hindi paragraphs separated by \\n, 75 to 90 Hindi words in Devanagari only, 30-40 seconds).\n'
        "Rules for script:\n"
        "1. Paragraph 1 MUST be a punchy 2-second curiosity hook question with a realistic number or everyday situation.\n"
        "2. Paragraph 2 explains the common mistake most Indians make.\n"
        "3. Paragraph 3 gives the simple rule, math, or smart habit.\n"
        "4. Paragraph 4 gives a crisp takeaway that loops back to Paragraph 1.\n"
        "Use natural commas (,) for breathing pauses. Write numbers in Hindi words for clean TTS pronunciation. "
        "No emojis, no < or > symbols, no English words inside script."
    )

    models = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"]
    base = "https://generativelanguage.googleapis.com/v1beta/models"
    for model in models:
        url = f"{base}/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.9},
        }
        for attempt in range(3):
            try:
                r = requests.post(url, json=payload, timeout=30)
                if r.status_code == 503:
                    print(f"Gemini {model} busy (503). Waiting 12s (retry {attempt + 1}/3)...")
                    time.sleep(12)
                    continue
                res_json = r.json()
                if "candidates" not in res_json:
                    print(f"Gemini {model} error:", res_json)
                    break
                raw_text = res_json["candidates"][0]["content"]["parts"][0]["text"].strip()
                parsed = extract_json_object(raw_text)
                script = parsed.get("script", "").replace("*", "").replace("<", "").replace(">", "").strip()
                topic_name = parsed.get("topic", "").strip()
                lines = [l.strip() for l in script.split("\n") if l.strip()]
                if (
                    topic_name
                    and len(lines) >= 3
                    and len(script.split()) >= 50
                    and topic_name not in used_topics
                ):
                    print(f"AI Topic Generated ({model}): {topic_name}")
                    return {
                        "topic": topic_name,
                        "search": parsed.get("search", "money finance calculator"),
                        "script": "\n".join(lines[:4]),
                    }
            except Exception as e:
                print(f"Gemini {model} parse error:", e)
                if attempt < 2:
                    time.sleep(8)

    print("Falling back to backup_data.")
    avail = [b for b in backup_data if b["topic"] not in used_topics]
    return random.choice(avail or backup_data)


async def generate_consistent_voice(paragraphs):
    # Har paragraph mein alag pacing aur pitch shift, par awaaz EK hi rahegi
    styles = [
        {"rate": "+8%", "pitch": "+2Hz"},  # Hook tez aur sharp
        {"rate": "+4%", "pitch": "+0Hz"},  # Problem clear
        {"rate": "+3%", "pitch": "+1Hz"},  # Solution / Math aaraam se
        {"rate": "+5%", "pitch": "+0Hz"},  # Takeaway punchy
    ]
    part_files = []
    for idx, text in enumerate(paragraphs):
        st = styles[min(idx, len(styles) - 1)]
        fname = f"voice_part_{idx}.mp3"
        comm = edge_tts.Communicate(
            text,
            DEFAULT_VOICE,
            rate=st["rate"],
            pitch=st["pitch"],
        )
        await comm.save(fname)
        part_files.append(fname)
    return part_files


def make_silence_clip(duration=0.22, fps=44100):
    samples = int(fps * duration)
    zeros = np.zeros((samples, 2), dtype=np.float32)
    return AudioArrayClip(zeros, fps=fps).set_duration(duration)


def generate_ambient_bgm(duration, fps=44100):
    total_samples = int(fps * duration)
    t = np.linspace(0, duration, total_samples, endpoint=False)
    chord_sets = [
        [110.0, 130.81, 164.81, 220.0],
        [98.0, 123.47, 146.83, 196.0],
        [130.81, 164.81, 196.0, 261.63],
    ]
    freqs = random.choice(chord_sets)
    wave = np.zeros_like(t)
    for f in freqs:
        wave += np.sin(2 * np.pi * f * t)
    swell = 0.65 + 0.35 * np.sin(2 * np.pi * 0.18 * t)
    # Dheema aur clean background music taaki voice clear rahe
    wave = (wave / len(freqs)) * swell * 0.032
    fade_len = min(int(fps * 1.2), total_samples // 4)
    if fade_len > 0:
        wave[:fade_len] *= np.linspace(0, 1, fade_len)
        wave[-fade_len:] *= np.linspace(1, 0, fade_len)
    stereo = np.column_stack([wave, wave])
    return AudioArrayClip(stereo, fps=fps).set_duration(duration)


def download_pixabay_clips(api_key, primary_query, count=12):
    extra_pool = [
        "money finance business",
        "stock market chart graph",
        "counting cash money",
        "businessman laptop office",
        "calculator budget saving",
        "credit card banking payment",
        "modern city skyline timelapse",
        "gold coins wealth",
    ]
    random.shuffle(extra_pool)
    queries = [primary_query] + extra_pool
    downloaded = []
    used_ids = set()
    if not api_key:
        return downloaded
    for q in queries:
        if len(downloaded) >= count:
            break
        try:
            page = random.randint(1, 3)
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
        except Exception:
            pass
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
    font_path = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
    try:
        badge_font = ImageFont.truetype(font_path, 34)
    except Exception:
        badge_font = ImageFont.load_default()
    draw.rounded_rectangle(
        [300, 30, 780, 96],
        radius=32,
        fill=(15, 15, 22, 195),
        outline=(255, 215, 0, 220),
        width=3,
    )
    draw.text(
        (540, 63),
        "MONEY MIND HINDI",
        fill="#FFD700",
        font=badge_font,
        anchor="mm",
    )
    return np.array(img)


def make_subtitle_frame(phrase, font, highlight=True):
    img = Image.new("RGBA", (1080, 340), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    words = phrase.split()
    lines = []
    cur = ""
    for w in words:
        test = (cur + " " + w).strip()
        if len(test) <= 16:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lines = lines[:2]

    line_h = 92
    total_h = len(lines) * line_h
    start_y = (340 - total_h) // 2 + line_h // 2

    box_top = max(18, start_y - line_h // 2 - 22)
    box_bot = min(322, start_y + (len(lines) - 1) * line_h + line_h // 2 + 22)
    draw.rounded_rectangle(
        [75, box_top, 1005, box_bot],
        radius=28,
        fill=(10, 10, 16, 185),
    )

    text_color = "#FFD700" if highlight else "#FFFFFF"
    for idx, line in enumerate(lines):
        y = start_y + idx * line_h
        draw.text(
            (540, y),
            line,
            font=font,
            fill=text_color,
            anchor="mm",
            stroke_width=5,
            stroke_fill="#000000",
        )
    return np.array(img)


def upload_to_channel(token_env_name, video_path, title, description, tags):
    token_str = os.environ.get(token_env_name, "").strip()
    if not token_str:
        print(f"{token_env_name} secret missing.")
        return
    token_info = json.loads(token_str)
    creds = Credentials.from_authorized_user_info(token_info)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    youtube = build("youtube", "v3", credentials=creds)

    safe_title = title.replace("<", "").replace(">", "").strip()[:95]
    safe_desc = description.replace("<", "").replace(">", "").strip()[:4800]

    body = {
        "snippet": {
            "title": safe_title,
            "description": safe_desc,
            "tags": tags,
            "categoryId": "27",  # Education category
        },
        "status": {
            "privacyStatus": UPLOAD_PRIVACY,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(video_path, chunksize=5 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )
    response = None
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                print(f"Uploading... {int(status.progress() * 100)}%")
        except Exception as e:
            print(f"Upload hiccup ({e}), retrying in 10s...")
            time.sleep(10)
    print("Uploaded Video ID:", response.get("id"))


def main():
    used_topics = load_history()
    content = get_ai_content(used_topics)
    topic = content["topic"]
    search_q = content["search"]
    script = content["script"]
    paragraphs = [p.strip() for p in script.split("\n") if p.strip()]

    part_files = asyncio.run(generate_consistent_voice(paragraphs))
    audio_clips = []
    para_timings = []
    cur_t = 0.0
    for idx, pf in enumerate(part_files):
        ac = AudioFileClip(pf)
        audio_clips.append(ac)
        para_timings.append((paragraphs[idx], cur_t, cur_t + ac.duration))
        cur_t += ac.duration
        if idx < len(part_files) - 1:
            sil = make_silence_clip(0.22)
            audio_clips.append(sil)
            cur_t += 0.22

    voice_audio = concatenate_audioclips(audio_clips)
    total_dur = voice_audio.duration + 0.4
    bgm = generate_ambient_bgm(total_dur)
    final_audio = CompositeAudioClip([voice_audio, bgm]).set_duration(total_dur)

    # 12 clips taaki har ~2.5-3 second mein visual badle
    pixabay_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    clip_paths = download_pixabay_clips(pixabay_key, search_q, count=12)

    if clip_paths:
        seg_dur = total_dur / len(clip_paths)
        bg_clips = []
        for cp in clip_paths:
            try:
                bg_clips.append(format_vertical_clip(cp, seg_dur))
            except Exception:
                pass
        if bg_clips:
            bg_video = concatenate_videoclips(bg_clips, method="compose").set_duration(total_dur)
        else:
            bg_video = ColorClip((1080, 1920), color=(15, 18, 28)).set_duration(total_dur)
    else:
        bg_video = ColorClip((1080, 1920), color=(15, 18, 28)).set_duration(total_dur)

    dark_overlay = ColorClip((1080, 1920), color=(0, 0, 0)).set_opacity(0.35).set_duration(total_dur)
    header_clip = ImageClip(make_header_badge()).set_position(("center", 110)).set_duration(total_dur)

    font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
    if not os.path.exists(font_path):
        font_path = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
    try:
        sub_font = ImageFont.truetype(font_path, 58)
    except Exception:
        sub_font = ImageFont.load_default()

    sub_clips = []
    for para_text, p_start, p_end in para_timings:
        words = para_text.split()
        # 3-3 words ke bade aur crisp captions
        chunks = [" ".join(words[i : i + 3]) for i in range(0, len(words), 3)]
        if not chunks:
            continue
        c_dur = (p_end - p_start) / len(chunks)
        for c_idx, chunk in enumerate(chunks):
            frame = make_subtitle_frame(chunk, sub_font, highlight=(c_idx % 2 == 0))
            ic = (
                ImageClip(frame)
                .set_start(p_start + c_idx * c_dur)
                .set_duration(c_dur)
                .set_position(("center", 1260))
            )
            sub_clips.append(ic)

    final_video = (
        CompositeVideoClip(
            [bg_video, dark_overlay, header_clip] + sub_clips,
            size=(1080, 1920),
        )
        .set_audio(final_audio)
        .set_duration(total_dur)
    )

    output_file = "final_short.mp4"
    final_video.write_videofile(
        output_file,
        fps=30,
        codec="libx264",
        audio_codec="aac",
        threads=4,
    )

    clean_title = paragraphs[0].replace("?", "").strip()
    if len(clean_title) > 65:
        clean_title = " ".join(clean_title.split()[:9])
    yt_title = f"{clean_title} #shorts #personalfinance #money"
    yt_desc = (
        f"{script}\n\n"
        "Note: Yeh video sirf jaankari aur educational purposes ke liye hai, koi financial advice nahi hai.\n\n"
        "#shorts #youtubeshorts #hindishorts #moneymindhindi #personalfinance #sip #saving"
    )
    yt_tags = ["shorts", "personal finance hindi", "money mind hindi", "sip", "saving tips", "hindi finance"]

    upload_to_channel("TOKEN_JSON", output_file, yt_title, yt_desc, yt_tags)

    if topic and topic not in used_topics:
        used_topics.append(topic)
        save_history(used_topics)


if __name__ == "__main__":
    main()
