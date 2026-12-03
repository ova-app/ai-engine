# Cours 3 : recherche et embeddings

La recherche d'exercices (`app/exercises/`) retrouve un exercice à partir d'une requête comme « tirage horizontal poulie » ou « exercice pour les pecs sans matériel ». C'est le premier pas vers un RAG : avant de répondre avec des documents, il faut savoir **retrouver les bons**.

Elle est mesurée hors ligne sur 35 requêtes de développement. Elle n'est pas encore exposée par une route de l'API.

## 1. Deux façons de chercher

```mermaid
flowchart LR
    Q["« exercice pour les pecs »"] --> K["Recherche par mots<br/>(plein texte, trigrammes)"]
    Q --> V["Recherche par sens<br/>(embeddings)"]
    K --> K1["Trouve les textes<br/>qui contiennent « pecs »"]
    V --> V1["Trouve aussi<br/>« développé couché »,<br/>sans le mot « pecs »"]
```

| | Par mots | Par sens |
| --- | --- | --- |
| Principe | Compter les mots en commun | Comparer des vecteurs qui résument le sens |
| Fort pour | Noms exacts, codes, fautes de frappe (trigrammes) | Synonymes, descriptions, paraphrases |
| Faible pour | « pecs » ne trouve pas « grand pectoral » sans aide | Un code exact ou un nom rare |
| Coût | Nul (Postgres) | Un appel d'API par requête (embedding) |

## 2. La recherche par mots dans Postgres

Fichier : `app/exercises/search.py`, fonction `search`.

**Étape 1, normaliser.** `fold` (dans `text.py`) met en minuscules, retire les accents et la ponctuation : « Développé Couché » devient `developpe couche`. Ainsi, une requête sans accents trouve quand même.

**Étape 2, deux scores additionnés.**

- **Trigrammes** (extension `pg_trgm`). Un trigramme est un groupe de 3 lettres : `squat` donne `squ`, `qua`, `uat` (plus des groupes de bord). Deux mots qui partagent beaucoup de trigrammes se ressemblent, même avec une faute : « sqaut » reste proche de « squat ». Ce score compare la requête aux **noms** des exercices.
- **Plein texte** (`tsvector`, `ts_rank_cd`). Postgres découpe le texte en mots, les ramène à leur racine en français (« pectoraux » et « pectoral » ont la même racine), et retire les mots vides (« le », « pour »). Chaque champ a un **poids** : le nom compte plus (A) que les muscles et le matériel (B), qui comptent plus que la description (C). Les mots de la requête sont reliés par OU.

**Étape 3, les libellés.** `MUSCLE_LABELS` relie les codes techniques aux mots des utilisateurs : `grand_pectoral` → « pectoraux pectoral pecs poitrine ». Ces libellés ont été écrits une fois, avant toute mesure, et ne sont pas ajustés aux résultats. Sinon on réglerait la recherche sur le jeu de test.

**Étape 4, les filtres.** Le muscle principal et le matériel sont des conditions **strictes** (`WHERE`) : un exercice qui ne correspond pas est exclu, quel que soit son score.

## 3. Les embeddings

Un **embedding** est une liste de nombres (un vecteur) qui représente le sens d'un texte. Ici, `mistral-embed` donne 1 024 nombres par texte.

Image : chaque texte devient un point dans un espace à 1 024 dimensions. Les textes de sens proche sont des points proches.

```mermaid
flowchart LR
    T1["« développé couché barre »"] --> E["mistral-embed"]
    T2["« exercice pour la poitrine »"] --> E
    T3["« curl biceps »"] --> E
    E --> P1["[0,12 ; -0,03 ; … ] (1 024 nombres)"]
    E --> P2["[0,11 ; -0,02 ; … ]"]
    E --> P3["[-0,40 ; 0,25 ; … ]"]
    P1 -. "proches" .- P2
    P1 -. "loin" .- P3
```

**Proche, comment ?** On mesure l'angle entre deux vecteurs : c'est la **distance cosinus**. Deux vecteurs qui pointent dans la même direction ont une distance proche de 0. Dans Postgres avec **pgvector**, l'opérateur `<=>` calcule cette distance :

```sql
ORDER BY e.embedding <=> %(vec)s::vector
```

**Le déroulé :**

1. À l'ingestion (`ingest.py --embed`), on calcule une fois l'embedding de chaque exercice (nom, muscles, matériel, description) et on le stocke dans la colonne `embedding vector(1024)`. Pour 276 exercices : 46 922 jetons d'embedding.
2. À chaque requête, on calcule l'embedding de la requête (290 jetons pour les 35 requêtes), puis on trie les exercices par distance.

## 4. Mesurer une recherche : recall@5 et MRR

Pour chaque requête du jeu, on connaît le ou les bons exercices.

**recall@5** : la requête compte 1 si un bon exercice est dans les 5 premiers résultats, 0 sinon. On fait la moyenne.

**MRR** (*mean reciprocal rank*) : pour chaque requête, 1 / rang du premier bon résultat. Premier : 1. Deuxième : 0,5. Troisième : 0,33. Absent des 10 premiers : 0. On fait la moyenne.

Exemple fictif sur 3 requêtes (les rangs sont inventés pour l'exercice) :

| Requête | Rang du bon exercice | recall@5 | 1 / rang |
| --- | --- | --- | --- |
| « hip thrust barre » | 1 | 1 | 1 |
| « exercice pour les pecs » | 3 | 1 | 0,33 |
| « gainage dynamique » | 7 | 0 | 0,14 |
| **Moyenne** | | **0,67** | **0,49** |

Le recall@5 dit « est-ce qu'on trouve ». Le MRR dit « est-ce qu'on trouve **tôt** ». Pour un RAG, le recall compte le plus : si le bon passage n'est pas dans ceux donnés au modèle, la réponse ne peut pas être bonne.

## 5. Le résultat de l'ablation A1

Mêmes 35 requêtes, deux variantes (26/11/2026) :

| Variante | recall@5 | MRR | Latence médiane |
| --- | --- | --- | --- |
| Mots seuls (a1) | 0,857 [0,743 ; 0,971] | 0,749 [0,629 ; 0,864] | 13,6 ms |
| Embeddings + filtres (emb) | 0,943 [0,857 ; 1,0] | 0,880 [0,785 ; 0,962] | 191,7 ms |
| **Écart apparié (emb − a1)** | +0,086 [0,0 ; +0,200] | **+0,131 [+0,050 ; +0,226]** | |

Comment le lire (le cours 4 explique les crochets) :

- Le gain de **MRR est établi** : tout l'intervalle de l'écart est au-dessus de 0.
- Le gain de **recall@5 n'est pas établi** : la borne basse touche 0. On ne peut pas exclure que les deux variantes trouvent aussi souvent.
- Les embeddings coûtent du temps : environ 180 ms de plus, surtout l'appel à l'API d'embedding.

C'est le genre de conclusion nuancée qu'on attend d'un ingénieur : « meilleur classement, gain de couverture non démontré sur 35 requêtes ».

## 6. Vers la recherche hybride

La phase 2 combinera les deux familles au lieu de choisir. On lance les deux recherches, puis on **fusionne les classements** avec la RRF (*Reciprocal Rank Fusion*). Le cours 8 l'explique.

## Pour vérifier

1. Pourquoi les libellés de muscles ne sont-ils pas ajustés après la mesure ?
2. Un système a un recall@5 de 1,0 et un MRR de 0,25. Que se passe-t-il ?
3. Pourquoi ne peut-on pas dire que les embeddings améliorent le recall@5 ?

<details><summary>Réponse</summary>

1. Les ajuster d'après les résultats reviendrait à régler la recherche sur les questions du test. La mesure deviendrait optimiste et ne prédirait plus le comportement sur des requêtes nouvelles.
2. Le bon résultat est toujours dans les 5 premiers, mais en moyenne vers le 4e rang : on trouve, mais tard.
3. L'intervalle de confiance de l'écart apparié va de 0,0 à +0,200. Il contient 0 : la différence observée peut venir du hasard du choix des 35 requêtes.

</details>
