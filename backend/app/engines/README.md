# Next engine boundaries

`contracts.py` defines validation only. The next agents can implement three pure functions in separate modules:

```python
def rank_clarifications(data: ClarificationRankingInput) -> ClarificationRankingResult: ...
def build_action_brief(data: ActionBriefInput) -> ActionBriefResult: ...
def recommend_technologies(data: TechnologyRecommendationInput) -> TechnologyRecommendationResult: ...
```

Keep ranking and graph algorithms outside route handlers and `app.analysis`. Integrate their results into `AnalysisResponse.questions`, `.tasks`, and `.stack_candidates` after their behavior is tested. The `score` of a ranked clarification is 0–1, the `rank` starts at 1, and each explanation names the criteria that mattered. Task dependencies refer to task IDs; blocked tasks reference unresolved requirement IDs; cycles must be reported instead of silently ordered. Technology scores use the existing 0–100 candidate field and are empty for non-software projects. Weight vectors are nonnegative and normalized by the engine before use.
