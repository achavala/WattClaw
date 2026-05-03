"""Minimal OpenAI Chat Completions client (no SDK dependency)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Callable

import httpx

API_URL = "https://api.openai.com/v1/chat/completions"


@dataclass
class OpenAICompletion:
    text: str
    prompt_tokens: int
    completion_tokens: int
    cached_input_tokens: int
    model: str


def is_available() -> bool:
    return bool(os.environ.get("OPENAI_API_KEY"))


def complete(
    prompt: str,
    model: str = "gpt-5.5",
    *,
    timeout: float = 120.0,
    on_chunk: Callable[[str], None] | None = None,
) -> OpenAICompletion:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not set")
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
    }
    if on_chunk is not None:
        return _stream(headers, {**payload, "stream": True,
                                  "stream_options": {"include_usage": True}},
                       model, timeout, on_chunk)

    r = httpx.post(API_URL, headers=headers, json=payload, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    msg = data["choices"][0]["message"]["content"]
    usage = data.get("usage") or {}
    cached = ((usage.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0
    return OpenAICompletion(
        text=msg,
        prompt_tokens=int(usage.get("prompt_tokens") or 0),
        completion_tokens=int(usage.get("completion_tokens") or 0),
        cached_input_tokens=int(cached),
        model=model,
    )


def _stream(headers, payload, model, timeout, on_chunk) -> OpenAICompletion:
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
            for ch in evt.get("choices") or []:
                d = ch.get("delta") or {}
                content = d.get("content")
                if content:
                    parts.append(content)
                    on_chunk(content)
            usage = evt.get("usage") or {}
            if usage:
                inp = int(usage.get("prompt_tokens") or inp)
                outp = int(usage.get("completion_tokens") or outp)
                cached = int(((usage.get("prompt_tokens_details") or {})
                              .get("cached_tokens")) or cached)
    return OpenAICompletion(
        text="".join(parts),
        prompt_tokens=inp,
        completion_tokens=outp,
        cached_input_tokens=cached,
        model=model,
    )
