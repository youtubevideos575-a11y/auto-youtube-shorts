import os, json, random, asyncio, requests, edge_tts
from PIL import Image, ImageDraw, ImageFont
from moviepy.editor import ImageClip, AudioFileClip
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

quotes = [
    "सफलता एक दिन में नहीं मिलती,\nलेकिन एक दिन ज़रूर मिलती है।\nबस रोज़ थोड़ी मेहनत करते रहो।",
    "जिस दिन तुमने अपनी सोच बड़ी कर ली,\nबड़े-बड़े लोग तुम्हारे बारे में\nसोचना शुरू कर देंगे।",
    "भीड़ हमेशा उस रास्ते पर चलती है\nजो आसान लगता है,\nलेकिन तुम अपना रास्ता खुद बनाओ।",
    "मेहनत इतनी खामोशी से करो\nकि तुम्हारी कामयाबी\nपूरी दुनिया में शोर मचा दे।",
    "हार तब होती है जब मान लिया जाता है,\nजीत तब होती है जब ठान लिया जाता है।"
]

text = random.choice(quotes)

open("bg.jpg", "wb").write(requests.get("https://picsum.photos/1080/1920").content)
img = Image.open("bg.jpg").convert("RGBA")
overlay = Image.new("RGBA", img.size, (0, 0, 0, 140))
img = Image.alpha_composite(img, overlay).convert("RGB")
draw = ImageDraw.Draw(img)
font = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf", 64)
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

body = {
    "snippet": {
        "title": "सुविचार | Motivational Hindi Short #shorts #motivation",
        "description": text.replace("\n", " ") + "\n\n#shorts #hindishorts #motivation #suvichar",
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
