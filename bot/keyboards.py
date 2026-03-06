"""
bot/keyboards.py — inline keyboard builders for Telegram approval flow.

Each clip gets a set of action buttons:
  ✅ Approve (all platforms)
  📱 Instagram Only
  ▶️  YouTube Only
  ❌ Reject
"""

from __future__ import annotations

from telegram import InlineKeyboardButton, InlineKeyboardMarkup


def build_approval_keyboard(clip_id: str) -> InlineKeyboardMarkup:
    """
    Build an inline keyboard for approving/rejecting a clip.

    The callback_data encodes both the action and the clip ID so the
    callback handler knows which clip and what to do with it.
    """
    buttons = [
        # Row 1 — primary actions
        [
            InlineKeyboardButton("✅ Approve All", callback_data=f"approve_all:{clip_id}"),
            InlineKeyboardButton("❌ Reject", callback_data=f"reject:{clip_id}"),
        ],
        # Row 2 — platform-specific approvals
        [
            InlineKeyboardButton("📱 IG Only", callback_data=f"approve_ig:{clip_id}"),
            InlineKeyboardButton("▶️ YT Only", callback_data=f"approve_yt:{clip_id}"),
        ],
    ]
    return InlineKeyboardMarkup(buttons)
