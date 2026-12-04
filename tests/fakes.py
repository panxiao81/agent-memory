import re
import zlib
from collections.abc import Sequence

from agent_memory.embedding import DIMENSIONS, EmbeddingUnavailable, Purpose

# Paraphrases a real embedding model would place close together but that share no
# words, so full-text search cannot connect them.
CONCEPTS: dict[str, tuple[str, ...]] = {
    "editor": ("neovim", "text editing program"),
    "sleep": ("goes to bed", "bedtime"),
    "deploy": ("flux reconciles", "ships changes to the cluster"),
}
_CONCEPT_WEIGHT = 1.0
_TOKEN_WEIGHT = 0.1


class FakeEmbedder:
    """Deterministic stand-in for the embeddings service (an external boundary)."""

    model = "fake-embedding"

    def __init__(self) -> None:
        self.available = True
        self.calls = 0

    def embed(self, texts: Sequence[str], purpose: Purpose) -> list[list[float]]:
        self.calls += 1
        if not self.available:
            raise EmbeddingUnavailable("fake embedder is switched off")
        return [_vector(t) for t in texts]


def _vector(text: str) -> list[float]:
    v = [0.0] * DIMENSIONS
    low = text.lower()
    for i, phrases in enumerate(CONCEPTS.values()):
        if any(p in low for p in phrases):
            v[i] += _CONCEPT_WEIGHT
    for token in re.findall(r"\w+", low):
        v[len(CONCEPTS) + zlib.crc32(token.encode()) % (DIMENSIONS - len(CONCEPTS) - 1)] += (
            _TOKEN_WEIGHT
        )
    v[-1] = 0.01
    return v
