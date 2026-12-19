"""Deterministic graph data derived only from comparison results."""

from __future__ import annotations

from app.version_tracking.contracts import ComparisonGraph, GraphEdge, GraphNode, VersionComparison


def build_graph(result: VersionComparison, *, change_types: set[str] | None = None) -> ComparisonGraph:
    nodes: dict[str, GraphNode] = {}
    edges: dict[str, GraphEdge] = {}
    for change in result.changes:
        if change_types is not None and change.change_type not in change_types:
            continue
        for side, version_id, item in (("base", result.base_version_id, change.base),
                                       ("target", result.target_version_id, change.target)):
            if item is None:
                continue
            node_id = f"{side}:{item.stable_id}"
            nodes[node_id] = GraphNode(id=node_id, version_id=version_id,
                                       stable_requirement_id=item.stable_id, label=item.statement,
                                       status=item.status.value, lifecycle=item.lifecycle,
                                       change_type=change.change_type)
        if change.base is None or change.target is None:
            continue
        source, target = f"base:{change.base.stable_id}", f"target:{change.target.stable_id}"
        relationship = ("supersedes" if change.change_type == "superseded" else
                        "uncertain_match" if change.change_type == "uncertain" else
                        change.change_type if change.change_type in {"common", "modified", "clarified"} else "modified")
        edge_id = f"change:{source}:{target}"
        edges[edge_id] = GraphEdge(id=edge_id, source=source, target=target,
                                   relationship=relationship, explanation=change.explanation)
    for conflict in result.conflicts:
        source, target = f"target:{conflict.target_requirement_id}", f"target:{conflict.related_requirement_id}"
        if source not in nodes or target not in nodes:
            continue
        if conflict.classification == "unresolved":
            edge_id = "conflict:" + ":".join(sorted((source, target)))
            edges[edge_id] = GraphEdge(id=edge_id, source=source, target=target,
                                       relationship="contradicts" if conflict.source == "semantic" else "potential_conflict",
                                       explanation=conflict.explanation)
        elif conflict.classification == "intentional_revision":
            edge_id = f"supersedes:{target}:{source}"
            edges[edge_id] = GraphEdge(id=edge_id, source=target, target=source,
                                       relationship="supersedes", explanation=conflict.explanation)
    ordered_nodes = [nodes[key] for key in sorted(nodes)]
    ordered_edges = [edges[key] for key in sorted(edges)]
    assert all(edge.source in nodes and edge.target in nodes for edge in ordered_edges)
    return ComparisonGraph(nodes=ordered_nodes, edges=ordered_edges, summary=result.summary)
