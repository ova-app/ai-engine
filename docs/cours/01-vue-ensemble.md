# Cours 1 : vue d'ensemble

## 1. Le projet en une phrase

ai-engine est un service Python sur AWS qui répond à des questions à partir de données précises, et qui **prouve par des mesures** qu'il répond bien.

Deux idées le portent :

1. **Le modèle de langage ne répond jamais de mémoire.** On lui donne les données dont il a besoin, au moment où il en a besoin.
2. **Rien n'est affirmé sans mesure.** Le protocole de mesure est écrit avant le code. Un chiffre non mesuré s'écrit « à mesurer ».

## 2. Les deux clients

```mermaid
flowchart LR
    A["Client A<br/>app de musculation"] --> M
    B["Client B<br/>appels d'offres publics"] --> M
    M["ai-engine<br/>(un seul moteur)"]
    M --> DA[("Base A<br/>séances")]
    M --> DB[("Base B<br/>avis BOAMP")]
    M --> L["LLM<br/>Claude, Mistral"]
```

| | Client A | Client B |
| --- | --- | --- |
| Données | Séances d'un utilisateur (séries, charges, dates) | Avis de marchés publics français |
| Exemple | « De combien a évolué ma charge au soulevé de terre roumain cet été ? » | « Quels marchés de voirie en Gironde ferment avant fin janvier ? » |
| Technique | **Agent** qui appelle des outils de calcul | **RAG** : chercher des passages, puis répondre en les citant |
| Phase | 1 (faite) | 2 (faite, mesurée le 03/12/2026) |

Pourquoi un seul moteur ? Les deux usages ont les mêmes briques : une API, un appel à un LLM, des garde-fous, des mesures, un contrôle du coût. On les construit une fois.

Les données restent séparées : **une base par client**, et le client A ne voit jamais la base du client B.

## 3. Ce qui existe aujourd'hui

```mermaid
flowchart TB
    subgraph Fait["Phase 1 : construit et mesuré"]
        S["Socle : API FastAPI, Docker,<br/>Terraform, CI, Lambda"]
        C["Coach : agent à 9 outils typés<br/>+ outil de réponse"]
        R["Recherche d'exercices :<br/>plein texte et embeddings"]
        G["Garde-fous : 32 questions<br/>notées à la main"]
        E["Évaluation : jeux dev / verrouillé,<br/>bootstrap, journal"]
    end
    subgraph Fait2["Phase 2 : construit et mesuré"]
        P2["RAG sur 300 avis BOAMP :<br/>agent cité, refus, verrouillé mesuré"]
    end
    subgraph AFaire["Reste"]
        V["Verrouillé de la recherche d'exercices"]
        W["Coût d'hébergement AWS"]
    end
    Fait --> Fait2
    Fait2 --> AFaire
```

Le code, dossier par dossier :

| Dossier | Contenu |
| --- | --- |
| `app/main.py` | L'application FastAPI : route `/health` et route du coach |
| `app/coach/` | L'agent (`agent.py`), les outils (`tools.py`), la route (`api.py`), la lecture Supabase (`supabase.py`), la vérification des chiffres (`verify.py`), les prix (`pricing.py`) |
| `app/exercises/` | La recherche d'exercices : schéma SQL, ingestion, embeddings, recherche |
| `eval/` | Les jeux de référence, les scripts de mesure, les statistiques, les résultats datés |
| `infra/` | Terraform : ECR, Lambda, budget, OIDC |
| `tests/` | 250 tests automatiques (ceux qui demandent une base Postgres sont ignorés sans `TEST_DATABASE_URL`) |
| `rag/` | La phase 2 : récupération du corpus (`fetch_boamp.py`), découpage (`chunking.py`), ingestion (`ingest.py`), recherche (`search.py`), agent cité (`agent.py`) |

## 4. Le trajet d'une question

Voici ce qui se passe quand l'application envoie « Combien de séances ai-je faites en octobre ? ».

```mermaid
sequenceDiagram
    autonumber
    participant App as App mobile
    participant API as API (Lambda)
    participant Auth as Supabase Auth
    participant LLM as Claude
    participant DB as Base Supabase

    App->>API: POST /coach/question + jeton
    API->>Auth: Ce jeton est-il valide ?
    Auth-->>API: Oui, utilisateur u123
    API->>API: u123 est-il dans la liste autorisée ?
    API->>LLM: Question + consignes + liste des outils
    LLM-->>API: Appelle l'outil seances(2026-10-01, 2026-10-31)
    API->>DB: Lire les séances de u123 (avec son jeton)
    DB-->>API: 4 séances
    API->>LLM: Résultat r1 : nombre = 4, dates…
    LLM-->>API: Appelle repondre(texte, valeur = 4, sources = [r1])
    API-->>App: Réponse + identifiants des séances citées
```

Trois points à retenir :

- **Tous les contrôles passent avant le premier appel payant.** Les étapes 2 à 4 ne coûtent rien.
- **Le modèle ne calcule rien.** Il choisit l'outil `seances` et ses dates. Le nombre 4 est calculé en Python.
- **Les sources viennent du serveur.** Le modèle cite `r1`, et le serveur sait quelles séances sont derrière `r1`. Le modèle ne recopie aucun identifiant, il ne peut donc pas en inventer un.

## 5. Les règles du projet

Elles sont dans `CLAUDE.md`. Chacune répond à un risque.

| Règle | Le risque évité |
| --- | --- |
| Évaluation d'abord | Écrire un test après coup, taillé pour que le système le réussisse |
| Jeu verrouillé intouchable | Une note finale gonflée, parce qu'on a réglé le système sur l'examen |
| Aucun chiffre inventé | Un chiffre faux publié, qui détruit la confiance dans tout le reste |
| Dépôt public sans secret ni donnée réelle | N'importe qui peut lire le dépôt |
| Données isolées par client | Une fuite des données d'un client vers un autre |
| Outils typés, pas de SQL libre | Un modèle qui écrit une requête dangereuse ou fausse |
| Ni diagnostic ni traitement | Un conseil de santé faux, qui peut faire du mal |
| Coût sous contrôle | Une facture qui explose |

## Pour vérifier

1. Pourquoi le modèle ne recopie-t-il pas lui-même les identifiants des séances ?
2. Quelle étape de la séquence coûte de l'argent ?
3. Quelle est la différence de technique entre le client A et le client B ?

<details><summary>Réponse</summary>

1. Un modèle peut se tromper en recopiant une longue chaîne, ou en inventer une. Le serveur garde la correspondance entre une référence (`r1`) et les séances. Le modèle ne manipule que des références courtes, et une référence inconnue ne donne aucune séance.
2. Les appels à Claude (étapes 5 et 9). Lire Supabase et vérifier le jeton ne coûte rien de plus.
3. Le client A pose des questions de calcul sur des données structurées : un agent choisit des outils qui calculent. Le client B pose des questions sur du texte : un RAG cherche les bons passages, puis le modèle répond en les citant.

</details>
