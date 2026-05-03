"""Minimal Anthropic Messages API client (no SDK dependency)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Callable

import httpx

API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"


@dataclass
class AnthropicCompletion:
    text: str
    prompt_tokens: int
    completion_tokens: int
    cached_input_tokens: int
    model: str


def is_available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def complete(
    prompt: str,
    model: str = "claude-sonnet-4-6",
    *,
    max_tokens: int = 2048,
    timeout: float = 120.0,
    on_chunk: Callable[[str], None] | None = None,
) -> AnthropicCompletion:
    """Call the Messages API. If `on_chunk` is given, stream and call it per token chunk."""
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY not set")
    headers = {
        "x-api-key": api_key,
        "anthropic-version": ANTHROPIC_VERSION,
        "content-type": "application/json",
    }
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "messages": [{"role": "user", "content": prompt}],
    }

    if on_chunk is not None:
        return _stream(headers, {**payload, "stream": True}, model, timeout, on_chunk)

    r = httpx.post(API_URL, headers=headers, json=payload, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    text = "".join(b.get("text", "") for b in data.get("content", []))
    usage = data.get("usage") or {}
    return AnthropicCompletion(
        text=text,
        prompt_tokens=int(usage.get("input_tokens") or 0),
        completion_tokens=int(usage.get("output_tokens") or 0),
        cached_input_tokens=int(usage.get("cache_read_input_tokens") or 0),
        model=model,
    )


def _stream(headers, payload, model, timeout, on_chunk) -> AnthropicCompletion:
    parts: list[str] = []
    inp = outp = cached = 0
    with httpx.stream("POST", API_URL, headers=headers, json=payload, timeout=timeout) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line or not line.startswith("data:"):
                continue
            raw = line[5:].strip()
            if raw == "[DONE]":
                break
            try:
                evt = json.loads(raw)
            except json.JSONDecodeError:
                continue
            t = evt.get("type")
            if t == "content_block_delta":
                delta = evt.get("delta", {})
                if delta.get("type") == "text_delta":
                    chunk = delta.get("text", "")
                    parts.append(chunk)
                    on_chunk(chunk)
            elif t == "message_start":
                u = (evt.get("message") or {}).get("usage") or {}
                inp = int(u.get("input_tokens") or inp)
                cached = int(u.get("cache_read_input_tokens") or cached)
            elif t == "message_delta":
                u = evt.get("usage") or {}
                outp = int(u.get("output_tokens") or outp)
    return AnthropicCompletion(
        text="".join(parts),
        prompt_tokens=inp,
        completion_tokens=outp,
        cached_input_tokens=cached,
        model=model,
    )
