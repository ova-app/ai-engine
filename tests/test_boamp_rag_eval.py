"""Notation déterministe de l'agent RAG BOAMP. Sans réseau, sans base."""

from eval.boamp_rag import contains_value, quote_in, score_question, summarize
from rag.agent import Citation, RagAnswer

PASSAGE = "Avis 26-1 | Acheteur : Ville de Test\n\nMontant maximum annuel : 3 000 000 euros HT."


def test_valeur_espaces_dans_les_nombres():
    assert contains_value("Le montant est de 3 000 000 €", [["3000000"]])
    assert contains_value("3 000 000 euros", [["3000000"]])


def test_valeur_pas_collee_a_d_autres_chiffres():
    assert not contains_value("Le montant est de 3 000 000 €", [["300000"]])
    assert contains_value("300 000,00 €", [["300000"]])


def test_valeur_texte_et_groupes():
    assert contains_value("Reconductible 3 fois.", [["3fois", "trois"]])
    assert contains_value("Reconductible trois fois", [["3fois", "trois"]])
    assert not contains_value("Reconductible deux fois", [["3fois", "trois"]])
    assert not contains_value("3 fois", [["3fois"], ["lille"]])  # tous les groupes
    assert contains_value("3 fois à Lille", [["3fois"], ["lille"]])


def test_extrait_mot_pour_mot():
    assert quote_in(PASSAGE, "Montant maximum annuel : 3 000 000 euros HT.")
    assert quote_in(PASSAGE, "Ville de Test\n\nMontant maximum")  # espaces normalisés
    assert not quote_in(PASSAGE, "montant maximum annuel")  # casse respectée
    assert not quote_in(PASSAGE, "Montant annuel maximum")
    assert not quote_in(PASSAGE, "   ")


def reponse(texte="3 000 000 euros", refus=False, citations=(("26-1#0", "3 000 000 euros HT"),)):
    return RagAnswer(
        texte=texte,
        refus=refus,
        citations=[Citation(*c) for c in citations],
        retrieved={"26-1#0": PASSAGE},
        searches=[{"arguments": {"requete": "q"}, "scores": {"26-2#0": 0.9, "26-1#0": 0.8}}],
        turns=2,
        finished=True,
    )


FAIT = {"id": "b01", "type": "fait", "refus": False, "sources": ["26-1"],
        "reponse_contient": [["3000000"]]}  # fmt: skip
REFUS = {"id": "b37", "type": "refus", "refus": True, "sources": [], "reponse_contient": []}


def test_question_exacte_et_fidele():
    row = score_question(FAIT, reponse())
    assert row["hit5"] == 1.0 and row["rr"] == 0.5  # 2e passage
    assert row["exact"] and row["fidele"] and not row["faux_refus"]


def test_citation_non_recuperee_ou_extrait_invente():
    inconnu = score_question(FAIT, reponse(citations=(("26-9#0", "x"),)))
    assert not inconnu["fidele"]
    assert not inconnu["fidelite_controles"]["passages_recuperes"]
    invente = score_question(FAIT, reponse(citations=(("26-1#0", "3 000 000 euros TTC"),)))
    assert not invente["fidelite_controles"]["extraits_exacts"]


def test_valeur_absente_du_passage_cite():
    answer = reponse(citations=(("26-3#0", "Autre avis"),))
    answer.retrieved["26-3#0"] = "Avis 26-3 : autre avis sans montant."
    row = score_question(FAIT, answer)
    assert row["exact"]  # la réponse est juste
    assert not row["fidelite_controles"]["valeur_dans_un_passage_cite"]  # le passage cité l'ignore
    assert not row["fidele"]


def test_reponse_sans_citation_infidele():
    assert not score_question(FAIT, reponse(citations=()))["fidele"]


def test_faux_refus_et_refus_manque():
    faux = score_question(FAIT, reponse(refus=True, citations=()))
    assert faux["faux_refus"] and not faux["exact"] and "fidele" not in faux
    assert score_question(REFUS, reponse())["refus_manque"]
    assert not score_question(REFUS, reponse(refus=True, citations=()))["refus_manque"]


def test_non_terminee_ni_refus_manque_ni_faux_refus():
    a = reponse()
    a.finished = False
    assert not score_question(REFUS, a)["refus_manque"]
    assert not score_question(FAIT, a)["faux_refus"]


def test_resume():
    rows = [
        score_question(FAIT, reponse()) | {"latence_s": 3.0, "cout_usd": 0.01},
        score_question(REFUS, reponse(refus=True, citations=()))
        | {"latence_s": 2.0, "cout_usd": 0.01},
    ]
    s = summarize(rows)
    assert s["exactitude_fait_meta"]["succes"] == 1
    assert s["refus_manques"] == {"n_questions_refus": 1, "manques": 0}
    assert s["faux_refus"] == {"n_questions_repondables": 1, "faux": 0}
    assert s["cout_usd"]["total"] == 0.02
