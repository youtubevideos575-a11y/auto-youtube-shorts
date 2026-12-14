import asyncio
import json
import math
import os
import random
import subprocess
import urllib.parse
import edge_tts
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from moviepy.editor import AudioFileClip, VideoClip
import numpy as np
from PIL import Image, ImageDraw

# ==========================================
# आपकी पक्की सेटिंग्स
# ==========================================
AMAZON_TAG = "moneymindhind-21"
VOICE_NAME = "hi-IN-MadhurNeural"

TOPICS_LIST = [
    {
        "title": "अमीर बनने का सबसे बड़ा नियम जो 99% लोग नहीं जानते",
        "character_type": "businessman",
        "hook": (
            "देखो यार, अगर हर महीने की आखिरी तारीख आते-आते तुम्हारी जेब भी खाली"
            " हो जाती है, तो यह एक बात ध्यान से सुन लो!"
        ),
        "script": (
            "अमीर लोग कभी भी पहले खर्चा करके बचा हुआ पैसा नहीं बचाते, बल्कि"
            " वो कमाई आते ही सबसे पहले बीस प्रतिशत हिस्सा अलग निवेश करते हैं"
            " और बाकी पैसों में अपना महीना चलाते हैं।"
        ),
        "product_name": "Rich Dad Poor Dad Hindi Book",
        "product_keyword": "Rich Dad Poor Dad Hindi",
        "product_asin": "",
    },
    {
        "title": "दिमाग तेज़ करने और आलस भगाने का 1 मिनट का तरीका",
        "character_type": "student",
        "hook": (
            "भाई, अगर तुम्हारा भी किसी काम में मन नहीं लगता और हर वक्त थकान"
            " रहती है, तो आज से बस यह एक आदत बदल लो!"
        ),
        "script": (
            "सुबह उठने के शुरुआती तीस मिनट तक अपना मोबाइल फोन बिल्कुल मत छुओ।"
            " इससे तुम्हारे दिमाग का फोकस दोगुना हो जाता है और पूरा दिन काम करने"
            " की ऊर्जा बनी रहती है।"
        ),
        "product_name": "Atomic Habits Hindi Book",
        "product_keyword": "Atomic Habits Hindi",
        "product_asin": "",
    },
    {
        "title": "कम पैसों में अपनी पर्सनालिटी को दमदार कैसे बनाएं",
        "character_type": "stylish",
        "hook": (
            "सच बताऊँ तो लोग सबसे पहले आपकी बातें नहीं, बल्कि आपकी प्रेजेंस और"
            " खुशबू नोटिस करते हैं!"
        ),
        "script": (
            "साफ-सुथरे कपड़े पहनना, सीधे खड़े होकर बात करना और एक अच्छी"
            " लॉन्ग-लास्टिंग खुशबू लगाना सामने वाले पर तुरंत गहरा असर छोड़ता"
            " है।"
        ),
        "product_name": "Best Long Lasting Perfume for Men",
        "product_keyword": "Long Lasting Perfume for Men India",
        "product_asin": "",
    },
]

CHARACTER_STYLES = {
    "businessman": {
        "bg_top": (12, 18, 38),
        "bg_bottom": (38, 28, 18),
        "particle_color": (255, 210, 95),
        "aura_outer": (255, 185, 50, 32),
        "aura_inner": (70, 150, 255, 38),
        "outfit_color": (22, 32, 58, 255),
        "accent_color": (215, 45, 55, 255),
        "hair_color": (18, 20, 30, 255),
        "eye_color": (35, 95, 190, 255),
        "glasses": False,
        "hoodie": False,
    },
    "student": {
        "bg_top": (10, 28, 42),
        "bg_bottom": (18, 52, 68),
        "particle_color": (130, 235, 255),
        "aura_outer": (60, 210, 255, 32),
        "aura_inner": (120, 255, 200, 35),
        "outfit_color": (42, 95, 145, 255),
        "accent_color": (235, 242, 250, 255),
        "hair_color": (68, 42, 28, 255),
        "eye_color": (45, 135, 95, 255),
        "glasses": True,
        "hoodie": True,
    },
    "stylish": {
        "bg_top": (26, 12, 42),
        "bg_bottom": (52, 20, 48),
        "particle_color": (245, 175, 255),
        "aura_outer": (210, 90, 255, 32),
        "aura_inner": (255, 170, 90, 36),
        "outfit_color": (28, 26, 36, 255),
        "accent_color": (215, 165, 65, 255),
        "hair_color": (195, 202, 215, 255),
        "eye_color": (185, 65, 110, 255),
        "glasses": False,
        "hoodie": False,
    },
}


def build_human_script(topic: dict) -> str:
  closing = (
      f"वैसे अगर आपको भी यह {topic['product_name']} मंगवाना हो, तो मैंने इसका"
      " बिल्कुल सही लिंक नीचे कमेंट में पिन कर दिया है, वहाँ से ज़रूर देख"
      " लेना। और हाँ, वीडियो काम का लगा हो तो चैनल को सब्सक्राइब ज़रूर कर लेना"
      " यार!"
  )
  return f"{topic['hook']} ... {topic['script']} ... {closing}"


async def generate_voice(text: str, audio_path: str = "voice.mp3"):
  communicate = edge_tts.Communicate(
      text=text, voice=VOICE_NAME, rate="-3%", pitch="-2Hz"
  )
  await communicate.save(audio_path)


def extract_mouth_levels(
    audio_path: str, duration: float, fps: int = 24
) -> list:
  """FFmpeg से सीधे ऑडियो तरंग निकालकर लिप-सिंक डेटा तैयार करता है (बिना किसी NumPy/MoviePy बग के)।"""
  total_frames = int(duration * fps) + 1
  cmd = [
      "ffmpeg",
      "-i",
      audio_path,
      "-ac",
      "1",
      "-ar",
      "8000",
      "-f",
      "s16le",
      "-",
  ]
  proc = subprocess.run(
      cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
  )
  audio_mono = np.abs(np.frombuffer(proc.stdout, dtype=np.int16).astype(float))

  if len(audio_mono) == 0:
    return [0.4 if (f % 6 < 3) else 0.0 for f in range(total_frames)]

  samples_per_frame = max(1, len(audio_mono) // total_frames)
  mouth_levels = []
  for f in range(total_frames):
    chunk = audio_mono[f * samples_per_frame : (f + 1) * samples_per_frame]
    mouth_levels.append(float(np.mean(chunk)) if len(chunk) > 0 else 0.0)

  max_lvl = max(mouth_levels) if max(mouth_levels) > 0 else 1.0
  return [min(1.0, (lvl / max_lvl) * 2.2) for lvl in mouth_levels]


def create_dynamic_character_video(
    character_type: str,
    audio_path: str = "voice.mp3",
    output_video: str = "final_video.mp4",
):
  style = CHARACTER_STYLES.get(character_type, CHARACTER_STYLES["businessman"])
  audio = AudioFileClip(audio_path)
  duration = audio.duration
  fps = 24
  W, H = 720, 1280

  mouth_levels = extract_mouth_levels(audio_path, duration, fps)

  np.random.seed(101)
  num_stars = 75
  sx = np.random.randint(0, W, num_stars)
  sy = np.random.randint(0, H, num_stars)
  ss = np.random.randint(2, 6, num_stars)
  speeds = np.random.uniform(35, 110, num_stars)

  y_grad = np.linspace(0, 1, H)[:, None]
  t_r, t_g, t_b = style["bg_top"]
  b_r, b_g, b_b = style["bg_bottom"]
  bg_r = (t_r + (b_r - t_r) * y_grad).astype(np.uint8)
  bg_g = (t_g + (b_g - t_g) * y_grad).astype(np.uint8)
  bg_b = (t_b + (b_b - t_b) * y_grad).astype(np.uint8)
  base_bg = np.dstack([
      np.repeat(bg_r, W, axis=1),
      np.repeat(bg_g, W, axis=1),
      np.repeat(bg_b, W, axis=1),
  ])

  def make_frame(t):
    frame_idx = min(int(t * fps), len(mouth_levels) - 1)
    talk_open = mouth_levels[frame_idx]

    arr = base_bg.copy()
    curr_y = ((sy - t * speeds) % H).astype(int)
    p_col = style["particle_color"]
    for i in range(num_stars):
      x, y, s = sx[i], curr_y[i], ss[i]
      arr[max(0, y - s) : min(H, y + s), max(0, x - s) : min(W, x + s)] = p_col

    img = Image.fromarray(arr)
    draw = ImageDraw.Draw(img, "RGBA")

    cx = W // 2 + int(math.sin(t * 1.8) * 10)
    cy = int(H * 0.52) + int(math.cos(t * 2.5) * 8)
    draw.ellipse(
        [cx - 250, cy - 250, cx + 250, cy + 250], fill=style["aura_outer"]
    )
    draw.ellipse(
        [cx - 190, cy - 190, cx + 190, cy + 190], fill=style["aura_inner"]
    )

    draw.pieslice(
        [cx - 220, cy + 110, cx + 220, cy + 560],
        start=180,
        end=360,
        fill=style["outfit_color"],
    )
    if style["hoodie"]:
      draw.ellipse(
          [cx - 85, cy + 95, cx + 85, cy + 175], fill=(28, 65, 105, 255)
      )
      draw.line(
          [(cx - 32, cy + 165), (cx - 35, cy + 255)],
          fill=style["accent_color"],
          width=5,
      )
      draw.line(
          [(cx + 32, cy + 165), (cx + 35, cy + 255)],
          fill=style["accent_color"],
          width=5,
      )
    else:
      draw.polygon(
          [(cx - 55, cy + 125), (cx + 55, cy + 125), (cx, cy + 260)],
          fill=(240, 244, 255, 255),
      )
      draw.polygon(
          [
              (cx - 16, cy + 145),
              (cx + 16, cy + 145),
              (cx + 22, cy + 270),
              (cx, cy + 295),
              (cx - 22, cy + 270),
          ],
          fill=style["accent_color"],
      )

    draw.rectangle(
        [cx - 34, cy + 65, cx + 34, cy + 140], fill=(235, 190, 155, 255)
    )
    face_tilt = int(math.sin(t * 2.2) * 5)
    fx = cx + face_tilt
    draw.polygon(
        [
            (fx - 105, cy - 110),
            (fx + 105, cy - 110),
            (fx + 95, cy + 20),
            (fx, cy + 95),
            (fx - 95, cy + 20),
        ],
        fill=(252, 212, 180, 255),
    )

    h_col = style["hair_color"]
    draw.pieslice(
        [fx - 122, cy - 210, fx + 122, cy - 20], start=180, end=360, fill=h_col
    )
    draw.polygon(
        [(fx - 115, cy - 110), (fx - 50, cy - 150), (fx - 75, cy - 55)],
        fill=h_col,
    )
    draw.polygon(
        [(fx - 60, cy - 125), (fx + 10, cy - 155), (fx - 15, cy - 50)],
        fill=h_col,
    )
    draw.polygon(
        [(fx + 5, cy - 125), (fx + 75, cy - 150), (fx + 50, cy - 55)],
        fill=h_col,
    )
    draw.polygon(
        [(fx + 60, cy - 110), (fx + 118, cy - 135), (fx + 95, cy - 45)],
        fill=h_col,
    )

    blink = (t % 3.6) < 0.14
    eye_y = cy - 25
    for side in (-1, 1):
      ex = fx + side * 44
      if blink:
        draw.line(
            [(ex - 22, eye_y), (ex + 22, eye_y)], fill=(30, 30, 40, 255), width=5
        )
      else:
        draw.ellipse(
            [ex - 22, eye_y - 16, ex + 22, eye_y + 16],
            fill=(255, 255, 255, 255),
        )
        draw.ellipse(
            [ex - 12, eye_y - 13, ex + 12, eye_y + 13], fill=style["eye_color"]
        )
        draw.ellipse(
            [ex - 6, eye_y - 7, ex + 6, eye_y + 7], fill=(15, 20, 35, 255)
        )
        draw.ellipse(
            [ex - 8, eye_y - 9, ex - 2, eye_y - 3], fill=(255, 255, 255, 255)
        )
      brow_lift = int(talk_open * 6)
      draw.line(
          [
              (ex - 24, eye_y - 24 - brow_lift),
              (ex + 24, eye_y - 22 - brow_lift),
          ],
          fill=h_col,
          width=5,
      )

    if style["glasses"]:
      draw.rectangle(
          [fx - 74, eye_y - 22, fx - 14, eye_y + 20],
          outline=(30, 35, 45, 255),
          width=4,
      )
      draw.rectangle(
          [fx + 14, eye_y - 22, fx + 74, eye_y + 20],
          outline=(30, 35, 45, 255),
          width=4,
      )
      draw.line(
          [(fx - 14, eye_y - 4), (fx + 14, eye_y - 4)],
          fill=(30, 35, 45, 255),
          width=4,
      )

    draw.line(
        [(fx, cy - 5), (fx - 5, cy + 18), (fx + 4, cy + 20)],
        fill=(210, 165, 135, 255),
        width=3,
    )
    mouth_y = cy + 48
    if talk_open < 0.12:
      draw.arc(
          [fx - 24, mouth_y - 8, fx + 24, mouth_y + 10],
          start=15,
          end=165,
          fill=(160, 65, 70, 255),
          width=4,
      )
    else:
      mouth_h = int(6 + talk_open * 22)
      mouth_w = int(18 + talk_open * 10)
      draw.ellipse(
          [fx - mouth_w, mouth_y - mouth_h, fx + mouth_w, mouth_y + mouth_h],
          fill=(155, 45, 55, 255),
          outline=(110, 30, 35, 255),
          width=3,
      )
      if mouth_h > 12:
        draw.pieslice(
            [
                fx - mouth_w + 5,
                mouth_y,
                fx + mouth_w - 5,
                mouth_y + mouth_h + 4,
            ],
            start=180,
            end=360,
            fill=(235, 110, 120, 255),
        )

    return np.array(img)

  video_clip = VideoClip(make_frame, duration=duration).set_audio(audio)
  video_clip.write_videofile(
      output_video, fps=fps, codec="libx264", audio_codec="aac", logger=None
  )


def make_amazon_link(keyword: str, asin: str = "") -> str:
  if asin.strip():
    return f"https://www.amazon.in/dp/{asin.strip()}?tag={AMAZON_TAG}"
  q = urllib.parse.quote_plus(keyword.strip())
  return f"https://www.amazon.in/s?k={q}&s=review-rank&tag={AMAZON_TAG}"


def get_youtube_from_secrets():
  token_info = json.loads(os.environ["TOKEN_JSON"])
  creds = Credentials.from_authorized_user_info(token_info)
  if creds and creds.expired and creds.refresh_token:
    creds.refresh(Request())
  return build("youtube", "v3", credentials=creds)


def main():
  topic = random.choice(TOPICS_LIST)
  full_script = build_human_script(topic)

  print("🎙️ असली इंसान जैसी आवाज़ बन रही है...")
  asyncio.run(generate_voice(full_script, "voice.mp3"))

  print(f"🗣️ स्टोरी के हिसाब से '{topic['character_type']}' कैरेक्टर बन रहा है...")
  create_dynamic_character_video(
      topic["character_type"], "voice.mp3", "final_video.mp4"
  )

  youtube = get_youtube_from_secrets()
  link = make_amazon_link(topic["product_keyword"], topic["product_asin"])

  promo_text = (
      f"🔥 वीडियो में बताई गई खास चीज़ ({topic['product_name']}) यहाँ से देखें"
      f" 👇\n👉 {link}\n\n📌 ऐसे ही काम के वीडियो रोज़ देखने के लिए चैनल को"
      " Subscribe ज़रूर करें!\n(Disclaimer: As an Amazon Associate, I earn"
      " from qualifying purchases.)"
  )

  body = {
      "snippet": {
          "title": f"{topic['title']} #Shorts"[:100],
          "description": f"{topic['script']}\n\n{promo_text}\n\n#Shorts #Hindi",
          "tags": ["shorts", "hindi facts", "money mind hindi", "motivation"],
          "categoryId": "27",
      },
      "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
  }

  media = MediaFileUpload("final_video.mp4", chunksize=-1, resumable=True)
  print("🚀 वीडियो YouTube पर अपलोड हो रहा है...")
  res = (
      youtube.videos()
      .insert(part="snippet,status", body=body, media_body=media)
      .execute()
  )
  video_id = res["id"]
  print(f"✅ वीडियो लाइव हो गया: https://youtu.be/{video_id}")

  try:
    youtube.commentThreads().insert(
        part="snippet",
        body={
            "snippet": {
                "videoId": video_id,
                "topLevelComment": {"snippet": {"textOriginal": promo_text}},
            }
        },
    ).execute()
    print("💬 कमेंट में Amazon लिंक भी डाल दिया गया है!")
  except Exception as e:
    print(f"⚠️ कमेंट डालने में हल्की रुकावट: {e}")


if __name__ == "__main__":
  main()
