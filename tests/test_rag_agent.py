"""Agent RAG BOAMP avec un modèle factice et des vecteurs factices (aucun appel réseau).

Les tests qui lisent la base demandent TEST_DATABASE_URL.
"""

import os
from datetime import date
from types import SimpleNamespace as NS

import pytest

from app.exercises.embeddings import EmbeddingResult
from rag.agent import ANSWER_TOOL, MAX_TURNS, SEARCH_TOOL, SYSTEM, RagAgent
from rag.chunking import chunk_avis
from rag.ingest import sync
from rag.search import FILTERS

TODAY = date(2026, 12, 3)


def tool_use(id_, name, args):
    return NS(type="tool_use", id=id_, name=name, input=args)


def message(*blocks, stop="tool_use"):
    usage = NS(input_tokens=100, output_tokens=10, cache_read_input_tokens=0)
    return NS(content=list(blocks), stop_reason=stop, usage=usage, model="faux")


class Scripted:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        return self.responses.pop(0)


def vec(i):
    return [1.0 if n == i else 0.0 for n in range(1024)]


class FakeEmbedder:
    """La requête `q<i>` donne le vecteur de base i."""

    def __call__(self, texts):
        return EmbeddingResult([vec(int(t[1:])) for t in texts], 7 * len(texts), "faux")


def search_call(id_, requete, **filtres):
    return tool_use(
        id_, "chercher_avis", {"requete": requete, "filtres": {k: None for k in FILTERS} | filtres}
    )


def final(texte="Réponse.", refus=False, citations=()):
    cites = [{"passage_id": p, "extrait": e} for p, e in citations]
    return tool_use("f", "repondre", {"texte": texte, "refus": refus, "citations": cites})


def avis(idweb, objet, texte, deps=("69",), parution="2026-10-16", secteur="Voirie"):
    return {
        "idweb": idweb, "nomacheteur": "Mairie de Test", "objet": objet, "secteur": secteur,
        "procedure_libelle": "Procédure Ouverte", "code_departement": list(deps),
        "dateparution": parution, "datelimitereponse": "2026-12-20T10:00:00+00:00",
        "url_avis": f"https://exemple.test/{idweb}",
        "sections": [{"section": "Objet du marché", "texte": texte}],
    }  # fmt: skip


@pytest.fixture
def conn():
    psycopg = pytest.importorskip("psycopg")
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL non défini")
    corpus = [
        avis("t-1", "Rénovation des chaussées", "Montant maximum annuel : 300 000 euros."),
        avis("t-2", "Assurance flotte", "Assurance des véhicules.", ("13",), "2026-09-05",
             "Assurance"),
    ]  # fmt: skip
    with psycopg.connect(url) as c:
        c.execute("DROP TABLE IF EXISTS rag_passages")
        c.commit()
        sync(c, [(a, p) for a in corpus for p in chunk_avis(a)])
        for n, doc in enumerate(["t-1", "t-2"]):
            c.execute(
                "UPDATE rag_passages SET embedding = %s::vector WHERE idweb = %s",
                ("[" + ",".join(str(x) for x in vec(n)) + "]", doc),
            )
        c.commit()
        yield c


def test_outils_et_filtres_fermes():
    assert SEARCH_TOOL["input_schema"]["properties"]["filtres"]["additionalProperties"] is False
    assert set(SEARCH_TOOL["input_schema"]["properties"]["filtres"]["properties"]) == set(FILTERS)
    assert ANSWER_TOOL["input_schema"]["required"] == ["texte", "refus", "citations"]
    assert "chercher_avis" in SYSTEM and "mot pour mot" in SYSTEM


def test_recherche_puis_reponse_citee(conn):
    llm = Scripted(
        message(search_call("a", "q0")),
        message(final("300 000 euros.", False, [("t-1#0", "300 000 euros")])),
    )
    agent = RagAgent(llm, conn, FakeEmbedder())
    answer = agent.ask("Quel montant ?", TODAY)
    assert answer.finished and not answer.refus
    assert answer.citations[0].passage_id == "t-1#0"
    assert "Montant maximum annuel" in answer.retrieved["t-1#0"]  # en-tête et texte gardés
    assert answer.embed_tokens == 7 and answer.turns == 2
    # Le modèle a reçu le passage dans le résultat d'outil.
    result = llm.requests[1]["messages"][-1]["content"][0]
    assert "t-1#0" in result["content"] and not result.get("is_error")
    assert llm.requests[0]["tools"][0]["strict"] is True


def test_seuil_ecarte_les_passages_peu_proches(conn):
    llm = Scripted(message(search_call("a", "q5")), message(final("Rien.", True)))
    answer = RagAgent(llm, conn, FakeEmbedder()).ask("Hors sujet ?", TODAY)  # cosinus 0 partout
    assert answer.retrieved == {} and answer.searches[0]["passages"] == []
    assert (
        "Aucun passage assez pertinent" in llm.requests[1]["messages"][-1]["content"][0]["content"]
    )
    assert answer.searches[0]["scores"]  # la recherche reste notable : scores gardés avant seuil


def test_sans_seuil_les_passages_passent(conn):
    llm = Scripted(message(search_call("a", "q5")), message(final("Rien.", True)))
    answer = RagAgent(llm, conn, FakeEmbedder(), seuil=None).ask("Hors sujet ?", TODAY)
    assert answer.retrieved  # B3 : sans seuil


def test_filtre_applique(conn):
    llm = Scripted(message(search_call("a", "q0", secteur="Assurance")), message(final("x", True)))
    answer = RagAgent(llm, conn, FakeEmbedder(), seuil=None).ask("q", TODAY)
    assert set(answer.searches[0]["scores"]) == {"t-2#0"}


def test_date_invalide_renvoyee_au_modele(conn):
    llm = Scripted(
        message(search_call("a", "q0", parution_min="demain")), message(final("x", True))
    )
    answer = RagAgent(llm, conn, FakeEmbedder()).ask("q", TODAY)
    result = llm.requests[1]["messages"][-1]["content"][0]
    assert result["is_error"] and answer.finished


def test_plafond_de_tours(conn):
    llm = Scripted(*[message(search_call(str(i), "q0")) for i in range(MAX_TURNS)])
    answer = RagAgent(llm, conn, FakeEmbedder()).ask("q", TODAY)
    assert answer.turns == MAX_TURNS and not answer.finished


def test_plafond_de_cout_modele_inconnu(conn):
    llm = Scripted(message(search_call("a", "q0")), message(final("x", True)))
    answer = RagAgent(llm, conn, FakeEmbedder(), max_cost_usd=1.0).ask("q", TODAY)
    assert answer.turns == 1 and not answer.finished  # coût « à mesurer » : on s'arrête


def test_arret_sans_repondre():
    llm = Scripted(message(NS(type="text", text="Bonjour."), stop="end_turn"))
    answer = RagAgent(llm, None, FakeEmbedder()).ask("q", TODAY)
    assert answer.texte == "Bonjour." and not answer.finished


def test_sans_agent_une_recherche_un_appel(conn):
    llm = Scripted(message(final("300 000 euros.", False, [("t-1#0", "300 000 euros")])))
    agent = RagAgent(llm, conn, FakeEmbedder())
    answer = agent.ask_direct("q0", TODAY)
    assert answer.finished and answer.turns == 1 and len(llm.requests) == 1
    request = llm.requests[0]
    assert [t["name"] for t in request["tools"]] == ["repondre"]
    assert "tool_choice" not in request  # ce modèle n'accepte pas de choix d'outil forcé
    assert "t-1#0" in request["messages"][0]["content"]
    assert "chercher_avis" not in request["system"][0]["text"]
    assert answer.embed_tokens == 7 and answer.searches[0]["arguments"]["filtres"] is None


def test_sans_agent_seuil_sans_passage(conn):
    llm = Scripted(message(final("Rien.", True)))
    answer = RagAgent(llm, conn, FakeEmbedder()).ask_direct("q5", TODAY)
    assert "Aucun passage assez pertinent" in llm.requests[0]["messages"][0]["content"]
    assert answer.retrieved == {} and answer.refus
