from wattclaw.scanner.redactor import redact


def test_aws_key():
    out, n = redact("config: AKIA1234567890123456 next")
    assert "AKIA" not in out
    assert "[REDACTED_AWS_KEY]" in out
    assert n == 1


def test_kv_assignment_keeps_keyname():
    out, n = redact('api_key = "abc1234567890def"\n')
    assert n == 1
    assert "api_key" in out
    assert "abc1234567890def" not in out


def test_private_key_block():
    raw = (
        "before\n-----BEGIN PRIVATE KEY-----\nABCDEF\nGHIJKL\n"
        "-----END PRIVATE KEY-----\nafter\n"
    )
    out, n = redact(raw)
    assert n == 1
    assert "REDACTED_PRIVATE_KEY_BLOCK" in out
    assert "ABCDEF" not in out


def test_no_false_positive_on_plain_text():
    out, n = redact("hello world, this is fine.")
    assert out == "hello world, this is fine."
    assert n == 0
