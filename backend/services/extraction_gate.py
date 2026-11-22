"""Fast zero-cost pre-filter gate before invoking local LLM extraction."""

from __future__ import annotations

import re

_MEMORY_BLOCK_RE = re.compile(r"\n?\[个人记忆参考\][\s\S]*$", re.MULTILINE)

_TRIVIAL_EXACT = {
    "ok",
    "okay",
    "yes",
    "no",
    "thanks",
    "thank you",
    "thx",
    "hi",
    "hello",
    "hey",
    "bye",
    "continue",
    "go on",
    "好的",
    "好",
    "嗯",
    "嗯嗯",
    "是的",
    "对",
    "谢谢",
    "感谢",
    "继续",
    "收到",
    "没问题",
    "可以",
    "你好",
    "再见",
    "明白",
    "知道了",
}

_SECRET_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"(?:密码|password|passcode|pin码)\s*(?:是|为|:|=)\s*\S+", re.IGNORECASE),
    re.compile(r"(?:验证码|otp|verification code)\s*(?:是|为|:|=)?\s*\d{4,8}", re.IGNORECASE),
]


def strip_injected_memory_block(text: str) -> str:
    """Remove any injected '[个人记忆参考]' footer before extraction."""
    return _MEMORY_BLOCK_RE.sub("", text).strip()


def evaluate_extraction_gate(raw_text: str) -> tuple[bool, str | None]:
    """Return (should_extract, skip_reason) using fast deterministic heuristics."""
    cleaned = strip_injected_memory_block(raw_text)
    if len(cleaned) < 6:
        return False, "trivial_or_too_short"

    lowered = cleaned.lower().strip(" .,!?;:。，！？；：")
    if lowered in _TRIVIAL_EXACT:
        return False, "trivial_chitchat"

    for pat in _SECRET_PATTERNS:
        if pat.search(cleaned):
            return False, "sensitive_credential_blocked"

    return True, None
