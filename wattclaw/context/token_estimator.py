"""Token estimation. Uses tiktoken when available, falls back to a calibrated heuristic."""
from __future__ import annotations

from functools import lru_cache

# tiktoken's cl100k_base / o200k_base is reasonably accurate for OpenAI/Anthropic
# class tokenizers. We use it when available; otherwise fall back to chars/4.

_FALLBACK_CHARS_PER_TOKEN = 4.0


@lru_cache(maxsize=4)
def _get_encoder(name: str = "cl100k_base"):
    try:
        import tiktoken  # type: ignore
        return tiktoken.get_encoding(name)
    except Exception:
        return None


def estimate_tokens(text: str, encoding: str = "cl100k_base") -> int:
    if not text:
        return 0
    enc = _get_encoder(encoding)
    if enc is not None:
        try:
            return len(enc.encode(text))
        except Exception:
            pass
    return max(1, int(len(text) / _FALLBACK_CHARS_PER_TOKEN))


def estimate_tokens_for_files(file_texts: list[str], encoding: str = "cl100k_base") -> int:
    return sum(estimate_tokens(t, encoding) for t in file_texts)
