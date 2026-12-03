# Cours : comprendre ai-engine

Ces cours expliquent les concepts du projet et ce qui est réellement construit, avec des schémas. Ils supposent que tu sais lire un peu de Python, rien de plus. Chaque mot technique est expliqué la première fois, et repris dans le [glossaire](09-glossaire.md).

État décrit : 03/12/2026. Les chiffres viennent des fichiers de `eval/results/` et du journal d'[`EVAL.md`](../../EVAL.md). Quand un chiffre n'est pas mesuré, le cours le dit.

## Ordre de lecture

| # | Cours | Ce que tu sauras faire après |
| --- | --- | --- |
| 1 | [Vue d'ensemble](01-vue-ensemble.md) | Expliquer le projet en deux minutes et suivre une question de bout en bout |
| 2 | [LLM, appel d'outils et agent](02-llm-et-agent.md) | Expliquer ce qu'est un agent, pourquoi des outils typés, comment marche la boucle du coach |
| 3 | [Recherche et embeddings](03-recherche-et-embeddings.md) | Expliquer la recherche plein texte, les vecteurs, pgvector, et lire un recall@5 |
| 4 | [Évaluer un système d'IA](04-evaluation.md) | Expliquer jeu verrouillé, intervalle de confiance, bootstrap, ablation |
| 5 | [Sécurité et garde-fous](05-securite-et-garde-fous.md) | Expliquer RLS, jetons, liste blanche, plafond de coût, règles du coach |
| 6 | [Cloud et déploiement](06-cloud-et-deploiement.md) | Expliquer Docker, Lambda, Terraform, OIDC et la CI |
| 7 | [Coûts d'un LLM](07-couts.md) | Calculer le coût d'une question et expliquer le cache de prompt |
| 8 | [Le RAG, et celui de la phase 2](08-rag.md) | Expliquer un RAG complet et défendre les choix de la phase 2 |
| 9 | [Glossaire](09-glossaire.md) | — |

Chaque cours finit par des questions pour vérifier que tu as compris. Les réponses sont cachées : clique sur « Réponse » pour les voir.

## Les schémas

Les schémas sont écrits en Mermaid, un format texte que GitHub dessine tout seul. Dans VS Code, l'aperçu Markdown les dessine avec une extension Mermaid (par exemple « Markdown Preview Mermaid Support »). Sans extension, tu vois le texte du schéma, qui reste lisible.
