"""Découpage 70 % développement / 30 % verrouillé (EVAL.md §2).

Seul module autorisé à écrire ou toucher le jeu verrouillé. Le développement lit les jeux
par `eval.datasets.load_dev`, qui n'ouvre que `dev.jsonl`. Un test (`tests/test_locked_guard.py`)
échoue si un autre fichier du dépôt mentionne le jeu verrouillé.

Disposition d'un jeu : `eval/sets/<nom>/dev.jsonl`, `locked.jsonl`, `manifest.json`.
Le manifeste porte la graine, les ids de chaque partie et l'empreinte sha256 de chaque fichier.
`verify` contrôle l'intégrité sans analyser le contenu du verrouillé (empreinte des octets).

Usage : python -m eval.split <nom> <source.jsonl> --seed <graine>
        python -m eval.split final <nom> --budget-usd X     (mesure unique, fin de phase)
        python -m eval.split final exercise_search --budget-usd X --base B.csv --textes T.csv
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections.abc import Sequence
from pathlib import Path

SETS_DIR = Path(__file__).resolve().parent / "sets"
DEV_FRACTION = 0.7
_DEV = "dev.jsonl"
_LOCKED = "locked.jsonl"
_MANIFEST = "manifest.json"


def split(items: Sequence[dict], seed: int, dev_fraction: float = DEV_FRACTION):
    """Renvoie (dev, verrouillé). Déterministe : tri par id, puis mélange à graine fixe."""
    ids = [it["id"] for it in items]
    if len(set(ids)) != len(ids):
        raise ValueError("ids en double dans le jeu")
    ordered = sorted(items, key=lambda it: it["id"])
    random.Random(seed).shuffle(ordered)
    n_dev = round(len(ordered) * dev_fraction)
    dev = sorted(ordered[:n_dev], key=lambda it: it["id"])
    held = sorted(ordered[n_dev:], key=lambda it: it["id"])
    return dev, held


def _dump(rows: Sequence[dict]) -> bytes:
    text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
    return text.encode("utf-8")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def split_and_write(name: str, items: Sequence[dict], seed: int, sets_dir: Path = SETS_DIR):
    dev, held = split(items, seed)
    target = sets_dir / name
    target.mkdir(parents=True, exist_ok=True)
    dev_bytes, held_bytes = _dump(dev), _dump(held)
    (target / _DEV).write_bytes(dev_bytes)
    (target / _LOCKED).write_bytes(held_bytes)
    manifest = {
        "name": name,
        "seed": seed,
        "dev_fraction": DEV_FRACTION,
        "n_total": len(items),
        "dev_ids": [r["id"] for r in dev],
        "locked_ids": [r["id"] for r in held],
        "sha256": {_DEV: _sha256(dev_bytes), _LOCKED: _sha256(held_bytes)},
    }
    (target / _MANIFEST).write_bytes(
        (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    )
    return manifest


def verify(name: str, sets_dir: Path = SETS_DIR) -> None:
    """Contrôle d'intégrité : empreintes conformes, parties disjointes, proportions, et
    découpage reproductible depuis les ids et la graine. Ne lit pas le contenu du verrouillé."""
    target = sets_dir / name
    manifest = json.loads((target / _MANIFEST).read_text(encoding="utf-8"))
    for fname in (_DEV, _LOCKED):
        actual = _sha256((target / fname).read_bytes())
        if actual != manifest["sha256"][fname]:
            raise AssertionError(f"{name}/{fname} modifié depuis le découpage")
    dev_ids, held_ids = manifest["dev_ids"], manifest["locked_ids"]
    if set(dev_ids) & set(held_ids):
        raise AssertionError(f"{name} : parties non disjointes")
    if len(dev_ids) + len(held_ids) != manifest["n_total"]:
        raise AssertionError(f"{name} : effectif incohérent")
    pseudo = [{"id": i} for i in dev_ids + held_ids]
    re_dev, re_held = split(pseudo, manifest["seed"], manifest["dev_fraction"])
    if [r["id"] for r in re_dev] != dev_ids or [r["id"] for r in re_held] != held_ids:
        raise AssertionError(f"{name} : découpage non reproductible avec la graine")
    on_disk_dev = [
        json.loads(line)["id"]
        for line in (target / _DEV).read_text(encoding="utf-8").splitlines()
        if line
    ]
    if on_disk_dev != dev_ids:
        raise AssertionError(f"{name} : ids de dev.jsonl différents du manifeste")


_ONCE = "mesure_unique.json"
FINAL_SETS = ("coach", "coach_jambes")


def mesure_unique(
    name: str,
    llm,
    budget_usd: float,
    sets_dir: Path = SETS_DIR,
    results_dir: Path | None = None,
    day: str | None = None,
) -> Path:
    """Mesure du coach sur la partie fermée d'un jeu, une seule fois (EVAL.md §2).

    Contrôle d'intégrité, puis écriture du témoin `mesure_unique.json` AVANT toute lecture du
    contenu et tout appel payant : un second lancement échoue, même après une panne. Le témoin
    et le fichier de résultats se commitent. Aucune note, aucun réglage ne suit cette mesure.
    """
    from datetime import date

    from eval import coach_eval  # import tardif : le module de mesure n'importe pas celui-ci

    if name not in FINAL_SETS:
        raise ValueError(f"mesure unique non prévue pour {name!r} (jeux : {FINAL_SETS})")
    if budget_usd <= 0:
        raise ValueError("un plafond de dépense strictement positif est obligatoire")
    day = day or date.today().isoformat()
    results_dir = results_dir or coach_eval.RESULTS_DIR
    target = sets_dir / name
    marker = target / _ONCE
    if marker.exists():
        raise RuntimeError(f"{name} : déjà mesuré (témoin {_ONCE}). Une seule mesure par jeu.")
    out = results_dir / f"{day}_{name}_{coach_eval.MODEL}_final.json"
    if out.exists():
        raise RuntimeError(f"{out.name} existe déjà")
    verify(name, sets_dir)
    marker.write_text(
        json.dumps({"date": day, "plafond_usd": budget_usd}, indent=2) + "\n", encoding="utf-8"
    )
    items = [
        json.loads(line) for line in (target / _LOCKED).read_text(encoding="utf-8").splitlines()
    ]
    items = [it for it in items if it]
    rows = coach_eval.run(items, llm, budget_usd=budget_usd)
    result = coach_eval.build_result(day, name, "fermé, mesure unique", items, rows, budget_usd)
    results_dir.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def mesure_unique_boamp(
    agent,
    index: dict,
    budget_usd: float,
    sets_dir: Path = SETS_DIR,
    results_dir: Path | None = None,
    day: str | None = None,
) -> Path:
    """Mesure de l'agent RAG BOAMP sur la partie fermée, une seule fois (EVAL.md §2).

    Même protocole que `mesure_unique` : intégrité, puis témoin écrit AVANT toute lecture du
    contenu et tout appel payant, plafond de dépense obligatoire. Ni note ni réglage ensuite.
    """
    from datetime import date

    from eval import boamp_rag  # import tardif : le module de mesure n'importe pas celui-ci

    if budget_usd <= 0:
        raise ValueError("un plafond de dépense strictement positif est obligatoire")
    day = day or date.today().isoformat()
    results_dir = results_dir or boamp_rag.RESULTS_DIR
    target = sets_dir / "boamp"
    marker = target / _ONCE
    if marker.exists():
        raise RuntimeError(f"boamp : déjà mesuré (témoin {_ONCE}). Une seule mesure par jeu.")
    out = Path(results_dir) / f"{day}_boamp-rag_final.json"
    if out.exists():
        raise RuntimeError(f"{out.name} existe déjà")
    verify("boamp", sets_dir)
    marker.write_text(
        json.dumps({"date": day, "plafond_usd": budget_usd}, indent=2) + "\n", encoding="utf-8"
    )
    items = [
        json.loads(line) for line in (target / _LOCKED).read_text(encoding="utf-8").splitlines()
    ]
    items = [it for it in items if it]
    rows, models = boamp_rag.run_questions(agent, items, budget_usd)
    result = boamp_rag.build_result(
        "fermé, mesure unique", items, rows, models, index, agent.seuil
    ) | {"plafond_usd": budget_usd}
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def mesure_unique_exercices(
    conn,
    embedder,
    budget_usd: float,
    catalogue: dict,
    sets_dir: Path = SETS_DIR,
    results_dir: Path | None = None,
    day: str | None = None,
) -> Path:
    """Ablation A1 sur la partie fermée de la recherche d'exercices, une fois (EVAL.md §2, §7).

    Les deux variantes du développement, sur les mêmes requêtes : plein texte et filtres (a1),
    embeddings et filtres (emb). Même protocole : intégrité, témoin écrit AVANT toute lecture du
    contenu et tout appel payant, plafond obligatoire. Ni note ni réglage ensuite.
    """
    import math
    from datetime import date

    from eval import exercise_search  # import tardif : le module de mesure n'importe pas celui-ci
    from eval.boamp_rag import EMBED_USD_PER_MILLION
    from eval.stats import paired_bootstrap_ci

    name = "exercise_search"
    if budget_usd <= 0:
        raise ValueError("un plafond de dépense strictement positif est obligatoire")
    day = day or date.today().isoformat()
    results_dir = Path(results_dir or exercise_search.RESULTS_DIR)
    target = sets_dir / name
    marker = target / _ONCE
    if marker.exists():
        raise RuntimeError(f"{name} : déjà mesuré (témoin {_ONCE}). Une seule mesure par jeu.")
    out = results_dir / f"{day}_exercise-search_final.json"
    if out.exists():
        raise RuntimeError(f"{out.name} existe déjà")
    verify(name, sets_dir)
    marker.write_text(
        json.dumps({"date": day, "plafond_usd": budget_usd}, indent=2) + "\n", encoding="utf-8"
    )
    items = [
        json.loads(line) for line in (target / _LOCKED).read_text(encoding="utf-8").splitlines()
    ]
    items = [it for it in items if it]
    # Borne haute grossière (un jeton pour 2 caractères) : rien n'est envoyé au-delà du plafond.
    estimate = sum(math.ceil(len(it["query"]) / 2) for it in items) * EMBED_USD_PER_MILLION / 1e6
    if estimate > budget_usd:
        raise RuntimeError(f"estimation {estimate:.6f} $ > plafond {budget_usd} $ : rien envoyé")
    rows = {
        "a1": exercise_search.run(conn, items),
        "emb": exercise_search.run(conn, items, embedder),
    }
    tokens = sum(r["tokens"] for r in rows["emb"])
    diff = {}
    for key, label in (("hit5", "recall@5"), ("rr", "MRR")):
        mean, low, high = paired_bootstrap_ci(
            [r[key] for r in rows["emb"]], [r[key] for r in rows["a1"]]
        )
        diff[label] = {"valeur": round(mean, 4), "ic95": [round(low, 4), round(high, 4)]}
    result = {
        "date": day,
        "fonction": "recherche d'exercices (ablation A1)",
        "jeu": "fermé, mesure unique",
        "plafond_usd": budget_usd,
        "code": {
            "commit": exercise_search._git("rev-parse", "HEAD"),
            "modifie": bool(exercise_search._git("status", "--porcelain")),
        },
        "catalogue": catalogue,
        "modele_embedding": sorted({r["model"] for r in rows["emb"]}),
        "temperature": "sans objet (embeddings)",
        "jetons_question_total": tokens,
        "prix_usd_par_million_jetons": EMBED_USD_PER_MILLION,
        "cout_usd_total": tokens * EMBED_USD_PER_MILLION / 1e6,
        "mesures": {v: exercise_search.summarize(rs) for v, rs in rows.items()},
        "ecart_apparie_emb_moins_a1": diff,
        "questions": rows,
    }
    results_dir.mkdir(exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out


def _main(argv: Sequence[str] | None = None) -> None:
    import sys

    args_in = list(sys.argv[1:] if argv is None else argv)
    if args_in and args_in[0] == "final":
        parser = argparse.ArgumentParser(prog="eval.split final")
        parser.add_argument("name")
        parser.add_argument("--budget-usd", type=float, required=True)
        parser.add_argument("--base", type=Path, help="exercise_search : CSV du catalogue")
        parser.add_argument("--textes", type=Path, help="exercise_search : CSV des textes")
        opts = parser.parse_args(args_in[1:])
        if opts.name == "exercise_search":
            import os

            import psycopg

            from app.exercises.embeddings import MistralEmbedder

            if not (opts.base and opts.textes):
                raise SystemExit("--base et --textes sont obligatoires pour exercise_search")
            with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
                n, n_vec = conn.execute(
                    "SELECT count(*), count(embedding) FROM exercises"
                ).fetchone()
                if n_vec != n:
                    raise SystemExit(f"{n_vec}/{n} exercices ont un embedding : --embed")
                catalogue = {
                    "n": n,
                    "sha256_base": hashlib.sha256(opts.base.read_bytes()).hexdigest(),
                    "sha256_textes": hashlib.sha256(opts.textes.read_bytes()).hexdigest(),
                }
                print(mesure_unique_exercices(conn, MistralEmbedder(), opts.budget_usd, catalogue))
            return
        from app.coach.agent import AnthropicLLM

        if opts.name == "boamp":
            import os

            import psycopg

            from app.exercises.embeddings import MistralEmbedder
            from eval.boamp_rag import EMBED_USD_PER_MILLION, index_info
            from rag.agent import RagAgent

            with psycopg.connect(os.environ["RAG_DATABASE_URL"]) as conn:
                agent = RagAgent(
                    AnthropicLLM(),
                    conn,
                    MistralEmbedder(),
                    max_cost_usd=0.10,
                    embed_usd_per_million=EMBED_USD_PER_MILLION,
                )
                print(mesure_unique_boamp(agent, index_info(conn), opts.budget_usd))
            return
        path = mesure_unique(opts.name, AnthropicLLM(), opts.budget_usd)
        print(path)
        return
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("name")
    parser.add_argument("source", type=Path)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args(args_in)
    rows = [
        json.loads(line) for line in args.source.read_text(encoding="utf-8").splitlines() if line
    ]
    manifest = split_and_write(args.name, rows, args.seed)
    print(
        f"{args.name} : {len(manifest['dev_ids'])} dev, "
        f"{len(manifest['locked_ids'])} verrouillées, graine {args.seed}"
    )


if __name__ == "__main__":
    _main()
