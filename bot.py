
def make_subtitle_frame(phrase, font, highlight=True):
    img = Image.new("RGBA", (1080, 340), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    words = phrase.split()
    lines = []
    cur = ""
    for w in words:
        test = (cur + " " + w).strip()
        if len(test) <= 18:
            cur = test
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lines = lines[:2]

    line_h = 88
    total_h = len(lines) * line_h
    start_y = (340 - total_h) // 2 + line_h // 2

    box_top = max(20, start_y - line_h // 2 - 22)
    box_bot = min(320, start_y + (len(lines) - 1) * line_h + line_h // 2 + 22)
    draw.rounded_rectangle(
        [90, box_top, 990, box_bot],
        radius=28,
        fill=(10, 10, 16, 175),
    )

    text_color = "#FFD700" if highlight else "#FFFFFF"
    for idx, line in enumerate(lines):
        y = start_y + idx * line_h
        draw.text(
            (540, y),
            line,
            font=font,
            fill=text_color,
            anchor="mm",
            stroke_width=4,
            stroke_fill="#000000",
        )
    return np.array(img)


def upload_to_channel(token_env_name, channel_label, video_path, title, description, tags):
    token_str = os.environ.get(token_env_name, "").strip()
    if not token_str:
        print(f"[{channel_label}] {token_env_name} secret missing, skipping.")
        return
    try:
        token_info = json.loads(token_str)
        creds = Credentials.from_authorized_user_info(token_info)
        youtube = build("youtube", "v3", credentials=creds)
        body = {
            "snippet": {
                "title": title[:95],
                "description": description,
                "tags": tags,
                "categoryId": "22",
            },
            "status": {
                "privacyStatus": "public",
                "selfDeclaredMadeForKids": False,
            },
        }
        media = MediaFileUpload(video_path, chunksize=-1, resumable=True)
        request = youtube.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media,
        )
        response = None
        while response is None:
            _, response = request.next_chunk()
        print(f"[{channel_label}] Uploaded! Video ID:", response.get("id"))
    except Exception as e:
        print(f"[{channel_label}] Upload error:", e)


def main():
    used_topics = load_history()
    content = get_ai_content(used_topics)
    topic = content["topic"]
    search_q = content["search"]
    script = content["script"]
    paragraphs = [p.strip() for p in script.split("\n") if p.strip()]

    part_files = asyncio.run(generate_expressive_voice(paragraphs))
    audio_clips = []
    para_timings = []
    cur_t = 0.0
    for idx, pf in enumerate(part_files):
        ac = AudioFileClip(pf)
        audio_clips.append(ac)
        para_timings.append((paragraphs[idx], cur_t, cur_t + ac.duration))
        cur_t += ac.duration
        if idx < len(part_files) - 1:
            sil = make_silence_clip(0.28)
            audio_clips.append(sil)
            cur_t += 0.28

    voice_audio = concatenate_audioclips(audio_clips)
    total_dur = voice_audio.duration + 0.5
    bgm = generate_ambient_bgm(total_dur)
    final_audio = CompositeAudioClip([voice_audio, bgm]).set_duration(total_dur)

    pixabay_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    clip_paths = download_pixabay_clips(pixabay_key, search_q, count=8)

    if clip_paths:
        seg_dur = total_dur / len(clip_paths)
        bg_clips = []
        for cp in clip_paths:
            try:
                bg_clips.append(format_vertical_clip(cp, seg_dur))
            except Exception as e:
                print("Clip skip:", e)
        if bg_clips:
            bg_video = concatenate_videoclips(bg_clips, method="compose").set_duration(total_dur)
        else:
            bg_video = ColorClip((1080, 1920), color=(15, 18, 28)).set_duration(total_dur)
    else:
        bg_video = ColorClip((1080, 1920), color=(15, 18, 28)).set_duration(total_dur)

    dark_overlay = ColorClip((1080, 1920), color=(0, 0, 0)).set_opacity(0.32).set_duration(total_dur)
    header_clip = ImageClip(make_header_badge()).set_position(("center", 110)).set_duration(total_dur)

    font_path = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
    if not os.path.exists(font_path):
        font_path = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"
    try:
        sub_font = ImageFont.truetype(font_path, 54)
    except Exception:
        sub_font = ImageFont.load_default()

    sub_clips = []
    for para_text, p_start, p_end in para_timings:
        words = para_text.split()
        chunks = [" ".join(words[i : i + 4]) for i in range(0, len(words), 4)]
        if not chunks:
            continue
        c_dur = (p_end - p_start) / len(chunks)
        for c_idx, chunk in enumerate(chunks):
            frame = make_subtitle_frame(chunk, sub_font, highlight=(c_idx % 2 == 0))
            ic = (
                ImageClip(frame)
                .set_start(p_start + c_idx * c_dur)
                .set_duration(c_dur)
                .set_position(("center", 1280))
            )
            sub_clips.append(ic)

    final_video = CompositeVideoClip(
        [bg_video, dark_overlay, header_clip] + sub_clips,
        size=(1080, 1920),
    ).set_audio(final_audio).set_duration(total_dur)

    output_file = "final_short.mp4"
    final_video.write_videofile(
        output_file,
        fps=30,
        codec="libx264",
        audio_codec="aac",
        threads=4,
    )

    clean_title = paragraphs[0].replace("?", "").strip()
    if len(clean_title) > 65:
        clean_title = " ".join(clean_title.split()[:9])
    yt_title = f"{clean_title} #shorts #motivation #money"
    yt_desc = (
        f"{script}\n\n"
        "#shorts #youtubeshorts #hindishorts #moneymindset #success #wealth"
    )
    yt_tags = ["shorts", "hindi motivation", "money mindset", "success", "wealth"]

    # Channel 1: Money Mind Hindi (TOKEN_JSON)
    upload_to_channel("TOKEN_JSON", "Channel 1 (Money Mind Hindi)", output_file, yt_title, yt_desc, yt_tags)

    # Channel 2: Realm of Legends (TOKEN_JSON_2)
    upload_to_channel("TOKEN_JSON_2", "Channel 2 (Realm of Legends)", output_file, yt_title, yt_desc, yt_tags)

    used_topics.append(topic)
    save_history(used_topics)


if __name__ == "__main__":
    main()
