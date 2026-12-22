import asyncio
import glob
import json
import os
import re
import subprocess
import time
import unicodedata
import requests
import edge_tts
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

STORIES_DIR = "stories"
POSTER_PATH = "poster.jpg"
CHANNEL_LOGO_PATH = "channel_logo.png"
BGM_PATH = "bgm.mp3"
USED_TOPICS_FILE = "used_topics.json"

HINDI_VOICE = "hi-IN-MadhurNeural"
ENGLISH_VOICE = "en-US-ChristopherNeural"

VOICE_RATE = "-2%"
VOICE_PITCH = "-2Hz"
BGM_VOLUME = 0.12

TARGET_EPISODE_CHARS = int(os.environ.get("TARGET_EPISODE_CHARS", "120000"))
MAX_STAGE_RETRIES = 2
UPLOAD_PRIVACY = "private"
TOKEN_ENV_NAME = "TOKEN_JSON"

HINDI_INTRO = (
    "भाई, Apex Audio में स्वागत है। कहानी अच्छी लगे तो लाइक और सब्सक्राइब कर देना, "
    "और कुछ कम-ज़्यादा लगे तो कमेंट में बता देना। चलो, शुरू करते हैं।"
)
HINDI_OUTRO = (
    "तो बस, आज का एपिसोड यहीं तक था। आगे क्या होगा, इसके लिए Apex Audio को सब्सक्राइब कर लो, "
    "लाइक करो और कमेंट में बताओ कि कैसा लगा।"
)
ENGLISH_INTRO = (
    "Welcome to Apex Audio. If you like the story, hit like and subscribe, "
    "and drop a comment if anything feels off. Let's get into it."
)
ENGLISH_OUTRO = (
    "That's it for this episode on Apex Audio. Subscribe, like, and let us know in the comments."
)


def retry_stage(stage_name: str, fn, retries: int = MAX_STAGE_RETRIES, delay_sec: float = 5.0):
    last_err = None
    for attempt in range(retries + 1):
        try:
            return fn()
        except Exception as e:
            last_err = e
            if attempt < retries:
                print(f"[{stage_name}] दोबारा कोशिश {attempt + 1}/{retries}: {e}")
                time.sleep(delay_sec * (attempt + 1))
            else:
                break
    raise RuntimeError(f"[{stage_name}] {retries} कोशिश के बाद भी फेल: {last_err}")


def run_cmd(cmd, timeout=7200, retries: int = 1):
    def _once():
        res = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        if res.returncode != 0:
            raise RuntimeError(f"कमांड फेल ({res.returncode}): {res.stderr[-1500:]}")
        return res.stdout

    return retry_stage("ffmpeg/cmd", _once, retries=retries, delay_sec=4.0)


def get_media_duration(path: str) -> float:
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return 0.0
    out = run_cmd([
        "ffprobe", "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        path,
    ], retries=1)
    try:
        return max(0.0, float(out.strip()))
    except Exception:
        return 0.0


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
            json.dump(history_list[-800:], f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("हिस्ट्री सेव करने में दिक्कत:", e)


def _load_ckpt(path: str) -> dict:
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"done": []}


def _save_ckpt(path: str, state: dict):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("चेकपॉइंट सेव करने में दिक्कत:", e)


def download_from_gdrive(url: str) -> tuple:
    m = re.search(r"/d/([a-zA-Z0-9_-]+)", url) or re.search(r"id=([a-zA-Z0-9_-]+)", url)
    if not m:
        raise ValueError("Google Drive लिंक सही नहीं है।")
    file_id = m.group(1)
    dl_url = f"https://drive.google.com/uc?export=download&id={file_id}"

    def _fetch():
        sess = requests.Session()
        r = sess.get(dl_url, timeout=90)
        r.raise_for_status()
        content = r.content
        if b"confirm=" in content or b"<!DOCTYPE html" in content[:300]:
            m_tok = re.search(r"confirm=([0-9A-Za-z_-]+)", content.decode("utf-8", errors="ignore"))
            if m_tok:
                r2 = sess.get(f"{dl_url}&confirm={m_tok.group(1)}", timeout=90)
                r2.raise_for_status()
                content = r2.content
        txt = content.decode("utf-8", errors="ignore").strip()
        if not txt or txt.lower().startswith("<!doctype html"):
            raise RuntimeError("Drive फ़ाइल पढ़ी नहीं जा सकी (लिंक Anyone with the link रखें)")
        return txt, f"gdrive_{file_id}.txt"

    return retry_stage("gdrive_download", _fetch, retries=MAX_STAGE_RETRIES, delay_sec=4.0)


def split_into_30min_chunks(text: str, max_chars: int = TARGET_EPISODE_CHARS) -> list:
    cleaned = re.sub(r"\s+", " ", (text or "")).strip()
    if len(cleaned) <= max_chars:
        return [cleaned]
    sentences = re.split(r"(?<=[.!?।])\s+", cleaned)
    chunks, cur = [], ""
    for s in sentences:
        if len(cur) + len(s) + 1 <= max_chars:
            cur = f"{cur} {s}".strip()
        else:
            if cur:
                chunks.append(cur)
            cur = s
    if cur:
        chunks.append(cur)
    return chunks or [cleaned]


def get_story_source(used_list):
    input_title = os.environ.get("INPUT_TITLE", "").strip()
    input_text = os.environ.get("INPUT_STORY_TEXT", "").strip()
    input_gdrive = os.environ.get("INPUT_GDRIVE_URL", "").strip()
    forced_part = os.environ.get("INPUT_PART", "").strip()
    done = set(used_list)

    if input_text:
        chunks = split_into_30min_chunks(input_text)
        part_idx = min(int(forced_part), len(chunks)) if forced_part.isdigit() and int(forced_part) >= 1 else 1
        title = f"{input_title or 'Episode'} Part {part_idx}" if len(chunks) > 1 else (input_title or "Episode")
        return title, chunks[part_idx - 1], None

    if input_gdrive:
        print("Google Drive से कहानी डाउनलोड हो रही है...")
        full_text, base_key = download_from_gdrive(input_gdrive)
        chunks = split_into_30min_chunks(full_text)
        if forced_part.isdigit() and int(forced_part) >= 1:
            part_idx = min(int(forced_part), len(chunks))
        else:
            part_idx = 1
            for i in range(1, len(chunks) + 1):
                if f"{base_key}#part_{i}" not in done:
                    part_idx = i
                    break
        title = f"{input_title or 'Daily Story'} Part {part_idx}" if len(chunks) > 1 else (input_title or "Daily Story")
        return title, chunks[part_idx - 1], f"{base_key}#part_{part_idx}"

    if os.path.isdir(STORIES_DIR):
        files = sorted(glob.glob(os.path.join(STORIES_DIR, "*.txt")), key=os.path.getmtime)
        if files:
            chosen = files[-1]
            for fpath in reversed(files):
                if os.path.basename(fpath) not in done:
                    chosen = fpath
                    break
            fname = os.path.basename(chosen)
            base_title = os.path.splitext(fname)[0].replace("_", " ").title()
            with open(chosen, "r", encoding="utf-8") as f:
                chunks = split_into_30min_chunks(f.read())
            part_idx = min(int(forced_part), len(chunks)) if forced_part.isdigit() and int(forced_part) >= 1 else 1
            if not forced_part:
                for i in range(1, len(chunks) + 1):
                    if f"{fname}#part_{i}" not in done:
                        part_idx = i
                        break
            title = f"{base_title} Part {part_idx}" if len(chunks) > 1 else base_title
            key = f"{fname}#part_{part_idx}" if len(chunks) > 1 else fname
            return title, chunks[part_idx - 1], key

    raise FileNotFoundError("कोई कहानी नहीं मिली।")


def normalize_hindi_text(text: str) -> str:
    return unicodedata.normalize("NFC", text or "")


def clean_script_for_tts(raw_text: str) -> str:
    text = normalize_hindi_text(raw_text)
    text = re.sub(r"\[SFX:.*?\]", "", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"\(.*?\)", "", text, flags=re.DOTALL)
    text = re.sub(r"[#*`_>]+", "", text)
    text = re.sub(r"^(Narrator|Kaelen|Lyra|System|Lin Chen|Lin Feng)\s*:\s*", "", text, flags=re.MULTILINE | re.IGNORECASE)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    text = " ".join(lines)
    text = re.sub(r"\.{2,}", " ", text)
    text = re.sub(r"।+", "। ", text)
    text = re.sub(r"[.!?]+", lambda m: f"{m.group(0)} ", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def call_gemini_json(prompt: str):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    models = ["gemini-2.5-flash", "gemini-2.0-flash"]
    base = "https://generativelanguage.googleapis.com/v1beta/models"
    for model in models:
        url = f"{base}/{model}:generateContent?key={api_key}"
        payload = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.45}}
        for attempt in range(MAX_STAGE_RETRIES + 1):
            try:
                r = requests.post(url, json=payload, timeout=120)
                if r.status_code in (429, 500, 502, 503, 504):
                    time.sleep(4 * (attempt + 1))
                    continue
                if r.status_code != 200:
                    break
                res = r.json()
                cands = res.get("candidates") or []
                if not cands:
                    break
                parts = (cands[0].get("content") or {}).get("parts") or []
                raw = (parts[0].get("text") if parts else "") or ""
                cleaned = re.sub(r"^```json\s*|\s*```$", "", raw.strip(), flags=re.IGNORECASE).strip()
                m = re.search(r"\{.*\}", cleaned, re.DOTALL)
                if m:
                    cleaned = m.group(0)
                return json.loads(cleaned, strict=False)
            except Exception as e:
                print(f"Gemini {model} कोशिश {attempt + 1}/{MAX_STAGE_RETRIES}: {e}")
                time.sleep(3)
    return None


def _has_devanagari(text: str) -> bool:
    return bool(re.search(r"[\u0900-\u097F]", text or ""))


def _has_latin_words(text: str) -> bool:
    return len(re.findall(r"[A-Za-z]{2,}", text or "")) >= 5


def generate_metadata_and_translation(base_title: str, input_script: str):
    sample_for_meta = input_script[:12000]
    prompt = (
        "Apex Audio के लिए आसान बोलचाल वाली हिंदी में लिखो (भारी किताबी शब्द नहीं)।\n"
        f"एपिसोड: {base_title}\n"
        "सिर्फ़ JSON दो जिसमें ये 4 चीज़ें हों:\n"
        '- "hindi_title": आसान हिंदी टाइटल (60 अक्षर तक, Apex Audio नहीं)\n'
        '- "hindi_summary": 1-2 आसान बोलचाल की लाइन कि इस एपिसोड में क्या होगा\n'
        '- "english_title": catchy English title (max 60 chars, no Apex Audio)\n'
        '- "english_summary": 1-2 short English lines\n\n'
        f"कहानी का हिस्सा:\n{sample_for_meta}"
    )
    data = call_gemini_json(prompt)
    if data:
        return {
            "hindi_title": normalize_hindi_text((data.get("hindi_title") or f"{base_title} | हिंदी कहानी").strip()),
            "hindi_summary": normalize_hindi_text((data.get("hindi_summary") or f"आज के एपिसोड में {base_title} की कहानी है।").strip()),
            "hindi_script": input_script,
            "english_title": (data.get("english_title") or f"{base_title} | English Story").strip(),
            "english_summary": (data.get("english_summary") or f"{base_title} episode.").strip(),
            "english_script": "" if _has_devanagari(input_script) else input_script,
        }
    return {
        "hindi_title": f"{base_title} | हिंदी कहानी",
        "hindi_summary": f"आज के एपिसोड में {base_title} की कहानी है।",
        "hindi_script": input_script,
        "english_title": f"{base_title} | English Story",
        "english_summary": f"{base_title} episode.",
        "english_script": "" if _has_devanagari(input_script) else input_script,
    }


def _fmt_srt_time(ticks_100ns: int) -> str:
    ms = int(ticks_100ns / 10_000)
    hrs, rem = divmod(ms, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1_000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def _clean_sub_text(text: str) -> str:
    t = normalize_hindi_text(text)
    t = t.replace("\\", " ").replace("{", "").replace("}", "")
    t = re.sub(r"\.{2,}", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _sanitize_for_voice(text: str, voice: str) -> str:
    cleaned = re.sub(r"\s+", " ", normalize_hindi_text(text)).strip()
    if voice.startswith("en-"):
        cleaned = re.sub(r"[\u0900-\u097F]+", " ", cleaned)
        cleaned = re.sub(r"[^\x20-\x7E]+", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _write_srt_from_words(words: list, out_srt: str, words_per_line: int = 4):
    blocks, idx = [], 1
    for i in range(0, len(words), words_per_line):
        chunk = words[i:i + words_per_line]
        st = chunk[0][0]
        et = max(st + 9_000_000, chunk[-1][0] + chunk[-1][1])
        txt = _clean_sub_text(" ".join(w[2] for w in chunk))
        if txt:
            blocks.append(f"{idx}\n{_fmt_srt_time(st)} --> {_fmt_srt_time(et)}\n{txt}\n")
            idx += 1
    with open(out_srt, "w", encoding="utf-8") as f:
        f.write("\n".join(blocks))


def _write_fallback_srt_from_text(text: str, duration_sec: float, out_srt: str):
    words = text.split()
    if not words:
        return
    chunks = [" ".join(words[i:i + 4]) for i in range(0, len(words), 4)]
    step_ticks = int((max(duration_sec, 1.0) / len(chunks)) * 10_000_000)
    blocks = []
    for idx, ch in enumerate(chunks):
        st = idx * step_ticks
        et = max(st + 9_000_000, (idx + 1) * step_ticks)
        txt = _clean_sub_text(ch)
        if txt:
            blocks.append(f"{idx + 1}\n{_fmt_srt_time(st)} --> {_fmt_srt_time(et)}\n{txt}\n")
    with open(out_srt, "w", encoding="utf-8") as f:
        f.write("\n".join(blocks))


async def _tts_chunk(text: str, voice: str, out_mp3: str, words_out: list = None):
    payload_text = _sanitize_for_voice(text, voice)
    if not payload_text:
        raise RuntimeError(f"आवाज़ के लिए टेक्स्ट खाली है: {voice}")

    fallback_voices = [voice]
    if voice.startswith("en-"):
        for v in ("en-US-AriaNeural", "en-GB-RyanNeural"):
            if v not in fallback_voices:
                fallback_voices.append(v)
    elif voice.startswith("hi-"):
        for v in ("hi-IN-SwaraNeural",):
            if v not in fallback_voices:
                fallback_voices.append(v)

    last_err = None
    for v in fallback_voices:
        for attempt in range(MAX_STAGE_RETRIES + 1):
            try:
                communicate = edge_tts.Communicate(payload_text, v, rate=VOICE_RATE, pitch=VOICE_PITCH)
                local_words = []
                with open(out_mp3, "wb") as af:
                    async for chunk in communicate.stream():
                        if chunk["type"] == "audio":
                            af.write(chunk["data"])
                        elif chunk["type"] == "WordBoundary" and words_out is not None:
                            local_words.append((chunk["offset"], chunk["duration"], chunk["text"]))
                if get_media_duration(out_mp3) > 0.2:
                    if words_out is not None:
                        words_out.extend(local_words)
                    return
            except Exception as e:
                last_err = e
                print(f"TTS ({v}) दोबारा कोशिश {attempt + 1}/{MAX_STAGE_RETRIES}: {e}")
                await asyncio.sleep(4 * (attempt + 1))

    raise RuntimeError(f"TTS फेल हो गया: {out_mp3} ({last_err})")


def _split_for_tts(text: str, max_chars: int = 1600) -> list:
    if len(text) <= max_chars:
        return [text]
    sentences = re.split(r"(?<=[.!?।])\s+", text)
    chunks, cur = [], ""
    for s in sentences:
        if len(cur) + len(s) + 1 <= max_chars:
            cur = f"{cur} {s}".strip()
        else:
            if cur:
                chunks.append(cur)
            cur = s
    if cur:
        chunks.append(cur)
    return chunks or [text]


async def generate_tts_with_srt(text: str, voice: str, out_mp3: str, out_srt: str = None):
    chunks = _split_for_tts(text)
    if len(chunks) == 1:
        words = [] if out_srt else None
        await _tts_chunk(chunks[0], voice, out_mp3, words)
        if out_srt:
            if words:
                _write_srt_from_words(words, out_srt)
            else:
                _write_fallback_srt_from_text(text, get_media_duration(out_mp3), out_srt)
        return

    part_files, all_words, offset_ticks = [], [], 0
    list_txt = f"{out_mp3}.parts.txt"
    try:
        for i, ch in enumerate(chunks):
            p_mp3 = f"{out_mp3}.part_{i}.mp3"
            p_words = [] if out_srt else None
            if not (os.path.exists(p_mp3) and get_media_duration(p_mp3) > 0.2):
                await _tts_chunk(ch, voice, p_mp3, p_words)
            part_files.append(p_mp3)
            if out_srt and p_words:
                for st, dur, tok in p_words:
                    all_words.append((st + offset_ticks, dur, tok))
            offset_ticks += int(get_media_duration(p_mp3) * 10_000_000)
            await asyncio.sleep(1.2)

        with open(list_txt, "w", encoding="utf-8") as f:
            for p in part_files:
                f.write(f"file '{os.path.abspath(p)}'\n")
        run_cmd(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_txt, "-c", "copy", out_mp3], retries=1)

        if out_srt:
            if all_words:
                _write_srt_from_words(all_words, out_srt)
            else:
                _write_fallback_srt_from_text(text, get_media_duration(out_mp3), out_srt)
    finally:
        for p in part_files:
            if os.path.exists(p):
                os.remove(p)
        if os.path.exists(list_txt):
            os.remove(list_txt)


def _draw_cta_badges(draw, w: int, h: int, y_top: int):
    from PIL import ImageFont
    try:
        font_badge = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", max(24, h // 34))
    except Exception:
        font_badge = ImageFont.load_default()

    badges = [
        ("LIKE", (37, 99, 235)),
        ("SUBSCRIBE", (220, 38, 38)),
        ("COMMENT", (13, 148, 136)),
    ]
    bw, bh, gap = max(180, w // 7), max(56, h // 16), max(20, w // 68)
    total_w = len(badges) * bw + (len(badges) - 1) * gap
    x = (w - total_w) // 2
    for label, color in badges:
        draw.rounded_rectangle([(x, y_top), (x + bw, y_top + bh)], radius=18, fill=color, outline=(255, 255, 255), width=2)
        draw.text((x + bw // 2, y_top + bh // 2), label, fill=(255, 255, 255), font=font_badge, anchor="mm")
        x += bw + gap


def create_card_with_logo(title_text: str, sub_text: str, out_path: str, size=(1920, 1080), show_badges: bool = False):
    from PIL import Image, ImageDraw, ImageFont
    w, h = size
    img = Image.new("RGB", (w, h), (11, 18, 32))
    draw = ImageDraw.Draw(img)

    for y in range(h):
        draw.line([(0, y), (w, y)], fill=(int(10 + y / h * 20), int(16 + y / h * 14), int(30 + y / h * 40)))
    draw.rectangle([(36, 36), (w - 36, h - 36)], outline=(56, 189, 248), width=4)

    logo_file = next((c for c in (CHANNEL_LOGO_PATH, "channel_logo.jpg", "logo.png", "logo.jpg") if os.path.exists(c)), None)
    text_y = int(h * 0.42)
    if logo_file:
        try:
            logo_size = int(h * 0.24)
            logo = Image.open(logo_file).convert("RGBA").resize((logo_size, logo_size))
            mask = Image.new("L", (logo_size, logo_size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, logo_size, logo_size), fill=255)
            lx, ly = (w - logo_size) // 2, int(h * 0.11)
            img.paste(logo, (lx, ly), mask)
            draw.ellipse((lx - 4, ly - 4, lx + logo_size + 4, ly + logo_size + 4), outline=(56, 189, 248), width=4)
            text_y = int(h * 0.47)
        except Exception as e:
            print("लोगो चेतावनी:", e)

    try:
        font_brand = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", max(52, h // 16))
        font_sub = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", max(28, h // 32))
    except Exception:
        font_brand = ImageFont.load_default()
        font_sub = ImageFont.load_default()

    draw.text((w // 2, text_y), title_text, fill=(56, 189, 248), font=font_brand, anchor="mm")
    draw.text((w // 2, text_y + int(h * 0.09)), sub_text[:65], fill=(241, 245, 249), font=font_sub, anchor="mm")
    if show_badges:
        _draw_cta_badges(draw, w, h, text_y + int(h * 0.18))

    img.save(out_path)
    return out_path


def create_audio_player_card(label_text: str, out_path: str, size=(1920, 1080)):
    from PIL import Image, ImageDraw, ImageFont
    w, h = size
    img = Image.new("RGB", (w, h), (9, 13, 22))
    draw = ImageDraw.Draw(img)

    draw.rectangle([(0, 0), (w, int(h * 0.22))], fill=(14, 22, 38))
    draw.line([(0, int(h * 0.22)), (w, int(h * 0.22))], fill=(56, 189, 248), width=3)

    logo_file = next((c for c in (CHANNEL_LOGO_PATH, "channel_logo.jpg", "logo.png", "logo.jpg") if os.path.exists(c)), None)
    text_x = 60
    if logo_file:
        try:
            logo_size = int(h * 0.13)
            logo = Image.open(logo_file).convert("RGBA").resize((logo_size, logo_size))
            mask = Image.new("L", (logo_size, logo_size), 0)
            ImageDraw.Draw(mask).ellipse((0, 0, logo_size, logo_size), fill=255)
            lx, ly = 60, int(h * 0.045)
            img.paste(logo, (lx, ly), mask)
            draw.ellipse((lx - 3, ly - 3, lx + logo_size + 3, ly + logo_size + 3), outline=(56, 189, 248), width=3)
            text_x = lx + logo_size + 36
        except Exception as e:
            print("ऑडियो कार्ड लोगो चेतावनी:", e)

    try:
        font_brand = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 46)
        font_ep = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 30)
    except Exception:
        font_brand = ImageFont.load_default()
        font_ep = ImageFont.load_default()

    draw.text((text_x, int(h * 0.085)), "APEX AUDIO", fill=(56, 189, 248), font=font_brand, anchor="lm")
    draw.text((text_x, int(h * 0.155)), label_text[:72], fill=(226, 232, 240), font=font_ep, anchor="lm")
    img.save(out_path)
    return out_path


def _find_subtitle_font_name() -> str:
    for p in (
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ):
        if os.path.exists(p):
            return "Noto Sans Devanagari" if "Devanagari" in p else "DejaVu Sans"
    return "DejaVu Sans"


def make_segment_video(image_path: str, audio_path: str, out_mp4: str, srt_path: str = None, add_bgm: bool = False):
    base_vf = "scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=#090d16"
    vf_filter = base_vf
    if srt_path and os.path.exists(srt_path) and os.path.getsize(srt_path) > 0:
        escaped_srt = os.path.abspath(srt_path).replace("\\", "/").replace(":", "\\:")
        font_name = _find_subtitle_font_name()
        style = (
            f"FontName={font_name},FontSize=44,Bold=1,"
            "PrimaryColour=&H00F8FAFC,OutlineColour=&H00090D16,BorderStyle=1,"
            "Outline=3,Shadow=2,Alignment=2,MarginL=90,MarginR=90,MarginV=70"
        )
        vf_filter = f"{base_vf},subtitles='{escaped_srt}':force_style='{style}'"

    cmd = ["ffmpeg", "-y", "-loop", "1", "-i", image_path, "-i", audio_path]
    if add_bgm and os.path.exists(BGM_PATH):
        cmd += [
            "-stream_loop", "-1", "-i", BGM_PATH,
            "-filter_complex", f"[2:a]volume={BGM_VOLUME}[bgm];[1:a][bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]",
            "-map", "0:v", "-map", "[aout]",
        ]
    else:
        cmd += ["-map", "0:v", "-map", "1:a"]
    cmd += [
        "-vf", vf_filter,
        "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        "-shortest", "-movflags", "+faststart", out_mp4,
    ]
    try:
        run_cmd(cmd, retries=1)
    except RuntimeError:
        if vf_filter != base_vf:
            fallback_cmd = [
                "ffmpeg", "-y", "-loop", "1", "-i", image_path, "-i", audio_path,
                "-map", "0:v", "-map", "1:a", "-vf", base_vf,
                "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                "-shortest", "-movflags", "+faststart", out_mp4,
            ]
            run_cmd(fallback_cmd, retries=1)
        else:
            raise


def concat_videos(video_list: list, out_mp4: str):
    list_file = f"{out_mp4}.txt"
    with open(list_file, "w", encoding="utf-8") as f:
        for v in video_list:
            f.write(f"file '{os.path.abspath(v)}'\n")
    try:
        run_cmd(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_file, "-c", "copy", "-movflags", "+faststart", out_mp4], retries=1)
    except RuntimeError:
        inputs = []
        for v in video_list:
            inputs += ["-i", v]
        n = len(video_list)
        streams = "".join(f"[{i}:v]setsar=1[{i}:a]" for i in range(n))
        cmd = ["ffmpeg", "-y"] + inputs + [
            "-filter_complex", f"{streams}concat=n={n}:v=1:a=1[outv][outa]",
            "-map", "[outv]", "-map", "[outa]",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", out_mp4,
        ]
        run_cmd(cmd, retries=1)
    finally:
        if os.path.exists(list_file):
            os.remove(list_file)


async def build_full_video(prefix: str, voice: str, intro_text: str, story_text: str, outro_text: str, label_text: str, out_video: str):
    ckpt_path = f"checkpoint_{prefix}.json"
    ckpt = _load_ckpt(ckpt_path)
    done_steps = set(ckpt.get("done") or [])

    def mark_done(step_name: str):
        done_steps.add(step_name)
        ckpt["done"] = sorted(done_steps)
        _save_ckpt(ckpt_path, ckpt)

    intro_mp3, story_mp3, story_srt, outro_mp3 = f"{prefix}_intro.mp3", f"{prefix}_story.mp3", f"{prefix}_story.srt", f"{prefix}_outro.mp3"
    intro_img, outro_img = f"{prefix}_intro_card.png", f"{prefix}_outro_card.png"
    story_bg = f"{prefix}_story_bg.png"
    story_img = POSTER_PATH if os.path.exists(POSTER_PATH) else create_audio_player_card(label_text, story_bg)

    create_card_with_logo("APEX AUDIO", label_text, intro_img, show_badges=True)
    create_card_with_logo("APEX AUDIO", "LIKE • SUBSCRIBE • COMMENT", outro_img, show_badges=True)

    if not ("intro_tts" in done_steps and get_media_duration(intro_mp3) > 0.2):
        await generate_tts_with_srt(intro_text, voice, intro_mp3)
        mark_done("intro_tts")
    await asyncio.sleep(2)

    if not ("story_tts" in done_steps and get_media_duration(story_mp3) > 0.2):
        await generate_tts_with_srt(story_text, voice, story_mp3, out_srt=story_srt)
        mark_done("story_tts")
    await asyncio.sleep(2)

    if not ("outro_tts" in done_steps and get_media_duration(outro_mp3) > 0.2):
        await generate_tts_with_srt(outro_text, voice, outro_mp3)
        mark_done("outro_tts")

    intro_mp4, story_mp4, outro_mp4 = f"{prefix}_intro.mp4", f"{prefix}_story.mp4", f"{prefix}_outro.mp4"
    if not ("intro_mp4" in done_steps and get_media_duration(intro_mp4) > 0.2):
        make_segment_video(intro_img, intro_mp3, intro_mp4, add_bgm=False)
        mark_done("intro_mp4")
    if not ("story_mp4" in done_steps and get_media_duration(story_mp4) > 0.2):
        make_segment_video(story_img, story_mp3, story_mp4, srt_path=story_srt, add_bgm=True)
        mark_done("story_mp4")
    if not ("outro_mp4" in done_steps and get_media_duration(outro_mp4) > 0.2):
        make_segment_video(outro_img, outro_mp3, outro_mp4, add_bgm=False)
        mark_done("outro_mp4")

    if not ("concat" in done_steps and get_media_duration(out_video) > 0.5):
        concat_videos([intro_mp4, story_mp4, outro_mp4], out_video)
        if get_media_duration(out_video) <= 0.5:
            raise RuntimeError(f"आखिरी वीडियो खाली या खराब है: {out_video}")
        mark_done("concat")

    for tmp in (intro_mp3, story_mp3, story_srt, outro_mp3, intro_img, outro_img, story_bg, intro_mp4, story_mp4, outro_mp4, ckpt_path):
        if os.path.exists(tmp) and tmp != POSTER_PATH:
            os.remove(tmp)


def upload_to_channel(token_env_name, video_path, title, description, tags, lang="hi", thumbnail_path=None):
    token_str = os.environ.get(token_env_name, "").strip() or os.environ.get("TOKEN_JSON_2", "").strip()
    if not token_str:
        raise EnvironmentError(f"GitHub Secrets में {token_env_name} नहीं मिला!")
    creds = Credentials.from_authorized_user_info(json.loads(token_str))
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
    youtube = build("youtube", "v3", credentials=creds)

    body = {
        "snippet": {
            "title": title.replace("<", "").replace(">", "").strip()[:95],
            "description": description.replace("<", "").replace(">", "").strip()[:4800],
            "tags": tags[:20],
            "categoryId": "24",
            "defaultLanguage": lang,
            "defaultAudioLanguage": lang,
        },
        "status": {"privacyStatus": UPLOAD_PRIVACY, "selfDeclaredMadeForKids": False},
    }
    media = MediaFileUpload(video_path, chunksize=5 * 1024 * 1024, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response, retries = None, 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                print(f"अपलोड हो रहा है ({lang})... {int(status.progress() * 100)}%")
                retries = 0
        except Exception as e:
            retries += 1
            if retries > MAX_STAGE_RETRIES:
                raise RuntimeError(f"अपलोड फेल हो गया: {e}")
            print(f"अपलोड में अटकाव ({e}), दोबारा कोशिश {retries}/{MAX_STAGE_RETRIES}...")
            time.sleep(8)

    vid_id = response.get("id")
    if vid_id and thumbnail_path and os.path.exists(thumbnail_path):
        try:
            retry_stage(
                "thumbnail_upload",
                lambda: youtube.thumbnails().set(videoId=vid_id, media_body=MediaFileUpload(thumbnail_path, mimetype="image/png")).execute(),
                retries=1,
                delay_sec=4.0,
            )
        except Exception as e:
            print("थंबनेल अपलोड चेतावनी:", e)
    return vid_id


def main():
    used_topics = load_history()
    base_title, raw_text, story_key = get_story_source(used_topics)
    input_script = clean_script_for_tts(raw_text)
    if not input_script:
        raise ValueError("कहानी खाली है!")

    selected_lang = os.environ.get("INPUT_LANGUAGE", "hi").strip().lower()
    if selected_lang not in ("hi", "en", "both"):
        selected_lang = "hi"

    meta = generate_metadata_and_translation(base_title, input_script)
    uploaded_any = False

    if selected_lang in ("hi", "both"):
        hi_video, hi_thumb = "output_hi.mp4", "thumb_hi.png"
        hi_hook = f"{meta['hindi_summary']} " if meta.get("hindi_summary") else ""
        full_hi_intro = f"{HINDI_INTRO} {hi_hook}".strip()
        create_card_with_logo("APEX AUDIO", f"{base_title} | HINDI AUDIO STORY", hi_thumb, size=(1280, 720), show_badges=True)
        asyncio.run(build_full_video("hi", HINDI_VOICE, full_hi_intro, meta["hindi_script"], HINDI_OUTRO, f"{base_title} | HINDI AUDIO STORY", hi_video))
        clean_hi = re.sub(r"\s*\|\s*Apex Audio\s*$", "", meta["hindi_title"], flags=re.IGNORECASE).strip()
        hi_desc = (
            f"Apex Audio में स्वागत है! 🎧🔥\n\n"
            f"📖 आज के एपिसोड में:\n{meta['hindi_summary']}\n\n"
            "आगे के एपिसोड के लिए सब्सक्राइब करें और कमेंट में बताएं कैसा लगा!\n\n"
            "#ApexAudio #HindiAudioStory #SystemStory #CultivationStory #ManhuaHindi"
        )
        hi_id = upload_to_channel(
            TOKEN_ENV_NAME, hi_video, f"{clean_hi} | Hindi | Apex Audio", hi_desc,
            ["apex audio", "hindi audio story", "system story", "cultivation story"], lang="hi", thumbnail_path=hi_thumb,
        )
        print("हिंदी वीडियो अपलोड हुआ:", hi_id)
        uploaded_any = True

    if selected_lang == "both":
        time.sleep(10)

    if selected_lang in ("en", "both"):
        en_script = meta.get("english_script") or ""
        if not _has_latin_words(en_script):
            print("अंग्रेज़ी स्क्रिप्ट नहीं मिली, इसलिए अंग्रेज़ी अपलोड छोड़ा गया।")
        else:
            en_video, en_thumb = "output_en.mp4", "thumb_en.png"
            en_hook = f"{meta['english_summary']} " if meta.get("english_summary") else ""
            full_en_intro = f"{ENGLISH_INTRO} {en_hook}".strip()
            create_card_with_logo("APEX AUDIO", f"{base_title} | ENGLISH AUDIO STORY", en_thumb, size=(1280, 720), show_badges=True)
            asyncio.run(build_full_video("en", ENGLISH_VOICE, full_en_intro, en_script, ENGLISH_OUTRO, f"{base_title} | ENGLISH AUDIO STORY", en_video))
            clean_en = re.sub(r"\s*\|\s*Apex Audio\s*$", "", meta["english_title"], flags=re.IGNORECASE).strip()
            en_desc = (
                f"Welcome to Apex Audio! 🎧🔥\n\n"
                f"📖 What happens in this episode:\n{meta['english_summary']}\n\n"
                "Subscribe to Apex Audio and tell us in the comments if you want any improvements!\n\n"
                "#ApexAudio #EnglishAudioStory #SystemStory #CultivationStory #Manhua"
            )
            en_id = upload_to_channel(
                TOKEN_ENV_NAME, en_video, f"{clean_en} | English | Apex Audio", en_desc,
                ["apex audio", "english audio story", "system story", "cultivation story"], lang="en", thumbnail_path=en_thumb,
            )
            print("अंग्रेज़ी वीडियो अपलोड हुआ:", en_id)
            uploaded_any = True

    if uploaded_any and story_key and story_key not in used_topics:
        used_topics.append(story_key)
        save_history(used_topics)


if __name__ == "__main__":
    main()

