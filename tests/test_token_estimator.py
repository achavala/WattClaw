from wattclaw.context.token_estimator import estimate_tokens


def test_empty_returns_zero():
    assert estimate_tokens("") == 0


def test_short_text_positive():
    assert estimate_tokens("hello world") >= 1


def test_longer_text_more_tokens():
    short = estimate_tokens("hello")
    long = estimate_tokens("hello " * 200)
    assert long > short


def test_fallback_proportional_to_length():
    # Even without tiktoken, the fallback should grow with input.
    a = estimate_tokens("x" * 40)
    b = estimate_tokens("x" * 4000)
    assert b > a * 50
