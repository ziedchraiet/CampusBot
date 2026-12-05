"""Cache Redis des réponses : une question déjà posée est servie sans appeler le LLM.

Le quota gratuit du LLM est limité (8 000 jetons par minute chez Groq) et les étudiants posent
souvent les mêmes questions. La clé dépend de la question normalisée, du modèle, des consignes
et de la version du corpus : ajouter ou supprimer un document invalide toutes les réponses.
Si Redis est indisponible, le service répond normalement, sans cache.
"""

import hashlib
import logging
import re
from typing import Any

from app.schemas import AskResponse

logger = logging.getLogger(__name__)

PREFIX = "campusbot"
VERSION_KEY = f"{PREFIX}:corpus_version"


def normalize_question(question: str) -> str:
    """« Combien coûte la 3e année ? » et « combien coûte la 3e  année » donnent la même clé."""
    text = re.sub(r"\s+", " ", question.lower()).strip()
    return text.rstrip(" ?!.").replace("’", "'")


class AnswerCache:
    def __init__(self, client: Any, ttl_seconds: int, fingerprint: str) -> None:
        self.client = client
        self.ttl = ttl_seconds
        self.fingerprint = fingerprint  # modèle + consignes : les changer vide le cache

    def _key(self, question: str, top_k: int) -> str:
        version = self.client.get(VERSION_KEY) or b"0"
        if isinstance(version, bytes):
            version = version.decode()
        raw = f"{self.fingerprint}|{top_k}|{normalize_question(question)}"
        digest = hashlib.sha256(raw.encode()).hexdigest()[:32]
        return f"{PREFIX}:answer:{version}:{digest}"

    def get(self, question: str, top_k: int) -> AskResponse | None:
        try:
            value = self.client.get(self._key(question, top_k))
        except Exception:  # Redis indisponible : on continue sans cache
            logger.warning("Cache Redis indisponible (lecture)", exc_info=True)
            return None
        return AskResponse.model_validate_json(value) if value else None

    def set(self, question: str, top_k: int, response: AskResponse) -> None:
        try:
            self.client.set(
                self._key(question, top_k),
                response.model_dump_json(exclude={"trace"}),
                ex=self.ttl,
            )
        except Exception:
            logger.warning("Cache Redis indisponible (écriture)", exc_info=True)

    def invalidate(self) -> None:
        """Les documents ont changé : les anciennes clés ne sont plus lues (et expirent seules)."""
        try:
            self.client.incr(VERSION_KEY)
        except Exception:
            logger.warning("Cache Redis indisponible (invalidation)", exc_info=True)


def fingerprint(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:12]
