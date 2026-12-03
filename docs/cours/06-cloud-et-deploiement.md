# Cours 6 : cloud et déploiement

Ce cours explique comment le code de ton poste devient une API publique sur AWS, et pourquoi chaque brique est là.

## 1. Vue d'ensemble

```mermaid
flowchart LR
    Dev["Ton poste<br/>code Python"] -- "docker build" --> Img["Image Docker"]
    Img -- "docker push" --> ECR[("ECR<br/>entrepôt d'images")]
    TF["Terraform<br/>infra/*.tf"] -- "terraform apply" --> L["Lambda<br/>ai-engine-api"]
    ECR -- "image v0.3.0" --> L
    L --> URL["Function URL<br/>HTTPS publique"]
    App["App mobile"] --> URL
    L --> CW["CloudWatch<br/>journaux 7 jours"]
    L --> Anth["API Claude"]
    L --> Supa["Supabase"]
    B["AWS Budgets"] -. "e-mail si la facture grimpe" .-> Toi["Toi"]
```

## 2. Docker : emballer le programme

Une **image Docker** contient le programme et tout ce qu'il lui faut : Python 3.12, les bibliothèques, le code. Elle tourne pareil sur ton poste et sur AWS.

Le `Dockerfile`, étape par étape :

1. Partir de `python:3.12-slim`, une image Python légère.
2. Installer les dépendances de **production** seulement, lues dans `pyproject.toml` (une seule source pour les versions). Pas les outils de test.
3. Copier le dossier `app/`. Ni `eval/`, ni `tests/` : l'image ne contient que ce qui sert en production.
4. Ajouter l'**AWS Lambda Web Adapter** (voir plus bas).
5. Créer un utilisateur sans droits (`appuser`) : le programme ne tourne pas en administrateur (*root*). Si quelqu'un trouvait une faille, il aurait moins de pouvoir.
6. Lancer `uvicorn`, le serveur web qui fait tourner l'application FastAPI.

## 3. Lambda : payer à l'appel

**AWS Lambda** lance ton programme seulement quand une requête arrive, et facture à la durée d'exécution. Sans requête, presque rien à payer. C'est adapté à un budget sous 20 € par mois et à un trafic faible.

Le **Lambda Web Adapter** fait le pont : Lambda reçoit des « événements », FastAPI attend des requêtes HTTP. L'adaptateur traduit l'un en l'autre. Il vérifie aussi que l'application est prête en appelant `/health`.

Réglages (`infra/lambda.tf`) :

| Réglage | Valeur | Pourquoi |
| --- | --- | --- |
| Mémoire | 512 Mo | Le `/health` mesuré utilisait 76 Mo |
| Délai maximal | 60 s | Une question = plusieurs appels au modèle |
| Concurrence réservée | aucune | Le compte est limité à 10 exécutions simultanées, et AWS exige d'en laisser 10 non réservées |
| Function URL | publique, sans authentification AWS | C'est la route qui vérifie le jeton Supabase (cours 5) |

**Le démarrage à froid.** Si la fonction n'a pas servi depuis un moment, AWS doit la préparer : mesuré à 2 703 ms pour `/health`. Les appels suivants, « à chaud », ont pris 2 à 3 ms de traitement.

**Le rôle d'exécution.** La Lambda reçoit un rôle IAM qui ne permet qu'une chose : écrire ses journaux. C'est le **principe du moindre privilège** : chaque pièce n'a que les droits dont elle a besoin.

## 4. Terraform : l'infrastructure écrite dans des fichiers

Au lieu de cliquer dans la console AWS, on décrit les ressources dans `infra/*.tf`. Terraform compare ce qui est décrit à ce qui existe, puis crée, modifie ou supprime ce qu'il faut.

```mermaid
flowchart LR
    F["Fichiers .tf<br/>(ce qu'on veut)"] --> P["terraform plan<br/>(ce qui va changer)"]
    E[("État Terraform<br/>(ce qui existe)")] --> P
    P --> A["terraform apply<br/>(on applique)"]
    A --> E
```

| Fichier | Ressource |
| --- | --- |
| `ecr.tf` | L'entrepôt d'images |
| `lambda.tf` | La fonction, son rôle, ses journaux, son URL |
| `budget.tf` | L'alerte de budget : e-mail à 80 % du budget réel et à 100 % du budget prévu |
| `oidc.tf` | La connexion de GitHub Actions à AWS sans mot de passe |
| `state.tf` | Où est gardé l'état : un bucket S3 versionné et chiffré |
| `variables.tf` | Les paramètres ; les valeurs secrètes sont dans `terraform.tfvars`, ignoré par git |

**Pourquoi c'est mieux que des clics ?** On peut relire, comparer (`plan`), rejouer et versionner l'infrastructure comme du code. Règle du projet : `terraform apply` seulement après un « go apply » explicite du mainteneur, car il change des ressources réelles.

## 5. OIDC : entrer sur AWS sans mot de passe stocké

Le problème : GitHub Actions doit pouvoir pousser une image sur AWS. La mauvaise solution : stocker une clé AWS permanente dans GitHub. Si elle fuit, elle marche pour toujours.

La solution **OIDC** :

```mermaid
sequenceDiagram
    participant GH as GitHub Actions
    participant AWS as AWS (STS)
    GH->>GH: GitHub signe un jeton : « dépôt ova-app/ai-engine, branche main »
    GH->>AWS: Je présente ce jeton et je demande le rôle de déploiement
    AWS->>AWS: Signature valide ? Bon dépôt ? Bonne branche ?
    AWS-->>GH: Identifiants temporaires (environ une heure)
    GH->>AWS: Pousser l'image dans ECR
```

Le rôle ne marche que pour ce dépôt et la branche `main`, et ne permet que de pousser une image et de mettre à jour le code de la fonction. Aucun secret AWS n'est stocké dans GitHub.

## 6. L'intégration continue

`.github/workflows/tests.yml` tourne à chaque pull request et à chaque push sur `main` :

1. démarre une base Postgres avec pgvector, pour les tests de recherche ;
2. installe les dépendances ;
3. `ruff check` (erreurs de code) et `ruff format --check` (mise en forme) ;
4. `pytest`.

Le contrôle `tests` est **obligatoire** : une PR ne peut pas être fusionnée s'il échoue. Les tests n'appellent aucun service payant : le LLM est remplacé par un faux, qui renvoie des réponses écrites à l'avance. Les mesures payantes se lancent à la main.

## 7. Le chemin d'une modification

```mermaid
flowchart LR
    B["Branche"] --> C["Commit<br/>(hooks pre-commit)"]
    C --> PR["Pull request"]
    PR --> CI["CI : ruff + pytest"]
    CI --> R["Relecture et fusion<br/>par le mainteneur"]
    R --> M["main"]
    M --> D["Image, push ECR,<br/>terraform apply"]
```

Une tâche = une branche = une PR. Jamais de push direct sur `main`.

## Pour vérifier

1. Pourquoi l'image ne contient-elle pas `eval/` ni `tests/` ?
2. Pourquoi la Function URL est-elle publique, et est-ce un problème ?
3. Quelle est la différence entre `terraform plan` et `terraform apply` ?
4. Pourquoi OIDC plutôt qu'une clé AWS dans les secrets GitHub ?

<details><summary>Réponse</summary>

1. Ils ne servent pas en production. Une image plus petite démarre plus vite, et moins de code embarqué veut dire moins de surface d'attaque.
2. L'app mobile doit pouvoir l'appeler. Ce n'est pas un problème tant que la route vérifie le jeton, la liste blanche et le plafond de coût avant tout appel payant. `/health` est public, mais ne coûte presque rien.
3. `plan` montre ce qui changerait, sans rien toucher. `apply` fait les changements sur AWS.
4. Les identifiants OIDC sont temporaires et limités à un dépôt, une branche et deux actions. Une clé stockée est permanente : si elle fuit, elle reste utilisable.

</details>
