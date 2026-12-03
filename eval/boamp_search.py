"""Mesure B1 : recherche de passages BOAMP, plein texte, vecteurs, hybride (EVAL.md §3, §5, §7).

Usage :
    python -m eval.boamp_search [--modes fulltext vector hybrid] [--prix-usd-par-million-jetons P]

Base : RAG_DATABASE_URL. Les modes `vector` et `hybrid` demandent MISTRAL_API_KEY : chaque
question est embeddée une seule fois, le vecteur sert aux deux modes. Aucun filtre (la question
seule), les trois modes voient les mêmes questions. Ne lit que `dev.jsonl` (`load_dev`).

Notation (eval/sets/boamp/README.md) : sur les questions qui ont des sources (les refus sont
exclus, rien à retrouver), recall@5 = un passage des 5 premiers vient d'un avis de `sources` ;
MRR = 1/rang du premier tel passage parmi les 10 premiers. Pour les questions `liste`, on
rapporte aussi la part des avis de `sources` présents dans les 5 premiers passages.
Écrit eval/results/<date>_boamp-b1.json.
"""

from __future__ import annotations

import argparse
import json
import os
import time
from datetime import date
from pathlib import Path

import psycopg

from app.exercises.embeddings import MistralEmbedder
from eval.datasets import load_dev
from eval.exercise_search import RESULTS_DIR, _git
from eval.stats import bootstrap_ci, hit_at, paired_bootstrap_ci, percentile, reciprocal_rank
from rag.search import Hit, search_fulltext, search_hybrid, search_vector

DEPTH = 10  # passages récupérés (MRR) ; recall@5 lit les 5 premiers
MODES = ("fulltext", "vector", "hybrid")


def score_question(item: dict, hits: list[Hit]) -> dict:
    sources = set(item["sources"])
    authors = [h.idweb for h in hits]
    return {
        "hit5": hit_at(authors, sources),
        "rr": reciprocal_rank(authors, sources, DEPTH),
        "couverture5": len(sources & set(authors[:5])) / len(sources),
        "passages": [h.passage_id for h in hits],
    }


def run_mode(conn, mode: str, items: list[dict], vectors: dict[str, list[float]]) -> list[dict]:
    rows = []
    for item in items:
        start = time.perf_counter()
        q = item["question"]
        if mode == "fulltext":
            hits = search_fulltext(conn, q, None, DEPTH)
        elif mode == "vector":
            hits = search_vector(conn, vectors[item["id"]], None, DEPTH)
        else:
            hits = search_hybrid(conn, q, vectors[item["id"]], None, DEPTH)
        latency_ms = (time.perf_counter() - start) * 1000  # base seule : l'embedding est à part
        rows.append(
            {"id": item["id"], "type": item["type"], **score_question(item, hits)}
            | {"latence_base_ms": latency_ms}
        )
    return rows


def summarize(rows: list[dict]) -> dict:
    def block(subset: list[dict]) -> dict:
        out = {"n": len(subset)}
        for key, name in (("hit5", "recall@5"), ("rr", "MRR")):
            mean, low, high = bootstrap_ci([r[key] for r in subset])
            out[name] = {"valeur": round(mean, 4), "ic95": [round(low, 4), round(high, 4)]}
        return out

    lists = [r["couverture5"] for r in rows if r["type"] == "liste"]
    lat = [r["latence_base_ms"] for r in rows]
    types = sorted({r["type"] for r in rows})
    return {
        "global": block(rows),
        "par_type": {t: block([r for r in rows if r["type"] == t]) for t in types},
        "liste_couverture5": round(sum(lists) / len(lists), 4) if lists else None,
        "latence_base_ms": {
            "mediane": round(percentile(lat, 0.5), 2),
            "p95": round(percentile(lat, 0.95), 2),
        },
    }


def compare(a_rows: list[dict], b_rows: list[dict]) -> dict:
    """Différence a - b, bootstrap apparié sur les questions."""
    out = {}
    for key, name in (("hit5", "recall@5"), ("rr", "MRR")):
        mean, low, high = paired_bootstrap_ci([r[key] for r in a_rows], [r[key] for r in b_rows])
        out[name] = {"valeur": round(mean, 4), "ic95": [round(low, 4), round(high, 4)]}
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--modes", nargs="+", choices=MODES, default=list(MODES))
    parser.add_argument("--prix-usd-par-million-jetons", type=float)
    parser.add_argument("--sans-ecrire", action="store_true", help="affiche, n'écrit pas")
    args = parser.parse_args()

    items = [i for i in load_dev("boamp") if i["sources"]]
    n_refus = len(load_dev("boamp")) - len(items)
    vectors, tokens, model = {}, 0, None
    if {"vector", "hybrid"} & set(args.modes):
        embedded = MistralEmbedder()([i["question"] for i in items])
        vectors = {i["id"]: v for i, v in zip(items, embedded.vectors, strict=True)}
        tokens, model = embedded.tokens, embedded.model

    with psycopg.connect(os.environ["RAG_DATABASE_URL"]) as conn:
        n, n_vec, digest = conn.execute(
            "SELECT count(*), count(embedding),"
            " md5(string_agg(content_hash, '' ORDER BY passage_id)) FROM rag_passages"
        ).fetchone()
        if {"vector", "hybrid"} & set(args.modes) and n_vec != n:
            raise SystemExit(
                f"{n_vec}/{n} passages ont un embedding : python -m rag.ingest --embed"
            )
        rows = {m: run_mode(conn, m, items, vectors) for m in args.modes}

    price = args.prix_usd_par_million_jetons
    if not tokens:
        cost = 0
    else:
        cost = "à mesurer" if price is None else tokens / len(items) * price / 1e6
    result = {
        "date": date.today().isoformat(),
        "fonction": "recherche de passages BOAMP (ablation B1)",
        "jeu": "développement",
        "questions_notees": len(items),
        "questions_refus_exclues": n_refus,
        "code": {
            "commit": _git("rev-parse", "HEAD"),
            "modifie": bool(_git("status", "--porcelain")),
        },
        "index": {"passages": n, "avec_embedding": n_vec, "empreinte_md5": digest},
        "modele_embedding": model or "aucun (pas d'appel de modèle)",
        "temperature": "sans objet (embeddings)",
        "parametres": {"rrf_k": 60, "pool": 50, "filtres": "aucun", "profondeur": DEPTH},
        "jetons_questions_total": tokens,
        "prix_usd_par_million_jetons": price,
        "cout_usd_par_question_embedding": cost,
        "mesures": {m: summarize(r) for m, r in rows.items()},
        "ecarts_apparies": {
            f"{a} - {b}": compare(rows[a], rows[b])
            for a, b in (("hybrid", "fulltext"), ("hybrid", "vector"), ("vector", "fulltext"))
            if a in rows and b in rows
        },
        "questions": rows,
    }
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    print(
        json.dumps(
            {k: result[k] for k in ("mesures", "ecarts_apparies")}, ensure_ascii=False, indent=1
        )
    )
    if not args.sans_ecrire:
        path = Path(RESULTS_DIR) / f"{result['date']}_boamp-b1.json"
        path.write_text(text, encoding="utf-8")
        print(path)


if __name__ == "__main__":
    main()
