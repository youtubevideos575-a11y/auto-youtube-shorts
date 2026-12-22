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
POSTER_PATH = "poster.jpg"
USED_TOPICS_FILE = "used_topics.json"

HINDI_VOICE = "hi-IN-MadhurNeural"
ENGLISH_VOICE = "en-US-ChristopherNeural"

UPLOAD_PRIVACY = "private"          # टेस्ट के बाद "public" कर दें
TOKEN_ENV_NAME = "TOKEN_JSON"       # Apex Audio चैनल का टोकन

PAUSE_SECONDS = 1.0                 # Intro, Story और Outro के बीच का pause

# ---------- भाषा के अनुसार अलग Intro और Outro ----------
HINDI_INTRO = (
    "नमस्कार दोस्तों, Apex Audio में आपका स्वागत है। ... "
    "यह कहानी हमारे पर्सनल AI की मदद से बनाई गई एक ओरिजिनल स्टोरी है, इसलिए कृपया इसे कॉपी या री-अपलोड न करें। ... "
    "अगर कहानी पसंद आए तो लाइक और सब्सक्राइब करें, और कुछ बदलाव या नया आइडिया चाहिए तो कमेंट में ज़रूर बताएँ। ... "
    "चलिए, कहानी शुरू करते हैं!"
)

HINDI_OUTRO = (
    "तो दोस्तों, आज का यह एपिसोड यहीं समाप्त होता है। ... "
    "आगे क्या होगा, यह जानने के लिए Apex Audio को सब्सक्राइब करके बेल आइकन दबा दें। ... "
    "वीडियो को लाइक करें और कमेंट में अपनी राय लिखें कि अगला पार्ट आपको कैसा चाहिए। ... "
    "मिलते हैं अगले एपिसोड में!"
)

ENGLISH_INTRO = (
    "Welcome to Apex Audio. ... "
    "This is an original story created with our personal AI, so please do not copy or re-upload it. ... "
    "If you enjoy it, hit like and subscribe, and let us know in the comments if you would like any changes or new ideas. ... "
    "Now, let's begin the story!"
)

ENGLISH_OUTRO = (
    "That wraps up this episode on Apex Audio. ... "
    "Subscribe and turn on the bell icon so you do not miss what happens next. ... "
    "Like this video and share your thoughts in the comments on how you want the next part to unfold. ... "
    "See you in the next episode!"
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
        print("GEMINI_API_KEY missing! Skipping AI metadata/translation.")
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


def generate_metadata_and_translation(base_title: str, hindi_script: str):
    prompt = (
        "You are an expert bilingual YouTube script editor for 'Apex Audio' (Manhua/System/Cultivation audio stories).\n"
        f"Base Episode Label: {base_title}\n"
        "Read the Hindi audio story script below and return ONLY valid JSON with these 5 exact keys:\n"
        '- "hindi_title": catchy YouTube title in Hindi (Devanagari) matching what happens in this story, max 60 chars, DO NOT include Apex Audio or Hindi\n'
        '- "hindi_summary": 2-4 crisp Hindi lines summarizing what happens in this episode (no spoilers of the very last twist)\n'
        '- "english_title": catchy YouTube title in English matching what happens in this story, max 60 chars, DO NOT include Apex Audio or English\n'
        '- "english_summary": 2-4 crisp English lines summarizing what happens in this episode\n'
        '- "english_script": FULL faithful English translation of the entire Hindi story script below, natural dramatic voiceover style, no [SFX], no character labels, ready for TTS.\n\n'
        f"HINDI STORY SCRIPT:\n{hindi_script}"
    )

    data = call_gemini_json(prompt)
    if data and data.get("english_script"):
        return {
            "hindi_title": data.get("hindi_title", f"{base_title} | हिंदी ऑडियो स्टोरी").strip(),
            "hindi_summary": data.get("hindi_summary", f"{base_title} — इस एपिसोड में आगे की कहानी सुनें।"),
            "english_title": data.get("english_title", f"{base_title} | English Audio Story").strip(),
            "english_summary": data.get("english_summary", f"{base_title} — Listen to the next chapter in this epic series."),
            "english_script": clean_script_for_tts(data["english_script"]),
        }

    return {
        "hindi_title": f"{base_title} | हिंदी ऑडियो स्टोरी",
        "hindi_summary": f"{base_title} — दमदार हिंदी ऑडियो स्टोरी। आगे क्या होता है, पूरा सुनें।",
        "english_title": f"{base_title} | English Audio Story",
        "english_summary": f"{base_title} — Listen to the full audio story.",
        "english_script": "",
    }


async def generate_tts(text: str, voice: str, out_path: str):
    communicate = edge_tts.Communicate(text, voice, rate="-6%", pitch="-3Hz")
    await communicate.save(out_path)


def make_silence_mp3(duration: float, out_path: str):
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", "anullsrc=r=24000:cl=mono",
        "-t", str(duration),
        "-c:a", "libmp3lame",
        "-b:a", "192k",
        out_path,
    ]
    subprocess.run(cmd, check=True)


def concat_audio_parts(parts: list, out_path: str):
    list_file = f"{out_path}.txt"
    with open(list_file, "w", encoding="utf-8") as f:
        for p in parts:
            abs_p = os.path.abspath(p).replace("'", "'\\''")
            f.write(f"file '{abs_p}'\n")
    try:
        cmd = [
            "ffmpeg", "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", list_file,
            "-c:a", "libmp3lame",
            "-b:a", "192k",
            out_path,
        ]
        subprocess.run(cmd, check=True)
    finally:
        if os.path.exists(list_file):
            os.remove(list_file)


async def build_3part_audio(prefix: str, voice: str, intro_text: str, story_text: str, outro_text: str, out_audio: str):
    intro_mp3 = f"{prefix}_intro.mp3"
    story_mp3 = f"{prefix}_story.mp3"
    outro_mp3 = f"{prefix}_outro.mp3"
    pause_mp3 = f"{prefix}_pause.mp3"

    await asyncio.gather(
        generate_tts(intro_text, voice, intro_mp3),
        generate_tts(story_text, voice, story_mp3),
        generate_tts(outro_text, voice, outro_mp3),
    )
    make_silence_mp3(PAUSE_SECONDS, pause_mp3)

    concat_audio_parts([intro_mp3, pause_mp3, story_mp3, pause_mp3, outro_mp3], out_audio)

    for tmp in (intro_mp3, story_mp3, outro_mp3, pause_mp3):
        if os.path.exists(tmp):
            os.remove(tmp)


def create_fallback_poster(title_text: str, out_path: str = "auto_poster.png"):
    try:
        from PIL import Image, ImageDraw, ImageFont
        w, h = 1920, 1080
        img = Image.new("RGB", (w, h), (11, 18, 32))
        draw = ImageDraw.Draw(img)

        for y in range(h):
            r = int(11 + (y / h) * 18)
            g = int(18 + (y / h) * 12)
            b = int(32 + (y / h) * 35)
            draw.line([(0, y), (w, y)], fill=(r, g, b))

        draw.rectangle([(60, 60), (w - 60, h - 60)], outline=(56, 189, 248), width=4)

        try:
            font_brand = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 72)
            font_sub = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 40)
        except Exception:
            font_brand = ImageFont.load_default()
            font_sub = ImageFont.load_default()

        draw.text((w // 2, h // 2 - 60), "APEX AUDIO", fill=(56, 189, 248), font=font_brand, anchor="mm")
        draw.text((w // 2, h // 2 + 40), title_text[:60], fill=(241, 245, 249), font=font_sub, anchor="mm")
        img.save(out_path)
        return out_path
    except Exception as e:
        print("Fallback poster warning:", e)
        return ""


def build_video(poster_path: str, audio_path: str, video_path: str, label_text: str = "AUDIO STORY"):
    use_poster = poster_path if os.path.exists(poster_path) else create_fallback_poster(label_text)

    if use_poster and os.path.exists(use_poster):
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1",
            "-i", use_poster,
            "-i", audio_path,
            "-vf", "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=#0b1220",
            "-c:v", "libx264",
            "-tune", "stillimage",
            "-c:a", "aac",
            "-b:a", "192k",
            "-pix_fmt", "yuv420p",
            "-shortest",
            "-movflags", "+faststart",
            video_path,
        ]
    else:
        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi",
            "-i", "color=c=#0b1220:s=1920x1080:r=24",
            "-i", audio_path,
            "-c:v", "libx264",
            "-tune", "stillimage",
            "-c:a", "aac",
            "-b:a", "192k",
            "-pix_fmt", "yuv420p",
            "-shortest",
            "-movflags", "+faststart",
            video_path,
        ]
    subprocess.run(cmd, check=True)


def upload_to_channel(token_env_name, video_path, title, description, tags, lang="hi"):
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
    return response.get("id")


def main():
    used_topics = load_history()
    base_title, raw_text, story_fname = get_story_source(used_topics)
    hindi_script = clean_script_for_tts(raw_text)
    if not hindi_script:
        raise ValueError("कहानी खाली है!")

    selected_lang = os.environ.get("INPUT_LANGUAGE", "both").strip().lower()
    if selected_lang not in ("hi", "en", "both"):
        selected_lang = "both"

    print(f"Running Apex Audio 3-Part Pipeline for: {base_title} (Language: {selected_lang})")
    meta = generate_metadata_and_translation(base_title, hindi_script)

    # ---------- 1. हिंदी डब वीडियो ----------
    if selected_lang in ("hi", "both"):
        hi_audio = "output_hi.mp3"
        hi_video = "output_hi.mp4"
        print("1/4: हिंदी 3-part ऑडियो (Intro + Story + Outro) बन रहा है...")
        asyncio.run(build_3part_audio("hi", HINDI_VOICE, HINDI_INTRO, hindi_script, HINDI_OUTRO, hi_audio))
        print("2/4: हिंदी वीडियो (ffmpeg) बन रहा है...")
        build_video(POSTER_PATH, hi_audio, hi_video, label_text=f"{base_title} | HINDI AUDIO STORY")

        clean_hi_title = re.sub(r"\s*\|\s*Apex Audio\s*$", "", meta["hindi_title"], flags=re.IGNORECASE).strip()
        hi_title = f"{clean_hi_title} | Hindi | Apex Audio"
        hi_desc = (
            f"Welcome to Apex Audio! 🎧🔥\n\n"
            f"📖 इस एपिसोड में क्या हुआ:\n{meta['hindi_summary']}\n\n"
            "⚠️ Note: यह एक ओरिजिनल पर्सनल AI-असिस्टेड ऑडियो स्टोरी है। कृपया इसे कॉपी या री-अपलोड न करें।\n"
            "आगे के एपिसोड सुनने के लिए चैनल को Subscribe करें और कमेंट में बताएँ आपको कहानी में कोई बदलाव या नया आइडिया चाहिए!\n\n"
            "#ApexAudio #HindiAudioStory #SystemStory #CultivationStory #ManhuaHindi"
        )
        hi_tags = ["apex audio", "hindi audio story", "system story", "cultivation story", "manhua hindi"]
        hi_id = upload_to_channel(TOKEN_ENV_NAME, hi_video, hi_title, hi_desc, hi_tags, lang="hi")
        print("हिंदी वीडियो अपलोड सफल! Video ID:", hi_id)
    else:
        print("Language 'en' selected, skipped Hindi upload.")

    # ---------- 2. इंग्लिश डब वीडियो ----------
    if selected_lang in ("en", "both"):
        if meta["english_script"]:
            en_audio = "output_en.mp3"
            en_video = "output_en.mp4"
            print("3/4: इंग्लिश 3-part ऑडियो (Intro + Story + Outro) बन रहा है...")
            asyncio.run(
                build_3part_audio("en", ENGLISH_VOICE, ENGLISH_INTRO, meta["english_script"], ENGLISH_OUTRO, en_audio)
            )
            print("4/4: इंग्लिश वीडियो (ffmpeg) बन रहा है...")
            build_video(POSTER_PATH, en_audio, en_video, label_text=f"{base_title} | ENGLISH AUDIO STORY")

            clean_en_title = re.sub(r"\s*\|\s*Apex Audio\s*$", "", meta["english_title"], flags=re.IGNORECASE).strip()
            en_title = f"{clean_en_title} | English | Apex Audio"
            en_desc = (
                f"Welcome to Apex Audio! 🎧🔥\n\n"
                f"📖 What happens in this episode:\n{meta['english_summary']}\n\n"
                "⚠️ Note: This is an original story created with our personal AI. Please do not copy or re-upload.\n"
                "Subscribe to Apex Audio and comment below if you'd like any changes or new ideas for future episodes!\n\n"
                "#ApexAudio #EnglishAudioStory #SystemStory #CultivationStory #Manhua"
            )
            en_tags = ["apex audio", "english audio story", "system story", "cultivation story", "manhua"]
            en_id = upload_to_channel(TOKEN_ENV_NAME, en_video, en_title, en_desc, en_tags, lang="en")
            print("इंग्लिश वीडियो अपलोड सफल! Video ID:", en_id)
        else:
            print("English script unavailable, skipped English upload.")
    else:
        print("Language 'hi' selected, skipped English upload.")

    if story_fname and story_fname not in used_topics:
        used_topics.append(story_fname)
        save_history(used_topics)


if __name__ == "__main__":
    main()

