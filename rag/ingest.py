"""Ingestion du corpus BOAMP : découpe, stockage Postgres, embeddings.

Usage :
    python -m rag.ingest [--embed] [--sample N] [--max-tokens N] [--dry-run]

Base : RAG_DATABASE_URL (base du client B, jamais celle de DATABASE_URL). Clé : MISTRAL_API_KEY,
lue dans l'environnement seulement. Idempotent : un passage dont l'empreinte (SHA-256 du texte
embeddé) est déjà embeddée n'est ni réécrit ni repayé. Les passages disparus du corpus sont
supprimés (sauf avec `--sample`). Sans `--embed`, aucun appel payant. `--max-tokens` est un
plafond : l'ingestion s'arrête avant tout appel dont l'estimation le dépasse, et après un appel
qui le dépasse.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import psycopg

from app.exercises.embeddings import BATCH, MODEL, Embedder, MistralEmbedder, to_pgvector
from app.exercises.text import fold
from rag.chunking import Passage, chunk_avis

SCHEMA = Path(__file__).with_name("schema.sql")
CORPUS = Path(__file__).with_name("corpus") / "boamp"


class TokenCapExceeded(RuntimeError):
    pass


@dataclass
class Report:
    passages: int = 0
    inserted: int = 0
    deleted: int = 0
    embedded: int = 0
    reused: int = 0
    api_tokens: int = 0  # jetons facturés (champ `usage`)
    est_tokens: int = 0  # estimation pour les passages embeddés
    model: str = ""


def content_hash(passage: Passage) -> str:
    return hashlib.sha256(passage.embed_text.encode("utf-8")).hexdigest()


def read_corpus(directory: Path = CORPUS) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(directory.glob("*.json"))]


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value[:10]) if value else None


def build_passages(avis_list: list[dict]) -> list[tuple[dict, Passage]]:
    return [(avis, p) for avis in avis_list for p in chunk_avis(avis)]


def sync(
    conn: psycopg.Connection, items: list[tuple[dict, Passage]], prune: bool = True
) -> tuple[int, int]:
    """Insère ou met à jour les passages, supprime les absents. Garde les embeddings valides."""
    inserted = 0
    with conn.cursor() as cur:
        cur.execute(SCHEMA.read_text(encoding="utf-8"))
        for avis, p in items:
            cur.execute(
                """INSERT INTO rag_passages (passage_id, idweb, ordre, acheteur, objet, secteur,
                       procedure, departements, date_parution, date_limite, url_avis, header,
                       texte, tokens_est, content_hash, objet_fold, acheteur_fold, texte_fold)
                   VALUES (%(id)s, %(idweb)s, %(ordre)s, %(acheteur)s, %(objet)s, %(secteur)s,
                       %(procedure)s, %(deps)s, %(parution)s, %(limite)s, %(url)s, %(header)s,
                       %(texte)s, %(tokens)s, %(hash)s, %(objet_fold)s, %(acheteur_fold)s,
                       %(texte_fold)s)
                   ON CONFLICT (passage_id) DO UPDATE SET
                       idweb = EXCLUDED.idweb, ordre = EXCLUDED.ordre,
                       acheteur = EXCLUDED.acheteur, objet = EXCLUDED.objet,
                       secteur = EXCLUDED.secteur, procedure = EXCLUDED.procedure,
                       departements = EXCLUDED.departements,
                       date_parution = EXCLUDED.date_parution, date_limite = EXCLUDED.date_limite,
                       url_avis = EXCLUDED.url_avis, header = EXCLUDED.header,
                       texte = EXCLUDED.texte, tokens_est = EXCLUDED.tokens_est,
                       content_hash = EXCLUDED.content_hash, objet_fold = EXCLUDED.objet_fold,
                       acheteur_fold = EXCLUDED.acheteur_fold, texte_fold = EXCLUDED.texte_fold
                   WHERE rag_passages.content_hash <> EXCLUDED.content_hash
                      OR rag_passages.header <> EXCLUDED.header
                   RETURNING (xmax = 0) AS inserted""",
                {
                    "id": p.passage_id,
                    "idweb": p.idweb,
                    "ordre": p.ordre,
                    "acheteur": avis.get("nomacheteur") or "",
                    "objet": avis.get("objet") or "",
                    "secteur": avis.get("secteur") or "",
                    "procedure": avis.get("procedure_libelle") or "",
                    "deps": avis.get("code_departement") or [],
                    "parution": _date(avis.get("dateparution")),
                    "limite": _date(avis.get("datelimitereponse")),
                    "url": avis.get("url_avis") or "",
                    "header": p.header,
                    "texte": p.text,
                    "tokens": p.tokens_est,
                    "hash": content_hash(p),
                    "objet_fold": fold(avis.get("objet") or ""),
                    "acheteur_fold": fold(avis.get("nomacheteur") or ""),
                    "texte_fold": fold(p.text),
                },
            )
            row = cur.fetchone()
            inserted += bool(row and row[0])
        deleted = 0
        if prune:
            cur.execute(
                "DELETE FROM rag_passages WHERE NOT (passage_id = ANY(%s))",
                ([p.passage_id for _, p in items],),
            )
            deleted = cur.rowcount
    conn.commit()
    return inserted, deleted


def embed_missing(
    conn: psycopg.Connection,
    items: list[tuple[dict, Passage]],
    embedder: Embedder,
    max_tokens: int | None = None,
) -> Report:
    """Embedde les passages sans embedding valide. Réutilise un vecteur de même empreinte."""
    report = Report(passages=len(items))
    wanted = {p.passage_id: p for _, p in items}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT passage_id FROM rag_passages WHERE passage_id = ANY(%s)"
            " AND (embedding IS NULL OR embedding_hash IS DISTINCT FROM content_hash)",
            (list(wanted),),
        )
        todo = [wanted[r[0]] for r in cur.fetchall()]
        # Un même texte déjà embeddé ailleurs dans la table n'est pas repayé.
        cur.execute(
            "SELECT DISTINCT ON (embedding_hash) embedding_hash, embedding::text, embedding_model"
            " FROM rag_passages WHERE embedding IS NOT NULL"
        )
        known = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
        paid: list[Passage] = []
        for p in todo:
            h = content_hash(p)
            if h in known:
                cur.execute(
                    "UPDATE rag_passages SET embedding = %s::vector, embedding_hash = %s,"
                    " embedding_model = %s WHERE passage_id = %s",
                    (known[h][0], h, known[h][1], p.passage_id),
                )
                report.reused += 1
            else:
                paid.append(p)
        conn.commit()
        report.est_tokens = sum(p.tokens_est for p in paid)
        if max_tokens is not None and report.est_tokens > max_tokens:
            raise TokenCapExceeded(
                f"estimation {report.est_tokens} jetons > plafond {max_tokens} : rien envoyé"
            )
        # Un appel et une écriture par lot : une coupure réseau ne perd que le lot en cours.
        for start in range(0, len(paid), BATCH):
            batch = paid[start : start + BATCH]
            result = embedder([p.embed_text for p in batch])
            report.api_tokens += result.tokens
            report.model = result.model
            for p, vec in zip(batch, result.vectors, strict=True):
                cur.execute(
                    "UPDATE rag_passages SET embedding = %s::vector, embedding_hash = %s,"
                    " embedding_model = %s WHERE passage_id = %s",
                    (to_pgvector(vec), content_hash(p), result.model, p.passage_id),
                )
            report.embedded += len(batch)
            conn.commit()
            if max_tokens is not None and report.api_tokens > max_tokens:
                raise TokenCapExceeded(
                    f"{report.api_tokens} jetons facturés > plafond {max_tokens} (déjà écrits)"
                )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--embed", action="store_true", help="appels payants à mistral-embed")
    parser.add_argument("--sample", type=int, help="N passages régulièrement espacés (essai)")
    parser.add_argument("--max-tokens", type=int, help="plafond de jetons d'embedding")
    parser.add_argument("--dry-run", action="store_true", help="découpe et estime, sans base")
    args = parser.parse_args()

    items = build_passages(read_corpus())
    if args.sample:
        items = items[:: max(len(items) // args.sample, 1)][: args.sample]
    est = sum(p.tokens_est for _, p in items)
    print(
        f"{len(items)} passages, {est} jetons estimés ({est / max(len(items), 1):.0f} en moyenne)"
    )
    if args.dry_run:
        return

    url = os.environ["RAG_DATABASE_URL"]
    if url == os.environ.get("DATABASE_URL"):
        raise SystemExit("RAG_DATABASE_URL doit être distincte de DATABASE_URL (règle 5)")
    with psycopg.connect(url) as conn:
        inserted, deleted = sync(conn, items, prune=not args.sample)
        print(f"base : {inserted} passages ajoutés ou modifiés, {deleted} supprimés")
        if args.embed:
            report = embed_missing(conn, items, MistralEmbedder(), args.max_tokens)
            print(
                f"embeddings : {report.embedded} payés, {report.reused} réutilisés, "
                f"{report.api_tokens} jetons facturés (estimation {report.est_tokens}), "
                f"modèle {report.model or MODEL}"
            )


if __name__ == "__main__":
    main()
