"""Découpage des avis en passages. Sans réseau, sans base."""

from rag.chunking import TARGET_TOKENS, chunk_avis, count_tokens, make_header


def avis(sections, **over):
    base = {
        "idweb": "26-1",
        "nomacheteur": "Ville de Test",
        "objet": "Entretien de la voirie",
        "secteur": "Voirie",
        "procedure_libelle": "Procédure Ouverte",
        "code_departement": ["69", "01"],
        "dateparution": "2026-10-16",
        "datelimitereponse": "2026-11-27T16:00:00+00:00",
        "sections": [{"section": "Objet du marché", "texte": t} for t in sections],
    }
    return base | over


def test_comptage_estime():
    assert count_tokens("") == 0
    assert count_tokens("a" * 28) == 10
    assert count_tokens("a" * 29) == 11


def test_entete_contient_les_metadonnees():
    h = make_header(avis([]))
    for attendu in ("26-1", "Ville de Test", "Entretien de la voirie", "Voirie",
                    "Procédure Ouverte", "69, 01", "2026-10-16", "2026-11-27"):  # fmt: skip
        assert attendu in h


def test_entete_valeurs_absentes():
    h = make_header(avis([], datelimitereponse=None, code_departement=[]))
    assert "Date limite : n/c" in h
    assert "Département : n/c" in h


def test_sections_courtes_fusionnees():
    passages = chunk_avis(avis(["Premier texte.", "Deuxième texte.", "Troisième."]))
    assert len(passages) == 1
    assert passages[0].passage_id == "26-1#0"
    assert "Deuxième texte." in passages[0].text


def test_texte_long_decoupe_sur_les_phrases():
    phrase = "Le titulaire exécute les prestations décrites au cahier des charges. "
    passages = chunk_avis(avis([phrase * 120]))
    assert len(passages) > 1
    for p in passages:
        assert p.tokens_est <= TARGET_TOKENS
        assert p.idweb == "26-1"
        assert p.header in p.embed_text
        assert p.text.rstrip().endswith(".")  # jamais coupé au milieu d'une phrase


def test_recouvrement_dans_une_section_coupee():
    phrases = [
        f"Phrase numéro {i} du cahier des charges, assez longue pour compter." for i in range(80)
    ]
    passages = chunk_avis(avis([" ".join(phrases)]))
    assert len(passages) > 1
    fin = passages[0].text.split("\n")[-1]
    assert passages[1].text.split("\n")[0] == fin


def test_pas_de_recouvrement_entre_sections():
    def phrase(c):
        return c * 99 + "."  # 100 caractères, 36 jetons

    target = count_tokens(make_header(avis([]))) + 1 + 90  # deux phrases tiennent, pas trois
    meme = chunk_avis(avis([phrase("a") + " " + phrase("b") + " " + phrase("c")]), target)
    assert meme[1].text.split("\n")[0] == phrase("b")  # même section : recouvrement
    deux = chunk_avis(avis([phrase("a") + " " + phrase("b"), phrase("c")]), target)
    assert [p.text for p in deux] == [phrase("a") + "\n" + phrase("b"), phrase("c")]


def test_phrase_geante_coupee_sur_les_mots():
    passages = chunk_avis(avis(["mot " * 3000]))
    assert len(passages) > 1
    assert all(p.tokens_est <= TARGET_TOKENS for p in passages)


def test_deterministe():
    a = avis(["Une phrase. " * 300, "Autre section. " * 50])
    assert chunk_avis(a) == chunk_avis(a)


def test_aucun_texte_perdu():
    a = avis([f"Phrase unique {i}." for i in range(200)])
    corps = "\n".join(p.text for p in chunk_avis(a))
    for i in range(200):
        assert f"Phrase unique {i}." in corps


def test_identifiants_uniques_et_ordonnes():
    ids = [p.passage_id for p in chunk_avis(avis(["Une phrase. " * 400]))]
    assert ids == [f"26-1#{n}" for n in range(len(ids))]


def test_avis_sans_section():
    assert chunk_avis(avis([])) == []
