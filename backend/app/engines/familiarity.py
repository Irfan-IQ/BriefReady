"""Derive team_familiarity priors from a user's past accepted stacks.

A technology that keeps appearing in prior accepted candidates for a user
becomes more familiar (closer to 1.0); one never seen stays at the neutral
baseline. Pure function; callers pass in the list of past candidates.
"""

from collections import Counter

from app.schemas import TechnologyStackCandidate


_BASELINE = 0.5
_STEP = 0.1
_MAX = 1.0


def derive_familiarity(past_candidates: list[TechnologyStackCandidate]) -> dict[str, float]:
    """Return a per-technology familiarity in [0, 1].

    `past_candidates` should be candidates that were ranked #1 or explicitly
    picked by the user in previous analyses. Callers upstream own that filter.
    """
    counts: Counter[str] = Counter()
    for candidate in past_candidates:
        for component in candidate.components:
            counts[component.name] += 1
    return {
        name: min(_MAX, _BASELINE + _STEP * count)
        for name, count in counts.items()
    }
