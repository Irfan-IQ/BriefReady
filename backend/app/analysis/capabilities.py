"""Optional semantic retrieval for downstream capability recommendations.

Eligibility is checked before retrieval. Embeddings suggest candidates but never
change a requirement's modality, polarity, or verification state.
"""

import numpy as np

from app.analysis.scope import eligible_task
from app.analysis.semantic_models import EmbeddingModel, cosine
from app.schemas import ExtractedRequirement


TASK_CAPABILITIES = {
    "Manage inventory": "Staff manage inventory and replenish sold-out products.",
    "Track deliveries": "Customers track their order delivery status and location.",
    "Set up account and authentication": "Customers sign in to their account using credentials or Google.",
    "Integrate booking and reservations": "Customers book or reserve an appointment or time slot.",
    "Integrate online ordering and payment": "Customers order products online and pay at checkout.",
    "Design information architecture": "Design pages and navigation for a website.",
    "Design visual style": "Design the visual style, layout, brand, and typography.",
}

TECH_CAPABILITIES = {
    "mobile": "Native or cross-platform iOS and Android mobile application.",
    "data": "Data ingestion, ETL pipeline, and data warehouse analytics.",
    "internal": "Internal administration dashboard for employees.",
    "auth": "Customers authenticate and sign in to personal accounts.",
    "realtime": "Live messaging and real-time updates.",
    "storage": "Users upload and store files or images.",
    "ai": "Artificial intelligence assistant or language model analysis.",
    "database": "Persist orders, customers, or transactional records.",
}


async def semantic_capabilities(requirements: list[ExtractedRequirement], embedder: EmbeddingModel | None,
                                deadline_seconds: float) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    eligible = [item for item in requirements if eligible_task(item)]
    if embedder is None or not eligible:
        return {}, {}
    descriptions = [*TASK_CAPABILITIES.values(), *TECH_CAPABILITIES.values()]
    try:
        vectors = await embedder.embed(descriptions, deadline_seconds)
        queries = await embedder.embed([item.statement for item in eligible], deadline_seconds)
        if vectors.shape[0] != len(descriptions) or queries.shape[0] != len(eligible):
            return {}, {}
    except Exception:
        return {}, {}
    task_names = list(TASK_CAPABILITIES)
    tag_names = list(TECH_CAPABILITIES)
    tasks: dict[str, list[str]] = {}
    tags: dict[str, list[str]] = {}
    for item, query in zip(eligible, queries, strict=True):
        scores = cosine(np.asarray(query), np.asarray(vectors))
        tasks[item.id] = [name for index, name in enumerate(task_names) if scores[index] >= 0.78]
        tags[item.id] = [name for index, name in enumerate(tag_names, len(task_names)) if scores[index] >= 0.80]
    return tasks, tags
