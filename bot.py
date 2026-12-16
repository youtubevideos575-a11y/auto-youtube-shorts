
import os
import re
import json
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
            json.dump(
                history_list[-300:],
                f,
                ensure_ascii=False,
                indent=2,
            )
    except Exception as e:
        print("History save warning:", e)


CHANNELS = [
    {
        "name": "Money Mind Hindi",
        "badge": "MONEY MIND HINDI",
        "token_env": "TOKEN_JSON",
        "voice": "hi-IN-SwaraNeural",
        "niche": "personal finance, money psychology, wealth habits, or business",
        "fallback_queries": [
            "money finance business",
            "city night lights",
            "businessman working office",
            "luxury lifestyle success",
            "gold coins wealth",
        ],
        "hashtags": "#shorts #youtubeshorts #hindishorts #moneymindset #success #wealth",
        "tags": ["shorts", "hindi motivation", "money mindset", "success", "wealth"],
        "backup": [
            {
                "topic": "20 percent savings rule before spending",
                "search": "money finance business",
                "script": (
                    "निन्यानवे प्रतिशत लोग, पैसा कमाने के बाद भी, जीवन भर गरीब क्यों रह जाते हैं?\n"
                    "क्योंकि वे पहले अपने शौक और दिखावे पर खर्च करते हैं, और जो बचता है, उसे बचाने की सोचते हैं।\n"
                    "लेकिन अमीर लोग, कमाई आते ही सबसे पहले बीस प्रतिशत हिस्सा निवेश करते हैं, और बाकी में खर्च चलाते हैं।\n"
                    "यही वजह है कि समय के साथ अमीर और अमीर होता जाता है, जबकि बाकी लोग वही गलती दोहराते रहते हैं।"
                ),
            },
            {
                "topic": "Why rich people buy assets not liabilities",
                "search": "luxury city investment",
                "script": (
                    "अमीर और गरीब की सोच में, वह कौन सा एक अंतर है जो उनकी पूरी जिंदगी बदल देता है?\n"
                    "गरीब व्यक्ति कमाते ही महंगे फोन और दिखावे की चीजें खरीदता है, जो उसकी जेब से पैसा निकालती हैं।\n"
                    "वहीं अमीर व्यक्ति पहले ऐसी संपत्ति बनाता है, जो सोते समय भी उसकी जेब में पैसा डालती रहे।\n"
                    "अब अगली बार कुछ भी खरीदने से पहले खुद से पूछें, कि यह आपकी कमाई बढ़ाएगा या फिर जेब खाली करेगा।"
                ),
            },
            {
                "topic": "24 hour rule before impulsive buying",
                "search": "shopping wallet money",
                "script": (
                    "फिजूलखर्ची रोकने का एक ऐसा मनोवैज्ञानिक नियम, जो आपका हजारों रुपया बचा सकता है।\n"
                    "जब भी ऑनलाइन या बाजार में कोई महंगी चीज खरीदने का मन करे, तो उसे तुरंत मत खरीदिए।\n"
                    "पूरे चौबीस घंटे रुकिए और सोचिए, कि क्या आपको सच में इसकी जरूरत है या यह सिर्फ दिखावा है।\n"
                    "अस्सी प्रतिशत मामलों में अगले दिन आपकी इच्छा खुद खत्म हो जाएगी, और आपका कीमती पैसा बच जाएगा।"
                ),
            },
        ],
    },
    {
        "name": "Realm of Legends",
        "badge": "REALM OF LEGENDS",
        "token_env": "TOKEN_JSON_2",
        "voice": "hi-IN-MadhurNeural",
        "niche": "legendary warriors, ancient history mysteries, epic battles, or inspiring historical heroes",
        "fallback_queries": [
            "ancient temple mountains",
            "warrior sword dark",
            "epic storm clouds",
            "castle fire cinematic",
            "lion strength nature",
        ],
        "hashtags": "#shorts #youtubeshorts #hindishorts #history #legends #warrior #motivation",
        "tags": ["shorts", "legends", "history hindi", "warrior mindset", "epic stories"],
        "backup": [
            {
                "topic": "Spartan warrior discipline at Thermopylae",
                "search": "ancient warrior armor",
                "script": (
                    "सिर्फ तीन सौ योद्धाओं ने, लाखों की विशाल सेना को तीन दिनों तक कैसे रोक कर रखा?\n"
                    "जब दुश्मन ने अपने तीरों से सूरज की रोशनी ढक देने की धमकी दी, तो वे जरा भी नहीं घबराए।\n"
                    "उन्होंने मुस्कुराते हुए जवाब दिया, कि तो फिर हम आज छांव में युद्ध लड़ेंगे।\n"
                    "इतिहास उन्हीं को याद रखता है, जो मौत के सामने भी अपने कदम पीछे नहीं हटाते।"
                ),
            },
            {
                "topic": "Silent strength of legendary kings",
                "search": "castle mountains epic",
                "script": (
                    "इतिहास के सबसे महान सम्राट, युद्ध के मैदान में उतरने से पहले ही आधी जंग कैसे जीत लेते थे?\n"
                    "क्योंकि वे गुस्से में फैसले लेने के बजाय, शांत दिमाग से दुश्मन की हर चाल को पढ़ते थे।\n"
                    "ताकत सिर्फ तलवार चलाने में नहीं, बल्कि सही समय आने तक सब्र रखने में होती है।\n"
                    "जो इंसान अपने मन को जीत लेता है, दुनिया की कोई भी ताकत उसे हरा नहीं सकती।"
                ),
            },
            {
                "topic": "Burning ships strategy of conquerors",
                "search": "ocean ship storm",
                "script": (
                    "एक महान सेनापति ने, अनजान धरती पर उतरते ही अपने ही जहाजों में आग क्यों लगा दी?\n"
                    "सैनिकों ने घबराकर पूछा, कि अब अगर हम हार गए, तो वापस अपने देश कैसे लौटेंगे?\n"
                    "सेनापति ने कहा, अब हमारे पास पीछे हटने का कोई रास्ता नहीं है, या तो जीतेंगे या इतिहास बनेंगे।\n"
                    "जब इंसान के पास दूसरा विकल्प खत्म हो जाता है, तभी उसकी असली ताकत बाहर आती है।"
                ),
            },
        ],
    },
]


def extract_json_object(text):
    cleaned = text.replace("```json", "").replace("```", "").strip()
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if match:
        cleaned = match.group(0)
    return json.loads(cleaned, strict=False)


def get_ai_content(channel_cfg, used_topics):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    backups = channel_cfg["backup"]
    if not api_key:
        avail = [b for b in backups if b["topic"] not in used_topics]
        return random.choice(avail or backups)

    avoid_text = ", ".join(used_topics[-50:]) if used_topics else "none"
    prompt = (
        f"You are a viral Hindi YouTube Shorts scriptwriter for '{channel_cfg['name']}'. "
        f"Generate a fresh, high-retention topic on {channel_cfg['niche']}. "
        f"Do NOT repeat these topics: [{avoid_text}]. "
        "Return ONLY valid JSON with 3 keys: "
        '"topic" (4-6 English words), '
        '"search" (2-3 English stock video keywords), '
        '"script" (4 short Hindi paragraphs separated by \\n, '
        "70 to 82 Hindi words in Devanagari only, 28-36s). "
        "Paragraph 1 MUST be a curiosity hook question. "
        "Paragraph 4 MUST loop back to Paragraph 1. "
        "Use natural commas (,) where a human pauses. "
        "No emojis, no English words inside script."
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
                print(f"[{channel_cfg['name']}] {model} error:", res_json)
                continue
            raw_text = res_json["candidates"][0]["content"]["parts"][0]["text"].strip()
            parsed = extract_json_object(raw_text)
            script = parsed.get("script", "").replace("*", "").strip()
            lines = [l.strip() for l in script.split("\n") if l.strip()]
            if len(lines) >= 3 and len(script.split()) >= 45:
                print(f"[{channel_cfg['name']}] AI Script generated using:", model)
                return {
                    "topic": parsed.get("topic", "Epic untold secret"),
                    "search": parsed.get("search", channel_cfg["fallback_queries"][0]),
                    "script": "\n".join(lines[:4]),
                }
        except Exception as e:
            print(f"[{channel_cfg['name']}] {model} parse/network error:", e)

    avail = [b for b in backups if b["topic"] not in used_topics]
    return random.choice(avail or backups)


async def generate_expressive_voice(paragraphs, voice_name, prefix):
    styles = [
        {"rate": "+5%", "pitch": "+3Hz"},
        {"rate": "+1%", "pitch": "+0Hz"},
        {"rate": "+2%", "pitch": "+1Hz"},
        {"rate": "-2%", "pitch": "-2Hz"},
    ]
    part_files = []
    for idx, text in enumerate(paragraphs):
        st = styles[min(idx, len(styles) - 1)]
        fname = f"{prefix}_voice_{idx}.mp3"
        comm = edge_tts.Communicate(
            text,
            voice_name,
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


def download_pixabay_clips(api_key, primary_query, fallback_queries, prefix, count=8):
    queries = [primary_query] + fallback_queries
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
                    fname = f"{prefix}_clip_{len(downloaded)}.mp4"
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
        vc = vc.crop(x_center=w / 2, width=new_w, y_center=h / 2, height=h)
    else:
        new_h = int(w / target_ratio)
        vc = vc.crop(x_center=w / 2, width=w, y_center=h / 2, height=new_h)
    return vc.resize((1080, 1920))


def make_header_badge(badge_text):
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
        fill=(15, 15, 22, 185),
        outline=(255, 215, 0, 200),
        width=2,
    )
    draw.text(
        (540, 63),
        badge_text,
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
        if len(test) <= 18:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lines = lines[:2]

    line_h = 88
    total_h = len(lines) * line_h
    start_y = (340 - total_h) // 2 + line_h // 2

    box_top = max(20, start_y - line_h // 2 - 22)
    box_bot = min(320, start_y + (len(lines) - 1) * line_h + line_h // 2 + 22)
    draw.rounded_rectangle(
        [90, box_top, 990, box_bot],
        radius=28,
        fill=(10, 10, 16, 175),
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
            stroke_width=4,
            stroke_fill="#000000",
        )
    return np.array(img)


def upload_to_channel(token_env_name, channel_label, video_path, title, description, tags):
    token_str = os.environ.get(token_env_name, "").strip()
    if not token_str:
        print(f"[{channel_label}] {token_env_name} secret missing, skipping.")
        return
    try:
        token_info = json.loads(token_str)
        creds = Credentials.from_authorized_user_info(token_info)
        youtube = build("youtube", "v3", credentials=creds)
        body = {
            "snippet": {
                "title": title[:95],
                "description": description,
                "tags": tags,
                "categoryId": "22",
            },
            "status": {
                "privacyStatus": "public",
                "selfDeclaredMadeForKids": False,
            },
        }
        media = MediaFileUpload(video_path, chunksize=-1, resumable=True)
        request = youtube.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media,
        )
        response = None
        while response is None:
            _, response = request.next_chunk()
        print(f"[{channel_label}] Uploaded! Video ID:", response.get("id"))
    except Exception as e:
        print(f"[{channel_label}] Upload error:", e)


def build_and_upload_for_channel(ch_idx, channel_cfg, used_topics, pixabay_key):
    prefix = f"ch{ch_idx + 1}"
    ch_name = channel_cfg["name"]
    print(f"\n=== Building unique video for {ch_name} ===")

    content = get_ai_content(channel_cfg, used_topics)
    topic = content["topic"]
    search_q = content["search"]
    script = content["script"]
    paragraphs = [p.strip() for p in script.split("\n") if p.strip()]

    part_files = asyncio.run(
        generate_expressive_voice(paragraphs, channel_cfg["voice"], prefix)
    )
    audio_clips = []
    para_timings = []
    cur_t = 0.0
    for idx, pf in enumerate(part_files):
        ac = AudioFileClip(pf)
        audio_clips.append(ac)
        para_timings.append((paragraphs[idx], cur_t, cur_t + ac.duration))
        cur_t += ac.duration
        if idx < len(part_files) - 1:
            sil = make_silence_clip(0.28)
            audio_clips.append(sil)
            cur_t += 0.28

    voice_audio = concatenate_audioclips(audio_clips)
    total_dur = voice_audio.duration + 0.5
    bgm = generate_ambient_bgm(total_dur)
    final_audio = CompositeAudioClip([voice_audio, bgm]).set_duration(total_dur)

    clip_paths = download_pixabay_clips(
        pixabay_key, search_q, channel_cfg["fallback_queries"], prefix, count=8
    )

    if clip_paths:
        seg_dur = total_dur / len(clip_paths)
        bg_clips = []
        for cp in clip_paths:
            try:
                bg_clips.append(format_vertical_clip(cp, seg_dur))
            except Exception as e:
                print("Clip skip:", e)
        if bg_clips:
            bg_video = concatenate_videoclips(bg_clips, method="compose").set_duration(total_dur)
        else:
            bg_video = ColorClip((1080, 1920), color=(15, 18, 28)).set_duration(total_dur)
    else:
        bg_video = ColorClip((1080, 1920), color=(15, 18, 28)).set_duration(total_dur)

    dark_overlay = ColorClip((1080, 1920), color=(0, 0, 0)).set_opacity(0.32).set_duration(total_dur)
    header_clip = (
        ImageClip(make_header_badge(channel_cfg["badge"]))
        .set_position(("center", 110))
        .set_duration(total_dur)
    )

    font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
    if not os.path.exists(font_path):
        font_path = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
    try:
        sub_font = ImageFont.truetype(font_path, 54)
    except Exception:
        sub_font = ImageFont.load_default()

    sub_clips = []
    for para_text, p_start, p_end in para_timings:
        words = para_text.split()
        chunks = [" ".join(words[i : i + 4]) for i in range(0, len(words), 4)]
        if not chunks:
            continue
        c_dur = (p_end - p_start) / len(chunks)
        for c_idx, chunk in enumerate(chunks):
            frame = make_subtitle_frame(chunk, sub_font, highlight=(c_idx % 2 == 0))
            ic = (
                ImageClip(frame)
                .set_start(p_start + c_idx * c_dur)
                .set_duration(c_dur)
                .set_position(("center", 1280))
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

    output_file = f"{prefix}_final_short.mp4"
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
    yt_title = f"{clean_title} #shorts"
    yt_desc = f"{script}\n\n{channel_cfg['hashtags']}"

    upload_to_channel(
        channel_cfg["token_env"],
        ch_name,
        output_file,
        yt_title,
        yt_desc,
        channel_cfg["tags"],
    )
    used_topics.append(topic)


def main():
    used_topics = load_history()
    pixabay_key = os.environ.get("PIXABAY_API_KEY", "").strip()

    for ch_idx, channel_cfg in enumerate(CHANNELS):
        try:
            build_and_upload_for_channel(ch_idx, channel_cfg, used_topics, pixabay_key)
        except Exception as e:
            print(f"[{channel_cfg['name']}] Pipeline error:", e)

    save_history(used_topics)


if __name__ == "__main__":
    main()
