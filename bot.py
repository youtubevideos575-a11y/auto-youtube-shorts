import asyncio
import json
import math
import os
import random
import re
import subprocess
import urllib.parse
import wave as wave_mod
import edge_tts
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from moviepy.editor import AudioFileClip, VideoClip
import numpy as np
from PIL import Image, ImageDraw
import requests

# ==========================================
# आपकी पक्की सेटिंग्स
# ==========================================
AMAZON_TAG = "moneymindhind-21"
VOICE_NAME = "hi-IN-MadhurNeural"
HISTORY_FILE = "used_topics.json"

# बैकअप कहानियाँ (अगर कभी Gemini API उपलब्ध न हो तो ये काम आएंगी)
BACKUP_TOPICS = [
    {
        "id": "money_01",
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
        "id": "money_02",
        "title": "पैसा कमाने के बाद भी गरीब रहने की सबसे बड़ी वजह",
        "character_type": "businessman",
        "hook": (
            "एक बात बताओ, कमाई बढ़ने के बाद भी आखिर ज़्यादातर लोगों के पास बचत"
            " क्यों नहीं हो पाती?"
        ),
        "script": (
            "क्योंकि जैसे ही कमाई बढ़ती है, लोग दिखावे की चीज़ों और किस्तों पर"
            " खर्चा बढ़ा लेते हैं। असली अमीर वही बनता है जो दिखावे के बजाय"
            " कमाई बढ़ाने वाली चीज़ों में पैसा लगाता है।"
        ),
        "product_name": "The Psychology of Money Hindi Book",
        "product_keyword": "The Psychology of Money Hindi",
        "product_asin": "",
    },
    {
        "id": "focus_01",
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
        "id": "style_01",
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
        "bg_top": (10, 16, 36),
        "bg_bottom": (36, 26, 18),
        "city_color": (18, 26, 48, 230),
        "window_color": (255, 215, 110, 190),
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
        "bg_top": (8, 24, 38),
        "bg_bottom": (16, 48, 64),
        "city_color": (14, 36, 52, 230),
        "window_color": (130, 240, 255, 185),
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
        "bg_top": (24, 10, 38),
        "bg_bottom": (48, 18, 44),
        "city_color": (34, 16, 46, 230),
        "window_color": (255, 185, 245, 185),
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


def get_youtube_from_secrets():
  token_info = json.loads(os.environ["TOKEN_JSON"])
  creds = Credentials.from_authorized_user_info(token_info)
  if creds and creds.expired and creds.refresh_token:
    creds.refresh(Request())
  return build("youtube", "v3", credentials=creds)


def load_used_history() -> list:
  if os.path.exists(HISTORY_FILE):
    try:
      with open(HISTORY_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
        if isinstance(data, list):
          return data
    except Exception:
      pass
  return []


def save_used_history(items: list):
  with open(HISTORY_FILE, "w", encoding="utf-8") as f:
    json.dump(items[-200:], f, ensure_ascii=False, indent=2)


def get_recent_youtube_titles(youtube) -> list:
  titles = []
  try:
    ch = youtube.channels().list(part="contentDetails", mine=True).execute()
    uploads_id = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    pl = (
        youtube.playlistItems()
        .list(part="snippet", playlistId=uploads_id, maxResults=50)
        .execute()
    )
    for item in pl.get("items", []):
      t = item["snippet"]["title"].replace("#Shorts", "").strip()
      if t:
        titles.append(t)
  except Exception as e:
    print(f"⚠️ पुराने टाइटल चेक करने में हल्की चेतावनी: {e}")
  return titles


def generate_topic_with_gemini(past_titles: list) -> dict | None:
  """Gemini API से अनलिमिटेड नई और अनोखी हिंदी कहानियाँ बनवाता है।"""
  api_key = os.environ.get("GEMINI_API_KEY", "").strip()
  if not api_key:
    print("⚠️ GEMINI_API_KEY नहीं मिली, बैकअप स्टोरी चल रही है।")
    return None

  avoid_list = (
      "\n".join(f"- {t}" for t in past_titles[-45:])
      if past_titles
      else "- कोई पुराना वीडियो नहीं"
  )
  categories = [
      "पैसा बचाने, निवेश करने और अमीर बनने के स्मार्ट नियम",
      "दिमाग तेज़ करने, आलस भगाने, पढ़ाई और काम में फोकस बढ़ाने की आदतें",
      "पर्सनालिटी डेवलपमेंट, आत्मविश्वास, ग्रूमिंग और कम्युनिकेशन स्किल्स",
      "सुबह की अच्छी आदतें, समय की बचत और जीवन में आगे बढ़ने के तरीके",
      "बिज़नेस माइंडसेट, स्मार्ट खरीदारी और फाइनेंशियल आज़ादी के सूत्र",
  ]
  chosen_cat = random.choice(categories)

  prompt = f"""
तुम एक वायरल हिंदी YouTube Shorts स्क्रिप्ट राइटर हो।
इस विषय पर एक बिल्कुल नई, दिलचस्प और दमदार हिंदी शॉर्ट वीडियो स्क्रिप्ट बनाओ: "{chosen_cat}"

ध्यान रहे, नीचे दिए गए पुराने वीडियो के टाइटल से मिलता-जुलता विषय बिल्कुल मत लेना:
{avoid_list}

केवल शुद्ध JSON फॉर्मेट में जवाब दो (कोई extra text या markdown नहीं):
{{
  "title": "आकर्षक हिंदी टाइटल (50 अक्षरों से कम, बिना हैशटैग के)",
  "character_type": "businessman या student या stylish में से कोई एक जो कहानी पर सूट करे",
  "hook": "पहली 1 लाइन जो सुनते ही दर्शक रुक जाए (हिंदी में, प्राकृतिक बोलचाल की भाषा)",
  "script": "2 से 3 छोटी लाइनें जो काम की बात समझाएं (हिंदी में, आसान और असरदार भाषा, अंकों की जगह हिंदी शब्द लिखें जैसे बीस, सौ)",
  "product_name": "कहानी से जुड़ी एक उपयोगी किताब या प्रोडक्ट का नाम (English में)",
  "product_keyword": "Amazon India पर उस प्रोडक्ट को खोजने के लिए सही कीवर्ड (English में)"
}}
"""

  url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"
  payload = {
      "contents": [{"parts": [{"text": prompt}]}],
      "generationConfig": {"temperature": 0.95},
  }

  try:
    resp = requests.post(url, json=payload, timeout=25)
    if resp.status_code != 200:
      print(
          f"⚠️ Gemini API चेतावनी ({resp.status_code}): {resp.text[:120]}"
      )
      return None

    raw_text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
    cleaned = re.sub(r"```json|```", "", raw_text).strip()
    data = json.loads(cleaned)

    if data.get("character_type") not in ("businessman", "student", "stylish"):
      data["character_type"] = "businessman"
    data["product_asin"] = ""
    data["id"] = f"ai_{random.randint(10000, 99999)}"
    return data
  except Exception as e:
    print(f"⚠️ Gemini से स्टोरी बनाने में रुकावट ({e}): बैकअप स्टोरी चलेगी।")
    return None


def pick_unique_topic(youtube) -> dict:
  past_titles = get_recent_youtube_titles(youtube)
  used_history = load_used_history()
  all_used_lower = {t.lower() for t in past_titles} | {
      u.lower() for u in used_history
  }

  ai_topic = generate_topic_with_gemini(past_titles + used_history)
  if ai_topic and ai_topic["title"].strip().lower() not in all_used_lower:
    used_history.append(ai_topic["title"].strip())
    save_used_history(used_history)
    print("✨ Gemini AI ने एक बिल्कुल नई स्टोरी तैयार की है!")
    return ai_topic

  available = [
      t
      for t in BACKUP_TOPICS
      if t["title"].strip().lower() not in all_used_lower
  ]
  if not available:
    available = BACKUP_TOPICS

  chosen = random.choice(available)
  used_history.append(chosen["title"].strip())
  save_used_history(used_history)
  return chosen


def build_human_script(topic: dict) -> str:
  closing = (
      f"वैसे अगर आपको भी यह {topic['product_name']} मंगवाना हो, तो मैंने इसका"
      " बिल्कुल सही लिंक नीचे कमेंट में पिन कर दिया है, वहाँ से ज़रूर देख"
      " लेना। और हाँ, वीडियो काम का लगा हो तो चैनल को सब्सक्राइब ज़रूर कर लेना"
      " यार!"
  )
  return f"{topic['hook']} ... {topic['script']} ... {closing}"


async def generate_voice_with_bgm(
    text: str, final_audio_path: str = "voice_final.mp3"
):
  raw_voice = "raw_voice.mp3"
  bgm_wav = "bgm.wav"

  communicate = edge_tts.Communicate(
      text=text, voice=VOICE_NAME, rate="-3%", pitch="-2Hz"
  )
  await communicate.save(raw_voice)

  probe = AudioFileClip(raw_voice)
  dur = probe.duration + 0.5
  probe.close()

  sr = 22050
  t = np.linspace(0, dur, int(sr * dur), endpoint=False)
  chords = [
      (220.00, 261.63, 329.63),
      (174.61, 220.00, 261.63),
      (130.81, 196.00, 246.94),
      (196.00, 246.94, 293.66),
  ]
  bgm = np.zeros_like(t)
  beat_len = 2.0
  chord_idx = (t // beat_len).astype(int) % len(chords)
  local_t = t % beat_len
  env = np.sin(np.pi * np.clip(local_t / beat_len, 0, 1)) ** 0.7

  for idx, (f1, f2, f3) in enumerate(chords):
    mask = chord_idx == idx
    tm = t[mask]
    wave = (
        0.45 * np.sin(2 * np.pi * f1 * tm)
        + 0.35 * np.sin(2 * np.pi * f2 * tm)
        + 0.20 * np.sin(2 * np.pi * f3 * tm)
    )
    bgm[mask] = wave * env[mask]

  bgm_int16 = np.int16(bgm * 32767 * 0.14)
  with wave_mod.open(bgm_wav, "w") as wf:
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(sr)
    wf.writeframes(bgm_int16.tobytes())

  cmd = [
      "ffmpeg",
      "-y",
      "-i",
      raw_voice,
      "-i",
      bgm_wav,
      "-filter_complex",
      "[0:a]volume=1.0[v];[1:a]volume=0.22[b];[v][b]amix=inputs=2:duration=first",
      "-c:a",
      "libmp3lame",
      "-q:a",
      "2",
      final_audio_path,
  ]
  subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
  return raw_voice


def extract_mouth_levels(
    audio_path: str, duration: float, fps: int = 24
) -> list:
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
    raw_voice_path: str,
    mixed_audio_path: str,
    output_video: str = "final_video.mp4",
):
  style = CHARACTER_STYLES.get(character_type, CHARACTER_STYLES["businessman"])
  audio = AudioFileClip(mixed_audio_path)
  duration = audio.duration
  fps = 24
  W, H = 720, 1280

  mouth_levels = extract_mouth_levels(raw_voice_path, duration, fps)

  np.random.seed(101)
  num_stars = 65
  sx = np.random.randint(0, W, num_stars)
  sy = np.random.randint(0, int(H * 0.75), num_stars)
  ss = np.random.randint(2, 5, num_stars)
  speeds = np.random.uniform(25, 85, num_stars)

  buildings = []
  bx = 0
  rng = random.Random(42)
  while bx < W * 2:
    bw = rng.randint(55, 95)
    bh = rng.randint(180, 420)
    buildings.append((bx, bw, bh))
    bx += bw + 8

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
    curr_y = ((sy - t * speeds) % int(H * 0.78)).astype(int)
    p_col = style["particle_color"]
    for i in range(num_stars):
      x, y, s = sx[i], curr_y[i], ss[i]
      arr[max(0, y - s) : min(H, y + s), max(0, x - s) : min(W, x + s)] = p_col

    img = Image.fromarray(arr)
    draw = ImageDraw.Draw(img, "RGBA")

    scroll_x = int(t * 28) % W
    for bx0, bw, bh in buildings:
      draw_x = bx0 - scroll_x
      if -bw < draw_x < W:
        top_y = H - bh
        draw.rectangle(
            [draw_x, top_y, draw_x + bw, H], fill=style["city_color"]
        )
        for wy in range(top_y + 20, H - 40, 32):
          for wx in range(draw_x + 12, draw_x + bw - 14, 22):
            if (wx + wy) % 3 != 0:
              draw.rectangle(
                  [wx, wy, wx + 8, wy + 12], fill=style["window_color"]
              )

    cx = W // 2 + int(math.sin(t * 1.8) * 10)
    cy = int(H * 0.50) + int(math.cos(t * 2.5) * 8)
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

    gesture_y = int(math.sin(t * 4.5) * 18 * max(0.25, talk_open))
    draw.rounded_rectangle(
        [cx + 125, cy + 210 - gesture_y, cx + 175, cy + 380],
        radius=22,
        fill=style["outfit_color"],
    )
    draw.ellipse(
        [cx + 122, cy + 175 - gesture_y, cx + 172, cy + 225 - gesture_y],
        fill=(252, 212, 180, 255),
    )
    draw.rounded_rectangle(
        [cx - 175, cy + 225 + gesture_y // 2, cx - 125, cy + 380],
        radius=22,
        fill=style["outfit_color"],
    )
    draw.ellipse(
        [
            cx - 172,
            cy + 190 + gesture_y // 2,
            cx - 122,
            cy + 240 + gesture_y // 2,
        ],
        fill=(252, 212, 180, 255),
    )

    draw.rectangle(
        [cx - 34, cy + 65, cx + 34, cy + 140], fill=(235, 190, 155, 255)
    )
    face_tilt = int(math.sin(t * 2.2) * 6)
    nod_y = int(math.sin(t * 3.8) * 5 * talk_open)
    fx = cx + face_tilt
    fy = cy + nod_y

    draw.polygon(
        [
            (fx - 105, fy - 110),
            (fx + 105, fy - 110),
            (fx + 95, fy + 20),
            (fx, fy + 95),
            (fx - 95, fy + 20),
        ],
        fill=(252, 212, 180, 255),
    )

    h_col = style["hair_color"]
    draw.pieslice(
        [fx - 122, fy - 210, fx + 122, fy - 20], start=180, end=360, fill=h_col
    )
    draw.polygon(
        [(fx - 115, fy - 110), (fx - 50, fy - 150), (fx - 75, fy - 55)],
        fill=h_col,
    )
    draw.polygon(
        [(fx - 60, fy - 125), (fx + 10, fy - 155), (fx - 15, fy - 50)],
        fill=h_col,
    )
    draw.polygon(
        [(fx + 5, fy - 125), (fx + 75, fy - 150), (fx + 50, fy - 55)],
        fill=h_col,
    )
    draw.polygon(
        [(fx + 60, fy - 110), (fx + 118, fy - 135), (fx + 95, fy - 45)],
        fill=h_col,
    )

    blink = (t % 3.6) < 0.14
    eye_y = fy - 25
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
        [(fx, fy - 5), (fx - 5, fy + 18), (fx + 4, fy + 20)],
        fill=(210, 165, 135, 255),
        width=3,
    )
    mouth_y = fy + 48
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


def main():
  youtube = get_youtube_from_secrets()
  topic = pick_unique_topic(youtube)
  full_script = build_human_script(topic)

  print(f"📌 नई स्टोरी: {topic['title']}")
  print("🎙️ असली आवाज़ + शांत बैकग्राउंड म्यूज़िक बन रहा है...")
  raw_voice = asyncio.run(
      generate_voice_with_bgm(full_script, "voice_final.mp3")
  )

  print(
      f"🗣️ '{topic['character_type']}' कैरेक्टर + सिटी बैकग्राउंड बन रहा है..."
  )
  create_dynamic_character_video(
      topic["character_type"], raw_voice, "voice_final.mp3", "final_video.mp4"
  )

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
          "description": (
              f"{topic['script']}\n\n{promo_text}\n\n#Shorts #Hindi #Motivation"
              " #SuccessTips"
          ),
          "tags": [
              "shorts",
              "hindi facts",
              "money mind hindi",
              "motivation",
              "success tips hindi",
              "self improvement",
          ],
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
