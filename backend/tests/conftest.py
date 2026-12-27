import pytest


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """The suite must never send test data to live services."""
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
