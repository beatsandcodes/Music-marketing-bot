"""
posting/instagram.py — upload Reels via the Instagram Graph API.

Flow:
  1. Host the video at a public URL (or use a pre-hosted URL)
  2. POST /{ig-user-id}/media  → create a media container (type=REELS)
  3. Poll until the container is ready
  4. POST /{ig-user-id}/media_publish → publish the reel

Requires INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_BUSINESS_ID in .env.
The access token must have `instagram_content_publish` permission.
"""

from __future__ import annotations

import asyncio
import time

import requests

from config import settings
from utils.logger import get_logger

logger = get_logger(__name__)

_GRAPH_URL = "https://graph.facebook.com/v19.0"


async def upload_to_instagram(
    video_path: str,
    caption: str = "",
    video_url: str | None = None,
) -> str:
    """
    Upload a Reel to Instagram.

    Parameters
    ----------
    video_path : local path to the video (used for logging / fallback)
    caption    : post caption (max 2200 chars)
    video_url  : publicly-accessible URL to the video file.
                 Instagram requires a URL — local files must be hosted first.

    Returns
    -------
    The published media ID.

    Raises
    ------
    RuntimeError if any step fails or tokens are missing.
    """
    if not settings.instagram_access_token or not settings.instagram_business_id:
        raise RuntimeError(
            "Instagram credentials not configured. "
            "Set INSTAGRAM_ACCESS_TOKEN and INSTAGRAM_BUSINESS_ID in .env"
        )

    if not video_url:
        raise RuntimeError(
            "Instagram Graph API requires a public video URL. "
            "Host the clip file and pass its URL via video_url parameter."
        )

    loop = asyncio.get_running_loop()
    media_id = await loop.run_in_executor(
        None, _upload_sync, video_url, caption
    )
    return media_id


def _upload_sync(video_url: str, caption: str) -> str:
    """Synchronous Instagram upload (runs in executor)."""
    ig_id = settings.instagram_business_id
    token = settings.instagram_access_token

    # Step 1 — Create media container for a Reel
    logger.info("Creating Instagram Reel container...")
    resp = requests.post(
        f"{_GRAPH_URL}/{ig_id}/media",
        data={
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption,
            "access_token": token,
        },
        timeout=30,
    )
    resp.raise_for_status()
    container_id = resp.json()["id"]
    logger.info("Container created: %s", container_id)

    # Step 2 — Poll until the container is ready (max 60s)
    _wait_for_container(container_id, token)

    # Step 3 — Publish
    logger.info("Publishing Reel...")
    pub_resp = requests.post(
        f"{_GRAPH_URL}/{ig_id}/media_publish",
        data={
            "creation_id": container_id,
            "access_token": token,
        },
        timeout=30,
    )
    pub_resp.raise_for_status()
    media_id = pub_resp.json()["id"]
    logger.info("Reel published: media_id=%s", media_id)
    return media_id


def _wait_for_container(container_id: str, token: str) -> None:
    """Poll container status until FINISHED or timeout."""
    max_wait = 60
    start = time.time()

    while time.time() - start < max_wait:
        resp = requests.get(
            f"{_GRAPH_URL}/{container_id}",
            params={"fields": "status_code", "access_token": token},
            timeout=10,
        )
        resp.raise_for_status()

        status = resp.json().get("status_code")
        logger.debug("Container %s status: %s", container_id, status)

        if status == "FINISHED":
            return
        if status == "ERROR":
            raise RuntimeError(f"Instagram container error: {resp.json()}")

        time.sleep(3)

    raise RuntimeError(f"Instagram container {container_id} timed out after {max_wait}s")
