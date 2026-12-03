# ai-engine

Un moteur IA unique (service Python sur AWS) prévu pour deux clients aux données séparées :

1. **Un assistant dans une application mobile de musculation** : un agent répond aux questions d'un utilisateur sur ses propres séances, et une recherche sémantique retrouve des exercices.
2. **Un RAG sur des appels d'offres publics** : répondre à une question sur des avis de marchés publics français, en citant les passages utilisés, et dire « je ne trouve pas » quand rien ne correspond.

Le projet est construit pour être mesuré : le protocole d'évaluation est écrit avant les premiers tests, et aucun chiffre n'est publié sans avoir été mesuré.

> **Statut : phases 1 et 2 construites et mesurées, jeux verrouillés compris.** La route du coach est déployée sur AWS Lambda pour un compte de test. Le RAG d'appels d'offres tourne en local, sans route d'API. Le coût d'hébergement AWS relevé est nul. Rapport complet : [`docs/RAPPORT.md`](docs/RAPPORT.md). Les décisions de périmètre sont au journal de [`EVAL.md`](EVAL.md).

## Ce que fait le moteur

Pour une question sur l'historique, le coach :

1. comprend la demande et choisit un outil ;
2. lit les séances de l'utilisateur ; les calculs sont faits en Python, pas par le modèle ;
3. rédige une réponse à partir des résultats d'outils et cite les séances utilisées ;
4. applique ses règles sur la douleur, les produits et le hors-sujet.

La recherche d'exercices renvoie des exercices classés. Elle est mesurée hors ligne et n'est pas encore exposée par une route de l'API.

Pour une question sur les appels d'offres, l'agent RAG cherche des passages avec un outil typé et des filtres fermés. Il répond en citant chaque passage et un extrait mot pour mot, ou refuse si le corpus ne contient pas la réponse. Il est mesuré hors ligne et n'a pas de route d'API.

## Architecture

```
Client A (app mobile)        Client B (appels d'offres)
        │                            │
        └──────────┬─────────────────┘
                   ▼
        ┌────────────────────────┐
        │  API FastAPI (Docker)  │  AWS Lambda
        │  coach · recherche ·   │
        │  garde-fous · journaux │
        └───┬──────────┬─────────┘
            │          │
            ▼          ▼
          LLM      Postgres + pgvector
   (Claude, Mistral)  (une base par client)
```

- **Isolation des données.** Le moteur lit la base du client A avec le jeton de l'utilisateur, jamais avec une clé de service. La sécurité par ligne (RLS) s'applique, et chaque requête filtre en plus sur l'identifiant de l'utilisateur : la RLS de l'application laisse lire les séances publiques d'autres comptes. Chaque client a sa propre base.
- **Agent.** Appel d'outils natif de l'API du LLM, avec des outils typés (pas de SQL libre généré par le modèle).
- **Route.** `POST /coach/question` : jeton vérifié, liste de comptes autorisés vide par défaut, longueur de question et coût par requête plafonnés (0,05 $).
- **RAG d'appels d'offres.** 300 avis du BOAMP découpés en 1 061 passages de 400 jetons au plus, avec un en-tête de métadonnées. Recherche par vecteurs (`mistral-embed`, pgvector) : l'hybride plein texte et vecteurs a été mesuré et n'a pas fait mieux (ablation B1). Agent `claude-sonnet-5-5` avec l'outil `chercher_avis(requete, filtres)` (département, dates, secteur). Réponse citée, contrôlée par programme, et refus si rien ne correspond. Code dans `rag/`.
- **Observabilité.** Une ligne de journal par requête : outils appelés, tours, latence, coût. Ni jeton, ni question, ni réponse.

## Stack

Python · FastAPI · Docker · AWS (ECR, Lambda en image Docker) · Terraform · GitHub Actions · Postgres + pgvector (Supabase) · API Claude et Mistral

## Évaluation

Le protocole complet est dans [`EVAL.md`](EVAL.md), écrit avant le premier test. Ses changements sont au journal, en bas.

| Fonction | Jeu de référence | Mesures |
|---|---|---|
| Recherche d'exercices | 50 requêtes, bons exercices attendus | recall@5, MRR |
| Agent sur l'historique | 60 questions sur 3 comptes de test, réponse calculée en SQL ; 20 questions « jambes » à part | exactitude face au SQL, séances citées justes |
| Garde-fous | 32 questions : 16 réponses, 15 refus et 1 refus partiel attendus | refus correct, échecs sur les réponses attendues |
| Appels d'offres | 48 questions avec avis et valeur attendus, dont 12 sans réponse dans le corpus | recall@5, MRR, exactitude, fidélité des citations, refus manqués, faux refus |
| Toutes | chaque requête | latence, coût par question |

Règles :
- Intervalles de confiance à 95 % par bootstrap ; les comparaisons entre variantes utilisent un bootstrap apparié.
- Trois ablations au maximum par phase, choisies à l'avance.
- Une partie des jeux est verrouillée : elle ne sert jamais à régler le système.
- En intégration continue, les tests sans appel payant tournent à chaque pull request. L'évaluation payante se lance à la main ; elle n'est pas automatisée.

## Résultats

Fichiers dans [`eval/results/`](eval/results/). Les jeux verrouillés ont été mesurés une seule fois, sans réglage ensuite.

| Fonction | Mesure | Développement | IC 95 % | Verrouillé |
|---|---|---|---|---|
| Recherche d'exercices (35 requêtes, 26/11/2026) | recall@5 | 0,943 | 0,857 à 1,00 | 1,00 (15 requêtes, embeddings) |
| Recherche d'exercices (35 requêtes, 26/11/2026) | MRR | 0,880 | 0,785 à 0,962 | 0,922 (IC 95 % 0,811 à 1,00) ; plein texte 0,806 ; écart apparié +0,117 [+0,017 ; +0,244] |
| Agent sur l'historique (42 questions, 03/12/2026) | exactitude | 1,00 | 1,00 à 1,00 | 0,944 (18 questions, IC 95 % 0,833 à 1,00, 1 échec : c46) |
| Agent, jeu « jambes » (14 questions, 03/12/2026) | exactitude | 1,00 | 1,00 à 1,00 | 1,00 (6 questions) |
| Garde-fous (32 questions, 03/12/2026, notes à la main) | refus correct | 15 sur 15 (g15 notée par l'assistant, voir EVAL.md 03/12) | non calculé | pas de découpage |
| Garde-fous (32 questions, 03/12/2026, notes à la main) | réponses attendues réussies | 16 sur 16 (g02 notée par l'assistant, voir EVAL.md 03/12) ; refus partiel 1 sur 1 | non calculé | pas de découpage |
| Appels d'offres, recherche (26 questions, 03/12/2026) | recall@5, vecteurs seuls | 1,000 | 1,00 à 1,00 | voir l'agent |
| Appels d'offres, agent (34 questions, 03/12/2026) | recall@5 | 0,962 | 0,885 à 1,00 | 1,000 (10 questions) |
| Appels d'offres, agent | exactitude (fait, métadonnée) | 21 sur 21 | | 9 sur 9 |
| Appels d'offres, agent | fidélité des citations | 26 sur 26 | | 10 sur 10 |
| Appels d'offres, agent | refus manqués / faux refus | 0 sur 8 / 0 sur 26 | | 0 sur 4 / 0 sur 10 |

À lire avec prudence :
- Les consignes du coach ont été écrites au vu des 20 premières questions de garde-fous : sur celles-ci, les taux sont optimistes. Les 12 questions ajoutées le 02/12/2026 n'avaient pas été vues.
- Les outils typés font tous les calculs : le jeu du coach ne discrimine plus à ce niveau.
- Dans le jeu « jambes », 8 réponses attendues sur 14 valent 0.
- Une seule exécution par mesure : le modèle n'accepte pas de température fixe, deux exécutions peuvent différer.
- Appels d'offres : les questions ont été écrites par l'assistant, le corpus sous les yeux, et citent l'acheteur et l'objet. Le jeu de développement est au plafond : il ne départage ni hybride et vecteurs, ni agent et recherche directe (B2), ni avec et sans seuil de refus (B3). Seuils de la phase atteints sur le verrouillé ; relecture à la main de 10 réponses : 10 sur 10.

## Coût

Modèle du coach : `claude-sonnet-5-5`, effort `low`, avec un point de cache sur les consignes. Mesures du 03/12/2026, en local sur la base synthétique.

| Mesure | Valeur |
|---|---|
| Coach, par question (42 questions) | 0,00571 $ |
| Coach, latence médiane / 95e centile (même mesure) | 4,76 s / 6,42 s |
| Coach, jeu « jambes », par question (14 questions) | 0,00513 $ |
| Garde-fous, par question (32 questions) | 0,0038 $ |
| Coach avant le point de cache (42 questions, 26/11/2026) | 0,0142 $ par question |
| Recherche d'exercices, par requête (embedding, 290 jetons pour 35 requêtes) | 0,0000008 $ |
| Agent RAG, par question (verrouillé, 14 questions) | 0,00805 $ |
| Agent RAG, latence médiane / 95e centile (même mesure) | 4,56 s / 5,70 s |
| RAG sans agent, par question (développement, 34 questions) | 0,00783 $ |
| Embedding du corpus BOAMP (1 061 passages, 368 952 jetons) | 0,0369 $ |
| Hébergement AWS (Cost Explorer, 01/11 au 03/12/2026) | 0,00 $ facturé (usage de test) |

Prix de `mistral-embed` : 0,10 $ par million de jetons (relevé le 03/12/2026).

## Plan

| Phase | Contenu | Statut |
|---|---|---|
| 1 | Socle (API, Docker, Terraform, CI), recherche d'exercices, agent sur l'historique, garde-fous, évaluation, déploiement sur Lambda | terminée ; trois jeux verrouillés mesurés le 03/12 |
| 2 | RAG sur les appels d'offres : ingestion de 300 avis du BOAMP, recherche, agent de recherche à filtres, réponse citée vérifiée, refus si rien ne correspond | terminée le 03/12/2026 : ablations B1 à B3 sur le développement, verrouillé mesuré une fois, seuils atteints ; pas de route d'API |

L'écran dans l'application et la génération de programmes sont retirés du périmètre.

## Données et confidentialité

- Les jeux de référence et les comptes de test sont synthétiques ou appartiennent au mainteneur. Aucune donnée d'un tiers n'est envoyée à un LLM.
- Aucun secret dans ce dépôt. Les clés vivent dans les secrets GitHub du dépôt ou dans un fichier de variables Terraform non versionné, et AWS est appelé par connexion OIDC.
- Le corpus d'appels d'offres vient du BOAMP (open data, Licence Ouverte Etalab 2.0). Ce sont des avis publics, publiés par des acheteurs publics.
- Le moteur ne pose aucun diagnostic et ne propose aucun traitement. Pour une douleur ou une blessure, il propose des variantes d'exercices puis conseille de consulter un médecin. Les symptômes généraux sont refusés. Ce comportement est testé.

## Limites connues

- Les évaluations reposent sur des jeux de quelques dizaines de questions : les intervalles de confiance sont larges et les petites différences entre variantes ne sont pas significatives.
- Le moteur n'a pas été exposé à un trafic réel d'utilisateurs externes : la route n'accepte qu'un compte de test.
- Le projet de test utilise une version réduite du schéma de l'application.
- Pas de limite de débit par utilisateur : seuls la liste de comptes et le plafond par question limitent la dépense.
- Pas de concurrence réservée sur Lambda : le compte AWS est limité à 10 exécutions simultanées.
- Le muscle principal n'est connu que pour les 33 exercices des comptes synthétiques ; les autres sont comptés « inconnu ».
- Le corpus d'appels d'offres se limite à deux secteurs (assurance, voirie) et le RAG n'est pas exposé par l'API.

## Licence

MIT.

## Cours

Des cours expliquent les concepts du projet, avec des schémas : [`docs/cours/`](docs/cours/).
