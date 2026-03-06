"""
posting/youtube.py — upload Shorts via the YouTube Data API v3.

Uses OAuth2 with a stored refresh token to get short-lived access tokens.
Uploads videos via resumable upload as YouTube Shorts (vertical, ≤60s).

Requires YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, and
YOUTUBE_REFRESH_TOKEN in .env.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from config import settings
from utils.logger import get_logger

logger = get_logger(__name__)

# YouTube API scopes needed for upload
_SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


async def upload_to_youtube(
    video_path: str,
    title: str = "New Music",
    description: str = "",
    tags: list[str] | None = None,
    category_id: str = "10",  # "10" = Music category
) -> str:
    """
    Upload a video to YouTube as a Short.

    Parameters
    ----------
    video_path   : local path to the .mp4 file
    title        : video title (prepended with #Shorts for discovery)
    description  : video description
    tags         : optional list of tags
    category_id  : YouTube category ID (default "10" = Music)

    Returns
    -------
    The uploaded video ID.
    """
    if not all([
        settings.youtube_client_id,
        settings.youtube_client_secret,
        settings.youtube_refresh_token,
    ]):
        raise RuntimeError(
            "YouTube credentials not configured. "
            "Set YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, "
            "and YOUTUBE_REFRESH_TOKEN in .env"
        )

    loop = asyncio.get_running_loop()
    video_id = await loop.run_in_executor(
        None,
        _upload_sync,
        video_path,
        title,
        description,
        tags or [],
        category_id,
    )
    return video_id


def _upload_sync(
    video_path: str,
    title: str,
    description: str,
    tags: list[str],
    category_id: str,
) -> str:
    """Synchronous YouTube upload (runs in executor)."""

    # Build credentials from refresh token
    credentials = Credentials(
        token=None,
        refresh_token=settings.youtube_refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.youtube_client_id,
        client_secret=settings.youtube_client_secret,
        scopes=_SCOPES,
    )

    # Build the YouTube API client
    youtube = build("youtube", "v3", credentials=credentials)

    # Ensure title includes #Shorts for YouTube Shorts discovery
    if "#Shorts" not in title:
        title = f"{title} #Shorts"

    body = {
        "snippet": {
            "title": title[:100],
            "description": description[:5000],
            "tags": tags,
            "categoryId": category_id,
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }

    # Resumable upload for reliability
    media = MediaFileUpload(
        video_path,
        chunksize=10 * 1024 * 1024,  # 10 MB chunks
        resumable=True,
        mimetype="video/mp4",
    )

    logger.info("Uploading to YouTube: %s", title)

    request = youtube.videos().insert(
        part="snippet,status",
        body=body,
        media_body=media,
    )

    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            logger.debug("Upload progress: %d%%", int(status.progress() * 100))

    video_id = response["id"]
    logger.info("YouTube upload complete: https://youtube.com/shorts/%s", video_id)
    return video_id
