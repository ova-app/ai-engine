"""Recherche de passages BOAMP. Les tests de classement demandent TEST_DATABASE_URL."""

import os

import pytest

from app.exercises.embeddings import EmbeddingResult
from rag.chunking import chunk_avis
from rag.ingest import sync
from rag.search import FILTERS, rrf, search, search_fulltext, search_hybrid, search_vector


def test_rrf_accord_des_deux_classements():
    fused = rrf([["a", "b", "c"], ["b", "a", "d"]])
    assert [d for d, _ in fused][:2] == ["a", "b"]  # a : 1er + 2e ; b : 2e + 1er ; égalité par id
    assert fused[0][1] == pytest.approx(1 / 61 + 1 / 62)


def test_rrf_present_dans_un_seul_classement():
    fused = dict(rrf([["a"], ["b"]]))
    assert fused["a"] == fused["b"] == pytest.approx(1 / 61)


def test_rrf_vide_et_deterministe():
    assert rrf([]) == []
    assert rrf([["x", "y"], []]) == rrf([["x", "y"], []])


def test_filtre_inconnu_refuse():
    with pytest.raises(ValueError, match="filtre inconnu"):
        search_fulltext(None, "voirie", {"sql": "1=1"})


def test_date_invalide_refusee():
    with pytest.raises(ValueError):
        search_fulltext(None, "voirie", {"parution_min": "demain"})


def test_mode_inconnu_et_embedder_manquant():
    with pytest.raises(ValueError, match="mode inconnu"):
        search(None, "q", mode="magique")
    with pytest.raises(ValueError, match="embedder"):
        search(None, "q", mode="hybrid")


def test_filtres_documentes():
    assert "departement" in FILTERS
    assert all(FILTERS.values())


def avis(idweb, objet, texte, deps=("69",), parution="2026-10-16", secteur="Voirie"):
    return {
        "idweb": idweb,
        "nomacheteur": "Mairie de Test",
        "objet": objet,
        "secteur": secteur,
        "procedure_libelle": "Procédure Ouverte",
        "code_departement": list(deps),
        "dateparution": parution,
        "datelimitereponse": "2026-12-20T10:00:00+00:00",
        "url_avis": f"https://exemple.test/{idweb}",
        "sections": [{"section": "Objet du marché", "texte": texte}],
    }


def vec(i):
    return [1.0 if n == i else 0.0 for n in range(1024)]


@pytest.fixture
def conn():
    psycopg = pytest.importorskip("psycopg")
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL non défini")
    corpus = [
        avis("t-1", "Rénovation des chaussées", "Travaux de rénovation des chaussées communales."),
        avis("t-2", "Assurance flotte", "Assurance des véhicules.",
             ("13",), "2026-09-05", "Assurance"),
        avis("t-3", "Signalisation", "Marquage au sol et panneaux.", ("69", "01"), "2026-11-20"),
    ]  # fmt: skip
    items = [(a, p) for a in corpus for p in chunk_avis(a)]
    with psycopg.connect(url) as c:
        c.execute("DROP TABLE IF EXISTS rag_passages")
        c.commit()
        sync(c, items)
        for n, doc in enumerate(["t-1", "t-2", "t-3"]):
            c.execute(
                "UPDATE rag_passages SET embedding = %s::vector WHERE idweb = %s",
                ("[" + ",".join(str(x) for x in vec(n)) + "]", doc),
            )
        c.commit()
        yield c


def ids(hits):
    return [h.idweb for h in hits]


def test_plein_texte_sans_accents(conn):
    assert ids(search_fulltext(conn, "chaussees renovation")) == ["t-1"]


def test_plein_texte_requete_de_mots_vides(conn):
    assert search_fulltext(conn, "le la de") == []


def test_vecteur_classe_par_cosinus(conn):
    assert ids(search_vector(conn, vec(2), k=3))[0] == "t-3"


def test_filtre_departement(conn):
    assert ids(search_vector(conn, vec(0), {"departement": "01"}, k=5)) == ["t-3"]
    assert ids(search_fulltext(conn, "assurance", {"departement": "69"})) == []


def test_filtre_dates_et_secteur(conn):
    assert ids(search_vector(conn, vec(0), {"parution_min": "2026-10-01"}, k=5)) == ["t-1", "t-3"]
    assert ids(search_vector(conn, vec(0), {"parution_min": "2026-11-01"}, k=5)) == ["t-3"]
    assert ids(search_vector(conn, vec(0), {"parution_max": "2026-09-30"}, k=5)) == ["t-2"]
    assert ids(search_vector(conn, vec(0), {"secteur": "Assurance"}, k=5)) == ["t-2"]
    assert search_vector(conn, vec(0), {"limite_min": "2027-01-01"}) == []


def test_filtre_injection_traitee_comme_valeur(conn):
    assert search_vector(conn, vec(0), {"departement": "69'; DROP TABLE rag_passages;--"}) == []
    assert search_vector(conn, vec(0), k=1)  # la table existe toujours


def test_hybride_favorise_l_accord(conn):
    # texte : t-1 ; vecteur : proche de t-1 puis t-3 -> t-1 doit être premier
    hits = search_hybrid(conn, "rénovation chaussées", vec(0), k=3)
    assert ids(hits)[0] == "t-1"
    assert len({h.passage_id for h in hits}) == len(hits)


def test_hybride_garde_les_candidats_d_un_seul_classement(conn):
    hits = search_hybrid(conn, "rénovation chaussées", vec(2), k=3)
    assert {"t-1", "t-3"} <= set(ids(hits))


def test_search_appelle_l_embedder_une_fois(conn):
    appels = []

    def embedder(texts):
        appels.append(list(texts))
        return EmbeddingResult([vec(1)], tokens=3, model="fake")

    assert ids(search(conn, "q", "vector", embedder=embedder, k=1)) == ["t-2"]
    assert appels == [["q"]]
    search(conn, "assurance", "fulltext")
    assert len(appels) == 1  # le plein texte ne paie rien
