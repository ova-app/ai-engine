"""Recherche de passages BOAMP : plein texte, vecteurs, hybride (fusion RRF).

Trois modes, pour l'ablation B1 (EVAL.md §7) :
- `search_fulltext` : classement plein texte français (mots de la question reliés par OU ;
  poids : objet > acheteur > texte), sans embeddings.
- `search_vector` : distance cosinus sur `mistral-embed`.
- `search_hybrid` : fusion des deux classements par RRF (Reciprocal Rank Fusion).

Filtres fermés (`FILTERS`), appliqués avant le classement. Une clé inconnue est refusée : le
modèle ne peut pas injecter de condition libre (règle 6 de CLAUDE.md), tout passe par des
paramètres liés. Constantes fixées ici avant toute mesure, non réglées sur le jeu de développement.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import psycopg

from app.exercises.embeddings import Embedder, to_pgvector
from app.exercises.text import tsquery_or

RRF_K = 60  # constante usuelle de la RRF (Cormack et al., 2009)
POOL = 50  # candidats gardés par classement avant fusion

FILTERS = {
    "departement": "code de département, ex. « 69 »",
    "parution_min": "date de parution minimale (incluse)",
    "parution_max": "date de parution maximale (incluse)",
    "limite_min": "date limite de réponse minimale (incluse)",
    "limite_max": "date limite de réponse maximale (incluse)",
    "secteur": "« Assurance » ou « Voirie »",
}
# Le code CPV prévu par EVAL.md n'est pas dans le corpus (BOAMP, champs retenus) :
# `secteur` le remplace. À noter au journal d'EVAL.md.

_WHERE = """
  (%(departement)s::text IS NULL OR departements @> ARRAY[%(departement)s::text])
  AND (%(parution_min)s::date IS NULL OR date_parution >= %(parution_min)s::date)
  AND (%(parution_max)s::date IS NULL OR date_parution <= %(parution_max)s::date)
  AND (%(limite_min)s::date IS NULL OR date_limite >= %(limite_min)s::date)
  AND (%(limite_max)s::date IS NULL OR date_limite <= %(limite_max)s::date)
  AND (%(secteur)s::text IS NULL OR secteur = %(secteur)s::text)
"""

_COLUMNS = "passage_id, idweb, header, texte"

SQL_FULLTEXT = f"""
WITH q AS (
    SELECT CASE WHEN %(tsq)s = '' THEN NULL ELSE to_tsquery('french', %(tsq)s) END AS tsq
)
SELECT {_COLUMNS}, ts_rank_cd(tsv, q.tsq) AS score
FROM rag_passages, q
WHERE q.tsq IS NOT NULL AND tsv @@ q.tsq AND {_WHERE}
ORDER BY score DESC, passage_id
LIMIT %(k)s
"""

SQL_VECTOR = f"""
SELECT {_COLUMNS}, 1 - (embedding <=> %(vec)s::vector) AS score
FROM rag_passages
WHERE embedding IS NOT NULL AND {_WHERE}
ORDER BY embedding <=> %(vec)s::vector, passage_id
LIMIT %(k)s
"""


@dataclass(frozen=True)
class Hit:
    passage_id: str
    idweb: str
    header: str
    text: str
    score: float  # score du mode (rang fusionné pour l'hybride)


def _filter_params(filters: dict | None) -> dict:
    filters = filters or {}
    unknown = set(filters) - set(FILTERS)
    if unknown:
        raise ValueError(f"filtre inconnu : {sorted(unknown)} ; permis : {sorted(FILTERS)}")
    params = {name: filters.get(name) for name in FILTERS}
    for name in ("parution_min", "parution_max", "limite_min", "limite_max"):
        if params[name] is not None:
            params[name] = date.fromisoformat(str(params[name])[:10])  # ValueError si invalide
    return params


def _run(conn: psycopg.Connection, sql: str, params: dict) -> list[Hit]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return [Hit(*row) for row in cur.fetchall()]


def search_fulltext(
    conn: psycopg.Connection, query: str, filters: dict | None = None, k: int = 5
) -> list[Hit]:
    params = _filter_params(filters) | {"tsq": tsquery_or(query), "k": k}
    return _run(conn, SQL_FULLTEXT, params)


def search_vector(
    conn: psycopg.Connection,
    query_vector: Sequence[float],
    filters: dict | None = None,
    k: int = 5,
) -> list[Hit]:
    params = _filter_params(filters) | {"vec": to_pgvector(query_vector), "k": k}
    return _run(conn, SQL_VECTOR, params)


def rrf(rankings: Sequence[Sequence[str]], k: int = RRF_K) -> list[tuple[str, float]]:
    """Fusion : score(d) = somme sur les classements de 1 / (k + rang), rang à partir de 1.

    Départage des égalités par identifiant, donc déterministe.
    """
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, doc in enumerate(ranking, start=1):
            scores[doc] = scores.get(doc, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def search_hybrid(
    conn: psycopg.Connection,
    query: str,
    query_vector: Sequence[float],
    filters: dict | None = None,
    k: int = 5,
    pool: int = POOL,
) -> list[Hit]:
    lexical = search_fulltext(conn, query, filters, pool)
    semantic = search_vector(conn, query_vector, filters, pool)
    by_id = {h.passage_id: h for h in [*semantic, *lexical]}
    fused = rrf([[h.passage_id for h in lexical], [h.passage_id for h in semantic]])
    return [
        Hit(h.passage_id, h.idweb, h.header, h.text, score)
        for pid, score in fused[:k]
        for h in [by_id[pid]]
    ]


def search(
    conn: psycopg.Connection,
    query: str,
    mode: str = "hybrid",
    filters: dict | None = None,
    k: int = 5,
    embedder: Embedder | None = None,
) -> list[Hit]:
    """Point d'entrée. `vector` et `hybrid` demandent `embedder` (un appel payant par requête)."""
    if mode == "fulltext":
        return search_fulltext(conn, query, filters, k)
    if mode not in ("vector", "hybrid"):
        raise ValueError(f"mode inconnu : {mode!r} ; permis : fulltext, vector, hybrid")
    if embedder is None:
        raise ValueError(f"le mode {mode!r} demande un embedder")
    vector = embedder([query]).vectors[0]
    if mode == "vector":
        return search_vector(conn, vector, filters, k)
    return search_hybrid(conn, query, vector, filters, k)
