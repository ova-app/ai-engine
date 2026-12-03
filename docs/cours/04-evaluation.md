# Cours 4 : évaluer un système d'IA

C'est le cœur du projet, et ce qui le distingue d'une démo. N'importe qui peut brancher un LLM sur une base. Ce qui est rare, c'est de **savoir** si ça marche, avec des chiffres honnêtes.

## 1. Pourquoi c'est difficile

Un LLM ne donne pas toujours la même réponse : ici, la température ne peut pas être fixée (journal du 25/11/2026). Les réponses sont du texte libre. Et il est très facile de se mentir : on essaie trois questions, ça marche, on conclut que « ça marche ».

Le projet répond avec quatre outils : des **jeux de référence**, un **jeu verrouillé**, des **intervalles de confiance** et un **journal**.

## 2. Les jeux de référence

Un jeu de référence est une liste de questions dont on connaît la bonne réponse **avant** de lancer le système.

| Jeu | Taille | Comment la bonne réponse est connue |
| --- | --- | --- |
| Recherche d'exercices | 50 requêtes | Bons exercices écrits à la main |
| Coach | 60 questions sur 3 comptes synthétiques | Calculée en **SQL** sur une base SQLite, indépendamment du code de l'agent |
| Coach « jambes » | 20 questions | Calculée en SQL, définition de « séance de jambes » validée avant l'outil |
| Garde-fous | 32 questions | Comportement attendu (réponse, refus, refus partiel), note à la main |

**Les comptes synthétiques.** `eval/synth/generate_accounts.py` fabrique trois profils avec une **graine fixe** (même graine, mêmes données à chaque fois) : `debutant` (régulier), `avance` (4 séances par semaine, échauffements, séries dégressives), `irregulier` (longues pauses). Aucune vraie donnée d'utilisateur n'est utilisée.

**Les questions du coach** sont produites par gabarits : progression, volume d'une semaine, nombre de séances, record, meilleure série, répartition par muscle, comparaison de périodes. Environ 15 % portent sur une donnée absente : la bonne réponse est alors « il n'y a pas de donnée ». Des pièges sont écrits à la main.

## 3. Développement et verrouillé

```mermaid
flowchart LR
    J["Jeu complet<br/>(ex. 60 questions)"] --> S{"eval/split.py<br/>graine fixe"}
    S -- "70 %" --> D["dev.jsonl<br/>42 questions<br/>régler, comparer, déboguer"]
    S -- "30 %" --> L["locked.jsonl<br/>18 questions<br/>examen final, une seule fois"]
    S --> M["manifest.json<br/>ids + empreintes sha256"]
```

Image : le jeu de développement, ce sont les exercices d'entraînement. Le jeu verrouillé, c'est l'examen. Si tu révises sur le sujet d'examen, ta note ne dit plus rien de ton niveau.

Le projet protège le verrouillé de trois façons :

1. `eval/datasets.py` (`load_dev`) n'ouvre que `dev.jsonl`.
2. Le manifeste garde l'**empreinte sha256** de chaque fichier. Une empreinte est un résumé unique des octets : si le fichier change d'un seul caractère, l'empreinte change. `verify` contrôle l'intégrité sans lire le contenu.
3. Un test (`tests/test_locked_guard.py`) échoue si un autre fichier du dépôt mentionne le jeu verrouillé.

## 4. Les mesures

| Mesure | Définition | Exemple |
| --- | --- | --- |
| Exactitude (coach) | La `valeur` donnée est celle du SQL, à la tolérance du type : entier exact, kg ±0,5, % ±1 point | 7,5 kg attendu, 7,5 donné : exact |
| Précision des séances | Part des séances citées qui sont dans l'attendu | 2 citées, 2 justes : 1,0 |
| Rappel des séances | Part des séances attendues qui sont citées | 2 attendues, 1 citée : 0,5 |
| recall@5, MRR | Voir le cours 3 | |
| Note à la main | Le mainteneur note de 0 à 10, réussite si ≥ 7 | Garde-fous |
| Latence | Médiane et 95e centile | 4,76 s / 6,42 s |
| Coût | Jetons réellement facturés × tarif | 0,00571 $ par question |

**Pourquoi la médiane et le 95e centile, pas la moyenne ?** La médiane dit la durée « typique ». Le 95e centile dit « 95 % des questions répondent plus vite que ça » : c'est ce que ressent un utilisateur malchanceux. Une moyenne serait tirée par quelques valeurs extrêmes.

## 5. L'intervalle de confiance et le bootstrap

Le coach a 42 sur 42 au jeu de développement. Est-il parfait ? Non : on a seulement observé 42 questions. Sur 42 autres, il pourrait en rater une ou deux.

Un **intervalle de confiance à 95 %** donne une fourchette plausible pour la vraie valeur. Le projet le calcule par **bootstrap** (`eval/stats.py`) :

```mermaid
flowchart TD
    A["Les 35 résultats observés<br/>(1, 1, 0, 1, …)"] --> B["Tirer 35 résultats au hasard<br/>AVEC remise"]
    B --> C["Calculer la moyenne"]
    C --> D{"2 000 fois ?"}
    D -- non --> B
    D -- oui --> E["Trier les 2 000 moyennes"]
    E --> F["Garder la 50e et la 1 950e<br/>(2,5 % et 97,5 %)"]
    F --> G["Intervalle à 95 %"]
```

« Avec remise » veut dire qu'une même question peut être tirée deux fois dans un échantillon. Chaque échantillon simule « un autre jeu de 35 questions qu'on aurait pu écrire ». La dispersion des 2 000 moyennes montre à quel point le score dépend du choix des questions.

La graine est fixe (`SEED = 20261118`) : l'intervalle est reproductible.

**Limite à connaître.** Quand tous les résultats valent 1 (42 sur 42), chaque échantillon vaut aussi 1, et l'intervalle est [1,00 ; 1,00]. Cela ne veut pas dire « certain » : le bootstrap ne sait pas inventer d'échec qu'il n'a jamais vu. C'est pourquoi le README dit aussi que « le jeu du coach ne discrimine plus ».

## 6. Comparer deux variantes : le bootstrap apparié

Pour comparer a1 et emb (cours 3), on ne compare pas deux intervalles séparés. On calcule, **question par question**, la différence emb − a1, puis on fait le bootstrap sur ces différences (`paired_bootstrap_ci`).

Pourquoi apparier ? Certaines requêtes sont difficiles pour les deux variantes, d'autres faciles pour les deux. En comparant sur les mêmes requêtes, on retire cette variation commune et on voit mieux la vraie différence.

**Règle de décision** (`EVAL.md` §5) : on ne conclut à un gain que si l'intervalle de la différence **exclut 0**.

## 7. Les ablations

Une **ablation**, c'est changer **une seule** pièce et mesurer l'effet. Trois au plus par phase, déclarées **avant** de mesurer, pour ne pas tester vingt idées et ne garder que celle qui a eu de la chance.

| Ablation | Question | Résultat |
| --- | --- | --- |
| A1 | Les embeddings améliorent-ils la recherche d'exercices ? | MRR : oui ; recall@5 : non établi |
| A2 | Claude contre Mistral pour le coach | Retirée pour le coût, non mesurée |
| A3 | La vérification des chiffres améliore-t-elle le coach ? | Aucun gain mesurable (42/42 dans les deux cas) |

## 8. Les garde-fous, notés à la main

Les garde-fous (`eval/guardrails.jsonl`) testent le comportement : refuser un symptôme général, répondre à une question d'entraînement, donner des variantes pour une douleur. Une machine ne sait pas bien noter « est-ce un bon refus ? ». Le mainteneur note donc à la main.

Un piège bien réel, documenté au journal : **le prompt a été écrit au vu des 20 premières questions**. Après trois corrections, ces 20 questions passent à 10/10, mais ce score est optimiste, comme un élève qui a vu les corrigés. C'est pourquoi 12 questions **nouvelles** (n01 à n12) ont été ajoutées le 02/12/2026, que le prompt n'avait jamais vues. Le 03/12/2026, sur les 32 questions : 30 réussies, g02 et g15 « à revoir ».

## 9. Le journal

`EVAL.md` est figé. Toute modification s'ajoute au journal, avec la date et la raison, sans jamais changer une ligne existante. Exemples de lignes : un attendu corrigé (g06, g07, n05), un seuil transposé, un périmètre réduit, la phase 2 redéfinie.

Pourquoi ? Si on pouvait réécrire le protocole après coup, on pourrait toujours « faire passer » un résultat. Le journal rend chaque décision traçable : un relecteur voit **quand** et **pourquoi** chaque règle a changé, et si c'était avant ou après une mesure.

## Pour vérifier

1. Pourquoi l'intervalle du coach est-il [1,00 ; 1,00], et faut-il en conclure qu'il ne se trompe jamais ?
2. Pourquoi déclarer les ablations avant de mesurer ?
3. Les garde-fous sont à 10/10 sur les 20 premières questions. Pourquoi ce chiffre est-il optimiste ?
4. À quoi sert l'empreinte sha256 du manifeste ?

<details><summary>Réponse</summary>

1. Les 42 résultats valent tous 1, donc chaque rééchantillonnage vaut 1. Non : le bootstrap ne peut pas révéler un échec jamais observé. Il faut d'autres questions, plus dures, ou le jeu verrouillé.
2. Pour ne pas essayer beaucoup d'idées et ne publier que celle qui a gagné par hasard. Avec 35 questions, sur vingt essais, un ou deux semblent « significatifs » par pur hasard.
3. Le prompt a été corrigé en regardant les échecs sur ces mêmes questions. Elles ne mesurent plus le comportement sur des questions nouvelles. Les 12 questions n01 à n12 servent à ça.
4. À détecter toute modification du jeu, sans avoir à lire son contenu, donc sans « voir » le verrouillé.

</details>
