from wattclaw.execution.diff_extractor import extract_diff


def test_raw_diff_returned_as_is():
    raw = "diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1,1 +1,1 @@\n-old\n+new\n"
    assert extract_diff(raw) == raw.strip()


def test_fenced_diff_block():
    text = "Here is the diff:\n```diff\ndiff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1,1 +1,1 @@\n-a\n+b\n```\nDone."
    out = extract_diff(text)
    assert out is not None
    assert out.startswith("diff --git")
    assert "```" not in out


def test_fenced_patch_block():
    text = "```patch\ndiff --git a/y b/y\n--- a/y\n+++ b/y\n@@ -1,1 +1,1 @@\n-a\n+b\n```"
    assert extract_diff(text) is not None


def test_no_diff_returns_none():
    assert extract_diff("just some prose, no diff here.") is None
    assert extract_diff("") is None
