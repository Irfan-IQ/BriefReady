"""Conservative project metadata candidates from a completed, evidenced analysis."""
import re
from datetime import date, datetime

from app.schemas import AnalysisResponse, ClientInput


_CLIENT = re.compile(r"\b(?i:we at|our company,?\s+|on behalf of)\s+([A-Z][A-Za-z0-9&.-]*(?:\s+[A-Z][A-Za-z0-9&.-]*){0,4})\b")
_SOFTWARE = re.compile(r"\b(?:website|web\s+(?:app|application|platform)|mobile\s+app|software|dashboard|API)\b", re.I)
_HARDWARE = re.compile(r"\b(?:hardware|physical device|circuit board|PCB|sensor|embedded device)\b", re.I)
_DATE = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},?\s+\d{4})\b", re.I)


def resolve_input_type(client_input: ClientInput) -> ClientInput:
    """Classify an unselected request before the existing analysis engines run."""
    if client_input.project_type != "unknown":
        return client_input
    software = bool(_SOFTWARE.search(client_input.text))
    hardware = bool(_HARDWARE.search(client_input.text))
    if software == hardware:
        return client_input
    return client_input.model_copy(update={"project_type": "software" if software else "hardware"})


def candidates(response: AnalysisResponse) -> dict[str, dict[str, str]]:
    text = response.input.text
    result: dict[str, dict[str, str]] = {}
    client = _CLIENT.search(text)
    if client:
        value = client.group(1).strip(" .,")
        if value.casefold() not in {"we", "our", "the", "a", "an"}:
            result["client_name"] = {"value": value, "quote": client.group(0)}

    software = _SOFTWARE.search(text)
    hardware = _HARDWARE.search(text)
    if bool(software) != bool(hardware):
        found = software or hardware
        assert found is not None
        result["project_type"] = {"value": "software" if software else "hardware", "quote": found.group(0)}

    dates: dict[str, str] = {}
    for requirement in response.requirements:
        if requirement.category != "deadline" or requirement.status != "confirmed":
            continue
        for evidence in requirement.evidence:
            if evidence.source_id != response.input.source_id or text[evidence.start:evidence.end] != evidence.quote:
                continue
            match = _DATE.fullmatch(evidence.quote.strip())
            if not match:
                continue
            sentence_start = max(text.rfind(".", 0, evidence.start), text.rfind("\n", 0, evidence.start), text.rfind("?", 0, evidence.start)) + 1
            before = text[sentence_start:evidence.start]
            explicit = re.search(r"\b(?:deadline|due|deliver|complete|launch)\b[^.!?]*$", before, re.I)
            completion_by = re.search(r"\b(?:build|finish|complete|deliver|launch|ready|need)\b[^.!?]*\bby\s*$", before, re.I)
            if not (explicit or completion_by):
                continue
            try:
                raw = match.group().replace(",", "")
                parsed = datetime.strptime(raw, "%Y-%m-%d" if raw[0].isdigit() else "%B %d %Y").date()
            except ValueError:
                continue
            dates[parsed.isoformat()] = evidence.quote
    if len(dates) == 1:
        value, quote = next(iter(dates.items()))
        result["deadline"] = {"value": value, "quote": quote}
    return result


def apply_candidates(project: object, response: AnalysisResponse, run_id: str) -> None:
    state = dict(getattr(project, "metadata_state", None) or {})
    for field, candidate in candidates(response).items():
        current = getattr(project, field)
        previous = dict(state.get(field) or {})
        value = candidate["value"]
        if previous.get("locked") or (current and current != "unknown" and previous.get("source") != "inferred"):
            continue
        if not current or current == "unknown":
            setattr(project, field, date.fromisoformat(value) if field == "deadline" else value)
            state[field] = {"source": "inferred", "quote": candidate["quote"], "run_id": run_id}
        elif str(current) != value and previous.get("source") == "inferred":
            state[field] = {**previous, "suggestion": {**candidate, "run_id": run_id}}
    setattr(project, "metadata_state", state)
