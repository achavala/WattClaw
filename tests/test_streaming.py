"""Provider-stream round-trip tests using a fake server.

We don't talk to real Anthropic/OpenAI — instead we monkeypatch httpx.stream
to feed canned SSE chunks and verify the on_chunk callback fires + final
counters are populated.
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from typing import Iterator


class _FakeStreamResponse:
    def __init__(self, lines: list[str]):
        self._lines = lines

    def raise_for_status(self) -> None:
        pass

    def iter_lines(self) -> Iterator[str]:
        for line in self._lines:
            yield line


@contextmanager
def _fake_stream(lines):
    yield _FakeStreamResponse(lines)


def test_anthropic_stream_collects_text(monkeypatch):
    import wattclaw.providers.anthropic_provider as ap
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")

    sse = [
        f"data: {json.dumps({'type':'message_start','message':{'usage':{'input_tokens':10,'cache_read_input_tokens':3}}})}",
        f"data: {json.dumps({'type':'content_block_delta','delta':{'type':'text_delta','text':'Hello '}})}",
        f"data: {json.dumps({'type':'content_block_delta','delta':{'type':'text_delta','text':'world'}})}",
        f"data: {json.dumps({'type':'message_delta','usage':{'output_tokens':5}})}",
        "data: [DONE]",
    ]
    monkeypatch.setattr(ap.httpx, "stream", lambda *a, **kw: _fake_stream(sse))

    chunks: list[str] = []
    out = ap.complete("prompt", model="claude-sonnet-4-6", on_chunk=chunks.append)
    assert chunks == ["Hello ", "world"]
    assert out.text == "Hello world"
    assert out.prompt_tokens == 10
    assert out.cached_input_tokens == 3
    assert out.completion_tokens == 5


def test_openai_stream_collects_text(monkeypatch):
    import wattclaw.providers.openai_provider as op
    monkeypatch.setenv("OPENAI_API_KEY", "x")

    sse = [
        f"data: {json.dumps({'choices':[{'delta':{'content':'A'}}]})}",
        f"data: {json.dumps({'choices':[{'delta':{'content':'B'}}]})}",
        f"data: {json.dumps({'choices':[{'delta':{}}],'usage':{'prompt_tokens':12,'completion_tokens':2,'prompt_tokens_details':{'cached_tokens':4}}})}",
        "data: [DONE]",
    ]
    monkeypatch.setattr(op.httpx, "stream", lambda *a, **kw: _fake_stream(sse))

    chunks: list[str] = []
    out = op.complete("p", model="gpt-5.5", on_chunk=chunks.append)
    assert chunks == ["A", "B"]
    assert out.text == "AB"
    assert out.prompt_tokens == 12
    assert out.cached_input_tokens == 4
    assert out.completion_tokens == 2
