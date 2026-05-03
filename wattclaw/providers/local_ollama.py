"""Thin Ollama HTTP client. No-ops gracefully if Ollama isn't running."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Callable

import httpx

DEFAULT_HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")


@dataclass
class LocalCompletion:
    text: str
    prompt_tokens: int
    completion_tokens: int
    cached_input_tokens: int
    model: str


def is_available(host: str = DEFAULT_HOST, timeout: float = 1.0) -> bool:
    try:
        r = httpx.get(f"{host}/api/tags", timeout=timeout)
        return r.status_code == 200
    except Exception:
        return False


def complete(
    prompt: str,
    model: str = "qwen2.5-coder:7b",
    *,
    host: str = DEFAULT_HOST,
    timeout: float = 120.0,
    on_chunk: Callable[[str], None] | None = None,
) -> LocalCompletion:
    """Generate via /api/generate. Streams when on_chunk is provided."""
    if on_chunk is not None:
        return _stream(prompt, model, host, timeout, on_chunk)
    payload = {"model": model, "prompt": prompt, "stream": False}
    r = httpx.post(f"{host}/api/generate", json=payload, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    return LocalCompletion(
        text=data.get("response", ""),
        prompt_tokens=int(data.get("prompt_eval_count") or 0),
        completion_tokens=int(data.get("eval_count") or 0),
        cached_input_tokens=0,
        model=model,
    )


def _stream(prompt, model, host, timeout, on_chunk) -> LocalCompletion:
    parts: list[str] = []
    inp = outp = 0
    payload = {"model": model, "prompt": prompt, "stream": True}
    with httpx.stream("POST", f"{host}/api/generate", json=payload, timeout=timeout) as r:
        r.raise_for_status()
        for raw in r.iter_lines():
            if not raw:
                continue
            try:
                evt = json.loads(raw)
            except json.JSONDecodeError:
                continue
            chunk = evt.get("response") or ""
            if chunk:
                parts.append(chunk)
                on_chunk(chunk)
            if evt.get("done"):
                inp = int(evt.get("prompt_eval_count") or inp)
                outp = int(evt.get("eval_count") or outp)
    return LocalCompletion(
        text="".join(parts),
        prompt_tokens=inp,
        completion_tokens=outp,
        cached_input_tokens=0,
        model=model,
    )
