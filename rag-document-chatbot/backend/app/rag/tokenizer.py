"""Token counting for chunking and context-window management.

Uses tiktoken's cl100k_base (the tokenizer behind text-embedding-3-small and
gpt-4o-class context accounting). If the encoding file cannot be loaded (e.g. an
offline build without the cached BPE file) we fall back to a conservative
regex approximation and log a warning, rather than crashing the pipeline.
"""

from __future__ import annotations

import logging
import math
import re
from functools import lru_cache

logger = logging.getLogger(__name__)

_FALLBACK_RE = re.compile(r"\w+|[^\w\s]", re.UNICODE)


class Tokenizer:
    def __init__(self, encoding_name: str = "cl100k_base") -> None:
        self.backend = "tiktoken"
        try:
            import tiktoken

            self._enc = tiktoken.get_encoding(encoding_name)
        except Exception as exc:  # network-less environments, missing cache, etc.
            logger.warning("tiktoken unavailable (%s); using approximate token counts", exc.__class__.__name__)
            self._enc = None
            self.backend = "approximate"

    def count(self, text: str) -> int:
        if not text:
            return 0
        if self._enc is not None:
            return len(self._enc.encode(text, disallowed_special=()))
        # ~1.25 BPE tokens per word/punctuation symbol for English prose (slight over-estimate is safe).
        return math.ceil(len(_FALLBACK_RE.findall(text)) * 1.25)


@lru_cache
def get_tokenizer() -> Tokenizer:
    return Tokenizer()
