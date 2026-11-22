"""Chinese + English tokenization and safe FTS5 query construction."""

import re
import jieba

# Suppress jieba startup stderr logging noise when running stdio MCP servers
jieba.setLogLevel(20)

_ALNUM_OR_CJK_RE = re.compile(r"[\w\u4e00-\u9fff]+", re.UNICODE)


def _extract_tokens(text: str) -> list[str]:
    """Segment mixed Chinese/English text into clean lowercase index tokens."""
    if not text or not text.strip():
        return []
    raw_tokens = jieba.cut_for_search(text)
    cleaned: list[str] = []
    for tok in raw_tokens:
        tok = tok.strip().lower()
        if not tok:
            continue
        # Keep tokens that contain at least one letter, digit, underscore, or CJK char
        if _ALNUM_OR_CJK_RE.search(tok):
            cleaned.append(tok)
    return cleaned


def tokenize_for_fts(text: str) -> str:
    """Return space-separated tokens suitable for FTS5 indexing."""
    return " ".join(_extract_tokens(text))


def build_fts_query(query: str) -> str:
    """Build a safe FTS5 MATCH expression using quoted tokens joined by OR.

    Quoting prevents FTS5 syntax errors on special characters like '-', ':', '/', 'C++', '@', etc.
    """
    tokens = _extract_tokens(query)
    if not tokens:
        return ""
    # Deduplicate while preserving order
    seen: set[str] = set()
    unique_tokens: list[str] = []
    for tok in tokens:
        if tok not in seen:
            seen.add(tok)
            unique_tokens.append(tok)
    escaped = ['"' + tok.replace('"', '""') + '"' for tok in unique_tokens]
    return " OR ".join(escaped)
