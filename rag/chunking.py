"""Découpage des avis BOAMP en passages d'environ 400 jetons, avec en-tête de métadonnées.

Comptage des jetons : estimation `ceil(caractères / 2,8)`, sans appel payant. C'est une
approximation de l'ordre de grandeur, pas le décompte facturé. Le décompte réel (champ `usage`
de l'API Mistral) est mesuré à l'ingestion et comparé à cette estimation.

Méthode : les sections de l'avis sont découpées en phrases, puis les phrases sont regroupées
tant que l'en-tête et le texte tiennent dans `TARGET_TOKENS`. Une section courte est donc
fusionnée avec ses voisines ; une section longue est coupée sur une frontière de phrase.
Quand une section est coupée, la dernière phrase du passage précédent est reprise au début
du suivant si elle est courte (recouvrement). Une phrase plus longue que le budget est
coupée sur les mots. Fonction pure et déterministe : même avis, mêmes passages.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

TARGET_TOKENS = 400
OVERLAP_MAX_TOKENS = 40  # on ne reprend qu'une phrase courte
CHARS_PER_TOKEN = (
    2.8  # mesuré sur un essai de 20 passages : 8 951 jetons facturés pour 25 284 caractères
)

_SENTENCE_END = re.compile(r"(?<=[.!?;])\s+|\n+")


def count_tokens(text: str) -> int:
    """Estimation : un jeton pour 2,8 caractères (français, mesuré), arrondi au-dessus."""
    return math.ceil(len(text) / CHARS_PER_TOKEN)


@dataclass(frozen=True)
class Passage:
    passage_id: str  # « idweb#ordre »
    idweb: str  # avis source
    ordre: int
    header: str
    text: str
    tokens_est: int

    @property
    def embed_text(self) -> str:
        """Texte envoyé à l'embedding et indexé : en-tête puis corps."""
        return f"{self.header}\n\n{self.text}"


def make_header(avis: dict) -> str:
    deps = ", ".join(avis.get("code_departement") or []) or "n/c"
    limite = (avis.get("datelimitereponse") or "")[:10] or "n/c"
    return "\n".join(
        [
            f"Avis {avis['idweb']} | Acheteur : {avis.get('nomacheteur') or 'n/c'}",
            f"Objet : {avis.get('objet') or 'n/c'}",
            f"Secteur : {avis.get('secteur') or 'n/c'} | Procédure : "
            f"{avis.get('procedure_libelle') or 'n/c'} | Département : {deps}",
            f"Parution : {avis.get('dateparution') or 'n/c'} | Date limite : {limite}",
        ]
    )


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_END.split(text) if s and s.strip()]


def _split_words(sentence: str, budget: int) -> list[str]:
    """Coupe sur les mots une phrase trop longue pour le budget."""
    pieces: list[str] = []
    current: list[str] = []
    for word in sentence.split():
        if current and count_tokens(" ".join([*current, word])) > budget:
            pieces.append(" ".join(current))
            current = []
        current.append(word)
    if current:
        pieces.append(" ".join(current))
    return pieces


def chunk_avis(avis: dict, target: int = TARGET_TOKENS) -> list[Passage]:
    header = make_header(avis)
    budget = max(target - count_tokens(header) - 1, 50)  # -1 : séparateur « \n\n »

    # Unités : (phrase, première phrase de sa section ?)
    units: list[tuple[str, bool]] = []
    for section in avis.get("sections", []):
        for i, sentence in enumerate(_sentences(section.get("texte", ""))):
            pieces = (
                _split_words(sentence, budget) if count_tokens(sentence) > budget else [sentence]
            )
            for j, piece in enumerate(pieces):
                units.append((piece, i == 0 and j == 0))

    groups: list[list[str]] = []
    current: list[str] = []
    for sentence, _starts_section in units:
        candidate = [*current, sentence]
        if current and count_tokens("\n".join(candidate)) > budget:
            groups.append(current)
            # Recouvrement : seulement à l'intérieur d'une section coupée.
            last = current[-1]
            keep = (
                last if count_tokens(last) <= OVERLAP_MAX_TOKENS and not _starts_section else None
            )
            current = [keep, sentence] if keep else [sentence]
            if count_tokens("\n".join(current)) > budget:
                current = [sentence]
        else:
            current = candidate
    if current:
        groups.append(current)

    return [
        Passage(
            passage_id=f"{avis['idweb']}#{n}",
            idweb=avis["idweb"],
            ordre=n,
            header=header,
            text=(body := "\n".join(group)),
            tokens_est=count_tokens(f"{header}\n\n{body}"),
        )
        for n, group in enumerate(groups)
    ]
