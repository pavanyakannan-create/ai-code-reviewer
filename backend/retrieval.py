import re

from sqlalchemy import func

import models

CANDIDATES = 20
RRF_K = 60
KEYWORD_WEIGHT = 0.3

def reciprocal_rank_fusion(
    rankings: list[list[int]],
    k: int = RRF_K,
    weights: list[float] | None = None,
) -> list[tuple[int, float]]:
    """Merge several ranked lists of ids. An id that ranks well in many lists wins.

    Each list can carry a weight, so a noisier list can count for less.
    """
    weights = weights or [1.0] * len(rankings)
    scores: dict[int, float] = {}
    for ranking, weight in zip(rankings, weights):
        for rank, item_id in enumerate(ranking, start=1):
            scores[item_id] = scores.get(item_id, 0.0) + weight / (k + rank)
    return sorted(scores.items(), key=lambda pair: pair[1], reverse=True)


def build_tsquery(question: str) -> str:
    """Turn a question into an OR query of plain words, e.g. 'get | current | user'.

    Only letters and digits are kept, so no search syntax can be injected, and
    identifiers like get_current_user are split the same way Postgres splits them.
    Postgres removes English stop words (the, where, how...) itself.
    """
    words = [w.lower() for w in re.findall(r"[A-Za-z0-9]+", question) if len(w) > 1]
    return " | ".join(dict.fromkeys(words))


def vector_search(db, repo_id: int, query_vector: list[float], limit: int = CANDIDATES):
    return (
        db.query(models.CodeChunk)
        .filter(models.CodeChunk.repository_id == repo_id)
        .order_by(models.CodeChunk.embedding.cosine_distance(query_vector))
        .limit(limit)
        .all()
    )


def keyword_search(db, repo_id: int, question: str, limit: int = CANDIDATES):
    expression = build_tsquery(question)
    if not expression:
        return []
    tsquery = func.to_tsquery("english", expression)
    return (
        db.query(models.CodeChunk)
        .filter(
            models.CodeChunk.repository_id == repo_id,
            models.CodeChunk.search_vector.op("@@")(tsquery),
        )
        .order_by(func.ts_rank_cd(models.CodeChunk.search_vector, tsquery).desc())
        .limit(limit)
        .all()
    )


def hybrid_search(
    db, repo_id: int, question: str, query_vector: list[float],
    top_k: int = 5, keyword_weight: float | None = None,
):
    vector_hits = vector_search(db, repo_id, query_vector)
    keyword_hits = keyword_search(db, repo_id, question)

    by_id = {chunk.id: chunk for chunk in [*vector_hits, *keyword_hits]}
    vector_ids = {chunk.id for chunk in vector_hits}
    keyword_ids = {chunk.id for chunk in keyword_hits}

    weight = KEYWORD_WEIGHT if keyword_weight is None else keyword_weight
    fused = reciprocal_rank_fusion(
        [[chunk.id for chunk in vector_hits], [chunk.id for chunk in keyword_hits]],
        weights=[1.0, weight],
    )

    results = []
    for chunk_id, score in fused[:top_k]:
        chunk = by_id[chunk_id]
        matched_by = []
        if chunk_id in vector_ids:
            matched_by.append("vector")
        if chunk_id in keyword_ids:
            matched_by.append("keyword")
        results.append({
            "id": chunk.id,
            "file_path": chunk.file_path,
            "start_line": chunk.start_line,
            "end_line": chunk.end_line,
            "content": chunk.content,
            "score": round(score, 4),
            "matched_by": matched_by,
        })
    return results