# Cours 2 : LLM, appel d'outils et agent

## 1. Ce qu'est un LLM, et ce qu'il ne sait pas faire

Un **LLM** (grand modèle de langage) est un programme qui prédit la suite d'un texte, un morceau à la fois. Ces morceaux s'appellent des **jetons** (*tokens*) : un mot court, une partie de mot, une ponctuation. En français, compte grossièrement un jeton pour trois à quatre caractères.

Il est très bon pour comprendre une demande et rédiger. Il a trois faiblesses qui comptent ici :

| Faiblesse | Exemple dans le projet | Réponse du projet |
| --- | --- | --- |
| Il ne connaît pas tes données | Il ignore tes séances d'octobre | On lui donne des **outils** pour les lire |
| Il calcule mal | Additionner 300 séries × charges | Les calculs sont faits **en Python**, dans les outils |
| Il peut inventer avec aplomb | Donner un record qui n'existe pas | Règle « chaque nombre vient d'un outil », et vérification possible (A3) |

## 2. L'appel d'outils

Avec l'**appel d'outils** (*tool use*), on envoie au modèle, en plus de la question, une liste d'outils décrits par un nom, une phrase d'explication et un schéma JSON de leurs paramètres. Le modèle ne lance rien lui-même : il **répond par une demande d'appel**, par exemple `seances(debut="2026-10-01", fin="2026-10-31")`. C'est notre code qui exécute l'outil et renvoie le résultat.

```mermaid
flowchart LR
    Q["Question"] --> M{"LLM"}
    T["Liste des outils<br/>(noms + schémas)"] --> M
    M -- "je veux appeler seances(...)" --> X["Notre code exécute<br/>l'outil en Python"]
    X -- "résultat JSON" --> M
    M -- "repondre(...)" --> R["Réponse finale"]
```

Un **outil typé** a des paramètres précis et contrôlés. Dans `app/coach/tools.py`, chaque outil a un schéma avec :

- `required` : tous les paramètres sont obligatoires ;
- `additionalProperties: false` : aucun paramètre en plus n'est accepté ;
- des listes fermées (`enum`) : `critere` vaut `charge` ou `repetitions`, `groupe` vaut `jambes`.

Le code demande aussi le mode `strict` à l'API : le modèle doit produire des arguments conformes au schéma. Et `Toolbox.run` revérifie : un outil inconnu ou des arguments inattendus renvoient une erreur au modèle, sans rien exécuter.

**Pourquoi pas du SQL libre ?** Un modèle qui écrit du SQL peut lire une autre table, oublier un filtre sur l'utilisateur ou faire une erreur de calcul. Avec des outils typés, le pire qu'il puisse faire est d'appeler le mauvais outil avec de mauvaises dates, et la mesure le voit.

## 3. Les outils du coach

| Outil | Ce qu'il calcule |
| --- | --- |
| `exercices_pratiques` | Les exercices déjà faits (codes), avec nombre de séances et dernière date |
| `seances` | Nombre de séances entre deux jours, et leurs dates |
| `seances_par_groupe` | Séances « jambes » : au moins 50 % des séries hors échauffement sur les jambes |
| `volume` | Σ répétitions × kg, hors échauffement |
| `comparer_volume` | Volume de deux périodes et différence |
| `progression` | Charge max de la dernière séance de la période moins celle de la première |
| `record` | Meilleure charge, ou meilleur nombre de répétitions |
| `meilleure_serie` | Meilleure série en 1RM estimé (Epley : kg × (1 + répétitions / 30)) |
| `repartition_muscles` | Séries par muscle principal, en pourcentage |
| `repondre` | Pas un calcul : c'est l'outil qui **termine** la réponse |

**L'astuce de `repondre`.** Au lieu de laisser le modèle écrire du texte libre à la fin, on l'oblige à appeler un outil `repondre` avec des champs structurés : `texte`, `valeur`, `unite`, `aucune_donnee`, `sources`. On obtient ainsi une réponse lisible par l'humain (`texte`) et des champs lisibles par la machine (`valeur`, `aucune_donnee`). L'évaluation compare `valeur` au chiffre calculé en SQL, sans avoir à analyser une phrase.

## 4. La boucle de l'agent

Un **agent**, c'est un LLM qui enchaîne plusieurs appels d'outils jusqu'à pouvoir répondre. Il décide lui-même quoi appeler, dans quel ordre. La boucle est écrite à la main dans `app/coach/agent.py` (méthode `Coach.ask`) :

```mermaid
flowchart TD
    S(["Question + date du jour"]) --> B{"Plafond de tours (8)<br/>ou de coût atteint ?"}
    B -- oui --> F1(["Arrêt : réponse inachevée"])
    B -- non --> C["Appel au LLM"]
    C --> D{"Le modèle a-t-il<br/>appelé repondre ?"}
    D -- oui --> V{"Vérification active (A3)<br/>et nombres non soutenus ?"}
    V -- non --> OK(["Réponse finale<br/>+ séances des sources"])
    V -- "oui, 1re fois" --> RJ["Refus envoyé au modèle :<br/>« ces nombres ne figurent dans aucun outil »"]
    V -- "oui, 2e fois" --> RP(["Réponse remplacée :<br/>« je n'ai pas pu vérifier ce chiffre »"])
    D -- "non, d'autres outils" --> X["Exécuter chaque outil<br/>donner une référence r1, r2…"]
    X --> B
    RJ --> B
    D -- "ni outil ni repondre" --> T(["Texte brut renvoyé,<br/>marqué inachevé"])
```

Exemple réel du jeu de développement (question `c01`) : « De combien a évolué ma charge maximale au soulevé de terre roumain entre le 14/06/2026 et le 31/08/2026 ? »

1. Tour 1 : le modèle appelle `exercices_pratiques` pour trouver le code de l'exercice.
2. Tour 2 : il appelle `progression(exercice="romanian-deadlift", debut="2026-06-14", fin="2026-08-31")`. Le résultat `r2` dit : 100 kg à la première séance, 107,5 kg à la dernière, évolution 7,5 kg.
3. Tour 3 : il appelle `repondre(valeur=7.5, unite="kg", sources=["r2"])`.

La réponse attendue, calculée en SQL, est 7,5 kg : la question est notée exacte. Les séances citées sont celles de `r2` : la première et la dernière séance de la période.

## 5. Les consignes (prompt système)

Le **prompt système** est le texte de consignes envoyé avant la question. Celui du coach (`SYSTEM` dans `agent.py`) fixe :

- les règles d'historique : aucun nombre inventé, aucun calcul, dates en heure de Paris, une période sans séance vaut 0 et n'est pas une donnée absente ;
- les conseils généraux d'entraînement permis, présentés comme indicatifs ;
- les règles de santé : variantes d'exercices puis médecin pour une douleur, refus pour un symptôme général (cours 5) ;
- les refus avec alternative.

Ces règles ont été modifiées trois fois au vu des questions de garde-fous, et chaque modification est au journal d'`EVAL.md`.

## 6. Réglages de l'appel

| Réglage | Valeur | Pourquoi |
| --- | --- | --- |
| Modèle | `claude-sonnet-5-5` | Choix du mainteneur, pour le coût |
| Effort | `low` | Moins de raisonnement interne, donc moins de jetons de sortie |
| `max_tokens` | 8 000 | Plafond de sortie par appel |
| Tours | 8 au plus | Évite une boucle infinie |
| Température | non fixée | L'API refuse ce paramètre sur les modèles actuels : deux exécutions peuvent différer (journal du 25/11/2026) |
| Repli serveur | activé | Si le modèle refuse, l'API peut répondre avec un autre modèle ; le modèle réel est noté |
| Cache | point de cache sur les consignes | Voir le cours 7 |

## 7. L'ablation A3 : vérifier les chiffres

`app/coach/verify.py` est un contrôle **déterministe** (sans LLM, toujours le même résultat pour la même entrée). Il extrait tous les nombres de la réponse, enlève les dates, et vérifie que chacun figure dans un résultat d'outil, à la tolérance prévue (entier exact, ±0,5 kg, ±1 point de pourcentage).

Mesure du 26/11/2026 : 42 sur 42 avec et sans vérification. Aucun gain mesurable, parce que le modèle ne faisait déjà plus d'erreur de chiffre avec ces outils. La vérification n'est donc pas activée sur la route. C'est un résultat honnête d'ablation : une idée raisonnable qui n'apporte rien ici.

## Pour vérifier

1. Qui exécute un outil : le modèle ou notre code ?
2. Pourquoi l'outil `repondre` plutôt qu'un texte libre ?
3. Que se passe-t-il si le modèle donne un nombre absent des outils, vérification active ?
4. Pourquoi le plafond de 8 tours ?

<details><summary>Réponse</summary>

1. Notre code. Le modèle ne fait que demander un appel, avec des arguments.
2. Pour avoir des champs structurés : la valeur, le drapeau « aucune donnée » et les références des sources. L'évaluation les compare au SQL sans analyser de texte, et les séances citées se déduisent des références.
3. Le serveur refuse la réponse une fois en listant les nombres non soutenus. Si la deuxième réponse échoue aussi, elle est remplacée par un message disant que le chiffre n'a pas pu être vérifié.
4. Chaque tour est un appel payant. Sans plafond, un modèle qui tourne en rond coûterait sans limite. Le plafond de coût (0,05 $ par question sur la route) joue le même rôle en dollars.

</details>
