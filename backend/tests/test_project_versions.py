import math

import pytest
from pydantic import ValidationError

from app.project_versions import MAX_NESTING_DEPTH, SnapshotCreateRequest, ProjectVersionService


def request(**overrides):
    values = {
        "title": "Initial scope",
        "description": "Manual snapshot",
        "snapshot_format": "manual_snapshot",
        "schema_version": 1,
        "snapshot": {"brief_markdown": "# Scope"},
    }
    values.update(overrides)
    return SnapshotCreateRequest(**values)


def test_snapshot_contract_accepts_arbitrary_json_object_and_digest_is_stable():
    first = request(snapshot={"b": [2, 1], "a": "x"})
    second = request(snapshot={"a": "x", "b": [2, 1]})
    assert ProjectVersionService._digest(first, include_metadata=False) == ProjectVersionService._digest(second, include_metadata=False)


def test_snapshot_contract_rejects_invalid_values_and_depth():
    with pytest.raises(ValidationError):
        request(title="   ")
    with pytest.raises(ValidationError):
        request(schema_version=0)
    with pytest.raises(ValidationError):
        request(snapshot={"bad": math.inf})
    nested = value = {}
    for _ in range(MAX_NESTING_DEPTH + 2):
        value["next"] = {}
        value = value["next"]
    with pytest.raises(ValidationError):
        request(snapshot=nested)


def test_snapshot_contract_rejects_unknown_outer_fields():
    with pytest.raises(ValidationError):
        request(requirements=[])
