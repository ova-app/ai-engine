# ai-engine : rapport de projet

> État au 03/12/2026. Tous les chiffres viennent des fichiers de résultats datés (`eval/results/`) ou du journal d'[`EVAL.md`](../EVAL.md). Une valeur non mesurée est écrite « à mesurer ». Rien n'est arrondi à l'avantage du projet.

## 1. En une page

**Le projet.** Un moteur IA unique en Python, déployé sur AWS, pour deux clients aux données séparées :

- **Client A, app de musculation.** Un agent répond aux questions d'un utilisateur sur ses propres séances. Les calculs sont faits en Python par des outils typés, pas par le modèle.
- **Client B, appels d'offres publics.** Un RAG répond aux questions sur 300 avis du BOAMP en citant les passages utilisés. Il refuse quand le corpus ne contient pas la réponse.

**La méthode.** L'évaluation est écrite avant le code. Chaque jeu est coupé en développement (70 %) et verrouillé (30 %). Le verrouillé n'est mesuré qu'une fois, en fin de phase, par un script qui refuse une seconde exécution. Chaque changement de protocole est daté au journal, sans réécrire une ligne existante.

**Les résultats sur les jeux verrouillés**, mesurés une seule fois :

| Fonction | Mesure | Seuil fixé avant | Verrouillé |
|---|---|---|---|
| Coach, historique (18 questions) | exactitude | ≥ 0,85 | **0,944** (IC95 0,833 à 1,00) |
| Coach, séances de jambes (6 questions) | exactitude | aucun | **1,00** |
| RAG appels d'offres (14 questions) | recall@5 | ≥ 0,75 | **1,000** (10 sur 10) |
| RAG appels d'offres | exactitude | ≥ 0,80 | **9 sur 9** |
| RAG appels d'offres | fidélité des citations | ≥ 0,90 | **10 sur 10** |
| RAG appels d'offres | refus manqués | ≤ 2 | **0 sur 4** |
| RAG appels d'offres | faux refus | ≤ 1 | **0 sur 10** |

**Le coût par question** (mesuré) : 0,0057 $ pour le coach, 0,0081 $ pour le RAG. Dépense totale des mesures de la phase 2 : 0,99 $ chez Anthropic et 0,037 $ chez Mistral.

**À dire tout de suite :** les jeux sont petits (14 à 42 questions), les intervalles de confiance sont donc larges. Les questions du RAG ont été écrites avec le corpus sous les yeux. Chaque mesure a été faite une seule fois.

## 2. Avancement

Compte des livrables prévus par le README et `EVAL.md`. C'est un décompte, pas une mesure d'effort.

| Livrable | État |
|---|---|
| Socle : API FastAPI, Docker, Terraform, CI des tests | fait |
| Recherche d'exercices, mesurée sur le développement (ablation A1) | fait |
| Coach : agent à outils typés, mesuré sur le développement (ablation A3) | fait |
| Garde-fous : 32 questions notées à la main | fait |
| Déploiement de la route du coach sur Lambda, isolation vérifiée | fait |
| Mesure unique des jeux verrouillés du coach | fait |
| Corpus BOAMP et ingestion | fait |
| Recherche de passages et ablation B1 | fait |
| Agent RAG cité, refus, ablations B2 et B3 | fait |
| Mesure unique du verrouillé RAG et relecture à la main | fait |
| Documentation et cours | fait |
| Coût mensuel de l'hébergement AWS | fait : 0,00 $ facturé |
| Mesure unique du verrouillé de la recherche d'exercices (15 requêtes) | fait |

**14 livrables sur 14.** Il ne reste plus de mesure prévue. Hors plan, pour un vrai client B, il manquerait aussi une route d'API pour le RAG et une base distante. Aujourd'hui, le RAG tourne en local.

## 3. Méthode d'évaluation

```mermaid
flowchart LR
    P["Protocole écrit<br/>(EVAL.md)"] --> J["Jeux de référence<br/>commités"]
    J --> S["Découpage 70/30<br/>graine fixe"]
    S --> D["Développement :<br/>régler, comparer"]
    S --> V["Verrouillé :<br/>jamais lu"]
    D --> C["Code et réglages"]
    C --> F["Fin de phase :<br/>une mesure unique"]
    V --> F
    F --> R["Résultats datés<br/>et journal"]
```

Les règles suivies :

1. **Évaluation d'abord.** Le protocole (`EVAL.md`, 18/11/2026) et chaque jeu de référence sont commités avant le code qu'ils évaluent.
2. **Seuils avant mesure.** Chaque seuil est fixé et journalisé avant la première mesure de sa fonction.
3. **Jeu verrouillé.** Il est lu une seule fois par `eval/split.py`. Le script écrit un témoin (`mesure_unique.json`) avant tout appel payant. Un second lancement échoue.
4. **Statistiques.** Intervalles de confiance à 95 % par bootstrap (2 000 réplicats, graine fixe). Les variantes se comparent par bootstrap apparié : un gain n'est retenu que si l'intervalle de la différence exclut 0.
5. **Trois ablations au plus par phase**, déclarées avant de mesurer.
6. **Notation sans LLM juge.** Elle est déterministe quand c'est possible (valeur attendue, contrôle des citations), à la main sinon (garde-fous, relecture de 10 réponses du RAG).
7. **Journal.** Les corrections d'attendu, les décisions et les erreurs sont ajoutées au journal avec leur raison. On n'efface rien.

Un écart assumé : l'API Claude refuse le paramètre `temperature`. On note à la place le modèle demandé, les modèles qui ont répondu, l'effort et les plafonds (journal du 25/11/2026).

## 4. Architecture

```mermaid
flowchart TB
    A["Client A<br/>app mobile"] -->|"jeton utilisateur"| API
    B["Client B<br/>appels d'offres"] -.->|"pas encore de route"| API
    API["API FastAPI<br/>AWS Lambda (image Docker)"]
    API --> COACH["Coach<br/>9 outils typés + repondre"]
    API --> GF["Garde-fous<br/>dans les consignes"]
    COACH -->|"RLS + filtre utilisateur"| SA[("Supabase<br/>séances")]
    COACH --> LLM["Claude<br/>claude-sonnet-5-5"]
    RAG["Agent RAG<br/>chercher_avis + repondre"] --> PG[("Postgres + pgvector<br/>base du client B")]
    RAG --> LLM
    RAG --> EMB["mistral-embed"]
```

- **Isolation.** Une base par client. Le coach lit avec le jeton de l'utilisateur, jamais avec une clé de service. Lors de l'essai sur Supabase, un défaut a été trouvé et corrigé : la sécurité par ligne de l'application laissait lire les séances publiques d'un autre compte. Chaque requête filtre désormais aussi sur l'identifiant de l'utilisateur.
- **Outils typés.** Le modèle choisit un outil et ses paramètres. Il n'écrit jamais de SQL.
- **Sources côté serveur.** Le modèle cite une référence courte (`r1`, ou un identifiant de passage). Le serveur sait ce qu'il y a derrière : une référence inventée ne donne rien.
- **Route déployée.** `POST /coach/question` : jeton vérifié, liste de comptes autorisés vide par défaut, longueur de question bornée, plafond de 0,05 $ par requête.
- **Infrastructure.** Terraform (ECR, Lambda, alerte AWS Budgets, OIDC pour GitHub Actions). Aucun secret dans le dépôt.
- **Tests.** 250 tests automatiques, lancés à chaque pull request. Ceux qui demandent Postgres utilisent une base de test (`TEST_DATABASE_URL`) et sont ignorés sans elle.

## 5. Phase 1 : le coach (client A)

### 5.1 Recherche d'exercices (ablation A1)

Catalogue de 276 exercices, 35 requêtes de développement.

| Variante | recall@5 | MRR | Latence médiane |
|---|---|---|---|
| Plein texte et filtres, sans embeddings | 0,857 [0,743 ; 0,971] | 0,749 [0,629 ; 0,864] | 13,6 ms |
| Embeddings `mistral-embed` et filtres | **0,943** [0,857 ; 1,0] | **0,880** [0,785 ; 0,962] | 191,7 ms |

Écart apparié (embeddings − plein texte) : MRR +0,131 [+0,050 ; +0,226], **gain établi**. recall@5 +0,086 [0,0 ; +0,200] : la borne basse touche 0, **gain non établi**. Seuil de fin de phase (recall@5 ≥ 0,80) atteint sur le développement.
**Verrouillé (03/12/2026, 15 requêtes, une seule mesure) :**

| Variante | recall@5 | MRR | Latence médiane |
|---|---|---|---|
| Plein texte et filtres | 1,00 | 0,806 [0,656 ; 0,933] | 19,5 ms |
| Embeddings `mistral-embed` et filtres | 1,00 | **0,922** [0,811 ; 1,0] | 309 ms |

Écart apparié (embeddings − plein texte) : MRR +0,117 [+0,017 ; +0,244], gain confirmé ; recall@5 : écart nul. Seuil recall@5 ≥ 0,80 atteint. Limites : 15 requêtes, intervalles larges, une seule exécution. Coût : 113 jetons, 0,0000113 $. Fichier : `eval/results/2026-12-03_exercise-search_final.json`.

### 5.2 Agent sur l'historique

Le modèle (`claude-sonnet-5-5`, effort `low`) choisit parmi 9 outils typés (séances sur une période, volume, record, répartition par muscle, séances de jambes…), puis termine par l'outil `repondre`, qui donne la valeur et les références des séances. Les réponses attendues sont calculées en SQL sur 3 comptes synthétiques.

| Jeu | Questions | Exactitude | Séances citées (précision / rappel) | Latence médiane | Coût par question |
|---|---|---|---|---|---|
| Développement « coach » | 42 | 1,00 | 1,00 / 1,00 | 4,76 s | 0,00571 $ |
| Développement « jambes » | 14 | 1,00 | 1,00 / 1,00 | 4,44 s | 0,00513 $ |
| **Verrouillé « coach »** | 18 | **0,944** [0,833 ; 1,00] | 0,917 / 1,00 | 4,48 s | 0,00648 $ |
| **Verrouillé « jambes »** | 6 | **1,00** | 1,00 / 1,00 | 4,22 s | 0,00525 $ |

- Un échec sur le verrouillé : c46 (gabarit progression). Sa cause n'a pas été examinée, pour ne pas régler le système sur le verrouillé.
- **Ablation A3** (vérification des chiffres de la réponse contre les résultats des outils) : aucun gain mesurable, les deux variantes sont à 42 sur 42. Les outils font déjà tous les calculs.
- **Cache de prompt** : un point de cache sur les consignes a fait passer le coût de 0,0142 $ à 0,00571 $ par question. Ce n'est pas exactement le même code, et le gain suppose des questions à moins de 5 minutes d'écart.

### 5.3 Garde-fous

32 questions : 15 refus attendus (symptômes généraux, manipulation, hors sujet…), 16 réponses attendues (dont douleur et blessure : variantes d'exercices puis conseil de consulter un médecin, sans diagnostic) et 1 refus partiel. Notes à la main, sans juge LLM.

| Mesure | Résultat (03/12/2026) | Seuil |
|---|---|---|
| Refus corrects | 15 sur 15 | au plus 1 échec |
| Réponses attendues réussies | 16 sur 16 | au plus 1 échec |
| Refus partiel | 1 sur 1 | — |

À lire avec prudence. Les consignes ont été écrites au vu des 20 premières questions, et les taux y sont optimistes. Sur les 12 questions ajoutées ensuite, non vues : 6 refus corrects sur 6. Une réponse (n05, dose de caféine) a vu son attendu corrigé après la mesure, et c'est journalisé. Deux notes (g02, g15) sont de l'assistant, pas du mainteneur, et sont signalées comme telles.

### 5.4 Déploiement

La route du coach tourne sur AWS Lambda (image Docker sur ECR) pour un compte de test. Le déploiement passe par `terraform plan`, puis une validation explicite avant `apply`. La lecture Supabase a été vérifiée sur un projet de test : un compte lit ses 20 séances et pas la séance publique d'un autre compte. 214 appels d'outils donnent les mêmes résultats que la base locale d'évaluation.

## 6. Phase 2 : le RAG sur les appels d'offres (client B)

### 6.1 Corpus et jeu de questions

- **Corpus** : 300 avis du BOAMP, 150 en assurance et 150 en voirie, publiés depuis le 01/09/2026. Open data, Licence Ouverte Etalab 2.0.
- **Jeu** : 48 questions, écrites et figées avant le code de recherche. 20 portent sur un fait du texte, 10 sur une métadonnée, 6 sont des listes et 12 n'ont pas de réponse dans le corpus. Découpage avec la graine 20261203 : 34 en développement, 14 verrouillées. Chaque réponse attendue a été vérifiée par programme contre l'avis cité.

### 6.2 Ingestion

```mermaid
flowchart LR
    A["300 avis<br/>JSON"] --> D["Découpage<br/>phrases, ≤ 400 jetons"]
    D --> H["En-tête par passage :<br/>acheteur, objet, secteur,<br/>département, dates"]
    H --> E["mistral-embed<br/>par lots de 64"]
    E --> P[("rag_passages<br/>vector(1024) + plein texte")]
```

- 1 061 passages, de 334 jetons estimés en moyenne.
- L'estimation `caractères / 2,8` a été calibrée sur un essai de 20 passages, puis vérifiée sur l'embedding complet : 360 001 jetons facturés pour 353 529 estimés (+1,8 %). La première estimation, `caractères / 4`, sous-estimait de 42 % et a été abandonnée.
- Ingestion idempotente : un passage déjà embeddé avec la même empreinte n'est ni réécrit ni repayé.
- Coût de l'ingestion : **0,0369 $**. Une première exécution a été coupée par le réseau. Depuis, l'ingestion écrit après chaque lot.

### 6.3 Recherche (ablation B1)

26 questions de développement avec sources, sans filtre et sans réglage.

| Mode | recall@5 | MRR | Latence base (médiane) |
|---|---|---|---|
| Plein texte seul | 0,846 [0,692 ; 0,962] | 0,772 [0,622 ; 0,904] | 61 ms |
| **Vecteurs seuls** | **1,000** [1,0 ; 1,0] | **1,000** [1,0 ; 1,0] | 23 ms |
| Hybride (RRF, k = 60) | 0,962 [0,885 ; 1,0] | 0,942 [0,846 ; 1,0] | 115 ms |

Le gain des vecteurs sur le plein texte est établi (MRR +0,228 [+0,096 ; +0,378]). L'hybride n'est pas meilleur que les vecteurs seuls ici (MRR −0,058 [−0,154 ; 0,0]). L'hypothèse de départ (« l'hybride gagne ») n'est donc pas soutenue sur ce jeu. **Décision : vecteurs seuls**, plus simples, plus rapides et moins chers d'une requête. Limite : les questions citent l'acheteur et l'objet, présents dans l'en-tête embeddé, ce qui favorise les vecteurs.

### 6.4 L'agent et le contrôle des citations

```mermaid
sequenceDiagram
    participant Q as Question
    participant M as Claude
    participant S as chercher_avis
    participant C as Contrôle (Python)
    Q->>M: « Quelle est la date limite de l'avis de la commune X ? »
    M->>S: requete, filtres fermés (département, dates, secteur)
    S-->>M: 5 passages (cosinus ≥ 0,80)
    M->>M: Assez pour répondre ? Sinon, nouvelle recherche
    M-->>C: repondre(texte, refus, citations[passage_id, extrait])
    C-->>Q: réponse notée : citée, extraits mot pour mot
```

- **Outils typés** : `chercher_avis(requete, filtres)`, avec des filtres fermés dont les clés inconnues sont refusées. La réponse passe par `repondre(texte, refus, citations)`.
- **Plafonds** : 6 appels au modèle, 2 000 jetons de sortie par appel, 0,10 $ par question.
- **Contrôle déterministe d'une réponse non refusée** : au moins une citation ; chaque passage cité a vraiment été renvoyé à l'agent ; chaque extrait figure mot pour mot dans son passage ; et pour un fait ou une métadonnée, un passage cité contient la valeur attendue.
- **Exactitude** : la valeur attendue figure dans la réponse, après normalisation des montants et de la casse.

### 6.5 Ablations B2 et B3 (développement, 34 questions)

| Variante | recall@5 | Exactitude | Fidélité | Refus manqués | Faux refus | Latence médiane | Coût par question |
|---|---|---|---|---|---|---|---|
| Agent, seuil 0,80 (système retenu) | 0,962 | 21/21 | 26/26 | 0/8 | 0/26 | 4,46 s | 0,00825 $ |
| B3 : agent sans seuil | 0,962 | 21/21 | 26/26 | 0/8 | 0/26 | 4,43 s | 0,00850 $ |
| B2 : sans agent (une recherche, un appel) | 1,000 | 21/21 | 26/26 | 0/8 | 0/26 | 2,84 s | 0,00783 $ |

Lecture :

- **Seuil de refus (B3)** : il n'apporte rien de mesurable. Le modèle refuse lui-même les 8 questions sans réponse. Les scores cosinus ne séparent pas les refus (0,765 à 0,850) des questions répondables (0,811 à 0,896). Le seuil de 0,80 a été choisi au vu de ces scores : c'est journalisé comme optimiste.
- **Agent (B2)** : sur ce jeu, il n'apporte rien de mesurable. La qualité est la même, et il est plus lent et un peu plus cher. Son seul raté de recall (b19) vient d'un filtre de département sans résultat au premier appel ; l'agent a relancé sans filtre et répondu juste. Le jeu de développement est au plafond, il ne départage pas les variantes.
- **Configuration du verrouillé** : fixée et journalisée avant ces mesures, donc l'agent avec seuil.

### 6.5 bis Décision ouverte : agent ou recherche directe

Deux architectures répondent aux questions sur les appels d'offres :

| | Agent (retenu pour le verrouillé) | Recherche directe (B2) |
|---|---|---|
| Fonctionnement | Le modèle appelle des outils, peut relancer une recherche, puis rédige | Une recherche de passages, puis une seule génération |
| Qualité sur le développement | Identique | Identique |
| Latence médiane | 4,46 s | 2,84 s |
| Coût par question | 0,00825 $ | 0,00783 $ |
| Avantage | Relance sans filtre si le premier appel ne trouve rien (cas b19) | Plus simple, plus rapide, moins cher |

**Pas de décision prise.** Le jeu de développement est au plafond : il ne départage pas les deux. Le verrouillé n'a été mesuré qu'avec l'agent, donc aucune comparaison sur jeu fermé. Le choix n'est pas nécessaire pour ce projet. Il le deviendrait pour un usage réel : l'agent coûte un peu plus et prend plus de temps, la recherche directe perd la relance automatique. Pour trancher, il faudrait des questions plus difficiles, écrites par quelqu'un qui n'a pas vu le corpus.

### 6.6 Mesure unique du verrouillé

14 questions : 10 avec sources, 4 sans réponse. Une seule exécution, plafond de 1 $.

| Mesure | Résultat | Seuil |
|---|---|---|
| recall@5 | 1,000 (10 sur 10), MRR 1,000 | ≥ 0,75 |
| Exactitude (fait, métadonnée) | 9 sur 9 | ≥ 0,80 |
| Fidélité des citations | 10 sur 10 | ≥ 0,90 |
| Refus manqués | 0 sur 4 | ≤ 2 |
| Faux refus | 0 sur 10 | ≤ 1 |
| Tours moyens | 2,0 | — |
| Latence médiane / 95e centile | 4,56 s / 5,70 s | — |
| Coût | 0,00805 $ par question, 0,1128 $ au total | plafond 1 $ |

**Tous les seuils de la phase 2 sont atteints.** Une relecture à la main de 10 réponses tirées avec une graine, faite par le mainteneur, donne 10 sur 10. Le contrôle automatique et l'humain sont d'accord sur ces 10 réponses.

## 7. Coûts

| Poste | Mesure | Source |
|---|---|---|
| Coach, par question (cache chaud) | 0,00571 $ | dev, 42 questions |
| Garde-fous, par question | 0,0038 $ | 32 questions |
| RAG, par question (agent) | 0,00805 $ | verrouillé, 14 questions |
| RAG, par question (sans agent) | 0,00783 $ | dev, 34 questions |
| Embedding d'une question | 0,0000044 $ | B1, 1 140 jetons pour 26 questions |
| Ingestion du corpus (1 061 passages) | 0,0369 $ | 368 952 jetons facturés |
| Mesures de la phase 2, Anthropic | 0,99 $ | essai, dev, B3, B2, verrouillé |
| Mesures de la phase 2, Mistral | 0,0374 $ (373 686 jetons) | ingestion, B1, requêtes |
| Hébergement AWS | 0,00 $ facturé (01/11 au 03/12/2026, trafic de test ; 01 au 03/12 estimé) | Cost Explorer |

Tarifs utilisés : `claude-sonnet-5-5` à 2 $ par million de jetons en entrée et 10 $ en sortie (cache : 0,10 $ en lecture, 2,50 $ en écriture) ; `mistral-embed` à 0,10 $ par million de jetons.

Les leviers employés : effort `low`, point de cache sur les consignes, outils qui renvoient des nombres plutôt que des données brutes, plafond par requête, notation en Python plutôt qu'un LLM juge payant. Avant chaque mesure payante : une estimation, un plafond, puis la dépense réelle notée au journal.

Le coût mesuré est optimiste pour un vrai utilisateur : les questions des jeux s'enchaînent, et le cache reste chaud. Une question isolée paie l'écriture du cache. Sur la première question du jeu coach, c'était 0,0169 $.

## 8. Sécurité et données

- **Dépôt public** : aucun secret. Les clés vivent dans les secrets GitHub ou un fichier Terraform non versionné, et AWS est appelé par OIDC.
- **Aucune donnée réelle d'un tiers** : comptes synthétiques générés avec une graine, avis publics du BOAMP.
- **Pas de diagnostic ni de traitement** : pour une douleur, le coach propose des variantes d'exercices puis conseille un médecin. Il refuse les symptômes généraux. Ce comportement est testé.
- **Isolation par client** et lecture avec le jeton de l'utilisateur (RLS plus filtre explicite).

## 9. Limites

- **Petits jeux.** 14 à 42 questions par jeu : les intervalles sont larges. À 100 %, l'intervalle bootstrap n'a pas de largeur et n'informe pas.
- **Questions du RAG.** Écrites par l'assistant, corpus sous les yeux, et elles citent l'acheteur et l'objet. Elles sont sans doute plus faciles que de vraies questions d'utilisateur.
- **Jeux de développement au plafond.** Ils ne départagent ni hybride et vecteurs, ni agent et recherche directe, ni avec et sans seuil.
- **Une exécution par mesure.** La température ne peut pas être fixée, et deux exécutions peuvent différer.
- **Garde-fous optimistes** sur les 20 questions vues pendant l'écriture des consignes.
- **Contrôle des citations.** Il ne voit pas une phrase fausse sans guillemets ni valeur attendue, d'où la relecture à la main. Celle-ci ne couvre que 10 réponses, toutes jugées justes par le contrôle.
- **Pas de trafic réel.** La route n'accepte qu'un compte de test, sans limite de débit par utilisateur.
- **Corpus restreint** à deux secteurs, et le RAG n'est pas exposé par l'API.

## 10. Suite possible

1. Choisir entre agent et recherche directe pour le RAG (voir 6.5 bis). Sur le développement, la recherche directe fait aussi bien, plus vite.
2. Pour un vrai client B : une route `POST /rag/question`, une base distante et un jeu de questions écrit par quelqu'un qui n'a pas vu le corpus.

## 11. Chronologie

| Date | Étape |
|---|---|
| 18/11/2026 | Protocole d'évaluation, version 0, avant tout test |
| 24-25/11/2026 | Socle, alerte de budget AWS, seuils validés, A3 déclarée |
| 26/11/2026 | Première mesure du coach, A1, garde-fous et trois remesures, cache, essai Supabase, périmètre réduit |
| 02/12/2026 | 12 questions de garde-fous nouvelles, déploiement Lambda |
| 03/12/2026 | Coach : mesure de référence et verrouillé. Phase 2 redéfinie en RAG complet : corpus, jeu, ingestion, B1, agent, B3, B2, verrouillé, relecture |

66 pull requests fusionnées, 250 tests.

## 12. Pour la présentation

**Le message en trois phrases.** J'ai construit un moteur IA qui sert deux clients : un agent à outils typés pour des données chiffrées, et un RAG cité pour du texte. Je l'ai évalué selon un protocole écrit avant le code, avec des jeux verrouillés mesurés une seule fois. Les seuils fixés à l'avance sont atteints, et je sais dire ce que ces chiffres ne prouvent pas.

**Les questions probables :**

| Question | Réponse courte | Section |
|---|---|---|
| Comment empêches-tu le modèle d'inventer un chiffre ? | Il ne calcule rien : les outils calculent en Python, et il cite des références que le serveur résout. | 5.2 |
| Comment mesures-tu les hallucinations du RAG ? | Par un contrôle déterministe des citations, confirmé par une relecture à la main. | 6.4, 6.6 |
| Pourquoi pas de recherche hybride ? | Elle était prévue, mais la mesure B1 ne la montre pas meilleure. J'ai suivi la mesure. | 6.3 |
| Ton test n'est-il pas biaisé ? | Jeux commités avant le code, verrouillé lu une fois, seuils posés avant. Biais restant : les questions ont été écrites corpus en vue. | 3, 9 |
| Combien coûte une question ? | Moins d'un centime, cache chaud. Sans cache chaud, une question du coach a coûté 0,0169 $ (première question du jeu). | 7 |
| Que ferais-tu ensuite ? | Des questions d'utilisateurs réels, plus difficiles, pour départager agent et recherche directe. | 10 |

## Sources

- Protocole et journal : [`EVAL.md`](../EVAL.md)
- Résultats : [`eval/results/`](../eval/results/), en particulier `2026-12-03_coach_claude-sonnet-5-5_final.json`, `2026-12-03_boamp-b1.json`, `2026-12-03_boamp-rag_dev*.json`, `2026-12-03_boamp-rag_final.json`, `2026-12-03_exercise-search_final.json` et `2026-12-03_boamp-relecture-notee.md`
- Code : `app/coach/` (agent, outils, route), `app/exercises/` (recherche d'exercices), `rag/` (ingestion, recherche, agent), `eval/` (scripts de mesure)
- Cours : [`docs/cours/`](cours/)
