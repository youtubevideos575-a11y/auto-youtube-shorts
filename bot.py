import os
import re
import json
import time
import random
import asyncio
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, timedelta
import requests
import edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageEnhance

if not hasattr(Image, "ANTIALIAS"):
    Image.ANTIALIAS = Image.Resampling.LANCZOS

from moviepy.editor import (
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
DEFAULT_VOICE = "hi-IN-MadhurNeural"

# Test ke liye "private" rakhein, live upload ke liye "public" karein
UPLOAD_PRIVACY = "public"

# Subah aur shaam ke liye alag-alag live Google News India search queries
MORNING_NEWS_QUERIES = [
    "RBI personal finance India savings FD",
    "Gold price SIP mutual fund India news",
    "income tax saving rule India latest",
    "bank interest rate PPF India latest",
]

EVENING_NEWS_QUERIES = [
    "UPI online scam fraud alert India",
    "credit card new rule charges India",
    "loan EMI RBI guideline India",
    "SEBI alert fake stock tips India",
]

BACKUP_MORNING = [
    {
        "topic": "Rule of 72 money doubling formula",
        "source_title": "Standard financial rule of 72",
        "source_link": "",
        "script": (
            "आपका पैसा कितने साल में दोगुना होगा, इसका हिसाब सिर्फ दो सेकंड में कैसे लगाएं?\n"
            "फाइनेंस के नियम के अनुसार बस बहत्तर को अपने ब्याज दर से भाग दे दीजिए, जैसे अगर आठ प्रतिशत रिटर्न मिले तो करीब नौ साल में पैसा डबल हो सकता है।\n"
            "अगर वही पैसा बैंक खाते में तीन प्रतिशत पर पड़ा रहे, तो उसे डबल होने में लगभग चौबीस साल लग जाएंगे।\n"
            "इसलिए पैसा जमा करने से पहले उसका असली रिटर्न और बहत्तर का यह नियम ज़रूर चेक करें।"
        ),
        "visuals": [
            "dark luxury Indian financial desk with glowing golden chart floating over marble table, cinematic vertical 9:16",
            "golden coins stacking up on a dark marble table with dramatic warm light rays, vertical 9:16",
            "vintage hourglass next to Indian currency notes fading softly in moody lighting, vertical 9:16",
            "minimal glowing upward financial arrow against dark navy blue background, vertical 9:16",
        ],
    }
]

BACKUP_EVENING = [
    {
        "topic": "Credit card minimum due interest trap",
        "source_title": "Standard RBI credit card billing awareness",
        "source_link": "",
        "script": (
            "क्रेडिट कार्ड का सिर्फ मिनिमम ड्यू भरने की एक गलती आपको भारी कर्ज में कैसे डुबो सकती है?\n"
            "लोग सोचते हैं कि मिनिमम ड्यू भरने से लेट फीस बच गई, पर बाकी बची रकम पर सालाना लगभग तीस से चालीस प्रतिशत तक ब्याज लग सकता है।\n"
            "इतना ही नहीं, नई खरीदारी पर ब्याज-मुक्त समय भी खत्म हो सकता है और पहले ही दिन से ब्याज जुड़ने लगता है।\n"
            "इसलिए क्रेडिट कार्ड का बिल हमेशा पूरा भरने की कोशिश करें, वरना मिनिमम ड्यू आपके लिए बड़ा बोझ बन सकता है।"
        ),
        "visuals": [
            "dark glowing credit card trapped inside a golden metallic web on black background, dramatic vertical 9:16",
            "rising red warning arrow chart next to a sleek black credit card in moody dark studio, vertical 9:16",
            "pile of ticking clocks and glowing percentage symbols floating around a dark leather wallet, vertical 9:16",
            "calm glowing shield protecting a dark wallet in soft golden light, clean financial theme, vertical 9:16",
        ],
    }
]


def get_current_slot():
    env_slot = os.environ.get("SLOT_MODE", "").strip().lower()
    if env_slot in ("morning", "evening"):
        return env_slot
    ist = timezone(timedelta(hours=5, minutes=30))
    hour = datetime.now(ist).hour
    return "morning" if 4 <= hour < 15 else "evening"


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
            json.dump(history_list[-400:], f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("History save warning:", e)


def fetch_live_india_finance_news(slot, used_topics):
    queries = MORNING_NEWS_QUERIES if slot == "morning" else EVENING_NEWS_QUERIES
    random.shuffle(queries)
    headers = {"User-Agent": "Mozilla/5.0"}

    for q in queries:
        try:
            eq = urllib.parse.quote(q)
            rss_url = f"https://news.google.com/rss/search?q={eq}+when:7d&hl=en-IN&gl=IN&ceid=IN:en"
            r = requests.get(rss_url, headers=headers, timeout=15)
            if r.status_code != 200:
                continue
            root = ET.fromstring(r.content)
            items = root.findall(".//item")
            random.shuffle(items)
            for item in items:
                title_el = item.find("title")
                link_el = item.find("link")
                pub_el = item.find("pubDate")
                source_el = item.find("source")

                title = (title_el.text or "").strip() if title_el is not None else ""
                link = (link_el.text or "").strip() if link_el is not None else ""
                pub_date = (pub_el.text or "").strip() if pub_el is not None else ""
                source_name = (source_el.text or "").strip() if source_el is not None else "Google News India"

                if not title or len(title) < 20:
                    continue
                # Duplicate check (exact ya kaafi milti-julti headline skip karein)
                short_key = " ".join(title.lower().split()[:5])
                if any(short_key in u.lower() or title.lower() in u.lower() for u in used_topics):
                    continue
                print(f"Live news fetched ({source_name}): {title}")
                return {
                    "title": title,
                    "link": link,
                    "pub_date": pub_date,
                    "source": source_name,
                }
        except Exception as e:
            print(f"RSS fetch warning for '{q}': {e}")
    return None


def extract_json_object(text):
    cleaned = text.replace("```json", "").replace("```", "").strip()
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if match:
        cleaned = match.group(0)
    return json.loads(cleaned, strict=False)


def get_ai_content(used_topics, slot):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    backups = BACKUP_MORNING if slot == "morning" else BACKUP_EVENING

    live_news = fetch_live_india_finance_news(slot, used_topics)

    if not api_key:
        print("GEMINI_API_KEY missing, using backup.")
        return random.choice(backups)

    if live_news:
        news_context = (
            f"REAL VERIFIED NEWS HEADLINE ({live_news['pub_date']} from {live_news['source']}): "
            f"{live_news['title']}\n"
        )
        factual_rule = (
            "STRICT FACTUAL RULE: Base the ENTIRE script ONLY on this real news headline and well-established basic "
            "Indian personal finance rules directly related to it. DO NOT invent fake statistics, fake percentages, "
            "fake dates, or guaranteed return promises. If the headline does not state an exact number, speak in general "
            "accurate terms."
        )
    else:
        news_context = "No live RSS news fetched right now."
        factual_rule = (
            "Use ONLY universally accepted, verified basic Indian personal finance facts. "
            "DO NOT invent fake numbers or guaranteed returns."
        )

    prompt = (
        f"You are a factual Hindi YouTube Shorts scriptwriter for 'Money Mind Hindi'.\n"
        f"Current slot: {slot.upper()}.\n"
        f"{news_context}\n"
        f"{factual_rule}\n"
        f"Avoid repeating these past topics: [{', '.join(used_topics[-60:])}].\n"
        "Return ONLY valid JSON with these 3 exact keys:\n"
        '- "topic": short unique English identifier (6-10 words)\n'
        '- "script": EXACTLY 4 short Hindi paragraphs separated by \\n (75 to 90 words in Devanagari ONLY, natural conversational Hindi, numbers written in Hindi words for clean TTS, natural commas for pauses, zero emojis, zero English letters)\n'
        '- "visuals": JSON list of EXACTLY 4 vivid English image prompts (one per paragraph) for vertical 9:16 dark-gold luxury cinematic finance illustrations. NO text, NO letters, NO cartoons, NO vampires, NO watermarks.\n'
    )

    models = ["gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"]
    base = "https://generativelanguage.googleapis.com/v1beta/models"
    for model in models:
        url = f"{base}/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.45},
        }
        for attempt in range(3):
            try:
                r = requests.post(url, json=payload, timeout=30)
                if r.status_code == 503:
                    print(f"Gemini {model} busy (503). Retry {attempt + 1}/3...")
                    time.sleep(10)
                    continue
                res_json = r.json()
                if "candidates" not in res_json:
                    print(f"Gemini {model} error:", res_json)
                    break
                raw_text = res_json["candidates"][0]["content"]["parts"][0]["text"].strip()
                parsed = extract_json_object(raw_text)
                script = parsed.get("script", "").replace("*", "").replace("<", "").replace(">", "").strip()
                topic_name = (live_news["title"] if live_news else parsed.get("topic", "")).strip()
                visuals = parsed.get("visuals", [])
                lines = [l.strip() for l in script.split("\n") if l.strip()]

                if (
                    topic_name
                    and len(lines) >= 3
                    and len(visuals) >= 4
                    and len(script.split()) >= 50
                ):
                    print(f"AI Script ready ({slot} | {model}): {topic_name}")
                    return {
                        "topic": topic_name,
                        "source_title": live_news["title"] if live_news else topic_name,
                        "source_link": live_news["link"] if live_news else "",
                        "script": "\n".join(lines[:4]),
                        "visuals": visuals[:4],
                    }
            except Exception as e:
                print(f"Gemini {model} parse error:", e)
                if attempt < 2:
                    time.sleep(6)

    print("Falling back to verified backup.")
    return random.choice(backups)


def generate_ai_image(prompt_text, out_path, seed=101):
    style_suffix = (
        ", luxury dark navy and gold cinematic financial editorial illustration, "
        "ultra clean photorealistic lighting, dramatic shadows, vertical 9:16 composition, "
        "NO text, NO numbers, NO watermark, NO cartoon, NO human face"
    )
    full_prompt = f"{prompt_text}{style_suffix}"
    encoded = urllib.parse.quote(full_prompt, safe="")
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=720&height=1280&model=flux&seed={seed}&nologo=true"
    for attempt in range(4):
        try:
            r = requests.get(url, timeout=90)
            if r.status_code == 200 and len(r.content) > 15000:
                with open(out_path, "wb") as f:
                    f.write(r.content)
                im = Image.open(out_path).convert("RGB").resize((1080, 1920), Image.Resampling.LANCZOS)
                im = ImageEnhance.Contrast(im).enhance(1.12)
                im.save(out_path, "JPEG", quality=92)
                print(f"Generated AI visual: {out_path}")
                return True
            print(f"Image retry {attempt + 1}/4 (status {r.status_code})...")
        except Exception as e:
            print(f"Image error retry {attempt + 1}/4: {e}")
        time.sleep(4)
    return False


async def generate_consistent_voice(paragraphs):
    styles = [
        {"rate": "+8%", "pitch": "+2Hz"},
        {"rate": "+4%", "pitch": "+0Hz"},
        {"rate": "+3%", "pitch": "+1Hz"},
        {"rate": "+5%", "pitch": "+0Hz"},
    ]
    part_files = []
    for idx, text in enumerate(paragraphs):
        st = styles[min(idx, len(styles) - 1)]
        fname = f"voice_part_{idx}.mp3"
        comm = edge_tts.Communicate(text, DEFAULT_VOICE, rate=st["rate"], pitch=st["pitch"])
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
    freqs = random.choice([[110.0, 130.81, 164.81, 220.0], [98.0, 123.47, 146.83, 196.0]])
    wave = np.zeros_like(t)
    for f in freqs:
        wave += np.sin(2 * np.pi * f * t)
    swell = 0.65 + 0.35 * np.sin(2 * np.pi * 0.18 * t)
    wave = (wave / len(freqs)) * swell * 0.030
    fade_len = min(int(fps * 1.2), total_samples // 4)
    if fade_len > 0:
        wave[:fade_len] *= np.linspace(0, 1, fade_len)
        wave[-fade_len:] *= np.linspace(1, 0, fade_len)
    stereo = np.column_stack([wave, wave])
    return AudioArrayClip(stereo, fps=fps).set_duration(duration)


def make_zoom_image_clip(img_path, duration, zoom_in=True):
    if not img_path or not os.path.exists(img_path):
        return ColorClip((1080, 1920), color=(14, 18, 28)).set_duration(duration)
    base = ImageClip(img_path).set_duration(duration)
    if zoom_in:
        return base.resize(lambda t: 1.0 + 0.08 * (t / max(duration, 0.1))).set_position("center")
    else:
        return base.resize(lambda t: 1.08 - 0.08 * (t / max(duration, 0.1))).set_position("center")


def make_header_badge(slot):
    img = Image.new("RGBA", (1080, 140), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font_path = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
    try:
        badge_font = ImageFont.truetype(font_path, 34)
    except Exception:
        badge_font = ImageFont.load_default()
    draw.rounded_rectangle(
        [270, 30, 810, 96],
        radius=32,
        fill=(12, 14, 22, 205),
        outline=(255, 215, 0, 230),
        width=3,
    )
    label = "MONEY MIND HINDI • AM" if slot == "morning" else "MONEY MIND HINDI • PM"
    draw.text((540, 63), label, fill="#FFD700", font=badge_font, anchor="mm")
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
    draw.rounded_rectangle([70, box_top, 1010, box_bot], radius=28, fill=(8, 10, 16, 195))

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
            "categoryId": "27",
        },
        "status": {
            "privacyStatus": UPLOAD_PRIVACY,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(video_path, chunksize=5 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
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
    slot = get_current_slot()
    print(f"Running Money Mind Hindi for slot: {slot.upper()}")

    used_topics = load_history()
    content = get_ai_content(used_topics, slot)
    topic = content["topic"]
    source_title = content.get("source_title", "")
    source_link = content.get("source_link", "")
    script = content["script"]
    visual_prompts = content.get("visuals", [])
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

    os.makedirs("scenes", exist_ok=True)
    bg_clips = []
    seed_base = random.randint(1000, 99999)
    for idx, (para_text, p_start, p_end) in enumerate(para_timings):
        seg_dur = (p_end - p_start) + (0.22 if idx < len(para_timings) - 1 else 0.4)
        v_prompt = visual_prompts[idx] if idx < len(visual_prompts) else "luxury golden financial chart dark background"
        img_path = f"scenes/scene_{idx}.jpg"
        ok = generate_ai_image(v_prompt, img_path, seed=seed_base + idx)
        bg_clips.append(make_zoom_image_clip(img_path if ok else None, seg_dur, zoom_in=(idx % 2 == 0)))

    bg_video = concatenate_videoclips(bg_clips, method="compose").set_duration(total_dur)
    dark_overlay = ColorClip((1080, 1920), color=(0, 0, 0)).set_opacity(0.28).set_duration(total_dur)
    header_clip = ImageClip(make_header_badge(slot)).set_position(("center", 110)).set_duration(total_dur)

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

    source_block = f"\n\nSource Reference: {source_title}"
    if source_link:
        source_block += f"\n{source_link}"

    yt_desc = (
        f"{script}{source_block}\n\n"
        "Note: Yeh video sirf jaankari aur educational purposes ke liye hai, koi financial advice nahi hai.\n\n"
        "#shorts #youtubeshorts #hindishorts #moneymindhindi #personalfinance #money"
    )
    yt_tags = ["shorts", "personal finance hindi", "money mind hindi", "finance news", "hindi finance"]

    upload_to_channel("TOKEN_JSON", output_file, yt_title, yt_desc, yt_tags)

    if topic and topic not in used_topics:
        used_topics.append(topic)
        save_history(used_topics)


if __name__ == "__main__":
    main()
