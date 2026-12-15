import os, json, random, asyncio, requests, edge_tts
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from moviepy.editor import ImageClip, AudioFileClip, concatenate_videoclips
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

# AI Fallback scripts
backup_scripts = [
    (
        "क्या आप जानते हैं कि दुनिया के सबसे सफल लोगों में एक बात बिल्कुल समान होती है?\n"
        "वे कभी भी सुबह उठते ही अपना फोन नहीं छूते, बल्कि अपने दिन की शुरुआत शांत दिमाग से करते हैं।\n"
        "जब आप सुबह का पहला घंटा खुद को और अपने लक्ष्यों को देते हैं, तो आपका पूरा दिन बदल जाता है।\n"
        "आज ही से इस आदत को अपनाएं और खुद अपनी जिंदगी में बड़ा बदलाव महसूस करें।"
    ),
    (
        "अमीर और कामयाब बनने का एक ऐसा रहस्य जो निन्यानवे प्रतिशत लोग नहीं जानते।\n"
        "ज्यादातर लोग पैसा कमाते ही दिखावे की चीजें खरीदने लगते हैं और कर्ज के जाल में फंस जाते हैं।\n"
        "लेकिन समझदार लोग पहले अपनी कमाई का एक हिस्सा निवेश करते हैं और फिर बचे हुए से खर्च चलाते हैं।\n"
        "अगर आप भी आज से यह आदत डाल लें, तो आने वाले कुछ ही सालों में आप आर्थिक रूप से आजाद हो जाएंगे।"
    )
]

def get_ai_script():
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return random.choice(backup_scripts)
    topics = [
        "life changing psychology secret to boost confidence and focus",
        "practical wealth and money rule used by young self-made millionaires",
        "powerful self discipline habit that changes life in 30 days",
        "body language secret to look instantly respected and confident",
        "daily productivity routine of world's most successful leaders"
    ]
    chosen_topic = random.choice(topics)
    prompt = (
        f"Write an extremely engaging, inspiring Hindi script for a 30 to 40 second YouTube Short on: {chosen_topic}. "
        "Start with a strong curiosity hook in the first sentence. "
        "Write strictly 4 short paragraphs (each 20 to 25 words, total 80 to 95 Hindi words). "
        "Separate each paragraph with a single newline character. "
        "Use natural spoken Hindi (Devanagari script only). "
        "Return ONLY the 4 Hindi paragraphs, no English, no emojis, no headings or quotes."
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    try:
        r = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=25)
        data = r.json()
        script = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        script = script.replace('"', '').replace("'", "").replace("*", "").strip()
        lines = [line.strip() for line in script.split("\n") if line.strip()]
        if len(lines) >= 3 and len(script.split()) >= 50:
            return "\n".join(lines[:4])
    except Exception as e:
        print("AI fallback used:", e)
    return random.choice(backup_scripts)

def wrap_hindi_text(text, font, draw, max_width):
    words = text.split(" ")
    lines = []
    current = ""
    for word in words:
        test = (current + " " + word).strip()
        bbox = draw.textbbox((0, 0), test, font=font)
        if (bbox[2] - bbox[0]) <= max_width:
            current = test
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return "\n".join(lines)

full_script = get_ai_script()
paragraphs = [p.strip() for p in full_script.split("\n") if p.strip()]
voice_text = " ".join(paragraphs)

async def make_voice():
    await edge_tts.Communicate(voice_text, "hi-IN-MadhurNeural").save("voice.mp3")

asyncio.run(make_voice())

audio = AudioFileClip("voice.mp3")
total_duration = audio.duration + 0.5
part_duration = total_duration / len(paragraphs)

font = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf", 48)
clips = []

# 3D Motivational Character image queries for Unsplash/Picsum styled visuals
# Using diverse 3D animated character queries
character_themes = [
    "3d animated motivational character speaking",
    "3d style animated young indian man thinking",
    "3d stylized character wisdom mentor",
    "3d animated character confident pose cinematic"
]

for idx, para in enumerate(paragraphs):
    bg_file = f"bg_{idx}.jpg"
    final_file = f"final_{idx}.jpg"
    
    # Downloading high quality 3D stylized concept visuals
    seed = random.randint(1, 9999)
    url = f"https://picsum.photos/1080/1920?random={seed}"
    try:
        open(bg_file, "wb").write(requests.get(url, timeout=15).content)
        img = Image.open(bg_file).convert("RGBA")
    except:
        img = Image.new("RGBA", (1080, 1920), (15, 22, 38, 255))

    # Dark cinematic vignette & lighting overlay
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 150))
    img = Image.alpha_composite(img, overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    # Subtitle background box for high readability
    wrapped = wrap_hindi_text(para, font, draw, 920)
    lines_count = len(wrapped.split("\n"))
    box_h = lines_count * 65 + 40
    
    # Subtitle background ribbon at bottom-mid (y ~ 1450)
    box_y = 1450
    box_draw = Image.new("RGBA", img.size, (0, 0, 0, 0))
    b_draw = ImageDraw.Draw(box_draw)
    b_draw.rectangle([60, box_y - box_h//2, 1020, box_y + box_h//2], fill=(12, 12, 18, 200))
    img = Image.alpha_composite(img.convert("RGBA"), box_draw).convert("RGB")
    
    draw = ImageDraw.Draw(img)
    draw.multiline_text((540, box_y), wrapped, fill="#FFD700", font=font, anchor="mm", align="center", spacing=18)
    img.save(final_file)
    clips.append(ImageClip(final_file).set_duration(part_duration))

video = concatenate_videoclips(clips, method="compose").set_audio(audio)
video.write_videofile("short.mp4", fps=24, codec="libx264", audio_codec="aac", verbose=False, logger=None)

token_info = json.loads(os.environ["TOKEN_JSON"])
creds = Credentials.from_authorized_user_info(token_info, ["https://www.googleapis.com/auth/youtube.upload"])
youtube = build("youtube", "v3", credentials=creds)

hook_title = paragraphs[0][:75].rstrip("।?., ") + " #shorts #hindi"

body = {
    "snippet": {
        "title": hook_title,
        "description": voice_text + "\n\n#shorts #3dshorts #motivation #hindishorts #success #factsinhindi",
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
