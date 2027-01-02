"""Local YouTube download via yt-dlp.

Returns a local mp4 path so the rest of the local pipeline can read it
directly off disk.
"""
import os
import re
import shutil
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from typing import Dict, Optional

from ..config import LOCAL_OUTPUT_DIR


def _import_ytdlp():
    try:
        import yt_dlp  # type: ignore
    except ImportError as e:
        raise RuntimeError(
            "yt-dlp is required for --mode local. Install it with:\n"
            "    pip install -r requirements-local.txt"
        ) from e
    return yt_dlp


def _detect_js_runtimes() -> Dict[str, Dict]:
    """Detect installed JS runtimes so yt-dlp can solve YouTube JS challenges locally."""
    runtimes: Dict[str, Dict] = {}
    for name in ("node", "deno", "bun", "quickjs"):
        if shutil.which(name):
            runtimes[name] = {}
    return runtimes


def _format_for(fmt: str) -> str:
    """Format selector prioritizing best direct HTTPS H.264 MP4 + M4A up to target height.

    Avoids fragile HLS (m3u8) / Premium-only streams that commonly trigger HTTP 403 errors
    or fail to merge cleanly with OpenCV/FFmpeg.
    """
    try:
        max_h = int(str(fmt).strip().rstrip("p"))
        if max_h < 144:
            max_h = 1080
    except (TypeError, ValueError):
        max_h = 1080

    return (
        f"bestvideo[height<={max_h}][vcodec^=avc1][protocol^=http][protocol!*=m3u8]+bestaudio[ext=m4a][protocol^=http][protocol!*=m3u8]/"
        f"bestvideo[height<={max_h}][ext=mp4][protocol^=http][protocol!*=m3u8]+bestaudio[ext=m4a][protocol^=http][protocol!*=m3u8]/"
        f"bestvideo[height<={max_h}][protocol!*=m3u8]+bestaudio[protocol!*=m3u8]/"
        f"bestvideo[height<={max_h}]+bestaudio/"
        "bestvideo+bestaudio/best"
    )


def _extract_youtube_video_id(source: str) -> Optional[str]:
    """Best-effort extraction of a YouTube video id from a URL."""
    parsed = urlparse(source)
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]

    if host in ("youtu.be", "www.youtu.be"):
        video_id = parsed.path.lstrip("/").split("/", 1)[0]
        return video_id or None

    if "youtube.com" in host:
        if parsed.path.startswith("/watch"):
            qs = parse_qs(parsed.query)
            video_id = qs.get("v", [""])[0]
            return video_id or None
        match = re.search(r"/(?:shorts|embed|live)/([^/?#&]+)", parsed.path)
        if match:
            return match.group(1)

    return None


def _resolve_local_path(source: str) -> Optional[str]:
    """Return a local filesystem path if the input already points at one."""
    parsed = urlparse(source)
    if parsed.scheme == "file":
        raw_path = unquote(parsed.path)
        if parsed.netloc and parsed.netloc not in ("", "localhost"):
            raw_path = f"//{parsed.netloc}{raw_path}"
        candidate = Path(raw_path).expanduser()
        if candidate.exists() and candidate.is_file():
            return str(candidate.resolve())
        raise RuntimeError(f"Local file URL does not exist: {source}")

    if parsed.scheme in ("http", "https"):
        return None

    candidate = Path(source).expanduser()
    if candidate.exists() and candidate.is_file():
        return str(candidate.resolve())

    if any(sep in source for sep in (os.sep, "/")) or source.startswith("~") or source.startswith("."):
        raise RuntimeError(f"Local file path does not exist: {source}")

    return None


def _existing_download(out_dir: str, video_id: str) -> Optional[str]:
    """Return a cached download path if we already have this YouTube id."""
    for ext in (".mp4", ".mkv", ".webm"):
        candidate = os.path.join(out_dir, f"source_{video_id}{ext}")
        if os.path.exists(candidate):
            return candidate
    return None


def download_youtube_local(video_url: str, fmt: str = "720", out_dir: Optional[str] = None) -> str:
    """Download a remote URL or return a local file path unchanged."""
    local_path = _resolve_local_path(video_url)
    if local_path:
        print(f"[download/local] using local file: {local_path}", flush=True)
        return local_path

    yt_dlp = _import_ytdlp()
    out_dir = out_dir or LOCAL_OUTPUT_DIR
    os.makedirs(out_dir, exist_ok=True)

    video_id = _extract_youtube_video_id(video_url)
    if video_id:
        cached = _existing_download(out_dir, video_id)
        if cached:
            print(f"[download/local] reusing cached download: {cached}", flush=True)
            return cached

    scripts_dir = str(Path(__file__).resolve().parent.parent.parent / "venv" / "Scripts")
    if os.path.exists(scripts_dir) and scripts_dir not in os.environ.get("PATH", ""):
        os.environ["PATH"] = scripts_dir + os.pathsep + os.environ.get("PATH", "")

    js_runtimes = _detect_js_runtimes()
    print(f"[download/local] {video_url} @ {fmt}p → {out_dir}/", flush=True)
    ydl_opts = {
        "format": _format_for(fmt),
        "outtmpl": os.path.join(out_dir, "source_%(id)s.%(ext)s"),
        "merge_output_format": "mp4",
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "retries": 5,
        "fragment_retries": 5,
        "concurrent_fragment_downloads": 4,
        "ffmpeg_location": scripts_dir if os.path.exists(scripts_dir) else None,
        "js_runtimes": js_runtimes,
        "remote_components": ["ejs:github"],
    }

    # Optional user-supplied YouTube cookies file (e.g. config/cookies.txt — private & gitignored)
    cookies_file = os.getenv("YTDLP_COOKIES_FILE", "").strip()
    if not cookies_file and os.path.exists(os.path.join("config", "cookies.txt")):
        cookies_file = os.path.join("config", "cookies.txt")
    if cookies_file and os.path.isfile(cookies_file):
        ydl_opts["cookiefile"] = cookies_file
        print(f"[download/local] using authenticated cookies file: {cookies_file}", flush=True)

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(video_url, download=True)
            path = ydl.prepare_filename(info)
    except Exception as e:
        err_lower = str(e).lower()
        if "requested format" in err_lower or "format" in err_lower or "403" in err_lower or "forbidden" in err_lower:
            print("[download/local] Retrying with universal non-m3u8 format fallback...", flush=True)
            fallback_opts = dict(ydl_opts)
            fallback_opts["format"] = "bestvideo[protocol!*=m3u8]+bestaudio[protocol!*=m3u8]/bestvideo+bestaudio/best"
            with yt_dlp.YoutubeDL(fallback_opts) as ydl:
                info = ydl.extract_info(video_url, download=True)
                path = ydl.prepare_filename(info)
        else:
            raise

    # merge_output_format may rename the extension after merge
    if not os.path.exists(path):
        stem, _ = os.path.splitext(path)
        for ext in (".mp4", ".mkv", ".webm"):
            if os.path.exists(stem + ext):
                path = stem + ext
                break

    print(f"[download/local] ready: {path}", flush=True)
    return path
