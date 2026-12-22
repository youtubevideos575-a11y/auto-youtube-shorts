import asyncio
import glob
import json
import os
import re
import subprocess
import time
import requests
import edge_tts
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# ---------- Apex Audio सेटिंग्स ----------
STORIES_DIR = "stories"
POSTER_PATH = "poster.jpg"              # कहानी के बैकग्राउंड फोटो का नाम
CHANNEL_LOGO_PATH = "channel_logo.png"  # चैनल का फोटो/लोगो इस नाम से GitHub में रखें
BGM_PATH = "bgm.mp3"                    # हल्का बैकग्राउंड म्यूज़िक (optional)
USED_TOPICS_FILE = "used_topics.json"

HINDI_VOICE = "hi-IN-MadhurNeural"
ENGLISH_VOICE = "en-US-ChristopherNeural"

VOICE_RATE = "-14%"
VOICE_PITCH = "-3Hz"

UPLOAD_PRIVACY = "private"              # टेस्ट के बाद "public" कर दें
TOKEN_ENV_NAME = "TOKEN_JSON"           # Apex Audio चैनल का टोकन

# ---------- साफ़ और सीधा Intro और Outro (बिना "नमस्कार") ----------
HINDI_INTRO = (
    "Apex Audio में आपका स्वागत है। ... "
    "अगर कहानी पसंद आए तो Like और Subscribe करें। ... "
    "कुछ improvement चाहिए तो comment में बताओ। ... "
    "चलिए, कहानी शुरू करते हैं!"
)

HINDI_OUTRO = (
    "यह एपिसोड यहीं समाप्त होता है। ... "
    "आगे क्या होगा, यह जानने के लिए Apex Audio को Subscribe करके बेल आइकन दबा दें। ... "
    "वीडियो को Like करें और comment में बताओ कि अगर कुछ improvement चाहिए।"
)

ENGLISH_INTRO = (
    "Welcome to Apex Audio. ... "
    "If you enjoy the story, hit Like and Subscribe. ... "
    "If you want any improvement, tell us in the comments. ... "
    "Let's begin the story!"
)

ENGLISH_OUTRO = (
    "That wraps up this episode on Apex Audio. ... "
    "Subscribe and turn on the bell icon so you don't miss what happens next. ... "
    "Like this video and tell us in the comments if you want any improvements."
)


def load_history():
    if os.path.exists(USED_TOPICS_FILE):
        try:
            with open(USED_TOPICS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
                if isinstance(data, dict) and isinstance(data.get("uploaded_stories"), list):
                    return data["uploaded_stories"]
        except Exception:
            pass
    return []


def save_history(history_list):
    try:
        with open(USED_TOPICS_FILE, "w", encoding="utf-8") as f:
            json.dump(history_list[-400:], f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("History save warning:", e)


def download_from_gdrive(url: str) -> str:
    m = re.search(r"/d/([a-zA-Z0-9_-]+)", url) or re.search(r"id=([a-zA-Z0-9_-]+)", url)
    if not m:
        raise ValueError("Google Drive लिंक सही नहीं है! Share → Anyone with the link वाला लिंक डालें।")
    file_id = m.group(1)
    dl_url = f"https://drive.google.com/uc?export=download&id={file_id}"
    r = requests.get(dl_url, timeout=60)
    r.raise_for_status()
    return r.content.decode("utf-8", errors="ignore")


def get_story_source(used_list):
    input_title = os.environ.get("INPUT_TITLE", "").strip()
    input_text = os.environ.get("INPUT_STORY_TEXT", "").strip()
    input_gdrive = os.environ.get("INPUT_GDRIVE_URL", "").strip()

    if input_text:
        return input_title or "Episode", input_text, None

    if input_gdrive:
        print("Google Drive से कहानी डाउनलोड हो रही है...")
        text = download_from_gdrive(input_gdrive)
        return input_title or "Episode", text, None

    if os.path.isdir(STORIES_DIR):
        files = sorted(glob.glob(os.path.join(STORIES_DIR, "*.txt")), key=os.path.getmtime)
        if files:
            done = set(used_list)
            chosen = files[-1]
            for fpath in reversed(files):
                if os.path.basename(fpath) not in done:
                    chosen = fpath
                    break
            fname = os.path.basename(chosen)
            base_title = os.path.splitext(fname)[0].replace("_", " ").title()
            with open(chosen, "r", encoding="utf-8") as f:
                return base_title, f.read(), fname

    raise FileNotFoundError(
        "कोई कहानी नहीं मिली! Run workflow बॉक्स, Google Drive लिंक या stories/*.txt में कहानी डालें।"
    )


def clean_script_for_tts(raw_text: str) -> str:
    text = re.sub(r"\[SFX:.*?\]", "", raw_text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"\(.*?\)", "", text, flags=re.DOTALL)
    text = re.sub(r"[#*`_>]+", "", text)
    text = re.sub(r"^(Narrator|Kaelen|Lyra|System)\s*:\s*", "", text, flags=re.MULTILINE | re.IGNORECASE)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) > 1:
        lines[0] = lines[0].rstrip(".।") + "। ... ... "
    text = " \n".join(lines)
    text = text.replace("।", "। ")
    text = re.sub(r"\s{2,}", " ", text).strip()
    return text


def call_gemini_json(prompt: str):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("GEMINI_API_KEY missing! Using direct input script.")
        return None

    models = ["gemini-2.5-flash", "gemini-2.0-flash"]
    base = "https://generativelanguage.googleapis.com/v1beta/models"
    for model in models:
        url = f"{base}/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.35},
        }
        for attempt in range(2):
            try:
                r = requests.post(url, json=payload, timeout=90)
                if r.status_code in (429, 503):
                    time.sleep(8)
                    continue
                res = r.json()
                if "candidates" not in res:
                    break
                raw = res["candidates"][0]["content"]["parts"][0]["text"].strip()
                cleaned = raw.replace("```json", "").replace("```", "").strip()
                m = re.search(r"\{.*\}", cleaned, re.DOTALL)
                if m:
                    cleaned = m.group(0)
                return json.loads(cleaned, strict=False)
            except Exception as e:
                print(f"Gemini {model} error:", e)
    return None


def generate_metadata_and_translation(base_title: str, input_script: str):
    prompt = (
        "You are an expert bilingual YouTube script editor for 'Apex Audio' (Manhua/System/Cultivation audio stories).\n"
        f"Base Episode Label: {base_title}\n"
        "Read the story script below (it may be in Hindi, Hinglish, or English) and return ONLY valid JSON with these 6 exact keys:\n"
        '- "hindi_title": catchy YouTube title in Hindi (Devanagari), max 60 chars, DO NOT include Apex Audio or Hindi\n'
        '- "hindi_summary": 2-4 crisp Hindi lines summarizing what happens in this episode\n'
        '- "hindi_script": FULL faithful Hindi (Devanagari) version of the entire story script, ready for TTS\n'
        '- "english_title": catchy YouTube title in English, max 60 chars, DO NOT include Apex Audio or English\n'
        '- "english_summary": 2-4 crisp English lines summarizing what happens in this episode\n'
        '- "english_script": FULL faithful English version of the entire story script, natural dramatic voiceover style, ready for TTS.\n\n'
        f"STORY SCRIPT:\n{input_script}"
    )

    data = call_gemini_json(prompt)
    if data:
        hi_s = clean_script_for_tts(data.get("hindi_script") or input_script)
        en_s = clean_script_for_tts(data.get("english_script") or input_script)
        return {
            "hindi_title": (data.get("hindi_title") or f"{base_title} | हिंदी ऑडियो स्टोरी").strip(),
            "hindi_summary": data.get("hindi_summary") or f"{base_title} — इस एपिसोड में आगे की कहानी सुनें।",
            "hindi_script": hi_s,
            "english_title": (data.get("english_title") or f"{base_title} | English Audio Story").strip(),
            "english_summary": data.get("english_summary") or f"{base_title} — Listen to the next chapter in this epic series.",
            "english_script": en_s,
        }

    return {
        "hindi_title": f"{base_title} | हिंदी ऑडियो स्टोरी",
        "hindi_summary": f"{base_title} — दमदार हिंदी ऑडियो स्टोरी। आगे क्या होता है, पूरा सुनें।",
        "hindi_script": input_script,
        "english_title": f"{base_title} | English Audio Story",
        "english_summary": f"{base_title} — Listen to the full audio story.",
        "english_script": input_script,
    }


def _fmt_srt_time(ticks_100ns: int) -> str:
    ms = int(ticks_100ns / 10_000)
    hrs, rem = divmod(ms, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1_000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _write_srt_from_words(words: list, out_srt: str, words_per_line: int = 7):
    lines = []
    idx = 1
    for i in range(0, len(words), words_per_line):
        chunk = words[i:i + words_per_line]
        start_t = _fmt_srt_time(chunk[0][0])
        end_t = _fmt_srt_time(chunk[-1][0] + chunk[-1][1])
        text = " ".join(w[2] for w in chunk)
        lines.append(f"{idx}\n{start_t} --> {end_t}\n{text}\n")
        idx += 1
    with open(out_srt, "w", encoding="utf-8") as srt_file:
        srt_file.write("\n".join(lines))


async def generate_tts_with_srt(text: str, voice: str, out_mp3: str, out_srt: str = None):
    for attempt in range(4):
        try:
            communicate = edge_tts.Communicate(text, voice, rate=VOICE_RATE, pitch=VOICE_PITCH)
            words = []

            with open(out_mp3, "wb") as audio_file:
                async for chunk in communicate.stream():
                    if chunk["type"] == "audio":
                        audio_file.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary" and out_srt:
                        words.append((chunk["offset"], chunk["duration"], chunk["text"]))

            if out_srt and words:
                _write_srt_from_words(words, out_srt, words_per_line=7)
            return
        except Exception as e:
            print(f"TTS attempt {attempt + 1} failed ({e}), retrying in 5s...")
            await asyncio.sleep(5)
    raise RuntimeError(f"TTS failed after 4 attempts for {out_mp3}")


def create_card_with_logo(title_text: str, sub_text: str, out_path: str, size=(1920, 1080)):
    """इंट्रो, आउट्रो और थंबनेल के लिए चैनल के लोगो वाला कार्ड।"""
    from PIL import Image, ImageDraw, ImageFont
    w, h = size
    img = Image.new("RGB", (w, h), (11, 18, 32))
    draw = ImageDraw.Draw(img)

    for y in range(h):
        r = int(10 + (y / h) * 20)
        g = int(16 + (y / h) * 14)
        b = int(30 + (y / h) * 40)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    border = max(3, w // 400)
    pad = max(25, w // 35)
    draw.rectangle([(pad, pad), (w - pad, h - pad)], outline=(56, 189, 248), width=border)

    logo_file = None
    for candidate in (CHANNEL_LOGO_PATH, "channel_logo.jpg", "logo.png", "logo.jpg"):
        if os.path.exists(candidate):
            logo_file = candidate
            break

    text_center_y = h // 2
    if logo_file:
        try:
            logo_size = int(h * 0.30)
            logo = Image.open(logo_file).convert("RGBA").resize((logo_size, logo_size))
            mask = Image.new("L", (logo_size, logo_size), 0)
            mask_draw = ImageDraw.Draw(mask)
            mask_draw.ellipse((0, 0, logo_size, logo_size), fill=255)
            logo_x = (w - logo_size) // 2
            logo_y = int(h * 0.14)
            img.paste(logo, (logo_x, logo_y), mask)
            draw.ellipse((logo_x - 4, logo_y - 4, logo_x + logo_size + 4, logo_y + logo_size + 4), outline=(56, 189, 248), width=5)
            text_center_y = int(h * 0.62)
        except Exception as e:
            print("Logo load warning:", e)

    try:
        brand_size = max(48, w // 20)
        sub_size = max(28, w // 40)
        font_brand = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", brand_size)
        font_sub = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", sub_size)
    except Exception:
        font_brand = ImageFont.load_default()
        font_sub = ImageFont.load_default()

    draw.text((w // 2, text_center_y), title_text, fill=(56, 189, 248), font=font_brand, anchor="mm")
    draw.text((w // 2, text_center_y + int(h * 0.11)), sub_text[:55], fill=(241, 245, 249), font=font_sub, anchor="mm")
    img.save(out_path)
    return out_path


def create_story_bg_image(label_text: str, out_path: str, size=(1920, 1080)):
    """कहानी के लिए इंट्रो से बिल्कुल अलग डार्क-क्रिमसन कल्टीवेशन बैकग्राउंड।"""
    from PIL import Image, ImageDraw, ImageFont
    w, h = size
    img = Image.new("RGB", (w, h), (22, 8, 12))
    draw = ImageDraw.Draw(img)

    # गहरा लाल/सुनहरा कल्टीवेशन ग्रेडिएंट (इंट्रो के नीले रंग से बिल्कुल अलग)
    for y in range(h):
        r = int(20 + (y / h) * 55)
        g = int(6 + (y / h) * 14)
        b = int(14 + (y / h) * 28)
        draw.line([(0, y), (w, y)], fill=(r, g, b))

    # हल्का गोल्डन बॉर्डर
    draw.rectangle([(45, 45), (w - 45, h - 45)], outline=(245, 158, 11), width=4)

    try:
        font_ep = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 44)
        draw.text((w // 2, 110), label_text[:60], fill=(251, 191, 36), font=font_ep, anchor="mm")
    except Exception:
        pass

    img.save(out_path)
    return out_path


def make_segment_video(image_path: str, audio_path: str, out_mp4: str, srt_path: str = None, add_bgm: bool = False):
    vf_parts = [
        "scale=1920:1080:force_original_aspect_ratio=decrease",
        "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=#0b1220",
    ]
    if srt_path and os.path.exists(srt_path):
        escaped_srt = os.path.abspath(srt_path).replace("\\", "/").replace(":", "\\:")
        style = (
            "FontName=Noto Sans Devanagari,FontSize=38,Bold=1,"
            "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BorderStyle=1,Outline=3,Shadow=2,"
            "Alignment=2,MarginV=70"
        )
        vf_parts.append(f"subtitles='{escaped_srt}':force_style='{style}'")

    vf_filter = ",".join(vf_parts)

    if add_bgm and os.path.exists(BGM_PATH):
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1", "-i", image_path,
            "-i", audio_path,
            "-stream_loop", "-1", "-i", BGM_PATH,
            "-filter_complex", "[2:a]volume=0.12[bgm];[1:a][bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]",
            "-map", "0:v", "-map", "[aout]",
            "-vf", vf_filter,
            "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest", "-movflags", "+faststart",
            out_mp4,
        ]
    else:
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1", "-i", image_path,
            "-i", audio_path,
            "-vf", vf_filter,
            "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest", "-movflags", "+faststart",
            out_mp4,
        ]
    subprocess.run(cmd, check=True)


def concat_videos(video_list: list, out_mp4: str):
    list_file = f"{out_mp4}.txt"
    with open(list_file, "w", encoding="utf-8") as f:
        for v in video_list:
            abs_v = os.path.abspath(v).replace("'", "'\\''")
            f.write(f"file '{abs_v}'\n")
    try:
        cmd = [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0",
            "-i", list_file,
            "-c", "copy",
            "-movflags", "+faststart",
            out_mp4,
        ]
        subprocess.run(cmd, check=True)
    finally:
        if os.path.exists(list_file):
            os.remove(list_file)


async def build_full_video(prefix: str, voice: str, intro_text: str, story_text: str, outro_text: str, label_text: str, out_video: str):
    intro_mp3 = f"{prefix}_intro.mp3"
    story_mp3 = f"{prefix}_story.mp3"
    story_srt = f"{prefix}_story.srt"
    outro_mp3 = f"{prefix}_outro.mp3"

    intro_img = f"{prefix}_intro_card.png"
    outro_img = f"{prefix}_outro_card.png"
    # कहानी के लिए अलग फोटो (poster.jpg हो तो वो, वरना अलग डार्क-क्रिमसन बैकग्राउंड)
    story_img = POSTER_PATH if os.path.exists(POSTER_PATH) else create_story_bg_image(label_text, f"{prefix}_story_bg.png")

    create_card_with_logo("APEX AUDIO", label_text, intro_img)
    create_card_with_logo("APEX AUDIO", "LIKE • SUBSCRIBE • COMMENT", outro_img)

    await generate_tts_with_srt(intro_text, voice, intro_mp3)
    await asyncio.sleep(2)
    await generate_tts_with_srt(story_text, voice, story_mp3, out_srt=story_srt)
    await asyncio.sleep(2)
    await generate_tts_with_srt(outro_text, voice, outro_mp3)

    intro_mp4 = f"{prefix}_intro.mp4"
    story_mp4 = f"{prefix}_story.mp4"
    outro_mp4 = f"{prefix}_outro.mp4"

    make_segment_video(intro_img, intro_mp3, intro_mp4, srt_path=None, add_bgm=False)
    make_segment_video(story_img, story_mp3, story_mp4, srt_path=story_srt, add_bgm=True)
    make_segment_video(outro_img, outro_mp3, outro_mp4, srt_path=None, add_bgm=False)

    concat_videos([intro_mp4, story_mp4, outro_mp4], out_video)

    for tmp in (intro_mp3, story_mp3, story_srt, outro_mp3, intro_img, outro_img, intro_mp4, story_mp4, outro_mp4):
        if os.path.exists(tmp):
            os.remove(tmp)


def upload_to_channel(token_env_name, video_path, title, description, tags, lang="hi", thumbnail_path=None):
    token_str = os.environ.get(token_env_name, "").strip()
    if not token_str:
        raise EnvironmentError(f"GitHub Secrets में {token_env_name} नहीं मिला!")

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
            "categoryId": "24",
            "defaultLanguage": lang,
            "defaultAudioLanguage": lang,
        },
        "status": {
            "privacyStatus": UPLOAD_PRIVACY,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(video_path, chunksize=5 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                print(f"Uploading ({lang})... {int(status.progress() * 100)}%")
        except Exception as e:
            print(f"Upload hiccup ({e}), retrying in 10s...")
            time.sleep(10)

    video_id = response.get("id")
    if video_id and thumbnail_path and os.path.exists(thumbnail_path):
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(thumbnail_path, mimetype="image/png"),
            ).execute()
            print(f"Thumbnail uploaded successfully for {video_id}!")
        except Exception as e:
            print("Thumbnail upload warning:", e)

    return video_id


def main():
    used_topics = load_history()
    base_title, raw_text, story_fname = get_story_source(used_topics)
    input_script = clean_script_for_tts(raw_text)
    if not input_script:
        raise ValueError("कहानी खाली है!")

    selected_lang = os.environ.get("INPUT_LANGUAGE", "both").strip().lower()
    if selected_lang not in ("hi", "en", "both"):
        selected_lang = "both"

    print(f"Running Apex Audio 3-Part Pipeline for: {base_title} (Language: {selected_lang})")
    meta = generate_metadata_and_translation(base_title, input_script)

    # ---------- 1. हिंदी डब वीडियो ----------
    if selected_lang in ("hi", "both"):
        hi_video = "output_hi.mp4"
        hi_thumb = "thumb_hi.png"
        create_card_with_logo("APEX AUDIO", f"{base_title} | HINDI AUDIO STORY", hi_thumb, size=(1280, 720))

        print("1/2: हिंदी वीडियो बन रहा है...")
        asyncio.run(
            build_full_video("hi", HINDI_VOICE, HINDI_INTRO, meta["hindi_script"], HINDI_OUTRO, f"{base_title} | HINDI AUDIO STORY", hi_video)
        )
        clean_hi_title = re.sub(r"\s*\|\s*Apex Audio\s*$", "", meta["hindi_title"], flags=re.IGNORECASE).strip()
        hi_title = f"{clean_hi_title} | Hindi | Apex Audio"
        hi_desc = (
            f"Welcome to Apex Audio! 🎧🔥\n\n"
            f"📖 इस एपिसोड में क्या हुआ:\n{meta['hindi_summary']}\n\n"
            "आगे के एपिसोड सुनने के लिए चैनल को Subscribe करें और कुछ improvement चाहिए तो comment में बताओ!\n\n"
            "#ApexAudio #HindiAudioStory #SystemStory #CultivationStory #ManhuaHindi"
        )
        hi_tags = ["apex audio", "hindi audio story", "system story", "cultivation story", "manhua hindi"]
        hi_id = upload_to_channel(TOKEN_ENV_NAME, hi_video, hi_title, hi_desc, hi_tags, lang="hi", thumbnail_path=hi_thumb)
        print("हिंदी वीडियो अपलोड सफल! Video ID:", hi_id)

    # ---------- 2. इंग्लिश डब वीडियो ----------
    if selected_lang in ("en", "both"):
        en_video = "output_en.mp4"
        en_thumb = "thumb_en.png"
        create_card_with_logo("APEX AUDIO", f"{base_title} | ENGLISH AUDIO STORY", en_thumb, size=(1280, 720))

        print("2/2: इंग्लिश वीडियो बन रहा है...")
        asyncio.run(
            build_full_video("en", ENGLISH_VOICE, ENGLISH_INTRO, meta["english_script"], ENGLISH_OUTRO, f"{base_title} | ENGLISH AUDIO STORY", en_video)
        )
        clean_en_title = re.sub(r"\s*\|\s*Apex Audio\s*$", "", meta["english_title"], flags=re.IGNORECASE).strip()
        en_title = f"{clean_en_title} | English | Apex Audio"
        en_desc = (
            f"Welcome to Apex Audio! 🎧🔥\n\n"
            f"📖 What happens in this episode:\n{meta['english_summary']}\n\n"
            "Subscribe to Apex Audio and tell us in the comments if you want any improvements!\n\n"
            "#ApexAudio #EnglishAudioStory #SystemStory #CultivationStory #Manhua"
        )
        en_tags = ["apex audio", "english audio story", "system story", "cultivation story", "manhua"]
        en_id = upload_to_channel(TOKEN_ENV_NAME, en_video, en_title, en_desc, en_tags, lang="en", thumbnail_path=en_thumb)
        print("इंग्लिश वीडियो अपलोड सफल! Video ID:", en_id)

    if story_fname and story_fname not in used_topics:
        used_topics.append(story_fname)
        save_history(used_topics)


if __name__ == "__main__":
    main()

