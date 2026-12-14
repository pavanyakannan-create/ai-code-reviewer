from functools import lru_cache

MODEL_NAME = "BAAI/bge-small-en-v1.5"
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache(maxsize=1)
def _model():
    # Imported here so the web app does not load the model until it is needed
    from fastembed import TextEmbedding

    return TextEmbedding(MODEL_NAME)


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed document chunks (384 numbers each)."""
    return [vector.tolist() for vector in _model().embed(texts)]


def embed_query(question: str) -> list[float]:
    """Embed a search question. This model works best with a short instruction prefix."""
    return embed_texts([QUERY_PREFIX + question])[0]