from wattclaw.context_policy import (
    Bucket, classify_line, classify_output, filter_text,
)


def test_assertion_is_exact():
    assert classify_line("    AssertionError: expected 5 got 3") == Bucket.EXACT


def test_python_traceback_frame_is_exact():
    assert classify_line('  File "tests/x.py", line 42, in test_x') == Bucket.EXACT


def test_eslint_style_file_line_is_exact():
    assert classify_line("src/foo.ts:120:5  error  Missing semicolon") == Bucket.EXACT


def test_http_5xx_is_exact():
    assert classify_line("HTTP/1.1 500 Internal Server Error") == Bucket.EXACT


def test_progress_line_is_dropped():
    assert classify_line("Progress: 42") == Bucket.DROP
    assert classify_line("====================") == Bucket.DROP
    assert classify_line("Already up to date.") == Bucket.DROP


def test_default_is_summarize():
    assert classify_line("anything else, mildly informative") == Bucket.SUMMARIZE


def test_filter_preserves_exact_drops_noise_summarizes_rest():
    raw = "\n".join([
        "INFO collected 100 items",      # drop (INFO)
        "PASS test_a",                   # summarize
        "PASS test_b",                   # summarize
        "PASS test_c",                   # summarize
        "PASS test_d",                   # summarize
        "FAILED tests/test_x.py::test_y",  # exact
        "  AssertionError: expected 5 got 3",  # exact
        '  File "tests/test_x.py", line 99, in test_y',  # exact
        "Progress: 50%",                 # drop
        "Already up to date",            # drop
    ])
    out, counts = filter_text(raw, max_summary_lines=2)
    # All EXACT lines preserved verbatim
    assert "AssertionError: expected 5 got 3" in out
    assert "FAILED tests/test_x.py::test_y" in out
    assert 'File "tests/test_x.py", line 99' in out
    # Drops gone
    assert "INFO collected" not in out
    assert "Progress:" not in out
    assert "Already up to date" not in out
    # Excess summarize lines collapsed
    assert "more lines summarized" in out
    # Counts add up
    assert counts["exact"] == 3
    assert counts["drop"] == 3
    assert counts["summarize"] == 4


def test_classify_output_chooses_reference_for_large_noisy_blob():
    # 20KB of noise, no EXACT line.
    big = ("INFO normal log line\n" * 1000)
    assert classify_output(big) == Bucket.REFERENCE


def test_classify_output_keeps_exact_when_present():
    # Even in a large blob, presence of an EXACT line wins.
    big = ("INFO normal log line\n" * 1000) + "AssertionError: expected 5 got 3\n"
    assert classify_output(big) == Bucket.EXACT


def test_empty_input_drops():
    assert classify_output("") == Bucket.DROP
    assert classify_line("") == Bucket.DROP
