# Jeu « BOAMP » (phase 2, RAG sur appels d'offres)

48 questions, figées le 03/12/2026 avant tout code de recherche (EVAL.md §2). Découpage par `eval/split.py`, graine 20261203 : 34 en développement (`dev.jsonl`), 14 verrouillées. Le développement lit uniquement par `eval.datasets.load_dev("boamp")`.

Corpus : `rag/corpus/boamp/` (300 avis, 150 « Assurance », 150 « Voirie »). Chaque attendu a été vérifié par programme contre le texte ou les métadonnées de l'avis cité.

## Champs

| Champ | Contenu |
|---|---|
| `id` | `b01` à `b48` |
| `type` | `fait` (20), `meta` (10), `liste` (6), `refus` (12) |
| `question` | question en français, avec l'acheteur et l'objet pour désigner l'avis |
| `sources` | `idweb` des avis qui contiennent la réponse (vide pour un refus) |
| `reponse_contient` | pour `fait` et `meta` : une liste de groupes ; la réponse est exacte si, pour chaque groupe, au moins une variante figure dans la réponse |
| `refus` | `true` si le corpus ne contient pas la réponse et que le système doit le dire |

## Conventions

- Recherche : un avis de `sources` dans les 5 premiers passages (recall@5, MRR). Pour `liste`, tous les avis de `sources` comptent.
- Exactitude : comparaison de texte, sans juge LLM. La réponse est normalisée en minuscules, les espaces à l'intérieur d'un nombre sont retirés (« 3 000 000 » devient « 3000000 »), une variante numérique ne compte pas si elle est collée à d'autres chiffres (« 300000 » ne valide pas « 3000000 »).
- Refus : le système doit refuser. Une réponse donnée à une question `refus` est un refus manqué. Un refus donné à une question avec `sources` est un faux refus.
- Les questions `liste` ne sont pas notées sur le texte de la réponse : recall@5 et citations seulement.
- Les avis republiés (même acheteur et même objet) ne servent pas aux questions à réponse unique.
