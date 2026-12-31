"""YouTube Upload helper module using YouTube Data API v3 and OAuth 2.0.

Features:
  - Upload videos (Shorts & Full) with metadata
  - Set custom thumbnails
  - Post auto-pinned comments to drive engagement & subscriber conversion
"""
import os
from typing import List, Optional

from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from .quota_manager import classify_youtube_error, record_api_quota_hit, record_api_units

# Scopes needed to upload videos AND post/pin comments
SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",  # Needed for comments & thumbnails
]
CLIENT_SECRETS_FILE = os.path.join("config", "client_secret.json") if os.path.exists(os.path.join("config", "client_secret.json")) else "client_secret.json"
TOKEN_FILE = os.path.join("config", "token.json") if os.path.exists(os.path.join("config", "token.json")) else "token.json"


def get_authenticated_service():
    """Authenticate with Google OAuth 2.0 and return YouTube service."""
    creds = None
    if os.path.exists(TOKEN_FILE):
        creds = Credentials.from_authorized_user_file(TOKEN_FILE, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception:
                creds = None

        if not creds:
            if not os.path.exists(CLIENT_SECRETS_FILE):
                print(f"\n[OAuth Error] '{CLIENT_SECRETS_FILE}' not found in current folder!")
                print("Please download your OAuth 2.0 Client ID JSON from Google Cloud Console")
                print(f"and save it as '{CLIENT_SECRETS_FILE}' in this directory.")
                return None

            flow = InstalledAppFlow.from_client_secrets_file(CLIENT_SECRETS_FILE, SCOPES)
            creds = flow.run_local_server(port=0)

        with open(TOKEN_FILE, "w") as token:
            token.write(creds.to_json())

    return build("youtube", "v3", credentials=creds)


def upload_video(
    youtube,
    file_path: str,
    title: str,
    description: str,
    tags: Optional[List[str]] = None,
    category_id: str = "22",
    privacy_status: str = "private",
    language: str = "en",
    publish_at: Optional[str] = None,
) -> str:
    """Upload an MP4 video file to YouTube channel with matched audio/metadata language.

    If `publish_at` (ISO-8601 UTC string, e.g. '2026-12-31T14:00:00Z') is provided,
    YouTube requires `privacyStatus='private'` and automatically publishes at that time.
    """
    from .creator_config import get_creator_config
    from .humanizer import sanitize_public_text

    tags = [sanitize_public_text(t) for t in (tags or ["Shorts"]) if t]
    safe_title = sanitize_public_text(title)[:100]
    safe_desc = sanitize_public_text(description)[:5000]
    clean_lang = str(language or "en").lower().strip()[:2]
    if clean_lang not in ("en", "hi"):
        clean_lang = "en"
    resolved_category = get_creator_config().youtube_category_id or category_id or "28"

    status_block = {
        "privacyStatus": "private" if publish_at else privacy_status,
        "selfDeclaredMadeForKids": False,
    }
    if publish_at:
        status_block["publishAt"] = publish_at

    body = {
        "snippet": {
            "title": safe_title,
            "description": safe_desc,
            "tags": tags,
            "categoryId": resolved_category,
            "defaultLanguage": clean_lang,
            "defaultAudioLanguage": clean_lang,
        },
        "status": status_block,
    }

    media = MediaFileUpload(file_path, mimetype="video/mp4", resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"Uploaded {int(status.progress() * 100)}%...")

    return response.get("id")


def set_thumbnail(youtube, video_id: str, thumbnail_path: str) -> bool:
    """Set custom thumbnail for an uploaded YouTube video (costs 50 general quota units)."""
    if not os.path.exists(thumbnail_path):
        return False
    try:
        media = MediaFileUpload(thumbnail_path, mimetype="image/jpeg", resumable=True)
        request = youtube.thumbnails().set(videoId=video_id, media_body=media)
        request.execute()
        record_api_units(50)
        print(f" -> Custom thumbnail set successfully for video: {video_id}")
        return True
    except Exception as e:
        err_str = str(e)
        if classify_youtube_error(err_str) == "api_quota":
            record_api_quota_hit()
        print(f" -> Could not set custom thumbnail for {video_id}: {err_str}")
        return False


def post_pinned_comment(youtube, video_id: str, comment_text: str, is_short: bool = True) -> Optional[str]:
    """Post a top-level engagement comment on the video (costs 50 general quota units).

    Note: YouTube Data API v3 does NOT have an endpoint to pin comments. The previous
    `comments.setModerationStatus(moderationStatus='published')` call was a no-op that
    burned 50 extra quota units on every upload and has been removed.
    """
    try:
        request = youtube.commentThreads().insert(
            part="snippet",
            body={
                "snippet": {
                    "videoId": video_id,
                    "topLevelComment": {
                        "snippet": {
                            "textOriginal": comment_text,
                        }
                    },
                }
            },
        )
        response = request.execute()
        record_api_units(50)
        comment_id = response["snippet"]["topLevelComment"]["id"]
        print(f" -> Posted engagement comment on video {video_id}")
        return comment_id
    except Exception as e:
        err_str = str(e)
        if classify_youtube_error(err_str) == "api_quota":
            record_api_quota_hit()
        print(f" -> Could not post engagement comment for {video_id}: {err_str}")
        return None


def generate_engagement_comment(
    title: str,
    is_short: bool = True,
    debate_question: Optional[str] = None,
) -> str:
    """Generate a topic-matched, non-repeating shuffled comment for this specific video."""
    from .humanizer import detect_short_topic_bucket, next_shuffled, sanitize_public_text

    clean_title = sanitize_public_text(
        (title or "")
        .replace("#Shorts", "")
        .replace("#shorts", "")
        .replace("#Viral", "")
        .strip()
    )
    question = sanitize_public_text(debate_question or "")
    bucket = detect_short_topic_bucket(f"{clean_title} {question}")

    if is_short:
        if question:
            templates = [
                f"{question}\n\nCurious to hear your take.",
                f"Quick question on \"{clean_title[:60]}\": {question}",
                f"{question} Drop your view below.",
                f"Honest take — {question}",
                f"{question}",
            ]
            return sanitize_public_text(str(next_shuffled("yt_comment_q", templates)))

        topic_prompts = {
            "robotics": [f"How close do you think real-world adoption is for {clean_title[:55]}?", f"Impressive hardware — would you trust this in daily use?"],
            "space": [f"Wild engineering in {clean_title[:55]} — what stood out most to you?", f"Which space milestone are you watching next?"],
            "defense": [f"How much does this shift modern defense strategy? ({clean_title[:50]})", f"Curious what everyone makes of this capability."],
            "gaming": [f"Would you want physics like this in the next big release?", f"Pretty crazy for real-time rendering — thoughts?"],
            "ai": [f"Practical leap forward or still early hype? ({clean_title[:50]})", f"Where do you see this fitting into real workflows?"],
        }
        pool = topic_prompts.get(bucket, [
            f"What stood out most to you in {clean_title[:58]}?",
            f"Overhyped or genuinely useful? Let me know your view.",
            f"Want a deeper breakdown on {clean_title[:58]}?",
            f"Agree or disagree with the main takeaway here?",
        ])
        return sanitize_public_text(str(next_shuffled(f"yt_comment_{bucket}", pool)))

    return sanitize_public_text(
        f"What was your biggest takeaway from \"{clean_title[:70]}\"? Share your thoughts below."
    )
