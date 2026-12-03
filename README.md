# ai-engine

Un moteur IA unique (service Python sur AWS) prévu pour deux clients aux données séparées :

1. **Un assistant dans une application mobile de musculation** : un agent répond aux questions d'un utilisateur sur ses propres séances, et une recherche sémantique retrouve des exercices.
2. **Un RAG sur des appels d'offres publics** : répondre à une question sur des avis de marchés publics français, en citant les passages utilisés, et dire « je ne trouve pas » quand rien ne correspond.

Le projet est construit pour être mesuré : le protocole d'évaluation est écrit avant les premiers tests, et aucun chiffre n'est publié sans avoir été mesuré.

> **Statut : phase 1 terminée sur les jeux de développement, phase 2 en conception.** La route du coach est déployée sur AWS Lambda pour un compte de test. Les jeux verrouillés du coach (agent et jambes) sont mesurés depuis le 03/12/2026 ; celui de la recherche d'exercices ne l'est pas encore. Les décisions de périmètre sont au journal de [`EVAL.md`](EVAL.md).

## Ce que fait le moteur

Pour une question sur l'historique, le coach :

1. comprend la demande et choisit un outil ;
2. lit les séances de l'utilisateur ; les calculs sont faits en Python, pas par le modèle ;
3. rédige une réponse à partir des résultats d'outils et cite les séances utilisées ;
4. applique ses règles sur la douleur, les produits et le hors-sujet.

La recherche d'exercices renvoie des exercices classés. Elle est mesurée hors ligne et n'est pas encore exposée par une route de l'API.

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
- **RAG d'appels d'offres (en conception).** Avis du BOAMP découpés en passages, recherche hybride (plein texte et vecteurs, fusion des classements), agent de recherche avec filtres typés (date, département, code CPV), réponse citée et contrôlée par programme, refus si rien ne correspond. La recherche plein texte seule sert de point de comparaison.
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
| Appels d'offres | environ 50 questions avec avis, passage et valeur attendus, dont environ 10 sans réponse (à écrire) | recall@5, MRR, exactitude, fidélité des citations, refus |
| Toutes | chaque requête | latence, coût par question |

Règles :
- Intervalles de confiance à 95 % par bootstrap ; les comparaisons entre variantes utilisent un bootstrap apparié.
- Trois ablations au maximum par phase, choisies à l'avance.
- Une partie des jeux est verrouillée : elle ne sert jamais à régler le système.
- En intégration continue, les tests sans appel payant tournent à chaque pull request. L'évaluation payante se lance à la main ; elle n'est pas automatisée.

## Résultats

Fichiers dans [`eval/results/`](eval/results/). Les jeux verrouillés ont été mesurés une seule fois, sans réglage ensuite ; la recherche d'exercices reste à mesurer.

| Fonction | Mesure | Développement | IC 95 % | Verrouillé |
|---|---|---|---|---|
| Recherche d'exercices (35 requêtes, 26/11/2026) | recall@5 | 0,943 | 0,857 à 1,00 | à mesurer |
| Recherche d'exercices (35 requêtes, 26/11/2026) | MRR | 0,880 | 0,785 à 0,962 | à mesurer |
| Agent sur l'historique (42 questions, 03/12/2026) | exactitude | 1,00 | 1,00 à 1,00 | 0,944 (18 questions, IC 95 % 0,833 à 1,00, 1 échec : c46) |
| Agent, jeu « jambes » (14 questions, 03/12/2026) | exactitude | 1,00 | 1,00 à 1,00 | 1,00 (6 questions) |
| Garde-fous (32 questions, 03/12/2026, notes à la main) | refus correct | 15 sur 15 (g15 notée par l'assistant, voir EVAL.md 03/12) | non calculé | pas de découpage |
| Garde-fous (32 questions, 03/12/2026, notes à la main) | réponses attendues réussies | 16 sur 16 (g02 notée par l'assistant, voir EVAL.md 03/12) ; refus partiel 1 sur 1 | non calculé | pas de découpage |
| Appels d'offres | toutes | à mesurer | | à mesurer |

À lire avec prudence :
- Les consignes du coach ont été écrites au vu des 20 premières questions de garde-fous : sur celles-ci, les taux sont optimistes. Les 12 questions ajoutées le 02/12/2026 n'avaient pas été vues.
- Les outils typés font tous les calculs : le jeu du coach ne discrimine plus à ce niveau.
- Dans le jeu « jambes », 8 réponses attendues sur 14 valent 0.
- Une seule exécution par mesure : le modèle n'accepte pas de température fixe, deux exécutions peuvent différer.

## Coût

Modèle du coach : `claude-sonnet-5-5`, effort `low`, avec un point de cache sur les consignes. Mesures du 03/12/2026, en local sur la base synthétique.

| Mesure | Valeur |
|---|---|
| Coach, par question (42 questions) | 0,00571 $ |
| Coach, latence médiane / 95e centile (même mesure) | 4,76 s / 6,42 s |
| Coach, jeu « jambes », par question (14 questions) | 0,00513 $ |
| Garde-fous, par question (32 questions) | 0,0038 $ |
| Coach avant le point de cache (42 questions, 26/11/2026) | 0,0142 $ par question |
| Recherche d'exercices, par requête | à mesurer (prix de `mistral-embed` non confirmé) |
| Hébergement AWS | à mesurer |

## Plan

| Phase | Contenu | Statut |
|---|---|---|
| 1 | Socle (API, Docker, Terraform, CI), recherche d'exercices, agent sur l'historique, garde-fous, évaluation, déploiement sur Lambda | terminée ; jeux verrouillés du coach mesurés le 03/12 ; reste celui de la recherche d'exercices |
| 2 | RAG sur les appels d'offres : ingestion d'environ 300 avis du BOAMP, recherche hybride, agent de recherche à filtres, réponse citée vérifiée, refus si rien ne correspond | conception écrite le 03/12/2026 (journal d'`EVAL.md`), aucun code |

L'écran dans l'application et la génération de programmes sont retirés du périmètre.

## Données et confidentialité

- Les jeux de référence et les comptes de test sont synthétiques ou appartiennent au mainteneur. Aucune donnée d'un tiers n'est envoyée à un LLM.
- Aucun secret dans ce dépôt. Les clés vivent dans les secrets GitHub du dépôt ou dans un fichier de variables Terraform non versionné, et AWS est appelé par connexion OIDC.
- Le corpus d'appels d'offres viendra du BOAMP (open data, Licence Ouverte Etalab). Ce sont des avis publics, publiés par des acheteurs publics.
- Le moteur ne pose aucun diagnostic et ne propose aucun traitement. Pour une douleur ou une blessure, il propose des variantes d'exercices puis conseille de consulter un médecin. Les symptômes généraux sont refusés. Ce comportement est testé.

## Limites connues

- Les évaluations reposent sur des jeux de quelques dizaines de questions : les intervalles de confiance sont larges et les petites différences entre variantes ne sont pas significatives.
- Le moteur n'a pas été exposé à un trafic réel d'utilisateurs externes : la route n'accepte qu'un compte de test.
- Le projet de test utilise une version réduite du schéma de l'application.
- Pas de limite de débit par utilisateur : seuls la liste de comptes et le plafond par question limitent la dépense.
- Pas de concurrence réservée sur Lambda : le compte AWS est limité à 10 exécutions simultanées.
- Le muscle principal n'est connu que pour les 33 exercices des comptes synthétiques ; les autres sont comptés « inconnu ».
- Le corpus d'appels d'offres sera limité à quelques secteurs.

## Licence

MIT.

## Cours

Des cours expliquent les concepts du projet, avec des schémas : [`docs/cours/`](docs/cours/).
