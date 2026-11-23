import pytest
from app import main, research_worker, worker
from app.model import ModelError
from fastapi.testclient import TestClient

_ENVS = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GROK_AI_API_KEY",
    "FOLIO_MODEL_STRONG",
    "FOLIO_MODEL_STANDARD",
    "FOLIO_MODEL_LIGHT",
)
_APPS = [main.app, worker.app, research_worker.app]


@pytest.fixture(autouse=True)
def _clean_model_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _ENVS:
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("app", _APPS)
def test_a_value_not_in_the_catalog_stops_the_service_at_start(
    monkeypatch: pytest.MonkeyPatch, app
) -> None:
    monkeypatch.setenv("FOLIO_MODEL_LIGHT", "openai:nothing")
    with pytest.raises(ModelError) as raised, TestClient(app):
        pass
    assert "FOLIO_MODEL_LIGHT" in str(raised.value)


@pytest.mark.parametrize("app", _APPS)
def test_a_partly_keyed_mapping_stops_the_service_at_start(
    monkeypatch: pytest.MonkeyPatch, app
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("FOLIO_MODEL_LIGHT", "anthropic:claude-haiku-5-5")
    with pytest.raises(ModelError), TestClient(app):
        pass


@pytest.mark.parametrize("app", _APPS)
def test_a_good_config_starts_the_service(monkeypatch: pytest.MonkeyPatch, app) -> None:
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


@pytest.mark.parametrize("app", _APPS)
def test_on_cloud_run_with_no_key_the_service_still_starts(
    monkeypatch: pytest.MonkeyPatch, app
) -> None:
    # The calls fail instead, so the person sees that the model is not set up.
    monkeypatch.setenv("K_SERVICE", "folio-api")
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
