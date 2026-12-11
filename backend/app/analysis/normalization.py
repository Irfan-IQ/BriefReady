from app.analysis.models import NormalizedInput
from app.schemas import ClientInput


def normalize_plain_text(client_input: ClientInput) -> NormalizedInput:
    """Plain text is already valid Markdown; identity preserves every source offset.

    Keeping the raw text as Markdown prevents evidence drift from whitespace,
    newline, or punctuation edits. Richer formatting requires an offset map later.
    """
    return NormalizedInput(
        source_text=client_input.text,
        markdown=client_input.text,
        source_id=client_input.source_id,
    )
