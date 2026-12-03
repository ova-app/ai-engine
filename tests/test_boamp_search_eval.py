"""Notation de la mesure B1. Sans réseau, sans base."""

import pytest

from eval.boamp_search import compare, score_question, summarize
from rag.search import Hit


def hits(*idwebs):
    return [Hit(f"{w}#{n}", w, "", "", 0.0) for n, w in enumerate(idwebs)]


def item(sources, type_="fait"):
    return {"sources": sources, "type": type_}


def test_trouve_au_rang_deux():
    s = score_question(item(["b"]), hits("a", "b", "c"))
    assert (s["hit5"], s["rr"]) == (1.0, 0.5)


def test_hors_des_cinq_premiers_mais_dans_les_dix():
    s = score_question(item(["z"]), hits("a", "b", "c", "d", "e", "z"))
    assert (s["hit5"], s["rr"]) == (0.0, pytest.approx(1 / 6))


def test_absent():
    assert score_question(item(["z"]), hits("a", "b"))["rr"] == 0.0


def test_plusieurs_passages_du_meme_avis_ne_comptent_qu_une_fois_pour_la_couverture():
    s = score_question(item(["a", "b"], "liste"), hits("a", "a", "a"))
    assert s["couverture5"] == 0.5


def test_resume_et_ecart_apparie():
    a = [{"hit5": 1.0, "rr": 1.0, "couverture5": 1, "type": "fait", "latence_base_ms": 1.0}] * 4
    b = [{"hit5": 0.0, "rr": 0.0, "couverture5": 0, "type": "fait", "latence_base_ms": 2.0}] * 4
    assert summarize(a)["global"]["recall@5"]["valeur"] == 1.0
    assert compare(a, b)["recall@5"]["valeur"] == 1.0
