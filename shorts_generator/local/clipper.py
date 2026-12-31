"""Local clipping: ffmpeg subclip + OpenCV face-aware vertical crop + viral Shorts overlays.

Three stages per highlight:
  1. Cut the source video to [start, end] with ffmpeg (re-encoded, audio kept).
  2. Reframe the cut to the target aspect ratio (1080x1920):
       - Face-tracking crop with dead-zone smoothing (talking heads / podcasts)
       - Pro darkened blurred-letterbox with border & shadow (screen shares / B-roll)
     Plus viral overlays:
       - Thin top retention progress bar
       - Opening 2.8s scroll-stopper hook banner (top safe zone)
       - Animated Hormozi-style word-by-word captions (Shorts safe zone)
  3. Final FFmpeg polish pass: subtle contrast/saturation/sharpness, -14 LUFS
     audio normalization (when audio is present), yuv420p + faststart for mobile.
"""
import os
import random
import subprocess
from typing import Dict, List, Optional, Tuple

from ..config import LOCAL_OUTPUT_DIR


def _env_flag(name: str, default: bool = True) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() not in ("0", "false", "no", "off")


def _ratio(aspect_ratio: str) -> float:
    """Parse '9:16' → 9/16, '1:1' → 1.0."""
    try:
        w, h = aspect_ratio.split(":")
        return float(w) / float(h)
    except (ValueError, ZeroDivisionError):
        return 9.0 / 16.0


def _cut_subclip(source_path: str, start: float, end: float, out_path: str) -> str:
    """ffmpeg -ss start -to end → high quality re-encoded mp4 with audio."""
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", source_path,
        "-ss", f"{start:.3f}",
        "-to", f"{end:.3f}",
        "-c:v", "libx264", "-preset", "slow", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k",
        out_path,
    ]
    subprocess.run(cmd, check=True)
    return out_path


def _get_words_for_clip(transcript: Optional[Dict], clip_start: float, clip_end: float) -> List[Dict]:
    """Extract word-level timestamps for a clip's time range, rebased to clip-local time."""
    if not transcript:
        return []
    segments = transcript.get("segments", [])
    words = []
    for seg in segments:
        seg_start = float(seg.get("start", 0))
        seg_end = float(seg.get("end", 0))
        # Skip segments entirely outside the clip range
        if seg_end < clip_start or seg_start > clip_end:
            continue
        seg_words = seg.get("words", [])
        if seg_words:
            for w in seg_words:
                ws = float(w.get("start", 0))
                we = float(w.get("end", 0))
                if ws >= clip_start - 0.1 and we <= clip_end + 0.5:
                    words.append({
                        "start": ws - clip_start,
                        "end": we - clip_start,
                        "word": w.get("word", ""),
                    })
        else:
            # Fallback: split segment text evenly across its duration
            text = seg.get("text", "").strip()
            if not text:
                continue
            text_words = text.split()
            effective_start = max(seg_start, clip_start)
            effective_end = min(seg_end, clip_end)
            if effective_end <= effective_start or not text_words:
                continue
            word_dur = (effective_end - effective_start) / len(text_words)
            for i, tw in enumerate(text_words):
                ws = effective_start + i * word_dur
                we = ws + word_dur
                words.append({
                    "start": ws - clip_start,
                    "end": we - clip_start,
                    "word": tw,
                })
    return words


def _has_audio_stream(media_path: str) -> bool:
    """Return True if media_path contains at least one audio stream (via ffprobe)."""
    try:
        proc = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-select_streams", "a:0",
                "-show_entries", "stream=codec_type",
                "-of", "csv=p=0",
                media_path,
            ],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return proc.returncode == 0 and "audio" in (proc.stdout or "").lower()
    except Exception:
        return True


def _build_subtitle_groups(words: List[Dict], max_words_per_group: int = 3) -> List[Dict]:
    """Group words into punchy Shorts-style 2-3 word display lines."""
    groups = []
    i = 0
    while i < len(words):
        chunk = words[i:i + max_words_per_group]
        groups.append({
            "start": chunk[0]["start"],
            "end": chunk[-1]["end"],
            "words": chunk,
        })
        i += max_words_per_group
    return groups


def _is_devanagari(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097f" for ch in (text or ""))


def _format_caption_word(word: str) -> str:
    """Uppercase English words for punchy Shorts captions; keep Hindi/Devanagari as-is."""
    clean = (word or "").strip()
    if not clean:
        return ""
    return clean if _is_devanagari(clean) else clean.upper()


_FONT_CACHE: Dict[Tuple[int, bool], object] = {}


def _get_subtitle_font(size: int = 64, prefer_hindi: bool = False):
    """Load and cache a bold font supporting English and Hindi (Devanagari).

    Uses PIL/Pillow TrueType font loading with a Windows + cross-platform fallback chain.
    """
    key = (int(size), bool(prefer_hindi))
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached

    from PIL import ImageFont

    if prefer_hindi:
        font_candidates = [
            r"C:\Windows\Fonts\NirmalaB.ttf",
            r"C:\Windows\Fonts\Nirmala.ttc",
            r"C:\Windows\Fonts\mangal.ttf",
            r"C:\Windows\Fonts\NotoSansDevanagari-Bold.ttf",
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\arial.ttf",
        ]
    else:
        font_candidates = [
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\segoeuib.ttf",
            r"C:\Windows\Fonts\impact.ttf",
            r"C:\Windows\Fonts\NirmalaB.ttf",
            r"C:\Windows\Fonts\Nirmala.ttc",
            r"C:\Windows\Fonts\arial.ttf",
        ]
    for font_path in font_candidates:
        if os.path.exists(font_path):
            try:
                font = ImageFont.truetype(font_path, size)
                _FONT_CACHE[key] = font
                return font
            except Exception:
                continue
    font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


def _composite_strip(frame, strip_bgr, strip_alpha, y0: int, opacity: float = 1.0):
    """Fast alpha-composite of a pre-rendered (H, W, 3) BGR strip onto frame[y0:y0+H, :]."""
    h = strip_bgr.shape[0]
    y1 = min(frame.shape[0], y0 + h)
    if y1 <= y0:
        return
    rh = y1 - y0
    roi = frame[y0:y1]
    a = strip_alpha[:rh] * opacity if opacity < 0.999 else strip_alpha[:rh]
    blended = roi + (strip_bgr[:rh] - roi) * a
    frame[y0:y1] = blended.clip(0, 255).astype(frame.dtype)


def _pil_strip_to_arrays(pil_img, np_module):
    """Convert an RGBA PIL strip into float32 (bgr, alpha) arrays for ultra-fast compositing."""
    arr = np_module.asarray(pil_img, dtype=np_module.float32)
    bgr = arr[:, :, [2, 1, 0]]
    alpha = arr[:, :, 3:4] * (1.0 / 255.0)
    return bgr, alpha


# Curated cohesive creator overlay themes:
# (banner_outline_rgba, bar_fill_bgr, bar_tip_bgr, caption_active_rgba, caption_pill_rgba)
_OVERLAY_PALETTES = [
    ((255, 220, 0, 240), (0, 225, 255), (255, 235, 0), (255, 230, 0, 255), (12, 12, 18, 205)),       # Viral Gold
    ((0, 220, 255, 240), (255, 215, 0), (140, 255, 255), (70, 235, 255, 255), (10, 18, 28, 205)),    # Electric Cyan
    ((80, 245, 160, 240), (150, 240, 80), (220, 255, 180), (95, 255, 165, 255), (10, 22, 16, 205)),  # Mint Neon
    ((255, 140, 65, 240), (65, 145, 255), (120, 215, 255), (255, 175, 70, 255), (24, 14, 10, 205)),  # Warm Amber
    ((185, 255, 65, 240), (65, 255, 185), (180, 255, 230), (195, 255, 70, 255), (14, 20, 10, 205)),  # Crisp Lime
]
_PALETTE_DECK: List[int] = []


def _next_overlay_palette():
    """Return a cohesive overlay theme from a non-repeating shuffled deck."""
    global _PALETTE_DECK
    if not _PALETTE_DECK:
        _PALETTE_DECK = list(range(len(_OVERLAY_PALETTES)))
        random.shuffle(_PALETTE_DECK)
    return _OVERLAY_PALETTES[_PALETTE_DECK.pop()]


def _draw_progress_bar(
    frame,
    frame_time: float,
    total_duration: float,
    out_w: int,
    cv2_module,
    bar_fill_bgr=(0, 225, 255),
    bar_tip_bgr=(255, 235, 0),
):
    """Draw a sleek 6px top retention progress bar."""
    if total_duration <= 0:
        return
    pct = max(0.0, min(1.0, frame_time / total_duration))
    bar_h = 6
    fill_w = max(0, int(out_w * pct))
    cv2_module.rectangle(frame, (0, 0), (out_w, bar_h), (35, 35, 45), -1)
    if fill_w > 0:
        cv2_module.rectangle(frame, (0, 0), (fill_w, bar_h), bar_fill_bgr, -1)
        tip_x0 = max(0, fill_w - 18)
        cv2_module.rectangle(frame, (tip_x0, 0), (fill_w, bar_h), bar_tip_bgr, -1)


def _wrap_banner_lines(text: str, draw, font, max_width: int, max_lines: int = 2) -> List[str]:
    """Wrap headline text into at most max_lines fitting within max_width."""
    words = [w for w in (text or "").replace("#Shorts", "").replace("#shorts", "").split() if w]
    if not words:
        return []
    lines: List[str] = []
    current: List[str] = []
    for w in words:
        trial = " ".join(current + [w])
        bbox = draw.textbbox((0, 0), trial, font=font)
        if (bbox[2] - bbox[0]) <= max_width or not current:
            current.append(w)
        else:
            lines.append(" ".join(current))
            if len(lines) >= max_lines - 1:
                break
            current = [w]
    else:
        if current:
            lines.append(" ".join(current))
        return lines[:max_lines]

    # Rebuild remainder accurately without .index() ambiguity
    used = sum(len(ln.split()) for ln in lines)
    tail = words[used:]
    if tail:
        tail_str = " ".join(tail)
        while tail and (draw.textbbox((0, 0), tail_str, font=font)[2] > max_width):
            tail.pop()
            tail_str = " ".join(tail) + ("…" if tail else "")
        if tail_str:
            lines.append(tail_str)
    return lines[:max_lines]


def _render_hook_banner_strip(hook_title: str, out_w: int, outline_rgba=(255, 220, 0, 240)):
    """Pre-render the opening hook banner as a tight RGBA strip -> (bgr, alpha, y0) or None."""
    clean_title = (hook_title or "").replace("#Shorts", "").replace("#shorts", "").strip()
    if not clean_title:
        return None
    if not _is_devanagari(clean_title):
        clean_title = clean_title.upper()

    try:
        from PIL import Image, ImageDraw
        import numpy as np
    except ImportError:
        return None

    prefer_hi = _is_devanagari(clean_title)
    max_text_w = out_w - 170
    font_size = 50
    font = _get_subtitle_font(font_size, prefer_hindi=prefer_hi)
    probe_img = Image.new("RGBA", (out_w, 300), (0, 0, 0, 0))
    probe_draw = ImageDraw.Draw(probe_img)
    lines = _wrap_banner_lines(clean_title, probe_draw, font, max_text_w, max_lines=2)
    if not lines:
        return None

    max_line_w = max(probe_draw.textbbox((0, 0), ln, font=font)[2] for ln in lines)
    if max_line_w > max_text_w and max_line_w > 0:
        font_size = max(32, int(font_size * (max_text_w / max_line_w)))
        font = _get_subtitle_font(font_size, prefer_hindi=prefer_hi)
        lines = _wrap_banner_lines(clean_title, probe_draw, font, max_text_w, max_lines=2)

    line_metrics = []
    for ln in lines:
        bb = probe_draw.textbbox((0, 0), ln, font=font, stroke_width=3)
        line_metrics.append((ln, bb[2] - bb[0], bb[3] - bb[1]))

    line_gap = 12
    total_text_h = sum(h for _, _, h in line_metrics) + line_gap * (len(line_metrics) - 1)
    max_w = max(w for _, w, _ in line_metrics)

    pad_x, pad_y = 42, 26
    pill_w = min(out_w - 80, max_w + pad_x * 2)
    pill_h = total_text_h + pad_y * 2
    pill_x0 = (out_w - pill_w) // 2
    pill_x1 = pill_x0 + pill_w
    strip_h = pill_h + 12

    strip_img = Image.new("RGBA", (out_w, strip_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(strip_img)
    draw.rounded_rectangle(
        [pill_x0, 4, pill_x1, 4 + pill_h],
        radius=26,
        fill=(12, 14, 24, 205),
        outline=outline_rgba,
        width=4,
    )

    cur_y = 4 + pad_y
    for ln, lw, lh in line_metrics:
        lx = (out_w - lw) // 2
        draw.text(
            (lx, cur_y),
            ln,
            font=font,
            fill=(255, 255, 255, 255),
            stroke_width=3,
            stroke_fill=(0, 0, 0, 255),
        )
        cur_y += lh + line_gap

    bgr, alpha = _pil_strip_to_arrays(strip_img, np)
    return (bgr, alpha, 185)


def _draw_hook_banner(frame, frame_time: float, banner_cache, out_w: int, out_h: int, banner_duration: float = 2.8):
    """Composite the pre-rendered hook banner with smooth fade-out over its last 0.6s."""
    if not banner_cache or frame_time > banner_duration:
        return
    fade_start = max(1.0, banner_duration - 0.6)
    opacity = 1.0 if frame_time <= fade_start else max(0.0, 1.0 - (frame_time - fade_start) / 0.6)
    if opacity <= 0.02:
        return
    bgr, alpha, y0 = banner_cache
    _composite_strip(frame, bgr, alpha, y0, opacity=opacity)


def _render_subtitle_strip(
    words: List[Dict],
    active_idx: int,
    out_w: int,
    out_h: int,
    active_rgba=(255, 230, 0, 255),
    pill_rgba=(12, 12, 18, 205),
    y_ratio: float = 0.72,
):
    """Pre-render a tight RGBA strip for a 2-3 word caption state -> (bgr, alpha, y0) or None."""
    try:
        from PIL import Image, ImageDraw
        import numpy as np
    except ImportError:
        return None

    display_words = [_format_caption_word(w.get("word", "")) for w in words]
    valid = [(idx, dw) for idx, dw in enumerate(display_words) if dw]
    if not valid:
        return None

    prefer_hi = any(_is_devanagari(dw) for _, dw in valid)
    max_chunk_w = out_w - 120
    font_size = 68
    spacing = 24
    stroke_w = 7

    probe = Image.new("RGBA", (out_w, 220), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(probe)

    def _measure(size: int):
        f_base = _get_subtitle_font(size, prefer_hindi=prefer_hi)
        f_pop = _get_subtitle_font(int(round(size * 1.10)), prefer_hindi=prefer_hi)
        items = []
        tot_w = 0
        for idx, dw in valid:
            is_active = (idx == active_idx)
            cur_f = f_pop if is_active else f_base
            bb = pdraw.textbbox((0, 0), dw, font=cur_f, stroke_width=stroke_w)
            tw = bb[2] - bb[0]
            th = bb[3] - bb[1]
            items.append((idx, dw, cur_f, is_active, tw, th, bb[1]))
            tot_w += tw + spacing
        tot_w -= spacing
        return items, tot_w

    metrics, total_w = _measure(font_size)
    if total_w > max_chunk_w and total_w > 0:
        font_size = max(40, int(font_size * (max_chunk_w / total_w)))
        spacing = max(14, int(spacing * (max_chunk_w / total_w)))
        metrics, total_w = _measure(font_size)

    strip_h = 180
    strip_cy = strip_h // 2
    cursor_x = max(40, (out_w - total_w) // 2)

    strip_img = Image.new("RGBA", (out_w, strip_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(strip_img)

    for idx, dw, cur_f, is_active, tw, th, top_offset in metrics:
        wy = strip_cy - (th // 2) - top_offset

        if is_active:
            px0 = cursor_x - 14
            py0 = strip_cy - (th // 2) - 10
            px1 = cursor_x + tw + 14
            py1 = strip_cy + (th // 2) + 12
            draw.rounded_rectangle(
                [px0, py0, px1, py1],
                radius=16,
                fill=pill_rgba,
            )
            color = active_rgba
        elif active_idx > idx:
            color = (255, 255, 255, 255)
        else:
            color = (224, 224, 232, 235)

        draw.text((cursor_x + 4, wy + 5), dw, font=cur_f, fill=(0, 0, 0, 175))
        draw.text(
            (cursor_x, wy),
            dw,
            font=cur_f,
            fill=color,
            stroke_width=stroke_w,
            stroke_fill=(0, 0, 0, 255),
        )
        cursor_x += tw + spacing

    bgr, alpha = _pil_strip_to_arrays(strip_img, np)
    y0 = max(0, int(out_h * y_ratio) - strip_cy)
    return (bgr, alpha, y0)


def _draw_animated_subtitles(frame, frame_time: float, subtitle_groups: List[Dict],
                              out_w: int, out_h: int, cv2_module,
                              strip_cache: Optional[Dict] = None,
                              active_rgba=(255, 230, 0, 255),
                              pill_rgba=(12, 12, 18, 205),
                              y_ratio: float = 0.72):
    """Draw cached Hormozi-style animated word-by-word captions in the Shorts safe zone."""
    active_group_idx = -1
    active_group = None
    for gi, grp in enumerate(subtitle_groups):
        if grp["start"] - 0.12 <= frame_time <= grp["end"] + 0.18:
            active_group_idx = gi
            active_group = grp
            break

    if not active_group:
        return

    words = active_group["words"]
    if not words:
        return

    active_idx = -1
    for wi, w_data in enumerate(words):
        if w_data["start"] - 0.04 <= frame_time <= w_data["end"] + 0.12:
            active_idx = wi
            break
    if active_idx == -1:
        # Between words: keep spoken state for words already finished
        past = [wi for wi, w_data in enumerate(words) if frame_time > w_data["end"]]
        active_idx = (past[-1] + 1) if past else -1

    cache_key = (active_group_idx, active_idx)
    if strip_cache is not None and cache_key in strip_cache:
        entry = strip_cache[cache_key]
    else:
        entry = _render_subtitle_strip(
            words,
            active_idx,
            out_w,
            out_h,
            active_rgba=active_rgba,
            pill_rgba=pill_rgba,
            y_ratio=y_ratio,
        )
        if strip_cache is not None:
            strip_cache[cache_key] = entry

    if entry:
        bgr, alpha, y0 = entry
        _composite_strip(frame, bgr, alpha, y0, opacity=1.0)


def _reframe_vertical(in_path: str, out_path: str, aspect_ratio: str,
                       clip_words: Optional[List[Dict]] = None,
                       hook_title: str = "") -> str:
    """Smart vertical reframing (9:16) with hook banner, animated captions & pro polish.

    1. Talking head / podcast (faces in >=40% of samples): smooth face-tracking crop
       with dead-zone hysteresis and cubic upscaling.
    2. Screen share / B-roll / tech demos: darkened blurred 9:16 backdrop with clean
       subtle border and soft shadow around the full 16:9 frame.
    3. Overlays: thin top progress bar, 2.8s opening hook banner, Hormozi-style
       2-3 word animated captions in Shorts safe zone.
    4. Final FFmpeg pass: subtle color/clarity polish, -14 LUFS loudness normalization,
       H.264 High yuv420p + faststart for instant mobile playback.
    """
    try:
        import cv2  # type: ignore
        import numpy as np  # type: ignore
    except ImportError as e:
        raise RuntimeError(
            "opencv-python is required for --mode local. Install it with:\n"
            "    pip install -r requirements-local.txt"
        ) from e

    enable_captions = _env_flag("SHORT_ENABLE_CAPTIONS", True)
    enable_banner = _env_flag("SHORT_ENABLE_HOOK_BANNER", True)

    target_ratio = _ratio(aspect_ratio)
    cap = cv2.VideoCapture(in_path)
    if not cap.isOpened():
        raise RuntimeError(f"could not open {in_path}")

    src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0

    # Target 9:16 vertical resolution in true 1080x1920 Full HD (YouTube Shorts Native Quality)
    out_w = 1080
    out_h = 1920

    face_cascade = None
    if hasattr(cv2, "CascadeClassifier") and hasattr(cv2, "data") and hasattr(cv2.data, "haarcascades"):
        try:
            face_cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        except Exception:
            face_cascade = None

    # Build punchy 2-3 word subtitle groups from word-level timestamps
    subtitle_groups = _build_subtitle_groups(clip_words or [], max_words_per_group=3) if enable_captions else []
    has_subtitles = len(subtitle_groups) > 0
    if has_subtitles:
        print(f"    [subtitles] {len(subtitle_groups)} punchy word groups ready for animated burn-in", flush=True)

    # Sample the clip to decide the best mode: Speaker-Focus Crop vs Smart Blurred Background
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    total_duration = (total_frames / fps) if fps > 0 else 0.0
    sample_stride = max(1, total_frames // 20)
    face_detected_count = 0
    sampled_count = 0

    if face_cascade and not face_cascade.empty():
        cur_f = 0
        while cur_f < total_frames and sampled_count < 20:
            cap.set(cv2.CAP_PROP_POS_FRAMES, cur_f)
            ret, s_frame = cap.read()
            if not ret:
                break
            sampled_count += 1
            gray = cv2.cvtColor(s_frame, cv2.COLOR_BGR2GRAY)
            faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60))
            if len(faces) > 0:
                face_detected_count += 1
            cur_f += sample_stride

    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)

    use_face_crop = (face_cascade is not None and not face_cascade.empty()) and ((face_detected_count / max(1, sampled_count)) >= 0.40)
    print(f"    [reframe] mode={'face-track' if use_face_crop else 'pro-blurred-letterbox'} ({face_detected_count}/{sampled_count} face hits)", flush=True)

    silent_path = out_path + ".silent.mp4"
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    writer = cv2.VideoWriter(silent_path, fourcc, fps, (out_w, out_h))

    # For face crop mode:
    crop_h = src_h
    crop_w = int(crop_h * target_ratio)
    crop_w = max(2, crop_w - (crop_w % 2))
    dead_zone = src_w * 0.035

    last_center: Optional[Tuple[int, int]] = None
    smoothing = 0.10
    frame_idx = 0

    # Pick a non-repeating shuffled visual theme per clip (cohesive banner, bar & captions)
    banner_outline_rgba, bar_fill_bgr, bar_tip_bgr, caption_active_rgba, caption_pill_rgba = _next_overlay_palette()
    banner_cache = _render_hook_banner_strip(hook_title, out_w, outline_rgba=banner_outline_rgba) if (enable_banner and hook_title) else None
    banner_duration = round(random.uniform(2.35, 3.10), 2)
    caption_y_ratio = round(random.uniform(0.70, 0.74), 3)
    subtitle_cache: Dict = {}

    # Precompute center-crop window for fast aspect-preserving bokeh background
    bg_target_ratio = out_w / out_h
    if (src_w / src_h) > bg_target_ratio:
        bg_crop_h = src_h
        bg_crop_w = int(src_h * bg_target_ratio)
        bg_cx0 = (src_w - bg_crop_w) // 2
        bg_cy0 = 0
    else:
        bg_crop_w = src_w
        bg_crop_h = int(src_w / bg_target_ratio)
        bg_cx0 = 0
        bg_cy0 = (src_h - bg_crop_h) // 2
    blur_small_w, blur_small_h = out_w // 8, out_h // 8

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        frame_time = frame_idx / fps

        if use_face_crop:
            # Smooth face tracking crop with dead-zone hysteresis to eliminate micro-jitter
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(50, 50))
            if len(faces) > 0:
                x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
                cx = x + w // 2
                cy = y + h // 2
                if last_center is None:
                    last_center = (cx, cy)
                else:
                    lx, ly = last_center
                    if abs(cx - lx) > dead_zone:
                        lx = int(lx + (cx - lx) * smoothing)
                    if abs(cy - ly) > dead_zone:
                        ly = int(ly + (cy - ly) * smoothing)
                    last_center = (lx, ly)
            if last_center is None:
                last_center = (src_w // 2, src_h // 2)

            cx, _ = last_center
            x0 = max(0, min(src_w - crop_w, cx - crop_w // 2))
            cropped = frame[0:crop_h, x0:x0 + crop_w]
            final_frame = cv2.resize(cropped, (out_w, out_h), interpolation=cv2.INTER_CUBIC)
        else:
            # Pro Darkened Blurred Background Mode (8x downscaled bokeh = ~60x faster, same smooth look)
            bg_src = frame[bg_cy0:bg_cy0 + bg_crop_h, bg_cx0:bg_cx0 + bg_crop_w]
            bg_small = cv2.resize(bg_src, (blur_small_w, blur_small_h), interpolation=cv2.INTER_AREA)
            bg_small = cv2.GaussianBlur(bg_small, (17, 17), 0)
            blurred_bg = cv2.resize(bg_small, (out_w, out_h), interpolation=cv2.INTER_LINEAR)
            blurred_bg = cv2.convertScaleAbs(blurred_bg, alpha=0.55, beta=0)

            # Foreground: full 16:9 frame centered with subtle shadow + crisp border
            fg_w = out_w
            fg_h = int(src_h * (out_w / src_w))
            fg_resized = cv2.resize(frame, (fg_w, fg_h), interpolation=cv2.INTER_CUBIC)
            y_offset = (out_h - fg_h) // 2

            # Soft drop shadow strip above & below foreground
            shadow_h = 22
            top_s0 = max(0, y_offset - shadow_h)
            bot_s1 = min(out_h, y_offset + fg_h + shadow_h)
            blurred_bg[top_s0:y_offset, 0:out_w] = cv2.convertScaleAbs(
                blurred_bg[top_s0:y_offset, 0:out_w], alpha=0.45, beta=0
            )
            blurred_bg[y_offset + fg_h:bot_s1, 0:out_w] = cv2.convertScaleAbs(
                blurred_bg[y_offset + fg_h:bot_s1, 0:out_w], alpha=0.45, beta=0
            )

            blurred_bg[y_offset:y_offset + fg_h, 0:out_w] = fg_resized
            # Subtle 3px light border line separating foreground from darkened backdrop
            cv2.line(blurred_bg, (0, y_offset), (out_w, y_offset), (220, 225, 235), 3)
            cv2.line(blurred_bg, (0, y_offset + fg_h - 1), (out_w, y_offset + fg_h - 1), (220, 225, 235), 3)
            final_frame = blurred_bg

        # Viral overlays: opening hook banner + animated word captions + retention progress bar
        if banner_cache and frame_time <= banner_duration:
            _draw_hook_banner(final_frame, frame_time, banner_cache, out_w, out_h, banner_duration=banner_duration)
        if has_subtitles:
            _draw_animated_subtitles(
                final_frame,
                frame_time,
                subtitle_groups,
                out_w,
                out_h,
                cv2,
                strip_cache=subtitle_cache,
                active_rgba=caption_active_rgba,
                pill_rgba=caption_pill_rgba,
                y_ratio=caption_y_ratio,
            )
        _draw_progress_bar(final_frame, frame_time, total_duration, out_w, cv2, bar_fill_bgr=bar_fill_bgr, bar_tip_bgr=bar_tip_bgr)

        writer.write(final_frame)
        frame_idx += 1

    cap.release()
    writer.release()

    # Final FFmpeg polish + mux audio with -14 LUFS loudness normalization & clean container metadata
    has_audio = _has_audio_stream(in_path)
    contrast = round(random.uniform(1.02, 1.05), 2)
    saturation = round(random.uniform(1.05, 1.09), 2)
    video_filter = f"eq=contrast={contrast}:saturation={saturation}:brightness=0.01,unsharp=5:5:0.35:3:3:0.0"

    base_cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", silent_path,
        "-i", in_path,
        "-map_metadata", "-1",
        "-vf", video_filter,
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-profile:v", "high", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-map", "0:v:0",
    ]
    if has_audio:
        cmd = base_cmd + [
            "-map", "1:a:0?",
            "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
            "-c:a", "aac", "-b:a", "192k",
            "-shortest",
            out_path,
        ]
    else:
        cmd = base_cmd + ["-shortest", out_path]

    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError:
        if has_audio:
            # Safe fallback without loudnorm if audio stream rejects filter
            fallback_cmd = base_cmd + [
                "-map", "1:a:0?",
                "-c:a", "aac", "-b:a", "192k",
                "-shortest",
                out_path,
            ]
            subprocess.run(fallback_cmd, check=True)
        else:
            raise
    finally:
        try:
            os.remove(silent_path)
        except Exception:
            pass
    return out_path


def _safe_remove(path: str, max_retries: int = 5, delay: float = 0.5):
    """Safely remove a file on Windows handling lingering file handle locks."""
    import time
    for _ in range(max_retries):
        try:
            if os.path.exists(path):
                os.remove(path)
            return
        except OSError:
            time.sleep(delay)
    # If still locked, don't crash the pipeline
    try:
        if os.path.exists(path):
            os.remove(path)
    except Exception:
        pass


def crop_clip_local(
    source_path: str,
    start_time: float,
    end_time: float,
    aspect_ratio: str,
    out_path: str,
    clip_words: Optional[List[Dict]] = None,
    hook_title: str = "",
) -> str:
    """Cut + reframe one highlight with hook banner & animated captions, returning the local mp4 path."""
    cut_path = out_path + ".cut.mp4"
    try:
        _cut_subclip(source_path, start_time, end_time, cut_path)
        _reframe_vertical(cut_path, out_path, aspect_ratio, clip_words=clip_words, hook_title=hook_title)
    finally:
        _safe_remove(cut_path)
    return out_path


def crop_highlights_local(
    source_path: str,
    highlights: List[Dict],
    aspect_ratio: str = "9:16",
    out_dir: Optional[str] = None,
    transcript: Optional[Dict] = None,
) -> List[Dict]:
    out_dir = out_dir or LOCAL_OUTPUT_DIR
    os.makedirs(out_dir, exist_ok=True)
    results: List[Dict] = []
    for i, h in enumerate(highlights, 1):
        out_path = os.path.join(out_dir, f"short_{i:02d}.mp4")
        clip_start = float(h["start_time"])
        clip_end = float(h["end_time"])
        hook_title = (h.get("banner_text") or h.get("title") or "").strip()

        # Extract word-level timestamps for this clip's time range
        clip_words = _get_words_for_clip(transcript, clip_start, clip_end)

        print(f"[clip/local] {i}/{len(highlights)}: {h.get('title', '(untitled)')} ({len(clip_words)} words for captions)", flush=True)
        try:
            crop_clip_local(
                source_path,
                clip_start,
                clip_end,
                aspect_ratio,
                out_path,
                clip_words=clip_words,
                hook_title=hook_title,
            )
            results.append({**h, "clip_url": out_path})
        except Exception as e:
            print(f"[clip/local] {i} failed: {e}", flush=True)
            results.append({**h, "clip_url": None, "error": str(e)})
    return results
