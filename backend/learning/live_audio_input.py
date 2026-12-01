"""Strict validation helpers for Gemini Live incoming PCM chunks.

The browser sends mono signed 16-bit PCM as canonical RFC 4648 base64.
Validation computes the decoded size without allocating a second audio buffer.
"""
from __future__ import annotations

import re
from typing import Any

_BASE64_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
_BASE64_PATTERN = re.compile(
    r"(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?"
)


def live_audio_base64_decoded_size(pcm_data: Any) -> int | None:
    """Return canonical base64 PCM byte size, or None for invalid PCM16 data."""
    if (
        not isinstance(pcm_data, str)
        or not pcm_data
        or len(pcm_data) % 4 != 0
        or _BASE64_PATTERN.fullmatch(pcm_data) is None
    ):
        return None

    # Reject non-zero unused pad bits: these are decodable but non-canonical.
    if pcm_data.endswith("=="):
        if (_BASE64_ALPHABET.index(pcm_data[-3]) & 0x0F) != 0:
            return None
    elif pcm_data.endswith("="):
        if (_BASE64_ALPHABET.index(pcm_data[-2]) & 0x03) != 0:
            return None

    padding = 2 if pcm_data.endswith("==") else 1 if pcm_data.endswith("=") else 0
    decoded_size = (len(pcm_data) // 4) * 3 - padding

    # Gemini Live input is 16-bit PCM: each sample occupies exactly two bytes.
    if decoded_size < 2 or decoded_size % 2:
        return None
    return decoded_size
