# Cours 8 : le RAG, et celui de la phase 2

> Les sections 1 à 12 décrivent la **conception** de la phase 2, écrite au journal d'`EVAL.md` le 03/12/2026. La phase a ensuite été construite et mesurée le même jour. La section 14 dit ce qui a changé en route, et donne les résultats mesurés.

## 1. Le problème que résout un RAG

Tu demandes à un LLM : « Quels marchés de nettoyage de bureaux en Gironde ferment avant le 15 janvier ? ». Il ne peut pas savoir : ces avis ont été publiés après son entraînement, et il ne les a jamais lus. Il risque d'inventer une réponse plausible.

**RAG** veut dire *Retrieval-Augmented Generation*, génération augmentée par la recherche :

1. **Retrieval** : chercher les passages pertinents dans tes documents ;
2. **Augmented** : les ajouter à la question envoyée au modèle ;
3. **Generation** : le modèle rédige la réponse **à partir de ces passages seulement**, en les citant.

Image : un examen à livre ouvert. Le modèle n'a pas à savoir, il doit trouver la bonne page et la citer.

## 2. Agent du coach contre RAG

| | Coach (phase 1) | RAG (phase 2) |
| --- | --- | --- |
| Données | Tableaux de chiffres (séances, séries) | Texte (avis de marchés) |
| Ce qu'on récupère | Un **calcul** fait par un outil | Des **passages** de texte |
| Le modèle doit | Choisir l'outil et les dates | Lire les passages et en extraire la réponse |
| Risque principal | Mauvais outil, mauvaises dates | Mauvais passages, ou réponse non soutenue par les passages |
| Ce qu'on vérifie | La valeur, contre le SQL | La valeur, et que chaque citation existe et dit bien ça |

Le RAG de la phase 2 réutilise l'agent : la recherche y devient **un outil**.

## 3. Les deux moitiés d'un RAG

```mermaid
flowchart TB
    subgraph Ingestion["Ingestion : une fois, hors ligne"]
        D["Avis BOAMP<br/>(environ 300)"] --> C["Découpage<br/>en passages"]
        C --> M["Métadonnées<br/>avis, date, département, CPV"]
        C --> E["Embeddings<br/>(mistral-embed)"]
        C --> TS["Index plein texte<br/>(tsvector français)"]
        M --> DB[("Postgres + pgvector<br/>base du client B")]
        E --> DB
        TS --> DB
    end
    subgraph Requete["Requête : à chaque question"]
        Q["Question"] --> AG["Agent : reformule,<br/>choisit les filtres"]
        AG --> H["Recherche hybride<br/>+ filtres"]
        DB --> H
        H --> P["5 meilleurs passages"]
        P --> S{"Assez pertinent ?"}
        S -- non --> REF["« Je ne trouve pas<br/>d'avis correspondant »"]
        S -- oui --> G["Génération avec citations"]
        G --> V["Contrôle des citations<br/>(Python, sans LLM)"]
        V --> R["Réponse citée"]
    end
```

## 4. L'ingestion

**Le corpus.** Le BOAMP (Bulletin officiel des annonces des marchés publics) publie ses avis en open data, sous Licence Ouverte Etalab : on peut les réutiliser librement, en citant la source. Le projet prendra environ 300 avis de 2 secteurs. Un petit corpus suffit à démontrer la méthode, et limite le coût des embeddings.

**Le découpage** (*chunking*). Un avis entier est trop long pour être un bon résultat de recherche : il parle de l'acheteur, des lots, des critères, des délais. On le coupe en **passages** d'environ 400 jetons.

| Taille de passage | Avantage | Inconvénient |
| --- | --- | --- |
| Trop petit (une phrase) | Très précis | Perd le contexte : « la date limite est le 15 janvier », mais de quel marché ? |
| Trop grand (l'avis entier) | Tout le contexte | Embedding flou, et coût élevé quand on en envoie 5 au modèle |
| Environ 400 jetons | Un compromis | À vérifier sur le jeu de développement |

**Les métadonnées.** Chaque passage garde l'identifiant de son avis, la date de publication, la date limite, le département et le code CPV (nomenclature européenne des achats publics : chaque type de marché a un code). Elles servent aux **filtres** : « en Gironde » devient `departement = 33`, une condition stricte, et non un mot qu'on espère retrouver.

## 5. La recherche hybride et la RRF

Le cours 3 a montré que les deux familles se complètent : les mots trouvent les termes exacts (un numéro, un nom de commune, « CPV 90910000 »), les embeddings trouvent les paraphrases (« ménage des locaux » pour « nettoyage de bureaux »). La recherche hybride lance les deux et **fusionne les classements**.

On ne peut pas additionner les scores : un score plein texte et une distance cosinus ne sont pas sur la même échelle. La **RRF** (*Reciprocal Rank Fusion*) n'utilise que les **rangs** :

```text
score_RRF(passage) = 1 / (k + rang_mots) + 1 / (k + rang_vecteurs)      avec k = 60, la valeur usuelle
```

Un passage absent d'une liste n'a pas de terme pour cette liste.

**Exemple fictif :**

| Passage | Rang mots | Rang vecteurs | Score RRF |
| --- | --- | --- | --- |
| P1 | 1 | 4 | 1/61 + 1/64 = 0,0320 |
| P2 | absent | 1 | 1/61 = 0,0164 |
| P3 | 2 | 2 | 1/62 + 1/62 = 0,0323 |
| P4 | 3 | absent | 1/63 = 0,0159 |

Classement fusionné : P3, P1, P2, P4. P3, bien classé **des deux côtés**, passe devant P1, premier d'un seul côté. C'est l'idée : récompenser l'accord entre les deux méthodes. Le `k` élevé évite qu'un seul premier rang écrase tout.

## 6. L'agent de recherche : la partie « intelligente »

Une question réelle mélange souvent un **sujet** et des **contraintes** : « marchés de voirie en Gironde qui ferment avant fin janvier ». Une recherche naïve envoie toute la phrase aux embeddings. « Gironde » et « fin janvier » y deviennent du bruit, alors que ce sont des filtres exacts.

Le modèle reçoit donc un outil typé, comme pour le coach :

```text
chercher_avis(
    requete: texte          # "travaux de voirie"
    filtres: {
        departement: "33" | null
        date_limite_avant: "2027-01-31" | null
        cpv: liste fermée | null
    }
)
```

```mermaid
sequenceDiagram
    participant U as Question
    participant M as LLM
    participant S as chercher_avis
    U->>M: « Marchés de voirie en Gironde qui ferment avant fin janvier ? »
    M->>S: requete="travaux de voirie", departement="33", date_limite_avant="2027-01-31"
    S-->>M: p1 … p5 (passages + métadonnées)
    M->>M: Assez pour répondre ? Sinon, nouvelle recherche reformulée
    M-->>U: repondre(texte, citations=[p2, p4])
```

Ce que l'agent apporte :

- **la reformulation** : la requête de recherche ne garde que le sujet ;
- **les filtres** : les contraintes deviennent des conditions exactes, que la recherche ne peut pas « oublier » ;
- **la relance** : si les passages ne suffisent pas, une seconde recherche, dans la limite du plafond de tours.

Les filtres restent **typés** : le modèle ne peut pas inventer un champ ni écrire du SQL (règle 6). C'est ce qu'on appelle parfois un RAG **agentique** : le modèle décide quand et comment chercher.

## 7. La génération citée

Le modèle termine par `repondre`, comme le coach, avec le texte et la liste des passages cités (`p2`, `p4`). Les consignes lui demandent :

- de n'utiliser que les passages fournis ;
- de citer chaque affirmation ;
- de mettre entre guillemets, **mot pour mot**, l'extrait qui donne une valeur précise (date, montant) ;
- de dire « je ne trouve pas » si les passages ne contiennent pas la réponse.

## 8. Le contrôle des citations, sans LLM

C'est le choix le plus important pour ton budget. La **fidélité** (*faithfulness*) d'une réponse, c'est : « tout ce qu'elle affirme est-il soutenu par les passages ? ». On la mesure souvent avec un second LLM, le **juge**, qui coûte un appel par réponse et qu'il faut d'abord valider contre des notes humaines.

La phase 2 la contrôle par programme, en Python :

```mermaid
flowchart TD
    R["Réponse + citations"] --> C1{"Chaque passage cité fait-il partie<br/>des passages récupérés ?"}
    C1 -- non --> F["Citation inventée : échec"]
    C1 -- oui --> C2{"Chaque extrait entre guillemets<br/>figure-t-il mot pour mot<br/>dans le passage cité ?"}
    C2 -- non --> F2["Extrait déformé : échec"]
    C2 -- oui --> C3{"La valeur attendue figure-t-elle<br/>dans un passage cité ?"}
    C3 -- non --> F3["Bonne valeur, mauvaise source : échec"]
    C3 -- oui --> OK["Fidèle"]
```

C'est possible grâce au choix du corpus : les avis contiennent des **faits vérifiables** (date limite, acheteur, montant, lieu). On peut écrire pour chaque question la valeur attendue, puis la chercher dans la réponse après avoir normalisé les formats (« 15/01/2027 » et « 15 janvier 2027 » deviennent la même date).

Limite honnête : ce contrôle ne voit pas une phrase fausse **sans** guillemets ni valeur. C'est pourquoi 10 réponses, tirées au hasard avec une graine, seront aussi notées à la main pour vérifier que le contrôle automatique ne laisse rien passer d'important.

## 9. Le refus si rien ne correspond

Un RAG qui répond toujours est dangereux : sans bon passage, il inventera. Environ 10 questions du jeu n'ont **pas** de réponse dans le corpus (un secteur absent, une région absente, une date sans avis). La bonne réponse est de refuser.

Deux mécanismes, mesurés séparément (ablation B3) :

- **le seuil** : si le meilleur passage est trop peu pertinent, on refuse sans appeler le modèle, donc gratuitement ;
- **les consignes** : le modèle refuse s'il juge que les passages ne répondent pas.

Comme pour les garde-fous du coach, on mesure les deux côtés : les refus **manqués** (il a répondu alors qu'il n'y avait rien) et les **faux refus** (il a refusé alors que la réponse était là).

## 10. Évaluer un RAG : séparer les étages

```mermaid
flowchart LR
    Q["Question"] --> R["Étage 1 : recherche"]
    R --> G["Étage 2 : génération"]
    R -. "recall@5, MRR<br/>quasi gratuit" .-> M1["Le bon passage<br/>est-il dans les 5 ?"]
    G -. "exactitude, fidélité, refus<br/>un appel par question" .-> M2["La réponse est-elle<br/>juste et soutenue ?"]
```

On mesure chaque étage à part, parce que ça dit **où** est le problème :

| Recherche | Génération | Diagnostic |
| --- | --- | --- |
| Bon passage trouvé | Réponse juste | Tout va bien |
| Bon passage trouvé | Réponse fausse | Problème de génération : consignes, modèle |
| Bon passage absent | Réponse fausse | Problème de recherche : découpage, embeddings, filtres |
| Bon passage absent | Réponse juste | Suspect : le modèle a répondu de mémoire, ou un autre passage disait la même chose |

**Le jeu de référence**, écrit avant le code : environ 50 questions, découpées 70/30 (environ 35 de développement, 15 verrouillées) par `eval/split.py`. Pour chacune : l'avis attendu, le passage attendu et la valeur attendue.

**Les seuils.** Gardés de la version 0 d'`EVAL.md` : recall@5 ≥ 0,75 et fidélité ≥ 0,90. Proposés, à valider avant la première mesure : exactitude ≥ 0,80, au plus 2 refus manqués, au plus 1 faux refus.

**Les trois ablations**, déclarées avant de mesurer :

| | Question | Coût |
| --- | --- | --- |
| B1 | Plein texte seul contre hybride | Quasi gratuit (recherche seule) |
| B2 | Hybride sans contre avec l'agent de recherche | Génération |
| B3 | Sans contre avec le seuil de refus | Génération |

**Ce qui n'est pas fait, et pourquoi :**

- **pas de reranker** (un second modèle qui reclasse les passages) : une dépendance de plus et une image plus lourde, pour un gain incertain sur 300 avis ;
- **pas de LLM juge** : remplacé par le contrôle des citations et 10 notes à la main ;
- **pas de comparaison Claude contre Mistral** : coût.

Savoir dire ce qu'on n'a pas fait, et pourquoi, fait partie du travail.

## 11. Le coût estimé

| Poste | Estimation | Statut |
| --- | --- | --- |
| Embeddings du corpus et des requêtes | Prix de `mistral-embed` non confirmé | À mesurer sur un essai de 20 passages |
| Recherche (B1, recall@5) | Requêtes Postgres, plus l'embedding des questions | Quasi nul |
| Génération, par question | Calcul : environ 2 500 jetons d'entrée (5 passages de 400 jetons plus consignes en cache) et 300 en sortie, soit environ 0,008 $ au tarif connu | **Estimation**, à mesurer sur 5 questions |
| Jeu de développement (35 questions) | Environ 0,30 $ par passage complet | Estimation |

Les tours de l'agent ajoutent des appels : la mesure sur 5 questions dira le vrai chiffre avant de lancer le jeu entier.

**Mesuré ensuite** : embeddings du corpus 0,0369 $ ; essai de 5 questions 0,00865 $ par question ; jeu de développement 0,00825 $ par question (0,2805 $ au total) ; verrouillé 0,00805 $ par question. L'estimation de 0,008 $ était juste.

## 12. Les pièges classiques d'un RAG

| Piège | Ce qui se passe | Parade dans ce projet |
| --- | --- | --- |
| Fuite du jeu de test | On règle le découpage en regardant les questions verrouillées | Jeu découpé avant tout code, verrouillé jamais lu |
| Questions trop proches des passages | Questions écrites en recopiant le texte : la recherche par mots gagne trop facilement | Varier les formulations, inclure des paraphrases |
| Coupure au mauvais endroit | La date limite est dans un passage, le nom du marché dans le suivant | Garder les métadonnées sur chaque passage, et une part de recouvrement entre passages, à mesurer |
| Contexte trop long | Le modèle se perd dans 20 passages, et le coût monte | 5 passages au plus |
| Réponse de mémoire | Le modèle répond sans utiliser les passages | Contrôle des citations : une réponse sans citation valide échoue |

## 13. Ce que tu pourras dire en entretien

Après la mesure :

> J'ai construit un RAG sur des avis de marchés publics, avec un agent de recherche qui transforme les contraintes de la question en filtres typés. J'avais prévu une recherche hybride, mais la mesure (ablation B1) a montré que les vecteurs seuls faisaient aussi bien : j'ai suivi la mesure. Les réponses citent leurs passages, et un contrôle déterministe vérifie chaque citation et chaque extrait. Le système refuse quand rien ne correspond. Je l'ai évalué étage par étage, avec trois ablations déclarées à l'avance, puis une seule fois sur un jeu verrouillé : tous les seuils fixés avant sont atteints.

Les questions qu'on te posera, et où trouver la réponse :

| Question d'entretien | Section |
| --- | --- |
| Pourquoi hybride ? | 5, et l'ablation B1 |
| Pourquoi la RRF et pas une somme des scores ? | 5 |
| Comment mesures-tu les hallucinations ? | 8 |
| Comment sais-tu que ton test n'est pas biaisé ? | 10, 12, et le cours 4 |
| Pourquoi pas de reranker ? | 10 |
| Combien coûte une question ? | 11 et 14 |

## 14. Construit et mesuré : les écarts avec la conception

| Prévu | Fait | Pourquoi |
| --- | --- | --- |
| Recherche hybride (RRF) | Vecteurs seuls | B1 : vecteurs recall@5 1,000, hybride 0,962, plein texte 0,846. L'hybride n'a pas fait mieux. |
| Filtre par code CPV | Filtre par secteur | Le corpus récupéré n'a pas le champ CPV |
| Environ 50 questions (35 / 15) | 48 questions (34 / 14) | Effectif réel du jeu écrit |
| Passages d'environ 400 jetons | 400 jetons au plus, 1 061 passages | La première estimation sous-estimait de 42 % ; recalibrée sur un essai de 20 passages |

**Les ablations, sur le développement (34 questions) :**

- **B1** (plein texte, vecteurs, hybride) : le gain des vecteurs sur le plein texte est établi. L'hybride n'est pas meilleur que les vecteurs seuls.
- **B2** (sans agent : une recherche avec la question brute, un seul appel) : même exactitude (21/21) et même fidélité (26/26) que l'agent, plus rapide (2,84 s contre 4,46 s) et un peu moins cher (0,00783 $ contre 0,00825 $). Sur ce jeu, l'agent n'apporte rien de mesurable.
- **B3** (avec ou sans seuil de refus) : mêmes résultats. Le modèle refuse lui-même les 8 questions sans réponse. Les scores cosinus des refus (0,765 à 0,850) recouvrent ceux des questions répondables (0,811 à 0,896) : un seuil ne peut pas les séparer.

**Le verrouillé (14 questions), mesuré une fois** : recall@5 1,000, exactitude 9 sur 9, fidélité 10 sur 10, 0 refus manqué sur 4, 0 faux refus sur 10, 0,00805 $ par question. La relecture à la main de 10 réponses donne 10 sur 10.

**La leçon** : le jeu de développement est au plafond, il ne départage pas les variantes. Les questions citent l'acheteur et l'objet, et ont été écrites corpus en vue. Pour aller plus loin, il faudrait des questions plus difficiles, écrites par quelqu'un qui n'a pas lu le corpus.

## Pour vérifier

1. Pourquoi la RRF utilise-t-elle les rangs et non les scores ?
2. La recherche trouve le bon passage, mais la réponse est fausse. Où chercher le problème ?
3. Pourquoi « en Gironde » doit-il devenir un filtre plutôt que rester dans la requête ?
4. Pourquoi le choix d'un corpus aux faits vérifiables fait-il baisser le coût de l'évaluation ?
5. Que rate le contrôle automatique des citations ?

<details><summary>Réponse</summary>

1. Les scores des deux méthodes ne sont pas sur la même échelle : un score plein texte et une distance cosinus ne s'additionnent pas. Les rangs, si.
2. Dans la génération : les consignes, le modèle, ou la façon dont les passages sont présentés. La recherche a fait son travail.
3. Un filtre est une condition exacte : aucun avis hors Gironde ne passe. Dans la requête, « Gironde » n'est qu'un mot parmi d'autres, que l'embedding peut ignorer, et un avis de Charente pourrait remonter.
4. On peut vérifier la réponse en Python (la valeur attendue est-elle dans la réponse et dans le passage cité ?) au lieu de payer un LLM juge pour chaque réponse.
5. Une affirmation fausse qui n'est ni entre guillemets ni la valeur attendue. D'où les 10 réponses notées à la main.

</details>
