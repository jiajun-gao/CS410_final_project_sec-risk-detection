import pytest


@pytest.fixture(autouse=True)
def isolate_model_configuration(monkeypatch):
    # A developer's private provider settings must not affect offline tests.
    for name in ("LLM_PROVIDER", "LLM_MODEL", "LLM_REASONING_EFFORT", "LLM_API_KEY", "DEEPSEEK_API_KEY"):
        monkeypatch.delenv(name, raising=False)
