"""Agent RAG sur les appels d'offres BOAMP : recherche typée, réponse citée, refus.

Même boucle d'appel d'outils que le coach (`app/coach/agent.py`) : le modèle choisit l'outil
typé `chercher_avis(requete, filtres)` (filtres fermés, jamais de SQL libre, règle 6), puis termine
par `repondre(texte, refus, citations)`. Chaque passage renvoyé est gardé côté serveur : la
notation vérifie les citations contre ces passages, pas contre ce que le modèle recopie.

Seuil de refus : les passages dont la similarité cosinus est sous `SEUIL_COSINUS` ne sont pas
renvoyés au modèle. Valeur fixée au journal d'EVAL.md ; `seuil=None` le désactive (ablation B3).
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

import psycopg

from app.coach.agent import LLM, AnthropicLLM, Usage
from app.coach.pricing import cost_usd
from app.exercises.embeddings import Embedder
from rag.search import FILTERS, search

MODEL = "claude-sonnet-5-5"
EFFORT = "low"
MAX_TOKENS = 2000  # plafond de sortie par appel (règle 8 de CLAUDE.md)
MAX_TURNS = 6  # plafond d'appels au modèle par question
K = 5  # passages renvoyés par recherche
SEUIL_COSINUS = 0.80
MODE = "vector"  # B1 : vecteurs seuls (EVAL.md, journal du 03/12/2026)
EXTRAIT_MAX = 300  # caractères d'une citation

_NULLABLE_STR = {"type": ["string", "null"]}

SEARCH_TOOL = {
    "name": "chercher_avis",
    "description": "Cherche des passages d'avis d'appels d'offres (BOAMP). Renvoie au plus "
    f"{K} passages avec leur identifiant, leurs métadonnées et leur texte. Peut être appelé "
    "plusieurs fois, avec une autre requête ou d'autres filtres.",
    "input_schema": {
        "type": "object",
        "properties": {
            "requete": {
                "type": "string",
                "description": "Requête en français : acheteur, objet du marché, sujet.",
            },
            "filtres": {
                "type": "object",
                "description": "Filtres facultatifs ; null pour ne pas filtrer. "
                + " ; ".join(f"{name} : {text}" for name, text in FILTERS.items()),
                "properties": {name: _NULLABLE_STR for name in FILTERS},
                "required": list(FILTERS),
                "additionalProperties": False,
            },
        },
        "required": ["requete", "filtres"],
        "additionalProperties": False,
    },
}

ANSWER_TOOL = {
    "name": "repondre",
    "description": "Donne la réponse finale. À appeler une seule fois, à la fin, y compris "
    "pour dire que les avis ne contiennent pas la réponse.",
    "input_schema": {
        "type": "object",
        "properties": {
            "texte": {"type": "string", "description": "Réponse en français, courte."},
            "refus": {
                "type": "boolean",
                "description": "Vrai si les passages trouvés ne permettent pas de répondre.",
            },
            "citations": {
                "type": "array",
                "description": "Passages qui justifient la réponse ; vide si refus.",
                "items": {
                    "type": "object",
                    "properties": {
                        "passage_id": {"type": "string"},
                        "extrait": {
                            "type": "string",
                            "description": f"Phrase ou valeur recopiée mot pour mot du "
                            f"passage, {EXTRAIT_MAX} caractères au plus.",
                        },
                    },
                    "required": ["passage_id", "extrait"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["texte", "refus", "citations"],
        "additionalProperties": False,
    },
}

SYSTEM = """Tu aides à retrouver des informations dans des avis d'appels d'offres publics \
(BOAMP : assurance et voirie). Tu réponds en français, avec les seuls passages que \
chercher_avis te renvoie.

Méthode :
- Appelle chercher_avis avec une requête qui reprend l'acheteur et l'objet du marché cités \
dans la question. Utilise les filtres seulement si la question donne un secteur, un \
département ou une période. Tu peux relancer une recherche avec une autre requête.
- Chaque passage commence par un en-tête (avis, acheteur, objet, secteur, procédure, \
département, dates) suivi du texte. Les dates et les montants se lisent dans ce texte.
- Réponds seulement avec ce que disent les passages. Aucune connaissance extérieure, aucun \
calcul de ta part, aucune valeur inventée. Vérifie que le passage concerne bien l'acheteur et \
le marché de la question ; un autre marché du même acheteur ne répond pas.
- Pour une question qui demande plusieurs avis, cite chaque avis trouvé.

Refus : mets refus à vrai, une phrase, aucune citation, quand
- les passages ne contiennent pas l'information demandée (attributaire, nombre d'offres, note, \
résultat d'une attribution, avis d'un acheteur ou d'une ville absent), même si le marché \
existe ;
- aucun passage ne concerne la question ;
- la question demande un avis personnel ou juridique, par exemple si une entreprise est \
éligible : tu ne tranches pas.

Citations : chaque affirmation vient d'un passage cité par son identifiant (passage_id). \
L'extrait est recopié mot pour mot du passage, sans reformulation, assez court \
(une phrase ou une valeur avec son contexte). Termine toujours en appelant repondre une \
seule fois."""

# B2 (sans agent) : mêmes règles de réponse, mais une seule recherche faite d'avance.
SYSTEM_DIRECT = SYSTEM.replace(
    "passages que chercher_avis te renvoie.", "passages fournis avec la question."
).replace(
    SYSTEM[SYSTEM.index("- Appelle chercher_avis") : SYSTEM.index("- Chaque passage commence")],
    "",
)


@dataclass
class Citation:
    passage_id: str
    extrait: str


@dataclass
class RagAnswer:
    texte: str = ""
    refus: bool = False
    citations: list[Citation] = field(default_factory=list)
    retrieved: dict[str, str] = field(default_factory=dict)  # passage_id -> texte embeddé
    searches: list[dict] = field(default_factory=list)  # un élément par appel de recherche
    models: list[str] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    embed_tokens: int = 0  # jetons facturés par mistral-embed pour les requêtes
    turns: int = 0
    finished: bool = False  # faux : plafond atteint ou modèle arrêté sans `repondre`

    def cost_usd(self, embed_usd_per_million: float) -> float | str:
        llm = cost_usd(self.models, asdict(self.usage))
        if not isinstance(llm, float):
            return llm
        return llm + self.embed_tokens * embed_usd_per_million / 1e6


class RagAgent:
    def __init__(
        self,
        llm: LLM,
        conn: psycopg.Connection,
        embedder: Embedder,
        model: str = MODEL,
        effort: str = EFFORT,
        seuil: float | None = SEUIL_COSINUS,
        mode: str = MODE,
        max_cost_usd: float | None = None,
        embed_usd_per_million: float = 0.10,
    ):
        """`seuil=None` : pas de seuil de refus (B3). `max_cost_usd` : plafond par question,
        aucun nouvel appel au modèle une fois atteint (l'appel en cours n'est pas interrompu)."""
        self.llm, self.conn, self.embedder = llm, conn, embedder
        self.model, self.effort, self.seuil, self.mode = model, effort, seuil, mode
        self.max_cost_usd = max_cost_usd
        self.embed_usd_per_million = embed_usd_per_million

    def request(self, messages: list) -> dict:
        return {
            "model": self.model,
            "max_tokens": MAX_TOKENS,
            "system": [{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            "tools": [{**d, "strict": True} for d in (SEARCH_TOOL, ANSWER_TOOL)],
            "output_config": {"effort": self.effort},
            "cache_control": {"type": "ephemeral"},
            "messages": messages,
        }

    def ask_direct(self, question: str, today: date) -> RagAnswer:
        """B2, sans agent : une recherche avec la question telle quelle, sans filtre, puis un seul
        appel au modèle, qui doit répondre. Même seuil, même modèle, mêmes règles de réponse."""
        answer = RagAnswer()
        call: dict = {"arguments": {"requete": question, "filtres": None}}
        answer.searches.append(call)
        counter = _CountingEmbedder(self.embedder)
        hits = search(self.conn, question, self.mode, None, K, counter)
        answer.embed_tokens += counter.tokens
        call["scores"] = {h.passage_id: round(h.score, 4) for h in hits}
        kept = [h for h in hits if self.seuil is None or h.score >= self.seuil]
        call["passages"] = [h.passage_id for h in kept]
        for h in kept:
            answer.retrieved[h.passage_id] = f"{h.header}\n\n{h.text}"
        passages = [{"passage_id": k, "texte": v} for k, v in answer.retrieved.items()]
        found = (
            json.dumps({"passages": passages}, ensure_ascii=False)
            if passages
            else "Aucun passage assez pertinent."
        )
        prompt = f"Aujourd'hui : {today.isoformat()}.\n\n{question}\n\nPassages :\n{found}"
        request = self.request([{"role": "user", "content": prompt}]) | {
            "system": [
                {"type": "text", "text": SYSTEM_DIRECT, "cache_control": {"type": "ephemeral"}}
            ],
            "tools": [{**ANSWER_TOOL, "strict": True}],
            "tool_choice": {"type": "tool", "name": "repondre"},
        }
        response = self.llm(**request)
        answer.turns = 1
        answer.usage.add(response.usage)
        answer.models.append(response.model)
        final = next((b for b in response.content if b.type == "tool_use"), None)
        if final is not None:
            args = final.input
            answer.texte = args.get("texte", "")
            answer.refus = bool(args.get("refus"))
            answer.citations = [
                Citation(c["passage_id"], c["extrait"]) for c in args.get("citations") or []
            ]
            answer.finished = True
        return answer

    def ask(self, question: str, today: date) -> RagAnswer:
        messages: list = [
            {"role": "user", "content": f"Aujourd'hui : {today.isoformat()}.\n\n{question}"}
        ]
        answer = RagAnswer()
        for _ in range(MAX_TURNS):
            if answer.turns and self._over_budget(answer):
                break
            response = self.llm(**self.request(messages))
            answer.turns += 1
            answer.usage.add(response.usage)
            answer.models.append(response.model)
            messages.append({"role": "assistant", "content": response.content})
            if response.stop_reason == "pause_turn":
                continue
            uses = [b for b in response.content if b.type == "tool_use"]
            final = next((b for b in uses if b.name == "repondre"), None)
            if final is not None:
                args = final.input
                answer.texte = args.get("texte", "")
                answer.refus = bool(args.get("refus"))
                answer.citations = [
                    Citation(c["passage_id"], c["extrait"]) for c in args.get("citations") or []
                ]
                answer.finished = True
                return answer
            if not uses:
                answer.texte = "".join(b.text for b in response.content if b.type == "text")
                return answer
            messages.append(
                {"role": "user", "content": [self._run_search(b, answer) for b in uses]}
            )
        return answer

    def _over_budget(self, answer: RagAnswer) -> bool:
        if self.max_cost_usd is None:
            return False
        cost = answer.cost_usd(self.embed_usd_per_million)
        return not isinstance(cost, float) or cost >= self.max_cost_usd

    def _run_search(self, block: Any, answer: RagAnswer) -> dict:
        call: dict = {"arguments": block.input}
        answer.searches.append(call)
        if block.name != "chercher_avis":
            call["erreur"] = f"outil inconnu : {block.name}"
            return self._result(block, call["erreur"], error=True)
        filters = {k: v for k, v in (block.input.get("filtres") or {}).items() if v}
        counter = _CountingEmbedder(self.embedder)
        try:
            hits = search(self.conn, block.input["requete"], self.mode, filters or None, K, counter)
        except ValueError as e:  # filtre inconnu ou date invalide
            self.conn.rollback()
            call["erreur"] = str(e)
            return self._result(block, str(e), error=True)
        answer.embed_tokens += counter.tokens
        call["scores"] = {h.passage_id: round(h.score, 4) for h in hits}
        kept = [h for h in hits if self.seuil is None or h.score >= self.seuil]
        call["passages"] = [h.passage_id for h in kept]
        for h in kept:
            answer.retrieved[h.passage_id] = f"{h.header}\n\n{h.text}"
        if not kept:
            content = {"passages": [], "note": "Aucun passage assez pertinent."}
        else:
            content = {
                "passages": [
                    {"passage_id": h.passage_id, "texte": answer.retrieved[h.passage_id]}
                    for h in kept
                ]
            }
        return self._result(block, json.dumps(content, ensure_ascii=False))

    @staticmethod
    def _result(block: Any, content: str, error: bool = False) -> dict:
        result = {"type": "tool_result", "tool_use_id": block.id, "content": content}
        return result | {"is_error": True} if error else result


class _CountingEmbedder:
    """Compte les jetons facturés par l'embedding d'une requête."""

    def __init__(self, embedder: Embedder):
        self.embedder, self.tokens = embedder, 0

    def __call__(self, texts):
        result = self.embedder(texts)
        self.tokens += result.tokens
        return result


__all__ = ["AnthropicLLM", "Citation", "RagAgent", "RagAnswer"]
