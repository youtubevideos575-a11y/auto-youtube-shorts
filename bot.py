
import os, json, random, asyncio, requests, edge_tts
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from moviepy.editor import (
    VideoFileClip, ImageClip, AudioFileClip,
    CompositeVideoClip, CompositeAudioClip, concatenate_videoclips
)
from moviepy.audio.fx.all import audio_loop, volumex
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

backup_scripts = [
    (
        "क्या आप जानते हैं कि दुनिया के सबसे सफल लोगों में एक आदत बिल्कुल समान होती है?\n"
        "वे कभी भी सुबह उठते ही अपना मोबाइल फोन नहीं छूते, बल्कि अपने दिन के सबसे जरूरी लक्ष्य तय करते हैं।\n"
        "जब आप सुबह का पहला घंटा बिना किसी भटकाव के खुद को देते हैं, तो आपकी काम करने की ताकत दोगुनी हो जाती है।\n"
        "आज से ही इस छोटे से नियम को अपनाएं और खुद अपनी जिंदगी में बड़ा बदलाव देखें।"
    ),
    (
        "अमीर और कामयाब बनने का एक ऐसा नियम जो निन्यानवे प्रतिशत लोग नजरअंदाज कर देते हैं।\n"
        "ज्यादातर लोग पैसा आते ही सबसे पहले दिखावे की चीजें खरीदते हैं और जो बचता है उसे बचाते हैं।\n"
        "लेकिन समझदार लोग अपनी कमाई का कम से कम बीस प्रतिशत हिस्सा पहले निवेश करते हैं और फिर खर्च चलाते हैं।\n"
        "अगर आप भी आज से यह आदत डाल लें, तो आने वाले कुछ ही सालों में आपकी जिंदगी पूरी तरह बदल जाएगी।"
    )
]

def get_ai_script():
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("GEMINI_API_KEY missing in environment")
        return random.choice(backup_scripts)
    topics = [
        "psychology secret about human confidence and respect",
        "practical money and wealth habit used by self-made people",
        "powerful self-discipline rule that changes life in 30 days",
        "focus and productivity secret of successful leaders",
        "mindset shift to overcome overthinking and fear",
        "why silent people are more powerful and respected in society"
    ]
    chosen_topic = random.choice(topics)
    prompt = (
        f"Write an engaging, hook-driven Hindi script for a 30 to 40 second YouTube Short on: {chosen_topic}. "
        "Start with a strong curiosity hook in the first sentence. "
        "Write strictly 4 short paragraphs (each 18 to 24 words, total 75 to 90 Hindi words). "
        "Separate each paragraph with a single newline character. "
        "Use natural conversational Hindi (Devanagari script only) with proper commas and full stops. "
        "Return ONLY the 4 Hindi paragraphs, no English, no emojis, no headings or quotes."
    )
    models = ["gemini-2.5-flash", "gemini-2.0-flash"]
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        try:
            r = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=25)
            data = r.json()
            if "candidates" not in data:
                print(f"{model} error:", data)
                continue
            script = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            script = script.replace('"', '').replace("'", "").replace("*", "").strip()
            lines = [line.strip() for line in script.split("\n") if line.strip()]
            if len(lines) >= 3 and len(script.split()) >= 45:
                return "\n".join(lines[:4])
        except Exception as e:
            print(f"{model} exception:", e)
    return random.choice(backup_scripts)

def download_pixabay_clips(api_key, count=4):
    queries = ["success motivation", "city night lights", "nature mountains sunrise", "person working laptop", "running fitness", "luxury lifestyle"]
    random.shuffle(queries)
    downloaded = []
    if not api_key:
        return downloaded
    for q in queries:
        if len(downloaded) >= count:
            break
        try:
            url = f"https://pixabay.com/api/videos/?key={api_key}&q={requests.utils.quote(q)}&per_page=10&safesearch=true"
            res = requests.get(url, timeout=20).json()
            hits = res.get("hits", [])
            random.shuffle(hits)
            for hit in hits:
                videos = hit.get("videos", {})
                vid_info = videos.get("medium") or videos.get("small")
                if vid_info and vid_info.get("url"):
                    fname = f"clip_{len(downloaded)}.mp4"
                    with open(fname, "wb") as f:
                        f.write(requests.get(vid_info["url"], timeout=30).content)
                    downloaded.append(fname)
                    break
        except Exception as e:
            print("Pixabay video error:", e)
    return downloaded

def format_vertical_clip(clip_path, target_duration):
    vc = VideoFileClip(clip_path).without_audio()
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

def make_subtitle_frame(phrase, font, highlight=True):
    img = Image.new("RGBA", (1080, 340), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    bbox = draw.textbbox((0, 0), phrase, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad_x, pad_y = 48, 30
    x1 = max(30, 540 - tw // 2 - pad_x)
    x2 = min(1050, 540 + tw // 2 + pad_x)
    y1 = max(20, 170 - th // 2 - pad_y)
    y2 = min(320, 170 + th // 2 + pad_y)
    draw.rounded_rectangle([x1, y1, x2, y2], radius=26, fill=(10, 10, 16, 220))
    text_color = "#FFD700" if highlight else "#FFFFFF"
    draw.text((540, 170), phrase, fill=text_color, font=font, anchor="mm")
    return np.array(img)

def get_bg_music():
    music_urls = [
        "https://cdn.pixabay.com/download/audio/2022/05/27/audio_1808fbf07a.mp3",
        "https://cdn.pixabay.com/download/audio/2022/03/15/audio_8cb749d484.mp3",
        "https://cdn.pixabay.com/download/audio/2021/11/25/audio_91b32e02f9.mp3"
    ]
    random.shuffle(music_urls)
    for m_url in music_urls:
        try:
            r = requests.get(m_url, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code == 200 and len(r.content) > 50000:
                open("bg_music.mp3", "wb").write(r.content)
                return "bg_music.mp3"
        except Exception as e:
            print("Music fetch retry:", e)
    return None

full_script = get_ai_script()
paragraphs = [p.strip() for p in full_script.split("\n") if p.strip()]
voice_text = " ".join(paragraphs)

# Natural female Hindi voice at normal pitch & speed (sounds much more human)
async def make_voice():
    await edge_tts.Communicate(
        voice_text,
        "hi-IN-SwaraNeural",
        rate="+0%",
        pitch="+0Hz"
    ).save("voice.mp3")

asyncio.run(make_voice())

voice_audio = AudioFileClip("voice.mp3")
total_duration = voice_audio.duration + 0.4
part_duration = total_duration / len(paragraphs)

pixabay_key = os.environ.get("PIXABAY_API_KEY", "").strip()
raw_clips = download_pixabay_clips(pixabay_key, count=len(paragraphs))

bg_clips = []
for idx in range(len(paragraphs)):
    if idx < len(raw_clips):
        try:
            bg_clips.append(format_vertical_clip(raw_clips[idx], part_duration))
            continue
        except Exception as e:
            print("Clip format fallback:", e)
    bg_file = f"fallback_{idx}.jpg"
    try:
        open(bg_file, "wb").write(requests.get(f"https://picsum.photos/1080/1920?random={random.randint(1,9999)}", timeout=15).content)
        img = Image.open(bg_file).convert("RGBA")
    except Exception:
        img = Image.new("RGBA", (1080, 1920), (15, 22, 38, 255))
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 140))
    img = Image.alpha_composite(img, overlay).convert("RGB")
    img.save(bg_file)
    bg_clips.append(ImageClip(bg_file).set_duration(part_duration))

base_video = concatenate_videoclips(bg_clips, method="compose")

words = voice_text.split()
chunks = [" ".join(words[i:i+3]) for i in range(0, len(words), 3)]
chunk_dur = total_duration / max(1, len(chunks))
font = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf", 70)

sub_clips = []
for i, chunk in enumerate(chunks):
    frame = make_subtitle_frame(chunk, font, highlight=(i % 2 == 0))
    sc = (
        ImageClip(frame, ismask=False)
        .set_start(i * chunk_dur)
        .set_duration(chunk_dur)
        .set_position(("center", 1220))
    )
    sub_clips.append(sc)

final_audio = voice_audio
music_path = get_bg_music()
if music_path:
    try:
        bgm = AudioFileClip(music_path)
        bgm = audio_loop(bgm, duration=total_duration).fx(volumex, 0.14)
        final_audio = CompositeAudioClip([voice_audio, bgm])
    except Exception as e:
        print("Music mix skipped:", e)

final_video = CompositeVideoClip([base_video] + sub_clips).set_audio(final_audio)
final_video.write_videofile("short.mp4", fps=24, codec="libx264", audio_codec="aac", verbose=False, logger=None)

token_info = json.loads(os.environ["TOKEN_JSON"])
creds = Credentials.from_authorized_user_info(token_info, ["https://www.googleapis.com/auth/youtube.upload"])
youtube = build("youtube", "v3", credentials=creds)

hook_title = paragraphs[0][:75].rstrip("।?., ") + " #shorts #hindi"

body = {
    "snippet": {
        "title": hook_title,
        "description": voice_text + "\n\n#shorts #hindishorts #motivation #psychologyfacts #success #hindifacts",
        "categoryId": "22"
    },
    "status": {"privacyStatus": "public"}
}

res = youtube.videos().insert(
    part="snippet,status",
    body=body,
    media_body=MediaFileUpload("short.mp4", chunksize=-1, resumable=True)
).execute()

print("Uploaded! Link: https://youtu.be/" + res["id"])
