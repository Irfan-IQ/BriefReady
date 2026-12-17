"""Process-local model registry; model objects initialize lazily and once."""

from pathlib import Path
from threading import Lock

from app.analysis.semantic_models import OnnxEmbedding, OnnxNLI
from app.config import Settings


_lock = Lock()
_instances: dict[tuple[str, str, str], tuple[OnnxEmbedding, OnnxNLI]] = {}


def _runtime(root: str, embedding_id: str, nli_id: str):
    key = (root, embedding_id, nli_id)
    with _lock:
        if key not in _instances:
            base = Path(root)
            _instances[key] = (OnnxEmbedding(base / "embedding", embedding_id),
                               OnnxNLI(base / "nli", nli_id))
        return _instances[key]


def get_semantic_models(settings: Settings):
    if settings.semantic_mode == "off":
        return None, None
    return _runtime(settings.semantic_model_root, settings.embedding_model_id, settings.nli_model_id)
