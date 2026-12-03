"""Ingestion des passages BOAMP, embedder factice. Demande TEST_DATABASE_URL, sinon ignoré."""

import os

import pytest

from app.exercises.embeddings import EmbeddingResult
from app.exercises.text import fold
from rag.chunking import Passage
from rag.ingest import TokenCapExceeded, build_passages, embed_missing, sync


def avis(idweb, texte, departements=("69",), acheteur="Métropole de Lyon"):
    return {
        "idweb": idweb,
        "nomacheteur": acheteur,
        "objet": "Entretien de la voirie",
        "secteur": "Voirie",
        "procedure_libelle": "Procédure Ouverte",
        "code_departement": list(departements),
        "dateparution": "2026-10-16",
        "datelimitereponse": None,
        "url_avis": f"https://exemple.test/{idweb}",
        "sections": [{"section": "Objet du marché", "texte": texte}],
    }


class FakeEmbedder:
    def __init__(self):
        self.calls: list[list[str]] = []

    def __call__(self, texts):
        self.calls.append(list(texts))
        vectors = [[(len(t) % 7) / 7] + [0.0] * 1023 for t in texts]
        return EmbeddingResult(vectors, tokens=sum(len(t) // 4 for t in texts), model="fake-1")


@pytest.fixture
def conn():
    psycopg = pytest.importorskip("psycopg")
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL non défini")
    with psycopg.connect(url) as c:
        c.execute("DROP TABLE IF EXISTS rag_passages")
        c.commit()
        yield c


def items(*avis_list):
    return build_passages(list(avis_list))


def count(conn, where="true"):
    return conn.execute(f"SELECT count(*) FROM rag_passages WHERE {where}").fetchone()[0]


def test_sync_idempotent(conn):
    its = items(avis("a-1", "Premier avis."), avis("a-2", "Second avis."))
    assert sync(conn, its) == (2, 0)
    assert sync(conn, its) == (0, 0)
    assert count(conn) == 2


def test_embeddings_payes_une_seule_fois(conn):
    its = items(avis("a-1", "Premier avis."), avis("a-2", "Second avis, plus long."))
    sync(conn, its)
    emb = FakeEmbedder()
    r1 = embed_missing(conn, its, emb)
    assert (r1.embedded, len(emb.calls)) == (2, 1)
    r2 = embed_missing(conn, its, emb)
    assert (r2.embedded, len(emb.calls)) == (0, 1)  # aucun nouvel appel
    assert count(conn, "embedding IS NOT NULL") == 2
    assert (
        conn.execute("SELECT vector_dims(embedding) FROM rag_passages LIMIT 1").fetchone()[0]
        == 1024
    )


def test_texte_modifie_seul_reembedde(conn):
    sync(conn, items(avis("a-1", "Premier avis."), avis("a-2", "Second avis.")))
    emb = FakeEmbedder()
    embed_missing(conn, items(avis("a-1", "Premier avis."), avis("a-2", "Second avis.")), emb)
    nouveau = items(avis("a-1", "Premier avis."), avis("a-2", "Second avis corrigé."))
    sync(conn, nouveau)
    r = embed_missing(conn, nouveau, emb)
    assert r.embedded == 1
    assert "corrigé" in emb.calls[-1][0]


def test_meme_texte_reutilise_le_vecteur(conn):
    its = items(avis("a-1", "Texte identique."))
    sync(conn, its)
    emb = FakeEmbedder()
    embed_missing(conn, its, emb)
    # Même en-tête et même corps sous un autre identifiant : empreinte identique.
    clone = Passage("a-1#9", "a-1", 9, its[0][1].header, its[0][1].text, its[0][1].tokens_est)
    sync(conn, [*its, (its[0][0], clone)])
    r = embed_missing(conn, [*its, (its[0][0], clone)], emb)
    assert (r.reused, r.embedded, len(emb.calls)) == (1, 0, 1)


def test_plafond_bloque_avant_l_appel(conn):
    its = items(avis("a-1", "Phrase assez longue pour dépasser le plafond. " * 5))
    sync(conn, its)
    emb = FakeEmbedder()
    with pytest.raises(TokenCapExceeded):
        embed_missing(conn, its, emb, max_tokens=5)
    assert emb.calls == []
    assert count(conn, "embedding IS NOT NULL") == 0


def test_passages_disparus_supprimes(conn):
    sync(conn, items(avis("a-1", "Un."), avis("a-2", "Deux.")))
    assert sync(conn, items(avis("a-1", "Un."))) == (0, 1)
    assert count(conn) == 1


def test_plein_texte_francais_sans_accents(conn):
    sync(
        conn,
        items(
            avis("a-1", "Les travaux de rénovation des chaussées."),
            avis("a-2", "Assurance des véhicules.", acheteur="Mairie d'Albi"),
        ),
    )
    ids = conn.execute(
        "SELECT idweb FROM rag_passages WHERE tsv @@ to_tsquery('french', %s)",
        (fold("chaussée"),),
    ).fetchall()
    assert [r[0] for r in ids] == ["a-1"]
    acheteur = conn.execute(
        "SELECT idweb FROM rag_passages WHERE tsv @@ to_tsquery('french', 'albi')"
    ).fetchall()
    assert [r[0] for r in acheteur] == ["a-2"]


def test_filtres_metadonnees(conn):
    sync(conn, items(avis("a-1", "Un.", ("69", "01")), avis("a-2", "Deux.", ("13",))))
    rows = conn.execute("SELECT idweb FROM rag_passages WHERE departements @> ARRAY['01']")
    assert [r[0] for r in rows.fetchall()] == ["a-1"]
    assert count(conn, "date_parution = DATE '2026-10-16' AND date_limite IS NULL") == 2


def test_coupure_en_cours_de_route_garde_les_lots_ecrits(conn):
    its = items(*[avis(f"b-{i}", f"Avis numéro {i}. " * 60) for i in range(70)])
    sync(conn, its)
    emb = FakeEmbedder()

    def coupe_au_second_lot(texts):
        if emb.calls:
            raise ConnectionError("coupure")
        return emb(texts)

    with pytest.raises(ConnectionError):
        embed_missing(conn, its, coupe_au_second_lot)
    assert count(conn, "embedding IS NOT NULL") == 64
    assert embed_missing(conn, its, emb).embedded == len(its) - 64
