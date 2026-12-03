"""Extraction du texte utile d'un avis eForms (sans réseau)."""

import json

from rag.fetch_boamp import extract_sections

LONG = "Fourniture et pose de panneaux de signalisation sur la commune."


def _notice():
    return {
        "EFORMS": {
            "ContractNotice": {
                "cac:ProcurementProject": {
                    "cbc:Name": {"#text": "Voirie 2027"},
                    "cbc:Description": {"#text": LONG},
                },
                "cac:ProcurementProjectLot": [
                    {
                        "cac:ProcurementProject": {
                            "cbc:Name": {"#text": "Lot 1 : panneaux"},
                            "cbc:Note": {"#text": "Montant maximum : 40 000 euros HT."},
                        }
                    }
                ],
            }
        }
    }


def test_sections_gardent_le_texte_long_et_ignorent_le_reste():
    sections = extract_sections(_notice())
    textes = [s["texte"] for s in sections]
    assert LONG in textes
    assert "Montant maximum : 40 000 euros HT." in textes
    assert "Voirie 2027" not in textes  # moins de 20 caractères


def test_sections_sans_doublon_et_depuis_une_chaine_json():
    notice = _notice()
    lot = notice["EFORMS"]["ContractNotice"]["cac:ProcurementProjectLot"]
    lot.append(lot[0])
    sections = extract_sections(json.dumps(notice))
    assert [s["texte"] for s in sections].count("Montant maximum : 40 000 euros HT.") == 1


def test_avis_hors_eforms_donne_zero_section():
    assert extract_sections({"AUTRE": {}}) == []
    assert extract_sections(None) == []
