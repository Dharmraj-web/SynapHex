from typing import Any


def build_knowledge_graph(
    *,
    query: str,
    sources: list[dict[str, Any]],
    claims: list[dict[str, Any]],
    findings: list[dict[str, Any]],
) -> dict[str, Any]:
    """Extract entities, claims, sources, and relationships into a node-edge graph."""
    nodes: dict[str, dict[str, Any]] = {}
    edges: list[dict[str, str]] = []

    root_id = "topic:root"
    nodes[root_id] = {
        "id": root_id,
        "label": query[:64] or "Research Topic",
        "type": "topic",
        "metadata": {"query": query},
    }

    source_node_by_id: dict[str, str] = {}
    for idx, src in enumerate(sources):
        sid = str(src.get("id") or f"src-{idx + 1}")
        node_id = f"source:{sid}"
        source_node_by_id[sid] = node_id
        nodes[node_id] = {
            "id": node_id,
            "label": str(src.get("domain") or src.get("title") or "Source")[:40],
            "type": "source",
            "metadata": {
                "title": src.get("title"),
                "url": src.get("url"),
                "credibility_score": src.get("credibility_score"),
                "source_category": src.get("source_category"),
            },
        }
        edges.append(
            {
                "id": f"e-root-{node_id}",
                "source": root_id,
                "target": node_id,
                "relation": "INVESTIGATED_IN",
            }
        )

    for idx, claim in enumerate(claims):
        cid = str(claim.get("claim_id") or claim.get("id") or f"claim-{idx + 1}")
        c_node_id = f"claim:{cid}"
        label_status = str(
            claim.get("verification_label") or claim.get("verification_status") or "claim"
        )
        nodes[c_node_id] = {
            "id": c_node_id,
            "label": str(claim.get("claim_text") or "")[:55],
            "type": "claim",
            "metadata": {
                "full_text": claim.get("claim_text"),
                "status": label_status,
                "metric_value": claim.get("metric_value"),
                "timeframe": claim.get("timeframe"),
                "confidence_score": claim.get("confidence_score"),
            },
        }

        entity = str(claim.get("entity") or "").strip()
        if entity:
            ent_id = f"entity:{entity.lower()}"
            if ent_id not in nodes:
                nodes[ent_id] = {
                    "id": ent_id,
                    "label": entity[:40],
                    "type": "entity",
                    "metadata": {"entity": entity},
                }
                edges.append(
                    {
                        "id": f"e-root-{ent_id}",
                        "source": root_id,
                        "target": ent_id,
                        "relation": "INVOLVES",
                    }
                )
            edges.append(
                {
                    "id": f"e-{ent_id}-{c_node_id}",
                    "source": ent_id,
                    "target": c_node_id,
                    "relation": "HAS_CLAIM",
                }
            )

        for sid in (claim.get("supporting_source_ids") or []):
            s_node = source_node_by_id.get(str(sid))
            if s_node:
                edges.append(
                    {
                        "id": f"e-{c_node_id}-{s_node}",
                        "source": c_node_id,
                        "target": s_node,
                        "relation": (
                            "CONFLICTS_WITH"
                            if label_status in {"conflicting", "contradicted"}
                            else "SUPPORTED_BY"
                        ),
                    }
                )

    for idx, finding in enumerate(findings):
        cat = str(finding.get("category") or "general").strip()
        cat_id = f"category:{cat.lower()}"
        if cat_id not in nodes:
            nodes[cat_id] = {
                "id": cat_id,
                "label": cat[:32],
                "type": "category",
                "metadata": {"category": cat},
            }
            edges.append(
                {
                    "id": f"e-root-{cat_id}",
                    "source": root_id,
                    "target": cat_id,
                    "relation": "THEMATIC_TRACK",
                }
            )
        src_id = finding.get("source_id")
        if src_id and str(src_id) in source_node_by_id:
            s_node = source_node_by_id[str(src_id)]
            edges.append(
                {
                    "id": f"e-{cat_id}-{s_node}-{idx}",
                    "source": cat_id,
                    "target": s_node,
                    "relation": "EVIDENCED_BY",
                }
            )

    return {
        "nodes": list(nodes.values()),
        "edges": edges,
    }
