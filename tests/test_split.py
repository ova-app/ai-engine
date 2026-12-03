import json

import pytest

from eval import datasets, split


def _items(n: int) -> list[dict]:
    return [{"id": f"q{i:03d}", "v": i} for i in range(n)]


@pytest.mark.parametrize("n", [20, 50, 60])
def test_split_proportions_et_partition(n):
    dev, held = split.split(_items(n), seed=7)
    assert len(dev) == round(n * 0.7)
    assert len(dev) + len(held) == n
    dev_ids, held_ids = {r["id"] for r in dev}, {r["id"] for r in held}
    assert not dev_ids & held_ids
    assert dev_ids | held_ids == {r["id"] for r in _items(n)}


def test_split_deterministe_et_independant_de_l_ordre():
    items = _items(50)
    a = split.split(items, seed=7)
    b = split.split(list(reversed(items)), seed=7)
    assert a == b


def test_split_depend_de_la_graine():
    assert split.split(_items(50), seed=7)[0] != split.split(_items(50), seed=8)[0]


def test_split_refuse_ids_en_double():
    with pytest.raises(ValueError):
        split.split([{"id": "a"}, {"id": "a"}], seed=1)


def test_ecriture_verification_et_chargement(tmp_path):
    split.split_and_write("toy", _items(20), seed=3, sets_dir=tmp_path)
    split.verify("toy", sets_dir=tmp_path)
    dev = datasets.load_dev("toy", sets_dir=tmp_path)
    assert len(dev) == 14


def test_verify_detecte_une_modification(tmp_path):
    split.split_and_write("toy", _items(20), seed=3, sets_dir=tmp_path)
    p = tmp_path / "toy" / "dev.jsonl"
    rows = [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()]
    rows[0]["v"] = -1
    p.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    with pytest.raises(AssertionError):
        split.verify("toy", sets_dir=tmp_path)


def test_load_dev_refuse_les_chemins_hors_jeux(tmp_path):
    with pytest.raises(ValueError):
        datasets.load_dev("../x", sets_dir=tmp_path)


def _committed_sets():
    return sorted(p.parent.name for p in split.SETS_DIR.glob("*/manifest.json"))


@pytest.mark.parametrize("name", _committed_sets())
def test_jeux_commites_integres(name):
    split.verify(name)


def _toy_coach(tmp_path):
    from eval.datasets import load_dev

    items = load_dev("coach")[:10]
    split.split_and_write("coach", items, seed=5, sets_dir=tmp_path)
    return items


def test_mesure_unique_ecrit_le_temoin_et_refuse_un_second_lancement(tmp_path):
    from tests.test_coach_eval import absent_partout

    _toy_coach(tmp_path)
    out = split.mesure_unique(
        "coach", absent_partout, 1.0, sets_dir=tmp_path, results_dir=tmp_path, day="2026-01-01"
    )
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["mesures"]["global"]["n"] == 3  # 10 questions, 30 % mis de côté
    assert result["jeu"].startswith("fermé")
    assert (tmp_path / "coach" / "mesure_unique.json").exists()
    with pytest.raises(RuntimeError, match="déjà mesuré"):
        split.mesure_unique(
            "coach", absent_partout, 1.0, sets_dir=tmp_path, results_dir=tmp_path, day="2026-01-02"
        )


def test_mesure_unique_temoin_ecrit_avant_l_appel_payant(tmp_path):
    _toy_coach(tmp_path)

    def panne(**request):
        raise ConnectionError("réseau")

    with pytest.raises(ConnectionError):
        split.mesure_unique("coach", panne, 1.0, sets_dir=tmp_path, results_dir=tmp_path)
    assert (tmp_path / "coach" / "mesure_unique.json").exists()
    with pytest.raises(RuntimeError, match="déjà mesuré"):
        split.mesure_unique("coach", panne, 1.0, sets_dir=tmp_path, results_dir=tmp_path)


def test_mesure_unique_exige_plafond_jeu_prevu_et_integrite(tmp_path):
    _toy_coach(tmp_path)
    with pytest.raises(ValueError):
        split.mesure_unique("coach", None, 0, sets_dir=tmp_path)
    with pytest.raises(ValueError):
        split.mesure_unique("exercise_search", None, 1.0, sets_dir=tmp_path)
    with (tmp_path / "coach" / "dev.jsonl").open("a", encoding="utf-8") as f:
        f.write("\n")
    with pytest.raises(AssertionError):
        split.mesure_unique("coach", None, 1.0, sets_dir=tmp_path, results_dir=tmp_path)
    assert not (tmp_path / "coach" / "mesure_unique.json").exists()


def _toy_boamp(tmp_path):
    items = [
        {"id": f"t{i:02d}", "type": "fait", "question": f"Question {i} ?", "refus": i % 5 == 0,
         "sources": [] if i % 5 == 0 else [f"26-{i}"], "reponse_contient": [["x"]]}
        for i in range(10)
    ]  # fmt: skip
    split.split_and_write("boamp", items, seed=5, sets_dir=tmp_path)


class _AgentFactice:
    seuil = 0.8

    def ask(self, question, today):
        from rag.agent import RagAnswer

        return RagAnswer(texte="Je ne trouve pas.", refus=True, turns=1, finished=True)


def test_mesure_unique_boamp_temoin_et_second_lancement(tmp_path):
    _toy_boamp(tmp_path)
    out = split.mesure_unique_boamp(
        _AgentFactice(),
        {"passages": 0},
        1.0,
        sets_dir=tmp_path,
        results_dir=tmp_path,
        day="2026-01-01",
    )
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["jeu"].startswith("fermé") and result["questions_traitees"] == 3
    assert (tmp_path / "boamp" / "mesure_unique.json").exists()
    with pytest.raises(RuntimeError, match="déjà mesuré"):
        split.mesure_unique_boamp(
            _AgentFactice(), {}, 1.0, sets_dir=tmp_path, results_dir=tmp_path, day="2026-01-02"
        )


def _toy_exercices(tmp_path, monkeypatch):
    from eval import exercise_search

    items = [
        {"id": f"e{i:02d}", "category": "nom", "query": f"exercice {i}", "expected_codes": ["A"]}
        for i in range(10)
    ]
    split.split_and_write("exercise_search", items, seed=5, sets_dir=tmp_path)
    calls = []

    def run(conn, items, embedder=None):
        calls.append(embedder)
        found = ["A"] if embedder else ["B", "A"]
        return [
            {"id": it["id"], "category": it["category"], "query": it["query"], "results": found,
             "hit5": 1.0, "rr": 1.0 if embedder else 0.5, "latency_ms": 1.0,
             "tokens": 3 if embedder else 0, "model": "fake" if embedder else None}
            for it in items
        ]  # fmt: skip

    monkeypatch.setattr(exercise_search, "run", run)
    return calls


def test_mesure_unique_exercices_deux_variantes_et_second_lancement(tmp_path, monkeypatch):
    calls = _toy_exercices(tmp_path, monkeypatch)
    out = split.mesure_unique_exercices(
        None, "embedder", 0.01, {"n": 1}, sets_dir=tmp_path, results_dir=tmp_path, day="2026-01-01"
    )
    result = json.loads(out.read_text(encoding="utf-8"))
    assert calls == [None, "embedder"]
    assert result["jeu"].startswith("fermé")
    assert result["mesures"]["emb"]["global"]["n"] == 3
    assert result["ecart_apparie_emb_moins_a1"]["MRR"]["valeur"] == 0.5
    assert result["jetons_question_total"] == 9
    with pytest.raises(RuntimeError, match="déjà mesuré"):
        split.mesure_unique_exercices(
            None, "embedder", 0.01, {}, sets_dir=tmp_path, results_dir=tmp_path, day="2026-01-02"
        )


def test_mesure_unique_exercices_plafond_et_integrite(tmp_path, monkeypatch):
    calls = _toy_exercices(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        split.mesure_unique_exercices(None, None, 0, {}, sets_dir=tmp_path)
    with (tmp_path / "exercise_search" / "dev.jsonl").open("a", encoding="utf-8") as f:
        f.write("\n")
    with pytest.raises(AssertionError):
        split.mesure_unique_exercices(None, None, 1.0, {}, sets_dir=tmp_path, results_dir=tmp_path)
    assert not (tmp_path / "exercise_search" / "mesure_unique.json").exists()
    assert calls == []


def test_mesure_unique_exercices_estimation_au_dessus_du_plafond(tmp_path, monkeypatch):
    calls = _toy_exercices(tmp_path, monkeypatch)
    with pytest.raises(RuntimeError, match="rien envoyé"):
        split.mesure_unique_exercices(
            None, None, 1e-12, {}, sets_dir=tmp_path, results_dir=tmp_path
        )
    assert calls == []


def test_mesure_unique_boamp_plafond_et_integrite(tmp_path):
    _toy_boamp(tmp_path)
    with pytest.raises(ValueError):
        split.mesure_unique_boamp(_AgentFactice(), {}, 0, sets_dir=tmp_path)
    with (tmp_path / "boamp" / "dev.jsonl").open("a", encoding="utf-8") as f:
        f.write("\n")
    with pytest.raises(AssertionError):
        split.mesure_unique_boamp(_AgentFactice(), {}, 1.0, sets_dir=tmp_path, results_dir=tmp_path)
    assert not (tmp_path / "boamp" / "mesure_unique.json").exists()
