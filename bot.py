import os, json, random, asyncio, requests, edge_tts
from PIL import Image, ImageDraw, ImageFont
from moviepy.editor import ImageClip, AudioFileClip
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

backup_quotes = [
    "सफलता एक दिन में नहीं मिलती,\nलेकिन एक दिन ज़रूर मिलती है।\nबस रोज़ थोड़ी मेहनत करते रहो।",
    "मेहनत इतनी खामोशी से करो\nकि तुम्हारी कामयाबी\nपूरी दुनिया में शोर मचा दे।",
    "हार तब होती है जब मान लिया जाता है,\nजीत तब होती है जब ठान लिया जाता है।"
]

def get_ai_quote():
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return random.choice(backup_quotes)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    prompt = (
        "Write one powerful, original, heart-touching Hindi motivational quote (Suvichar) for YouTube Shorts. "
        "Keep it strictly 3 short lines (total 18 to 25 words). "
        "Put a newline character between each of the 3 lines. "
        "Return ONLY the Hindi quote text, no English, no emojis, no quotes or extra explanation."
    )
    try:
        r = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=25)
        data = r.json()
        q = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        q = q.replace('"', '').replace("'", "").strip()
        if len(q) > 15:
            return q
    except Exception as e:
        print("AI fallback used:", e)
    return random.choice(backup_quotes)

text = get_ai_quote()

open("bg.jpg", "wb").write(requests.get("https://picsum.photos/1080/1920").content)
img = Image.open("bg.jpg").convert("RGBA")
overlay = Image.new("RGBA", img.size, (0, 0, 0, 145))
img = Image.alpha_composite(img, overlay).convert("RGB")
draw = ImageDraw.Draw(img)
font = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf", 62)
draw.multiline_text((540, 960), text, fill="white", font=font, anchor="mm", align="center", spacing=25)
img.save("final_bg.jpg")

async def make_voice():
    await edge_tts.Communicate(text.replace("\n", " "), "hi-IN-MadhurNeural").save("voice.mp3")

asyncio.run(make_voice())

audio = AudioFileClip("voice.mp3")
clip = ImageClip("final_bg.jpg").set_duration(audio.duration + 0.5).set_audio(audio)
clip.write_videofile("short.mp4", fps=24, codec="libx264", audio_codec="aac", verbose=False, logger=None)

token_info = json.loads(os.environ["TOKEN_JSON"])
creds = Credentials.from_authorized_user_info(token_info, ["https://www.googleapis.com/auth/youtube.upload"])
youtube = build("youtube", "v3", credentials=creds)

titles = [
    "आज का सुविचार | Motivational Hindi Short #shorts #motivation",
    "ज़िंदगी बदल देने वाली बात | Hindi Motivation #shorts #suvichar",
    "सफलता का मंत्र | Inspirational Quote in Hindi #shorts #quotes",
    "मेहनत और कामयाबी | Motivational Status #shorts #hindishorts"
]

body = {
    "snippet": {
        "title": random.choice(titles),
        "description": text.replace("\n", " ") + "\n\n#shorts #hindishorts #motivation #suvichar #inspirationalquotes",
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
