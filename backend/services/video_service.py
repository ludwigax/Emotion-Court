"""
Video service for generating and managing celebration videos.

Provides async video generation that runs in background on startup.
"""

import asyncio
import logging
import os
from pathlib import Path
from typing import Optional

from ..config import config

logger = logging.getLogger(__name__)

# Fixed video path
CELEBRATION_VIDEO_PATH = config.uploads_dir / "celebration_video.mp4"

# Video generation status
_video_ready = False
_video_generating = False


def is_video_ready() -> bool:
    """Check if the celebration video is ready."""
    return _video_ready and CELEBRATION_VIDEO_PATH.exists()


def get_video_url() -> Optional[str]:
    """Get the URL for the celebration video."""
    if is_video_ready():
        return "/uploads/celebration_video.mp4"
    return None


async def generate_video_async() -> bool:
    """
    Generate the celebration video asynchronously.

    Returns True if video was generated successfully.
    """
    global _video_ready, _video_generating

    if _video_generating:
        logger.info("[VIDEO] Video generation already in progress")
        return False

    if CELEBRATION_VIDEO_PATH.exists():
        logger.info("[VIDEO] Celebration video already exists: %s", CELEBRATION_VIDEO_PATH)
        _video_ready = True
        return True

    _video_generating = True
    logger.info("[VIDEO] Starting celebration video generation...")

    try:
        # Import the video generation function
        from backend.jimeng_generate_video import generate_video_jimeng

        # Generate video in thread pool to not block event loop
        prompt = """
一个可爱的卡通人物正在真诚地道歉，表情既搞笑又诚恳。
场景：温馨的室内环境，柔和的光线。
动作：人物双手合十，微微鞠躬，然后露出一个尴尬但可爱的笑容。
风格：温暖、治愈、幽默。
画面要求：真实摄影质感，自然光照，中景镜头。

【一致性约束】
1) Photorealistic, live-action look. NOT sketch/illustration/cartoon.
2) 主人公在全片中保持同一张脸、同一发型、同一服装风格。
3) 镜头以中景为主，避免极近特写。
4) 画面为真实摄影质感：自然光照、真实阴影、真实皮肤纹理。
5) 动作幅度不要过于夸张，保持自然流畅。
6) No text, no watermark.
"""

        result = await asyncio.to_thread(
            generate_video_jimeng,
            prompt=prompt,
            seconds=5,
            size="1280x720",
            out_path=str(CELEBRATION_VIDEO_PATH),
        )

        logger.info("[VIDEO] Video generated successfully: %s", result)
        _video_ready = True
        return True

    except Exception as e:
        logger.error("[VIDEO] Failed to generate video: %s", e)
        _video_ready = False
        return False
    finally:
        _video_generating = False


async def ensure_video_ready() -> None:
    """
    Ensure the celebration video is ready.

    Called on startup to pre-generate the video.
    """
    if CELEBRATION_VIDEO_PATH.exists():
        global _video_ready
        _video_ready = True
        logger.info("[VIDEO] Celebration video already exists, skipping generation")
        return

    # Start generation in background
    asyncio.create_task(generate_video_async())
