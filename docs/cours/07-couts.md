# Cours 7 : le coût d'un LLM

Un LLM se paie **au jeton**, en entrée (ce qu'on envoie) et en sortie (ce qu'il écrit). Savoir calculer ce coût, et le faire baisser sans perdre en qualité, est une compétence attendue d'un ingénieur IA.

## 1. Les quatre compteurs

Chaque réponse de l'API contient un champ `usage` avec quatre compteurs. `app/coach/pricing.py` les multiplie par le tarif public de `claude-sonnet-5-5` (relevé le 03/11/2026) :

| Compteur | Ce que c'est | Prix par million de jetons |
| --- | --- | --- |
| `input_tokens` | Entrée lue normalement | 2,00 $ |
| `cache_creation_input_tokens` | Entrée **écrite** en cache | 2,50 $ (1,25 × entrée) |
| `cache_read_input_tokens` | Entrée **relue** depuis le cache | 0,10 $ (20 fois moins cher) |
| `output_tokens` | Texte écrit par le modèle, raisonnement compris | 10,00 $ |

```text
coût = (entrée × 2,0 + sortie × 10,0 + lecture cache × 0,1 + écriture cache × 2,5) / 1 000 000
```

## 2. Pourquoi une question coûte plusieurs appels

Une question du coach prend en général 3 tours (cours 2). **À chaque tour, on renvoie toute la conversation** : consignes, liste des outils, question, résultats des tours précédents. Le modèle ne garde aucune mémoire entre deux appels.

```mermaid
flowchart LR
    subgraph T1["Tour 1"]
        A1["consignes + outils<br/>+ question"]
    end
    subgraph T2["Tour 2"]
        A2["consignes + outils<br/>+ question<br/>+ appel 1 + résultat r1"]
    end
    subgraph T3["Tour 3"]
        A3["consignes + outils<br/>+ question<br/>+ appels 1, 2 + r1, r2"]
    end
    T1 --> T2 --> T3
```

Sans précaution, les consignes et les outils, plusieurs milliers de jetons, sont payés trois fois par question.

## 3. Le cache de prompt

Le **cache de prompt** garde côté serveur le début d'une requête (le **préfixe**) pendant 5 minutes. Si la requête suivante commence exactement pareil, ce préfixe est relu 20 fois moins cher.

Dans `agent.py`, la méthode `request` pose deux points de cache :

- un sur les **consignes** (avec les outils, qui les précèdent) : commun à **toutes** les questions ;
- un sur la **conversation** : le préfixe grandit d'un tour à l'autre, chaque tour relit le précédent.

**Exemple réel** (03/12/2026, fichier `eval/results/2026-12-03_coach_claude-sonnet-5-5_cache.json`) :

| | c01 (1re question du jeu) | c04 (question suivante) |
| --- | --- | --- |
| Entrée normale | 8 × 2,0 = 16 | 8 × 2,0 = 16 |
| Sortie | 362 × 10,0 = 3 620 | 362 × 10,0 = 3 620 |
| Lecture du cache | 8 823 × 0,1 = 882 | 12 775 × 0,1 = 1 278 |
| Écriture en cache | 4 972 × 2,5 = 12 430 | 1 024 × 2,5 = 2 560 |
| **Coût** (÷ 1 000 000) | **0,0169 $** | **0,0075 $** |

Ce qu'on lit dans ce tableau :

- c01 paie l'**écriture** des consignes en cache. c04 trouve le cache déjà chaud et ne réécrit que la petite partie propre à sa conversation.
- Pour c04, la **sortie** pèse presque la moitié du coût. Le levier suivant serait d'écrire moins, d'où l'effort `low`.
- Sur le jeu entier (42 questions), le coût moyen est passé de 0,0142 $ (26/11/2026, avant le point de cache) à 0,00571 $ par question. Les deux mesures ne portent pas sur exactement le même code, mais l'ordre de grandeur est clair.

**La condition cachée.** Le cache dure 5 minutes. Les questions du jeu d'évaluation s'enchaînent, donc le cache est toujours chaud. Un vrai utilisateur qui pose une question par jour paiera l'écriture à chaque fois, comme c01. Le coût réel en production sera plus proche de 0,017 $ que de 0,006 $ par question. C'est noté au journal du 26/11/2026 : « le gain suppose des questions à moins de cinq minutes d'écart ».

## 4. Les autres leviers

| Levier | Effet | Utilisé ? |
| --- | --- | --- |
| Effort `low` | Moins de raisonnement, donc moins de sortie | Oui |
| Plafond de 8 tours et de 0,05 $ | Borne le pire cas | Oui |
| Outils qui renvoient peu de données | Moins d'entrée aux tours suivants | Oui : les outils renvoient des nombres, pas des séances brutes |
| Modèle plus petit | Moins cher par jeton, qualité à mesurer | Non mesuré |
| Contrôles en Python plutôt qu'un LLM juge | Mesure gratuite | Oui (A3, phase 2) |

## 5. Le budget du projet

- Cible : moins de 20 € par mois, AWS compris (règle 8).
- Alerte AWS Budgets par e-mail à 80 % du budget.
- Dépenses mesurées de la série du 03/12/2026 : 0,4336 $ pour 88 questions (coach, jambes, garde-fous).
- Phase 2 (RAG) : 0,99 $ chez Anthropic pour toutes les mesures (essai, développement, ablations, verrouillé), 0,0374 $ chez Mistral (373 686 jetons, ingestion comprise). Une question coûte 0,00805 $ (verrouillé, 14 questions).
- Coût de l'hébergement AWS : 0,00 $ facturé du 01/11 au 03/12/2026 (Cost Explorer, trafic de test). Ce n'est pas un coût de production : une vraie charge coûterait des appels Lambda en plus.
- Prix de `mistral-embed` : 0,10 $ par million de jetons (relevé le 03/12/2026). Embedder une question coûte environ 0,000004 $.

**La méthode suivie avant chaque mesure payante :** estimer le coût d'après une mesure précédente, poser un plafond (`--budget-usd`), lancer, puis noter la dépense réelle au journal.

## Pour vérifier

1. Calcule le coût d'un appel avec 1 000 jetons lus en cache, 0 écrit, 10 en entrée normale et 200 en sortie.
2. Pourquoi le coût mesuré sur le jeu est-il optimiste pour un vrai utilisateur ?
3. Pourquoi les outils renvoient-ils un nombre plutôt que la liste de toutes les séries ?

<details><summary>Réponse</summary>

1. (10 × 2 + 200 × 10 + 1 000 × 0,1) / 1 000 000 = (20 + 2 000 + 100) / 1 000 000 = 0,00212 $.
2. Les questions du jeu s'enchaînent en moins de 5 minutes : le cache des consignes est chaud. Un utilisateur isolé paie l'écriture en cache à chaque question.
3. Tout ce qu'un outil renvoie est relu aux tours suivants. Une liste de centaines de séries coûterait des milliers de jetons, et pousserait le modèle à calculer lui-même, ce qu'on veut éviter.

</details>
