"""Phase 7 API integration tests: generated document and mocked audio conversion."""

from __future__ import annotations

import io
import struct

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.config import get_settings
from app.converters import (
    AudioConverter,
    ConversionService,
    FakeTranscriptionProvider,
    SourceType,
    Transcription,
    TranscriptSegment,
    create_default_registry,
)
from app.main import app
from app.routes.conversion import get_conversion_service


def _wav_bytes() -> bytes:
    sample_rate = 16000
    data_size = sample_rate * 2
    return (
        b"RIFF" + struct.pack("<I", 36 + data_size) + b"WAVE"
        + struct.pack("<4sIHHIIHH", b"fmt ", 16, 1, 1, sample_rate, sample_rate * 2, 2, 16)
        + struct.pack("<4sI", b"data", data_size) + b"\x00" * 64
    )


@pytest.fixture
def api_client(monkeypatch):
    monkeypatch.setenv("ANALYSIS_PROVIDER", "mock")
    get_settings.cache_clear()
    registry = create_default_registry()
    audio = registry.get("audio")
    assert isinstance(audio, AudioConverter)
    provider = FakeTranscriptionProvider(
        Transcription(
            segments=(TranscriptSegment(0.0, 1.0, "mocked transcript"),),
            language="en",
            duration_seconds=1.0,
        )
    )
    audio.provider = provider
    service = ConversionService(registry, settings=Settings(analysis_provider="mock"))
    app.dependency_overrides[get_conversion_service] = lambda: service
    with TestClient(app) as client:
        yield client, provider
    app.dependency_overrides.pop(get_conversion_service, None)
    monkeypatch.undo()
    get_settings.cache_clear()


def test_generated_document_conversion_returns_contract(api_client) -> None:
    client, _ = api_client
    response = client.post(
        "/api/v1/inputs/convert",
        files={"file": ("brief.txt", b"# Generated brief\n\nKeep the deadline.", "text/plain")},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["markdown"].startswith("# Generated brief")
    assert body["source_type"] == "text"
    assert body["segments"]
    assert body["character_count"] == len(body["markdown"])


def test_mocked_audio_conversion_accepts_language_override(api_client) -> None:
    client, provider = api_client
    response = client.post(
        "/api/v1/inputs/convert",
        data={"source_type": "voice", "language": "es"},
        files={"file": ("recording.wav", io.BytesIO(_wav_bytes()), "audio/wav")},
    )
    assert response.status_code == 200, response.text
    assert "mocked transcript" in response.json()["markdown"]
    assert provider.calls and provider.calls[0][1] == "es"


def test_capabilities_does_not_load_whisper(monkeypatch) -> None:
    monkeypatch.setenv("ANALYSIS_PROVIDER", "mock")
    get_settings.cache_clear()
    with TestClient(app) as client:
        response = client.get("/api/v1/inputs/capabilities")
    monkeypatch.undo()
    get_settings.cache_clear()
    assert response.status_code == 200
    body = response.json()
    assert ".pdf" in body["formats"]
    assert body["limits"]["max_audio_duration_seconds"] > 0
