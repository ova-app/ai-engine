"""Téléchargement d'un corpus d'avis du BOAMP (données ouvertes, Licence Ouverte Etalab).

Source : https://boamp-datadila.opendatasoft.com (jeu `boamp`). Seuls les avis de marché
au format eForms sont gardés. On conserve les métadonnées et le texte utile (objet, description,
lots, conditions, recours), pas le XML complet. Un fichier par avis dans `rag/corpus/boamp/`.

Usage : python -m rag.fetch_boamp --par-secteur 150 --depuis 2026-09-01
Aucune clé, aucun coût. Stdlib seule.
"""

from __future__ import annotations

import argparse
import json
import re
import urllib.parse
import urllib.request
from collections.abc import Iterator
from pathlib import Path

API = "https://boamp-datadila.opendatasoft.com/api/explore/v2.1/catalog/datasets/boamp/records"
CORPUS_DIR = Path(__file__).resolve().parent / "corpus" / "boamp"
SECTEURS = ("Assurance", "Voirie")  # un service et des travaux
_META = (
    "idweb",
    "objet",
    "nomacheteur",
    "dateparution",
    "datelimitereponse",
    "procedure_libelle",
    "type_marche",
    "descripteur_libelle",
    "code_departement",
    "url_avis",
)
_PARTS = {
    "cbc:Name": "intitule",
    "cbc:Description": "description",
    "cbc:Note": "note",
}


def _text(node) -> str:
    if isinstance(node, dict):
        node = node.get("#text", "")
    if isinstance(node, list):
        return " ".join(_text(n) for n in node)
    return re.sub(r"\s+", " ", str(node or "")).strip()


def _walk(obj, path: str = "") -> Iterator[tuple[str, object]]:
    if isinstance(obj, dict):
        for key, val in obj.items():
            yield from _walk(val, f"{path}/{key}")
    elif isinstance(obj, list):
        for val in obj:
            yield from _walk(val, path)
    else:
        yield path, obj


def extract_sections(donnees) -> list[dict]:
    """Sections de texte d'un avis eForms : (titre, texte), sans doublon, dans l'ordre."""
    root = json.loads(donnees) if isinstance(donnees, str) else donnees
    notice = (root or {}).get("EFORMS", {}).get("ContractNotice", {})
    wanted = {
        "cac:ProcurementProject": "Objet du marché",
        "cac:ProcurementProjectLot/cac:ProcurementProject": "Lot",
        "cac:TenderingTerms/cac:ContractExecutionRequirement": "Conditions d'exécution",
        "cac:TenderingTerms/cac:AppealTerms/cac:PresentationPeriod": "Voies de recours",
        "cac:ProcurementProject/cac:ContractExtension": "Options et reconduction",
    }
    out, seen = [], set()
    for path, val in _walk(notice):
        if not isinstance(val, str):
            continue
        clean = path.replace("/#text", "")
        for prefix, titre in wanted.items():
            if prefix in clean and clean.rsplit("/", 1)[-1] in {
                "cbc:Name",
                "cbc:Description",
                "cbc:Note",
                "cbc:OptionsDescription",
            }:
                texte = _text(val)
                if len(texte) >= 20 and texte not in seen:
                    seen.add(texte)
                    out.append({"section": titre, "texte": texte})
                break
    return out


def _get(params: dict) -> dict:
    url = f"{API}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(url, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_secteur(secteur: str, n: int, depuis: str) -> list[dict]:
    where = (
        f'dateparution>="{depuis}" AND nature="APPEL_OFFRE" AND source_schema="3.2.5" '
        f'AND descripteur_libelle="{secteur}"'
    )
    docs: list[dict] = []
    offset = 0
    while len(docs) < n and offset < 20 * n:
        page = _get(
            {
                "select": ",".join((*_META, "donnees")),
                "where": where,
                "order_by": "idweb",
                "limit": 50,
                "offset": offset,
            }
        )
        rows = page.get("results", [])
        if not rows:
            break
        for row in rows:
            sections = extract_sections(row.get("donnees"))
            if sum(len(s["texte"]) for s in sections) < 400:
                continue  # trop pauvre pour servir de source
            meta = {k: row.get(k) for k in _META}
            meta["secteur"] = secteur
            docs.append({**meta, "sections": sections})
            if len(docs) >= n:
                break
        offset += 50
    return docs


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--par-secteur", type=int, default=150)
    ap.add_argument("--depuis", default="2026-09-01")
    args = ap.parse_args(argv)
    CORPUS_DIR.mkdir(parents=True, exist_ok=True)
    for secteur in SECTEURS:
        docs = fetch_secteur(secteur, args.par_secteur, args.depuis)
        for doc in docs:
            path = CORPUS_DIR / f"{doc['idweb']}.json"
            path.write_text(
                json.dumps(doc, ensure_ascii=False, indent=1, sort_keys=True) + "\n",
                encoding="utf-8",
            )
        print(f"{secteur} : {len(docs)} avis")


if __name__ == "__main__":
    main()
