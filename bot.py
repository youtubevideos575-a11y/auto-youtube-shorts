import asyncio
import glob
import json
import os
import re
import subprocess
import time
from datetime import datetime
import edge_tts
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# ---------- Apex Audio सेटिंग्स ----------
STORIES_DIR = "stories"
POSTER_PATH = "poster.jpg"          # अगर आप पोस्टर अपलोड करें तो यही नाम रखें
USED_TOPICS_FILE = "used_topics.json"
OUTPUT_AUDIO = "output_audio.mp3"
OUTPUT_VIDEO = "output_video.mp4"
VOICE = "hi-IN-MadhurNeural"        # हिंदी भारी पुरुष आवाज़ (महिला के लिए: hi-IN-SwaraNeural)
UPLOAD_PRIVACY = "private"          # टेस्ट के लिए private, लाइव के लिए "public" कर दें
TOKEN_ENV_NAME = "TOKEN_JSON"       # यही सीक्रेट आपके Apex Audio चैनल से जुड़ा है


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


def get_next_story(used_list):
    """stories/ फ़ोल्डर से वह सबसे नई .txt फ़ाइल चुनता है जो अभी अपलोड नहीं हुई है।"""
    if not os.path.isdir(STORIES_DIR):
        raise FileNotFoundError(f"'{STORIES_DIR}' फ़ोल्डर नहीं मिला! पहले stories/ep01_part1.txt बनाएँ।")

    files = sorted(glob.glob(os.path.join(STORIES_DIR, "*.txt")), key=os.path.getmtime)
    if not files:
        raise FileNotFoundError(f"'{STORIES_DIR}' फ़ोल्डर में कोई .txt कहानी नहीं मिली!")

    done = set(used_list)
    for fpath in reversed(files):
        fname = os.path.basename(fpath)
        if fname not in done:
            return fpath
    return files[-1]


def clean_script_for_tts(raw_text: str) -> str:
    """स्क्रिप्ट से [SFX: ...] और (निर्देश) हटाकर सिर्फ़ बोलने लायक टेक्स्ट रखता है।"""
    text = re.sub(r"\[SFX:.*?\]", "", raw_text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"\(.*?\)", "", text, flags=re.DOTALL)
    text = re.sub(r"[#*`_>]+", "", text)
    text = re.sub(r"^(Narrator|Kaelen|Lyra|System)\s*:\s*", "", text, flags=re.MULTILINE | re.IGNORECASE)
    text = re.sub(r"\n{2,}", "\n", text).strip()
    return text


async def generate_tts(text: str, out_path: str):
    communicate = edge_tts.Communicate(text, VOICE, rate="+0%", pitch="-2Hz")
    await communicate.save(out_path)


def build_video(poster_path: str, audio_path: str, video_path: str):
    """अगर poster.jpg है तो उसके साथ, वरना डार्क बैकग्राउंड के साथ 16:9 वीडियो बनाता है।"""
    if os.path.exists(poster_path):
        cmd = [
            "ffmpeg", "-y",
            "-loop", "1",
            "-i", poster_path,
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


def upload_to_channel(token_env_name, video_path, title, description, tags):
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
            "categoryId": "24",  # Entertainment
            "defaultLanguage": "hi",
            "defaultAudioLanguage": "hi",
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
                print(f"Uploading... {int(status.progress() * 100)}%")
        except Exception as e:
            print(f"Upload hiccup ({e}), retrying in 10s...")
            time.sleep(10)
    return response.get("id")


def main():
    used_topics = load_history()
    story_file = get_next_story(used_topics)
    story_name = os.path.basename(story_file)
    print(f"Running Apex Audio for story: {story_file}")

    with open(story_file, "r", encoding="utf-8") as f:
        raw_text = f.read()

    clean_text = clean_script_for_tts(raw_text)
    if not clean_text:
        raise ValueError("कहानी फ़ाइल खाली है!")

    print("1/3: हिंदी ऑडियो (edge-tts) बन रहा है...")
    asyncio.run(generate_tts(clean_text, OUTPUT_AUDIO))

    print("2/3: पोस्टर और ऑडियो मिलाकर वीडियो (ffmpeg) बन रहा है...")
    build_video(POSTER_PATH, OUTPUT_AUDIO, OUTPUT_VIDEO)

    base_title = os.path.splitext(story_name)[0].replace("_", " ").title()
    yt_title = f"{base_title} | Hindi Audio Story | Apex Audio"
    yt_desc = (
        f"Welcome to Apex Audio!\n\n"
        f"{base_title} — दमदार हिंदी ऑडियो स्टोरी।\n\n"
        "आगे के एपिसोड सुनने के लिए चैनल को Subscribe करें और कमेंट में बताएँ आपको कहानी कैसी लगी!\n\n"
        "#ApexAudio #HindiAudioStory #SystemStory #CultivationStory #ManhuaHindi"
    )
    yt_tags = ["apex audio", "hindi audio story", "system story", "cultivation story", "manhua hindi"]

    print("3/3: Apex Audio चैनल पर अपलोड हो रहा है...")
    video_id = upload_to_channel(TOKEN_ENV_NAME, OUTPUT_VIDEO, yt_title, yt_desc, yt_tags)
    print("अपलोड सफल! Video ID:", video_id)

    if story_name not in used_topics:
        used_topics.append(story_name)
        save_history(used_topics)


if __name__ == "__main__":
    main()

