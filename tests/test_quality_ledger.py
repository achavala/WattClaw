from wattclaw.telemetry.quality_ledger import blast_radius


def test_blast_radius_weights_critical_paths():
    safe = blast_radius(["README.md", "docs/intro.md"])
    risky = blast_radius(["src/auth/session.py", ".env"])
    assert risky > safe


def test_blast_radius_unknown_files_count_one():
    score = blast_radius(["src/x.py"])
    assert score == 1


def test_blast_radius_first_match_wins():
    # ".env" matches before "/api/"
    s = blast_radius([".env", "src/api/handler.py"])
    # 10 (env) + 4 (api) = 14
    assert s == 14
