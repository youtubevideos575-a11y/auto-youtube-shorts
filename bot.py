import os, json, random, asyncio, requests, edge_tts
from PIL import Image, ImageDraw, ImageFont
from moviepy.editor import ImageClip, AudioFileClip
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

backup_quotes = [
    "सफलता एक दिन में नहीं मिलती,\nलेकिन एक दिन ज़रूर मिलती है,\nबस रोज़ थोड़ी मेहनत करते रहो।",
    "मेहनत इतनी खामोशी से करो,\nकि तुम्हारी कामयाबी,\nपूरी दुनिया में शोर मचा दे।",
    "हार तब होती है जब मान लिया जाता है,\nजीत तब होती है,\nजब ठान लिया जाता है।",
    "समय और समझ दोनों एक साथ,\nसिर्फ़ किस्मत वालों को मिलते हैं,\nइसलिए हर पल की कद्र करो।",
    "जो अपने कदमों की काबिलियत पर विश्वास रखते हैं,\nवही अक्सर मंज़िल तक,\nपहुँचने में सफल होते हैं।",
    "भीड़ हमेशा उस रास्ते पर चलती है,\nजो रास्ता आसान लगता है,\nलेकिन अपना रास्ता खुद चुनो।",
    "सपने वो नहीं जो हम नींद में देखते हैं,\nसपने वो हैं,\nजो हमें सोने नहीं देते।",
    "मुश्किलें केवल बेहतरीन लोगों के हिस्से में आती हैं,\nक्योंकि वही लोग उसे,\nबेहतरीन तरीके से अंजाम दे सकते हैं।",
    "खुद को इतना कमजोर मत होने दो,\nकि तुम्हें किसी के एहसान की,\nज़रूरत पड़ जाए।",
    "बदल जाओ वक्त के साथ या फिर वक्त बदलना सीखो,\nमजबूरियों को मत कोसो,\nहर हाल में चलना सीखो।"
]

def get_ai_quote():
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("API Key missing, using backup")
        return random.choice(backup_quotes)
    
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
    seed = random.randint(1000, 99999)
    prompt = (
        f"Write one completely new, unique, powerful Hindi motivational quote (Suvichar) for YouTube Shorts (Seed: {seed}). "
        "Keep it strictly 3 short lines (total 18 to 25 words). "
        "Put a newline character between each of the 3 lines. "
        "Return ONLY the Hindi quote text, no English, no emojis, no quotes or extra explanation."
    )
    try:
        r = requests.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=25)
        data = r.json()
        if "candidates" in data:
            q = data["candidates"][0]["content"]["parts"][0]["text"].strip()
            q = q.replace('"', '').replace("'", "").strip()
            if len(q) > 15:
                print("AI quote generated successfully!")
                return q
        else:
            print("API Error:", data)
    except Exception as e:
        print("AI fallback used:", e)
    return random.choice(backup_quotes)

text = get_ai_quote()

# Har baar alag background photo ke liye random parameter
bg_url = f"https://picsum.photos/1080/1920?random={random.randint(1, 100000)}"
open("bg.jpg", "wb").write(requests.get(bg_url).content)
img = Image.open("bg.jpg").convert("RGBA")
overlay = Image.new("RGBA", img.size, (0, 0, 0, 145))
img = Image.alpha_composite(img, overlay).convert("RGB")
draw = ImageDraw.Draw(img)
font = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf", 62)
draw.multiline_text((540, 960), text, fill="white", font=font, anchor="mm", align="center", spacing=25)
img.save("final_bg.jpg")

async def make_voice():
    await edge_tts.communicate(text.replace("\n", " "), "hi-IN-MadhurNeural").save("voice.mp3")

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
