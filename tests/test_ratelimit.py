"""Rate limits on online OCR (Vertex AI) for the public demo."""
from clinitrace import ratelimit


def test_per_visitor_and_daily_limits(monkeypatch):
    monkeypatch.setattr(ratelimit, "VERTEX_LIMIT_PER_IP_HOUR", 5)
    monkeypatch.setattr(ratelimit, "VERTEX_LIMIT_PER_DAY", 8)
    ratelimit.reset()
    t = 1_000_000.0
    assert ratelimit.take_vertex("1.1.1.1", 4, t) is None
    msg = ratelimit.take_vertex("1.1.1.1", 2, t + 10)  # would be 6 > 5
    assert msg and "5 files per visitor per hour" in msg and "1 left" in msg
    assert ratelimit.take_vertex("1.1.1.1", 1, t + 20) is None
    assert ratelimit.take_vertex("2.2.2.2", 3, t + 30) is None  # 8 today
    assert "daily allowance" in ratelimit.take_vertex("3.3.3.3", 1, t + 40)
    assert ratelimit.take_vertex("1.1.1.1", 1, t + 3700) is not None  # hour passed, but the day cap still holds
    assert ratelimit.take_vertex("1.1.1.1", 1, t + 86500) is None  # next day
    assert ratelimit.take_vertex("1.1.1.1", 0, t) is None
    ratelimit.reset()


def test_no_limits_by_default(monkeypatch):
    monkeypatch.setattr(ratelimit, "VERTEX_LIMIT_PER_IP_HOUR", 0)
    monkeypatch.setattr(ratelimit, "VERTEX_LIMIT_PER_DAY", 0)
    ratelimit.reset()
    assert all(ratelimit.take_vertex("x", 10, 1.0 + i) is None for i in range(20))


def test_engines_hide_project():
    from clinitrace.ingest import ocr

    v = ocr.engines()["vertex"]
    assert "project" not in v and "aaroca" not in v["note"] and "limits" in v


def test_llm_limits(monkeypatch):
    monkeypatch.setattr(ratelimit, "LLM_LIMIT_PER_IP_HOUR", 2)
    monkeypatch.setattr(ratelimit, "LLM_LIMIT_PER_DAY", 3)
    ratelimit.reset()
    t = 2_000_000.0
    assert ratelimit.llm_check("a", t) is None
    assert ratelimit.take_llm("a", t) is None and ratelimit.take_llm("a", t + 1) is None
    assert "per visitor per hour" in ratelimit.llm_check("a", t + 2)  # check does not use up the allowance
    assert "per visitor per hour" in ratelimit.take_llm("a", t + 2)
    assert ratelimit.take_llm("b", t + 3) is None
    assert "daily allowance" in ratelimit.take_llm("c", t + 4)
    assert ratelimit.take_llm("a", t + 86500) is None
    ratelimit.reset()


def test_vertex_llm_provider_is_wired(monkeypatch):
    from clinitrace.llm import client

    monkeypatch.setattr(client, "LLM_PROVIDER", "vertex")
    monkeypatch.setenv("VERTEX_ACCESS_TOKEN", "test-token")
    assert client.available() and client.model_name().startswith("vertex:")
