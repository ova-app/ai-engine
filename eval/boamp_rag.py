"""Mesure de l'agent RAG BOAMP sur le jeu de développement (EVAL.md §3, §5, journal du 03/12/2026).

Usage :
    python -m eval.boamp_rag [--ids b01 b02 …] [--sans-seuil] [--sans-agent] [--suffixe S]
                             [--plafond-total-usd P] [--plafond-question-usd P]

Bases : RAG_DATABASE_URL. Clés : ANTHROPIC_API_KEY, MISTRAL_API_KEY (environnement seulement).
Ne lit que `dev.jsonl` (`load_dev`). Notation entièrement déterministe, sans juge LLM :

- recall@5, MRR : un passage d'un avis de `sources` dans les passages du premier appel de recherche
  (profondeur `K`, avant le seuil de refus : la recherche est notée seule).
- exactitude (`fait`, `meta`) : chaque groupe de `reponse_contient` figure dans la réponse.
- fidélité d'une réponse non refusée : au moins une citation, tout passage cité a été renvoyé à
  l'agent, tout extrait figure mot pour mot dans le passage cité, et pour `fait` et `meta` un
  passage cité contient la valeur attendue.
- refus manqué : réponse non refusée à une question `refus` ; faux refus : refus à une question
  avec `sources`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
import unicodedata
from datetime import date
from pathlib import Path

import psycopg

from app.exercises.embeddings import MistralEmbedder
from eval.datasets import load_dev
from eval.exercise_search import RESULTS_DIR, _git
from eval.stats import bootstrap_ci, hit_at, percentile, reciprocal_rank
from rag.agent import EFFORT, MODE, MODEL, SEUIL_COSINUS, AnthropicLLM, K, RagAgent, RagAnswer

EMBED_USD_PER_MILLION = 0.10  # docs.mistral.ai/inference/pricing, relevé le 03/12/2026
_DIGIT_GAP = re.compile(r"(?<=\d)[\s  ]+(?=\d)")
_SPACES = re.compile(r"\s+")


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFC", text).lower()
    previous = None
    while previous != text:  # « 3 000 000 » : une paire de chiffres à la fois
        previous, text = text, _DIGIT_GAP.sub("", text)
    return text


def contains_value(text: str, groups: list[list[str]]) -> bool:
    """Règles de `eval/sets/boamp/README.md` : un groupe est satisfait par une de ses variantes."""
    plain = _norm(text)
    squeezed = _SPACES.sub("", plain)
    for group in groups:
        ok = False
        for variant in group:
            v = _norm(variant)
            if v.isdigit():  # pas collée à d'autres chiffres : 300000 ne valide pas 3000000
                ok = re.search(rf"(?<!\d){re.escape(v)}(?!\d)", plain) is not None
            else:
                ok = _SPACES.sub("", v) in squeezed
            if ok:
                break
        if not ok:
            return False
    return True


def quote_in(passage: str, extrait: str) -> bool:
    """Mot pour mot, espaces normalisés (retours à la ligne compris), casse respectée."""
    needle = _SPACES.sub(" ", extrait).strip()
    return bool(needle) and needle in _SPACES.sub(" ", passage)


def score_question(item: dict, answer: RagAnswer) -> dict:
    sources = set(item["sources"])
    first = list(answer.searches[0].get("scores", {})) if answer.searches else []
    authors = [pid.split("#")[0] for pid in first]
    row = {
        "id": item["id"],
        "type": item["type"],
        "termine": answer.finished,
        "refus": answer.refus,
        "texte": answer.texte,
        "citations": [{"passage_id": c.passage_id, "extrait": c.extrait} for c in answer.citations],
        "recherches": [
            {k: v for k, v in s.items() if k != "arguments"} | s["arguments"]
            for s in answer.searches
        ],
        "tours": answer.turns,
    }
    if item["refus"]:
        row["refus_manque"] = answer.finished and not answer.refus
        return row
    row |= {
        "hit5": hit_at(authors, sources, K),
        "rr": reciprocal_rank(authors, sources, K),
        "faux_refus": answer.finished and answer.refus,
    }
    if item["type"] in ("fait", "meta"):
        row["exact"] = (
            answer.finished
            and not answer.refus
            and contains_value(answer.texte, item["reponse_contient"])
        )
    if answer.finished and not answer.refus:
        cited = [answer.retrieved.get(c.passage_id) for c in answer.citations]
        checks = {
            "au_moins_une_citation": bool(answer.citations),
            "passages_recuperes": all(p is not None for p in cited),
            "extraits_exacts": all(
                p is not None and quote_in(p, c.extrait)
                for c, p in zip(answer.citations, cited, strict=True)
            ),
        }
        if item["type"] in ("fait", "meta"):
            checks["valeur_dans_un_passage_cite"] = any(
                contains_value(p, item["reponse_contient"]) for p in cited if p is not None
            )
        row["fidelite_controles"] = checks
        row["fidele"] = all(checks.values())
    return row


def _rate(values: list[bool]) -> dict:
    if not values:
        return {"n": 0, "valeur": None}
    mean, low, high = bootstrap_ci([float(v) for v in values])
    return {
        "n": len(values),
        "valeur": round(mean, 4),
        "ic95": [round(low, 4), round(high, 4)],
        "succes": sum(values),
    }


def summarize(rows: list[dict]) -> dict:
    answerable = [r for r in rows if "faux_refus" in r]
    refus = [r for r in rows if "refus_manque" in r]
    graded = [r for r in answerable if "exact" in r]
    answered = [r for r in answerable if "fidele" in r]
    lat = [r["latence_s"] for r in rows if "latence_s" in r]
    cost = [r["cout_usd"] for r in rows if isinstance(r.get("cout_usd"), float)]
    out = {
        "questions": len(rows),
        "recall@5": _rate([bool(r["hit5"]) for r in answerable]),
        "mrr": round(sum(r["rr"] for r in answerable) / len(answerable), 4) if answerable else None,
        "exactitude_fait_meta": _rate([r["exact"] for r in graded]),
        "fidelite_des_reponses": _rate([r["fidele"] for r in answered]),
        "refus_manques": {
            "n_questions_refus": len(refus),
            "manques": sum(r["refus_manque"] for r in refus),
        },
        "faux_refus": {
            "n_questions_repondables": len(answerable),
            "faux": sum(r["faux_refus"] for r in answerable),
        },
        "non_terminees": sum(not r["termine"] for r in rows),
        "tours_moyens": round(sum(r["tours"] for r in rows) / len(rows), 2) if rows else None,
    }
    if lat:
        out["latence_s"] = {
            "mediane": round(percentile(lat, 0.5), 2),
            "p95": round(percentile(lat, 0.95), 2),
        }
    if cost and len(cost) == len(rows):
        out["cout_usd"] = {
            "total": round(sum(cost), 5),
            "par_question": round(sum(cost) / len(cost), 5),
        }
    else:
        out["cout_usd"] = "à mesurer"
    return out


def index_info(conn) -> dict:
    n, n_vec, digest = conn.execute(
        "SELECT count(*), count(embedding),"
        " md5(string_agg(content_hash, '' ORDER BY passage_id)) FROM rag_passages"
    ).fetchone()
    if n_vec != n:
        raise SystemExit(f"{n_vec}/{n} passages ont un embedding : python -m rag.ingest --embed")
    return {"passages": n, "avec_embedding": n_vec, "empreinte_md5": digest}


def run_questions(
    agent: RagAgent, items: list[dict], plafond_total_usd: float, direct: bool = False
) -> tuple[list[dict], set[str]]:
    """Une réponse par question ; arrêt avant une question si le plafond est atteint."""
    rows, spent, models = [], 0.0, set()
    for item in items:
        if spent >= plafond_total_usd:
            print(f"plafond total {plafond_total_usd} $ atteint : arrêt avant {item['id']}")
            break
        start = time.perf_counter()
        ask = agent.ask_direct if direct else agent.ask
        answer = ask(item["question"], date.today())
        row = score_question(item, answer)
        row["latence_s"] = round(time.perf_counter() - start, 2)
        row["cout_usd"] = answer.cost_usd(EMBED_USD_PER_MILLION)
        row["jetons"] = vars(answer.usage) | {"embedding": answer.embed_tokens}
        models |= set(answer.models)
        spent += row["cout_usd"] if isinstance(row["cout_usd"], float) else 0.0
        rows.append(row)
        print(item["id"], "refus" if answer.refus else "réponse", row["cout_usd"], flush=True)
    return rows, models


def build_result(
    jeu: str, items: list[dict], rows: list[dict], models: set[str], index: dict,
    seuil: float | None, direct: bool = False,
) -> dict:  # fmt: skip
    return {
        "date": date.today().isoformat(),
        "fonction": "RAG BOAMP sans agent (B2)" if direct else "agent RAG BOAMP",
        "jeu": jeu,
        "questions_demandees": len(items),
        "questions_traitees": len(rows),
        "code": {
            "commit": _git("rev-parse", "HEAD"),
            "modifie": bool(_git("status", "--porcelain")),
        },
        "index": index,
        "modele_demande": MODEL,
        "modeles_ayant_repondu": sorted(models),
        "effort": EFFORT,
        "temperature": "non réglable : l'API refuse le paramètre (journal du 25/11/2026)",
        "modele_embedding": "mistral-embed",
        "parametres": {"mode": MODE, "seuil_cosinus": seuil, "k": K, "sans_agent": direct},
        "prix_embedding_usd_par_million": EMBED_USD_PER_MILLION,
        "mesures": summarize(rows),
        "questions": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ids", nargs="+", help="seulement ces questions (essai de coût)")
    parser.add_argument("--sans-seuil", action="store_true", help="B3 : pas de seuil de refus")
    parser.add_argument("--sans-agent", action="store_true", help="B2 : une recherche, un appel")
    parser.add_argument("--suffixe", default="", help="ajouté au nom du fichier de résultats")
    parser.add_argument("--plafond-total-usd", type=float, default=1.0)
    parser.add_argument("--plafond-question-usd", type=float, default=0.10)
    args = parser.parse_args()

    items = [i for i in load_dev("boamp") if not args.ids or i["id"] in args.ids]
    if not items:
        raise SystemExit("aucune question")
    seuil = None if args.sans_seuil else SEUIL_COSINUS
    path = Path(RESULTS_DIR) / f"{date.today().isoformat()}_boamp-rag{args.suffixe}.json"
    if path.exists():
        raise SystemExit(f"{path} existe : choisir un autre --suffixe")

    with psycopg.connect(os.environ["RAG_DATABASE_URL"]) as conn:
        index = index_info(conn)
        agent = RagAgent(
            AnthropicLLM(), conn, MistralEmbedder(), seuil=seuil,
            max_cost_usd=args.plafond_question_usd, embed_usd_per_million=EMBED_USD_PER_MILLION,
        )  # fmt: skip
        rows, models = run_questions(agent, items, args.plafond_total_usd, args.sans_agent)
    result = build_result("développement", items, rows, models, index, seuil, args.sans_agent)
    print(json.dumps(result["mesures"], ensure_ascii=False, indent=1))
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
