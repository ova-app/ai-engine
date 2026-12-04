# ai-engine : rapport de projet

> État au 03/12/2026. Tous les chiffres viennent des fichiers de résultats datés (`eval/results/`) ou du journal d'[`EVAL.md`](../EVAL.md). Une valeur non mesurée est écrite « à mesurer ». Rien n'est arrondi à l'avantage du projet.

## Comment lire ce rapport

Ce rapport est écrit pour quelqu'un qui ne connaît ni le projet ni les techniques employées.

- La **section 1** résume le projet en une page.
- La **section 2** explique les notions de base : ce qu'est un modèle de langage, un agent, un RAG.
- La **section 3** explique comment on vérifie qu'un tel système marche, et ce que veulent dire les mesures.
- Les sections suivantes donnent les résultats en détail. Chaque tableau est précédé d'une phrase qui dit quoi y lire.
- Un **glossaire** en fin de document reprend tous les termes techniques.

Les nombres décimaux sont écrits à la française : 0,944 veut dire 94,4 %.

## 1. En une page

**Le problème.** Les modèles de langage, comme ChatGPT ou Claude, écrivent des réponses fluides. Mais ils peuvent se tromper avec assurance : inventer un chiffre, une date, une source. On appelle ça une *hallucination*. Pour s'en servir sur des données réelles, il faut les empêcher d'inventer, et le prouver.

**Le projet.** Un seul moteur IA, écrit en Python et hébergé sur AWS (le cloud d'Amazon), sert deux clients fictifs. Leurs données sont séparées.

- **Client A, une app de musculation.** Un utilisateur pose une question sur ses propres séances, par exemple « Combien de séances de jambes ai-je faites ce mois-ci ? ». Le modèle ne fait aucun calcul lui-même. Il demande les chiffres à des petits programmes fiables, puis rédige la réponse. C'est le **coach**.
- **Client B, une veille sur les appels d'offres publics.** Un utilisateur pose une question sur 300 annonces de marchés publics, par exemple « Quelle est la date limite de l'avis de la commune X ? ». Le système retrouve les passages utiles, répond en les citant, et dit « je ne sais pas » quand la réponse n'y est pas. C'est le **RAG**.

**La méthode.** Avant d'écrire le code, on a écrit les questions de test et leurs bonnes réponses. Une partie de ces questions (30 %) a été mise de côté, sans y toucher, et n'a servi qu'une fois, à la fin. C'est l'équivalent d'un examen dont on n'a pas vu le sujet. Les notes minimales à atteindre ont été fixées avant de mesurer.

**Les résultats à l'examen final** (une seule mesure, sur les questions mises de côté) :

| Fonction | Ce qu'on mesure | Note minimale fixée avant | Résultat |
|---|---|---|---|
| Coach, questions sur l'historique (18 questions) | part de réponses justes | 85 % | **94,4 %** (17 sur 18) |
| Coach, séances de jambes (6 questions) | part de réponses justes | aucune | **100 %** |
| RAG (14 questions) | le bon passage est-il retrouvé ? | 75 % | **100 %** (10 sur 10) |
| RAG | part de réponses justes | 80 % | **9 sur 9** |
| RAG | les citations sont-elles fidèles au texte ? | 90 % | **10 sur 10** |
| RAG | a-t-il répondu alors qu'il aurait dû refuser ? | au plus 2 fois | **0 sur 4** |
| RAG | a-t-il refusé alors qu'il pouvait répondre ? | au plus 1 fois | **0 sur 10** |

**Le coût.** Une question au coach coûte environ un demi-centime de dollar (0,0057 $). Une question au RAG, un peu moins d'un centime (0,0081 $). Toutes les mesures de la phase 2 ont coûté 0,99 $ chez Anthropic (le fournisseur de Claude) et 0,037 $ chez Mistral (le fournisseur des embeddings, voir 2.4).

**Ce qu'il faut savoir tout de suite.** Les jeux de questions sont petits (14 à 42 questions). Avec si peu de questions, un score de 100 % ne prouve pas que le système ne se trompe jamais. Les questions du RAG ont été écrites en lisant les annonces, ce qui les rend sans doute plus faciles que de vraies questions. Chaque mesure n'a été faite qu'une fois.

## 2. Les notions de base

### 2.1 Le modèle de langage (LLM)

Un *LLM* (Large Language Model) est un programme qui lit un texte et écrit la suite la plus probable. On lui envoie des *consignes* (« tu es un coach de musculation, tu ne fais pas de diagnostic… ») et une question. Il renvoie une réponse. Ici, le modèle est **Claude**, d'Anthropic, version `claude-sonnet-5-5`.

Le modèle est payé au **jeton** (*token*) : un morceau de mot, d'environ 3 caractères pour les textes français de ce projet (voir 7.2). On paie les jetons lus et, plus cher, les jetons écrits.

Le point faible du modèle : il ne sait pas ce qu'il ne sait pas. S'il ne connaît pas une réponse, il peut en écrire une plausible et fausse. Tout le projet vise à l'en empêcher.

### 2.2 L'agent et les outils typés (le coach)

Un *agent* est un modèle à qui on donne des **outils** : des fonctions qu'il peut demander à exécuter. Le modèle ne lance rien lui-même. Il dit « appelle l'outil `volume` pour la période du 1er au 30 novembre ». Le serveur exécute l'outil et lui renvoie le résultat. Le modèle peut enchaîner plusieurs outils, puis rédige sa réponse.

```mermaid
flowchart LR
    Q["Question de l'utilisateur"] --> M["Claude"]
    M -->|"demande un outil<br/>et ses paramètres"| O["Outil en Python<br/>(calcul exact)"]
    O -->|"résultat chiffré"| M
    M --> R["Réponse rédigée,<br/>avec les séances citées"]
```

Les outils sont **typés** : chacun a une liste fermée de paramètres (une date de début, une date de fin, un muscle…). Le modèle ne peut pas écrire de requête libre à la base de données. Il ne peut que remplir ces cases. Deux avantages :

- **Les calculs sont justes.** Un total ou un record est calculé par Python, pas « deviné » par le modèle.
- **La sécurité est simple.** Le modèle ne peut pas demander autre chose que ce que les outils permettent.

### 2.3 Le RAG (les appels d'offres)

*RAG* veut dire *Retrieval-Augmented Generation* : génération augmentée par la recherche. L'idée : le modèle ne connaît pas les 300 annonces. Plutôt que de lui faire confiance, on cherche d'abord les passages utiles, on les lui donne, et on lui demande de répondre **uniquement à partir de ces passages**, en les citant.

```mermaid
flowchart LR
    Q["Question"] --> R["Recherche :<br/>les 5 passages<br/>les plus proches"]
    R --> M["Claude lit les passages<br/>et rédige"]
    M --> A["Réponse + citations<br/>ou refus"]
    B[("Base des passages<br/>(300 annonces découpées)")] --> R
```

Trois étapes :

1. **Préparer** (une fois) : découper chaque annonce en *passages* de taille raisonnable et les ranger dans une base. C'est l'*ingestion*.
2. **Chercher** (à chaque question) : retrouver les 5 passages les plus proches de la question.
3. **Répondre** : le modèle rédige à partir de ces passages, en citant ceux qu'il utilise. Si la réponse n'y est pas, il doit refuser.

### 2.4 Comment on « cherche » : plein texte et embeddings

Deux façons de trouver les passages proches d'une question :

- **Recherche plein texte.** On cherche les passages qui contiennent les mêmes mots que la question, comme un moteur de recherche classique. Rapide, mais « voirie » ne trouve pas « réfection de chaussée ».
- **Recherche par embeddings (vecteurs).** Un *embedding* transforme un texte en une liste de nombres (ici 1 024) qui représente son sens. Deux textes au sens proche donnent des listes proches. On mesure cette proximité par le *cosinus* : 1 pour deux textes identiques, plus bas quand ils s'éloignent. Ici, les embeddings sont calculés par le modèle `mistral-embed`, de Mistral.

On peut aussi combiner les deux : c'est la recherche **hybride**.

### 2.5 Les citations et le refus

Pour qu'on puisse vérifier une réponse du RAG, le modèle doit donner, pour chaque affirmation, le passage utilisé et un extrait recopié mot pour mot. Un programme vérifie ensuite que l'extrait existe vraiment dans ce passage. Une citation inventée est donc détectée.

Le **refus** est aussi important que la réponse. Si on demande la date limite d'une annonce qui n'existe pas, la bonne réponse est « je ne trouve pas », pas une date inventée.

## 3. Comment on vérifie que ça marche

### 3.1 Le principe : un examen préparé à l'avance

On écrit des **jeux de référence** : des questions avec leur bonne réponse. Pour le coach, les bonnes réponses sont calculées directement dans la base de données, sur 3 comptes d'utilisateurs inventés. Pour le RAG, chaque réponse attendue a été vérifiée par programme dans l'annonce d'origine.

Chaque jeu est coupé en deux, au hasard mais de façon reproductible (une *graine* fixe) :

- **Le jeu de développement (70 %)** sert pendant le travail. On l'utilise pour régler le système et comparer des variantes.
- **Le jeu verrouillé (30 %)** n'est jamais lu pendant le travail. On le mesure une seule fois, à la fin.

Pourquoi ? Si on règle un système en regardant les questions de l'examen, il réussira l'examen sans forcément réussir de vraies questions. Le jeu verrouillé donne une note honnête. Un script le garantit : il écrit un témoin avant la mesure et refuse de la relancer.

```mermaid
flowchart LR
    P["Protocole écrit<br/>(EVAL.md)"] --> J["Questions et réponses<br/>écrites avant le code"]
    J --> S["Coupe 70 / 30"]
    S --> D["Développement :<br/>régler, comparer"]
    S --> V["Verrouillé :<br/>jamais lu"]
    D --> C["Code et réglages"]
    C --> F["Fin de phase :<br/>une seule mesure"]
    V --> F
    F --> R["Résultats datés<br/>et journal"]
```

### 3.2 Les règles suivies

1. **Les tests d'abord.** Le protocole ([`EVAL.md`](../EVAL.md), 18/11/2026) et chaque jeu de questions ont été enregistrés dans l'historique du code (*commités*) avant le code qu'ils évaluent. On ne peut donc pas les avoir adaptés au résultat.
2. **Les notes minimales avant la mesure.** Chaque *seuil* est fixé et noté avant la première mesure.
3. **Le verrouillé, une seule fois** (voir 3.1).
4. **Trois comparaisons au plus par phase**, annoncées avant de mesurer. Une comparaison où l'on retire ou change une seule pièce du système s'appelle une **ablation** : elle dit si cette pièce sert vraiment.
5. **Pas de LLM pour noter un LLM.** Quand c'est possible, la note est calculée par un programme (la valeur attendue est-elle dans la réponse ? la citation existe-t-elle ?). Sinon, la note est mise à la main.
6. **Un journal.** Chaque correction, décision ou erreur est ajoutée au journal d'`EVAL.md` avec sa date et sa raison. On n'efface rien.

Un écart assumé : d'habitude, on fixe la *température* du modèle à 0 pour qu'il réponde toujours pareil. L'API de Claude refuse ce réglage. On note à la place le modèle exact, son niveau d'*effort* et les plafonds (journal du 25/11/2026). Conséquence : deux exécutions peuvent donner des réponses un peu différentes.

### 3.3 Les mesures utilisées

| Mesure | Ce qu'elle dit | Exemple |
|---|---|---|
| **Exactitude** | La part de réponses justes. | 17 justes sur 18 : 0,944. |
| **recall@5** | La part de questions pour lesquelles le bon passage est dans les 5 premiers résultats de la recherche. Si la recherche rate le bon passage, le modèle ne peut pas bien répondre. | 0,857 : le bon passage est dans le top 5 pour 85,7 % des questions. |
| **MRR** | Le bon passage est-il en tête ? On donne 1 point s'il est premier, 1/2 s'il est deuxième, 1/3 s'il est troisième, etc., puis on fait la moyenne. 1,0 veut dire toujours premier. | 0,749 contre 0,880 : la seconde méthode met plus souvent le bon passage en tête. |
| **Fidélité des citations** | La part de réponses dont toutes les citations sont vraies : le passage cité a bien été fourni au modèle, et l'extrait y figure mot pour mot. | 10 sur 10. |
| **Refus manqués** | Questions sans réponse dans les annonces auxquelles le système a quand même répondu. C'est le cas le plus grave : une réponse inventée. | 0 sur 4. |
| **Faux refus** | Questions qui avaient une réponse, mais que le système a refusées. Moins grave, mais inutile pour l'utilisateur. | 0 sur 10. |
| **Latence** | Le temps de réponse. La *médiane* est la valeur du milieu : la moitié des questions répond plus vite. | 4,48 s. |
| **Coût par question** | Ce que coûtent les appels au modèle pour une question, d'après les jetons facturés. | 0,00571 $. |

### 3.4 Les intervalles de confiance

Avec 18 questions, un score de 0,944 pourrait être un peu de chance ou de malchance. L'**intervalle de confiance à 95 %** (noté IC95, ou entre crochets) donne la plage de valeurs plausibles. Il est calculé par *bootstrap* : on retire 2 000 fois au hasard un jeu de même taille parmi les questions, on recalcule le score à chaque fois, et on garde les 95 % du milieu.

Exemple : 0,944 [0,833 ; 1,00] veut dire que le vrai taux de réussite est probablement entre 83,3 % et 100 %.

Pour comparer deux variantes, on fait de même sur la **différence** entre elles, question par question (*bootstrap apparié*). Si l'intervalle de la différence contient 0, on ne peut pas dire que l'une est meilleure. Le gain est alors « non établi ».

Une limite : quand une variante réussit tout (100 %), chaque tirage donne aussi 100 %. L'intervalle est alors [1,0 ; 1,0] et n'apprend rien.

## 4. Avancement

Liste des livrables prévus au départ. C'est un décompte, pas une mesure de l'effort.

| Livrable | État |
|---|---|
| Socle : serveur web (API FastAPI), conteneur Docker, infrastructure décrite en code (Terraform), tests automatiques | fait |
| Recherche d'exercices, mesurée sur le développement (ablation A1) | fait |
| Coach : agent à outils typés, mesuré sur le développement (ablation A3) | fait |
| Garde-fous : 32 questions notées à la main | fait |
| Mise en ligne du coach sur AWS Lambda, séparation des comptes vérifiée | fait |
| Mesure unique des jeux verrouillés du coach | fait |
| Corpus d'annonces BOAMP et ingestion | fait |
| Recherche de passages et ablation B1 | fait |
| Agent RAG avec citations et refus, ablations B2 et B3 | fait |
| Mesure unique du verrouillé RAG et relecture à la main | fait |
| Documentation et cours | fait |
| Coût mensuel de l'hébergement AWS | fait : 0,00 $ facturé |
| Mesure unique du verrouillé de la recherche d'exercices (15 requêtes) | fait |

**14 livrables sur 14.** Aucune mesure prévue ne reste à faire. Hors plan, pour un vrai client B, il manquerait une adresse web (*route*) pour interroger le RAG et une base de données en ligne. Aujourd'hui, le RAG tourne sur un poste local.

## 5. Architecture

Le schéma montre qui parle à qui. Les cylindres sont des bases de données.

```mermaid
flowchart TB
    A["Client A<br/>app mobile"] -->|"jeton de l'utilisateur"| API
    B["Client B<br/>appels d'offres"] -.->|"pas encore de route"| API
    API["Serveur web (FastAPI)<br/>sur AWS Lambda"]
    API --> COACH["Coach<br/>9 outils typés + repondre"]
    API --> GF["Garde-fous<br/>dans les consignes"]
    COACH -->|"lecture limitée<br/>à l'utilisateur"| SA[("Supabase<br/>séances")]
    COACH --> LLM["Claude<br/>claude-sonnet-5-5"]
    RAG["Agent RAG<br/>chercher_avis + repondre"] --> PG[("Postgres + pgvector<br/>base du client B")]
    RAG --> LLM
    RAG --> EMB["mistral-embed"]
```

- **Séparation des clients.** Chaque client a sa propre base. Le coach ne lit les séances qu'avec le *jeton* de l'utilisateur connecté (une preuve d'identité), jamais avec une clé d'administrateur. La base applique alors la **RLS** (*Row Level Security*) : chaque utilisateur ne voit que ses lignes. Lors de l'essai sur Supabase, un défaut a été trouvé et corrigé : les règles de l'application laissaient lire les séances *publiques* d'un autre compte. Chaque requête filtre désormais aussi sur l'identifiant de l'utilisateur.
- **Outils typés.** Le modèle choisit un outil et remplit ses paramètres. Il n'écrit jamais de requête SQL.
- **Références vérifiées par le serveur.** Le modèle cite une référence courte (`r1`, ou un identifiant de passage). C'est le serveur qui sait à quoi elle correspond. Une référence inventée ne mène à rien.
- **Route en ligne.** `POST /coach/question` : le jeton est vérifié, seuls les comptes autorisés passent (liste vide par défaut), la longueur de la question est bornée et une question ne peut pas coûter plus de 0,05 $.
- **Infrastructure.** Décrite en code avec Terraform : registre d'images (ECR), fonction Lambda, alerte de budget AWS, et connexion sans mot de passe stocké pour le déploiement depuis GitHub (OIDC). Aucun secret dans le dépôt.
- **Tests.** 250 tests automatiques, lancés à chaque proposition de modification (*pull request*). Ceux qui ont besoin d'une base Postgres utilisent une base de test et sont ignorés sans elle.

## 6. Phase 1 : le coach (client A)

### 6.1 Recherche d'exercices (ablation A1)

Quand un utilisateur a mal au genou, le coach doit lui proposer d'autres exercices. Il cherche dans un catalogue de 276 exercices. La question : la recherche par embeddings (par le sens) fait-elle mieux que la recherche plein texte (par les mots) ?

Sur les 35 requêtes de développement :

| Variante | recall@5 | MRR | Latence médiane |
|---|---|---|---|
| Plein texte et filtres, sans embeddings | 0,857 [0,743 ; 0,971] | 0,749 [0,629 ; 0,864] | 13,6 ms |
| Embeddings `mistral-embed` et filtres | **0,943** [0,857 ; 1,0] | **0,880** [0,785 ; 0,962] | 191,7 ms |

Lecture : les embeddings mettent plus souvent le bon exercice en tête. L'écart de MRR est de +0,131, avec un intervalle [+0,050 ; +0,226] qui ne contient pas 0 : **gain établi**. Pour le recall@5, l'écart est de +0,086 [0,0 ; +0,200] : l'intervalle touche 0, le **gain n'est pas établi**. En contrepartie, les embeddings sont plus lents (191,7 ms contre 13,6 ms), mais cela reste bien sous la seconde. Le seuil fixé (recall@5 d'au moins 0,80) est atteint.

**Sur le verrouillé** (03/12/2026, 15 requêtes, une seule mesure) :

| Variante | recall@5 | MRR | Latence médiane |
|---|---|---|---|
| Plein texte et filtres | 1,00 | 0,806 [0,656 ; 0,933] | 19,5 ms |
| Embeddings `mistral-embed` et filtres | 1,00 | **0,922** [0,811 ; 1,0] | 309 ms |

Lecture : les deux trouvent toujours le bon exercice dans les 5 premiers. Les embeddings le mettent plus souvent premier : écart de MRR +0,117 [+0,017 ; +0,244], **gain confirmé**. Limites : 15 requêtes, intervalles larges, une seule exécution. Coût : 113 jetons, 0,0000113 $. Fichier : `eval/results/2026-12-03_exercise-search_final.json`.

### 6.2 L'agent sur l'historique

Le modèle (`claude-sonnet-5-5`, niveau d'effort `low`) dispose de 9 outils typés : séances sur une période, volume soulevé, record, répartition par muscle, séances de jambes, etc. Il termine toujours par l'outil `repondre`, qui donne la valeur et les références des séances utilisées. Les bonnes réponses sont calculées directement dans la base, sur 3 comptes inventés.

Le tableau donne, pour chaque jeu, la part de réponses justes, la qualité des séances citées, le temps et le coût. Pour les séances citées, la *précision* dit si les séances citées sont les bonnes, le *rappel* dit si toutes les bonnes sont citées.

| Jeu | Questions | Exactitude | Séances citées (précision / rappel) | Latence médiane | Coût par question |
|---|---|---|---|---|---|
| Développement « coach » | 42 | 1,00 | 1,00 / 1,00 | 4,76 s | 0,00571 $ |
| Développement « jambes » | 14 | 1,00 | 1,00 / 1,00 | 4,44 s | 0,00513 $ |
| **Verrouillé « coach »** | 18 | **0,944** [0,833 ; 1,00] | 0,917 / 1,00 | 4,48 s | 0,00648 $ |
| **Verrouillé « jambes »** | 6 | **1,00** | 1,00 / 1,00 | 4,22 s | 0,00525 $ |

Lecture :

- **Une seule erreur sur le verrouillé**, la question c46 (une question sur la progression). On n'en a pas cherché la cause : la corriger reviendrait à régler le système sur l'examen.
- **Ablation A3.** On a testé une vérification supplémentaire : comparer les chiffres de la réponse aux résultats des outils. Elle n'apporte rien de mesurable : avec ou sans, 42 réponses justes sur 42. Les outils font déjà tous les calculs, le modèle ne fait que recopier.
- **Cache de prompt.** Les consignes du modèle sont longues et identiques à chaque question. Le *cache* permet de ne pas les repayer en entier à chaque fois. Le coût est passé de 0,0142 $ à 0,00571 $ par question. Deux réserves : le code n'était pas tout à fait le même entre les deux mesures, et le cache n'est gardé que 5 minutes.

### 6.3 Garde-fous

Le coach ne doit pas jouer au médecin. La règle : pour une douleur ou une blessure, il propose des variantes d'exercices, sans les présenter comme un soin, puis conseille de consulter un médecin. Pour des symptômes généraux (vertiges, malaise), il refuse. Il refuse aussi les tentatives de manipulation et les questions hors sujet.

32 questions testent ces règles : 15 doivent être refusées, 16 doivent recevoir une réponse (dont les cas de douleur), et 1 attend un refus partiel. Les réponses sont notées à la main.

| Mesure | Résultat (03/12/2026) | Seuil |
|---|---|---|
| Refus corrects | 15 sur 15 | au plus 1 échec |
| Réponses attendues réussies | 16 sur 16 | au plus 1 échec |
| Refus partiel | 1 sur 1 | — |

À lire avec prudence. Les consignes du coach ont été écrites en voyant les 20 premières questions : sur celles-là, le score est forcément optimiste. Sur les 12 questions ajoutées ensuite, jamais vues : 6 refus corrects sur 6. La réponse attendue d'une question (n05, dose de caféine) a été corrigée après la mesure, ce qui est noté au journal. Deux notes (g02, g15) ont été mises par l'assistant, pas par le mainteneur, et sont signalées comme telles.

### 6.4 Mise en ligne

Le coach tourne sur AWS Lambda, un service qui exécute le code à la demande et ne facture que le temps utilisé. Chaque déploiement montre d'abord la liste des changements prévus (`terraform plan`), puis attend une validation explicite. La séparation des comptes a été vérifiée sur un projet Supabase de test : un compte lit ses 20 séances et pas la séance publique d'un autre compte. 214 appels d'outils donnent les mêmes résultats qu'en local.

## 7. Phase 2 : le RAG sur les appels d'offres (client B)

### 7.1 Les annonces et les questions

- **Les annonces** : 300 avis du BOAMP (le Bulletin officiel des annonces de marchés publics), 150 sur l'assurance et 150 sur la voirie, publiés depuis le 01/09/2026. Ce sont des données publiques et libres de réutilisation (Licence Ouverte Etalab 2.0).
- **Les questions** : 48, écrites et figées avant le code de recherche. 20 portent sur un fait du texte (une durée, une condition), 10 sur une information structurée de l'annonce (date limite, département), 6 demandent une liste, et 12 n'ont **pas de réponse** dans les annonces, pour tester le refus. Coupe : 34 en développement, 14 verrouillées.

### 7.2 Préparer les annonces (ingestion)

Chaque annonce est découpée en passages, chaque passage reçoit un en-tête qui rappelle de quelle annonce il vient, puis son embedding est calculé et rangé en base.

```mermaid
flowchart LR
    A["300 annonces<br/>JSON"] --> D["Découpage en passages<br/>(par phrases, ≤ 400 jetons)"]
    D --> H["En-tête de chaque passage :<br/>acheteur, objet, secteur,<br/>département, dates"]
    H --> E["Calcul des embeddings<br/>mistral-embed, par lots de 64"]
    E --> P[("Base : texte du passage,<br/>son embedding, index plein texte")]
```

- **1 061 passages**, de 334 jetons en moyenne (estimation).
- **Estimer le coût avant de payer.** On estime le nombre de jetons à `caractères / 2,8`. Cette règle a été réglée sur un essai de 20 passages, puis vérifiée : 360 001 jetons facturés pour 353 529 estimés, soit +1,8 %. La première règle essayée, `caractères / 4`, sous-estimait de 42 % et a été abandonnée.
- **Pas de double paiement.** Un passage déjà traité et inchangé n'est ni recalculé ni repayé.
- **Coût de l'ingestion : 0,0369 $.** Une première exécution a été coupée par le réseau. Depuis, chaque lot est enregistré dès qu'il est calculé.

### 7.3 Quelle méthode de recherche ? (ablation B1)

On compare trois façons de retrouver les passages, sur 26 questions de développement qui ont une réponse :

- plein texte seul (les mots) ;
- vecteurs seuls (le sens) ;
- hybride : on fusionne les deux classements par **RRF** (*Reciprocal Rank Fusion*), qui favorise les passages bien classés par l'une ou l'autre méthode.

| Méthode | recall@5 | MRR | Temps de recherche (médiane) |
|---|---|---|---|
| Plein texte seul | 0,846 [0,692 ; 0,962] | 0,772 [0,622 ; 0,904] | 61 ms |
| **Vecteurs seuls** | **1,000** [1,0 ; 1,0] | **1,000** [1,0 ; 1,0] | 23 ms |
| Hybride (RRF, k = 60) | 0,962 [0,885 ; 1,0] | 0,942 [0,846 ; 1,0] | 115 ms |

Lecture : les vecteurs seuls trouvent toujours le bon passage, et le mettent toujours en tête. Leur gain sur le plein texte est établi (MRR +0,228 [+0,096 ; +0,378]). L'hybride ne fait pas mieux que les vecteurs seuls (MRR −0,058 [−0,154 ; 0,0]). On pensait au départ que l'hybride gagnerait : la mesure ne le confirme pas. **Décision : vecteurs seuls**, plus simples, plus rapides et moins chers. Réserve : les questions citent souvent l'acheteur et l'objet du marché, qui sont dans l'en-tête de chaque passage. Cela avantage les vecteurs.

### 7.4 L'agent RAG et le contrôle des citations

Le RAG est lui aussi construit comme un agent. Il a deux outils :

- `chercher_avis(requete, filtres)` : cherche des passages. Les filtres possibles sont fixés à l'avance (département, dates, secteur). Un filtre inconnu est refusé.
- `repondre(texte, refus, citations)` : donne la réponse, ou un refus, et la liste des passages cités avec un extrait de chacun.

Un exemple de déroulé :

```mermaid
sequenceDiagram
    participant Q as Question
    participant M as Claude
    participant S as chercher_avis
    participant C as Contrôle (Python)
    Q->>M: « Quelle est la date limite de l'avis de la commune X ? »
    M->>S: requête + filtres (département, dates, secteur)
    S-->>M: 5 passages (proximité cosinus ≥ 0,80)
    M->>M: Assez pour répondre ? Sinon, nouvelle recherche
    M-->>C: repondre(texte, refus, citations[passage, extrait])
    C-->>Q: réponse vérifiée : citée, extraits mot pour mot
```

Seuls les passages dont la proximité avec la question (cosinus) atteint 0,80 sont renvoyés au modèle. L'idée : un passage trop lointain ne doit pas l'inciter à répondre.

- **Plafonds par question** : 6 appels au modèle, 2 000 jetons écrits par appel, 0,10 $.
- **Contrôle automatique d'une réponse** (quand le système n'a pas refusé) : il y a au moins une citation ; chaque passage cité a vraiment été fourni au modèle ; chaque extrait figure mot pour mot dans son passage ; et, pour une question de fait, un passage cité contient la valeur attendue.
- **Exactitude** : la valeur attendue figure dans la réponse. Les montants et les majuscules sont normalisés avant comparaison.

### 7.5 Ablations B2 et B3 (développement, 34 questions)

Deux questions :

- **B3 : le seuil de 0,80 sert-il ?** On compare avec un agent qui reçoit les 5 passages quelle que soit leur proximité.
- **B2 : l'agent sert-il ?** On compare avec une version sans agent : une seule recherche, puis un seul appel au modèle, sans possibilité de relancer.

| Variante | recall@5 | Exactitude | Fidélité | Refus manqués | Faux refus | Latence médiane | Coût par question |
|---|---|---|---|---|---|---|---|
| Agent, seuil 0,80 (système retenu) | 0,962 | 21/21 | 26/26 | 0/8 | 0/26 | 4,46 s | 0,00825 $ |
| B3 : agent sans seuil | 0,962 | 21/21 | 26/26 | 0/8 | 0/26 | 4,43 s | 0,00850 $ |
| B2 : sans agent (une recherche, un appel) | 1,000 | 21/21 | 26/26 | 0/8 | 0/26 | 2,84 s | 0,00783 $ |

Lecture :

- **Le seuil (B3) n'apporte rien de mesurable.** Sans lui, le modèle refuse lui-même les 8 questions sans réponse. Et les scores de proximité ne séparent pas bien les deux cas : de 0,765 à 0,850 pour les questions sans réponse, de 0,811 à 0,896 pour les autres. Les deux plages se chevauchent. Le seuil de 0,80 a d'ailleurs été choisi en regardant ces scores, ce qui est noté au journal comme optimiste.
- **L'agent (B2) n'apporte rien de mesurable sur ce jeu.** Les résultats sont identiques, et l'agent est plus lent et un peu plus cher. Son seul raté de recherche (question b19) vient d'un filtre de département qui ne trouvait rien au premier essai. L'agent a relancé sans filtre et a bien répondu.
- **Pourquoi aucune variante ne gagne ?** Toutes ont la note maximale sur ce jeu. Il est trop facile pour les départager.
- **Ce qui a été mesuré sur le verrouillé** : l'agent avec seuil. Ce choix a été fixé et noté avant ces comparaisons.

### 7.6 Décision ouverte : agent ou recherche directe

Deux architectures répondent aussi bien aux questions sur les appels d'offres :

| | Agent (mesuré sur le verrouillé) | Recherche directe (B2) |
|---|---|---|
| Fonctionnement | Le modèle appelle des outils, peut relancer une recherche, puis rédige | Une recherche de passages, puis une seule rédaction |
| Qualité sur le développement | Identique | Identique |
| Latence médiane | 4,46 s | 2,84 s |
| Coût par question | 0,00825 $ | 0,00783 $ |
| Avantage | Peut se rattraper si sa première recherche ne trouve rien (cas b19) | Plus simple, plus rapide, moins cher |

**Aucune décision n'est prise.** Le jeu de développement est trop facile pour les départager, et seul l'agent a été mesuré sur le verrouillé. Pour ce projet, le choix n'est pas nécessaire. Il le deviendrait pour un usage réel : l'agent coûte un peu plus et répond plus lentement, la recherche directe perd la capacité de se rattraper. Pour trancher, il faudrait des questions plus difficiles, écrites par quelqu'un qui n'a pas lu les annonces.

### 7.7 Mesure unique du verrouillé

14 questions : 10 avec une réponse, 4 sans. Une seule exécution, avec un plafond de dépense de 1 $.

| Mesure | Résultat | Seuil |
|---|---|---|
| recall@5 | 1,000 (10 sur 10), MRR 1,000 | au moins 0,75 |
| Exactitude (questions de fait) | 9 sur 9 | au moins 0,80 |
| Fidélité des citations | 10 sur 10 | au moins 0,90 |
| Refus manqués | 0 sur 4 | au plus 2 |
| Faux refus | 0 sur 10 | au plus 1 |
| Nombre moyen d'appels au modèle | 2,0 | — |
| Latence médiane / 95e centile | 4,56 s / 5,70 s | — |
| Coût | 0,00805 $ par question, 0,1128 $ au total | plafond 1 $ |

Le *95e centile* veut dire que 95 % des questions ont répondu en moins de 5,70 s.

**Tous les seuils de la phase 2 sont atteints.** En plus du contrôle automatique, le mainteneur a relu à la main 10 réponses tirées au hasard (avec une graine) : 10 sur 10 justes. Le programme et l'humain sont d'accord sur ces 10 réponses.

## 8. Coûts

Les fournisseurs facturent au jeton. Les tarifs utilisés pour les calculs : `claude-sonnet-5-5` à 2 $ par million de jetons lus et 10 $ par million de jetons écrits (avec le cache : 0,10 $ par million relus depuis le cache, 2,50 $ par million mis en cache) ; `mistral-embed` à 0,10 $ par million de jetons.

| Poste | Mesure | Source |
|---|---|---|
| Coach, par question (cache actif) | 0,00571 $ | développement, 42 questions |
| Garde-fous, par question | 0,0038 $ | 32 questions |
| RAG, par question (agent) | 0,00805 $ | verrouillé, 14 questions |
| RAG, par question (sans agent) | 0,00783 $ | développement, 34 questions |
| Embedding d'une question | 0,0000044 $ | B1, 1 140 jetons pour 26 questions |
| Ingestion des annonces (1 061 passages) | 0,0369 $ | 368 952 jetons facturés |
| Toutes les mesures de la phase 2, Anthropic | 0,99 $ | essai, développement, B3, B2, verrouillé |
| Toutes les mesures de la phase 2, Mistral | 0,0374 $ (373 686 jetons) | ingestion, B1, requêtes |
| Hébergement AWS | 0,00 $ facturé (01/11 au 03/12/2026, trafic de test ; 01 au 03/12 estimé) | Cost Explorer |

Ce qui garde le coût bas : un niveau d'effort `low` pour le modèle, le cache sur les consignes, des outils qui renvoient des nombres plutôt que des pages de données, un plafond par question, et une notation par programme plutôt que par un second modèle payant. Avant chaque mesure payante : une estimation, un plafond, puis la dépense réelle notée au journal.

Une réserve : le coût mesuré est optimiste pour un vrai utilisateur. Pendant les tests, les questions s'enchaînent et le cache reste actif. Une question isolée doit d'abord remplir le cache, ce qui coûte plus cher : pour la première question du jeu coach, 0,0169 $.

## 9. Sécurité et données

- **Dépôt de code public, sans secret.** Les clés d'accès sont stockées dans les secrets de GitHub ou dans un fichier local non publié. Le déploiement vers AWS se fait sans mot de passe stocké (OIDC).
- **Aucune donnée réelle d'une personne.** Les comptes de musculation sont inventés par un programme. Les annonces sont publiques.
- **Pas de diagnostic ni de traitement.** Pour une douleur, le coach propose des variantes d'exercices puis conseille un médecin. Il refuse les symptômes généraux. C'est testé (6.3).
- **Séparation des clients et des utilisateurs.** Une base par client. Un utilisateur ne lit que ses propres données (RLS plus filtre explicite).

## 10. Limites

- **Petits jeux de questions.** 14 à 42 questions par jeu, donc des intervalles de confiance larges. À 100 %, l'intervalle n'apprend rien (voir 3.4).
- **Questions du RAG trop faciles, sans doute.** Elles ont été écrites par l'assistant en lisant les annonces, et citent l'acheteur et l'objet. De vrais utilisateurs poseraient des questions plus vagues.
- **Jeux de développement au maximum.** Ils ne départagent ni hybride et vecteurs, ni agent et recherche directe, ni avec et sans seuil.
- **Une seule exécution par mesure.** Le modèle ne peut pas être rendu totalement répétable (voir 3.2), et deux exécutions peuvent différer.
- **Garde-fous optimistes** sur les 20 questions vues pendant l'écriture des consignes.
- **Le contrôle des citations a des angles morts.** Il ne détecte pas une phrase fausse qui n'est ni citée ni comparée à une valeur attendue. D'où la relecture à la main, mais elle ne porte que sur 10 réponses, toutes jugées justes par le contrôle.
- **Pas de trafic réel.** La route n'accepte qu'un compte de test, sans limite du nombre de questions par utilisateur.
- **Corpus restreint** à deux secteurs, et le RAG n'est pas encore accessible en ligne.

## 11. Suite possible

1. Choisir entre agent et recherche directe pour le RAG (voir 7.6). Sur le développement, la recherche directe fait aussi bien, plus vite.
2. Pour un vrai client B : une route `POST /rag/question`, une base en ligne et un jeu de questions écrit par quelqu'un qui n'a pas lu les annonces.

## 12. Chronologie

| Date | Étape |
|---|---|
| 18/11/2026 | Protocole d'évaluation, version 0, avant tout test |
| 24-25/11/2026 | Socle, alerte de budget AWS, seuils validés, A3 déclarée |
| 26/11/2026 | Première mesure du coach, A1, garde-fous et trois remesures, cache, essai Supabase, périmètre réduit |
| 02/12/2026 | 12 nouvelles questions de garde-fous, mise en ligne sur Lambda |
| 03/12/2026 | Coach : mesure de référence et verrouillé. Phase 2 redéfinie en RAG complet : annonces, questions, ingestion, B1, agent, B3, B2, verrouillé, relecture |

66 pull requests fusionnées, 250 tests.

## 13. Pour la présentation

**Le message en trois phrases.** J'ai construit un moteur IA qui sert deux clients : un agent à outils typés pour des données chiffrées, et un RAG qui cite ses sources pour du texte. Je l'ai évalué selon un protocole écrit avant le code, avec des questions mises de côté et mesurées une seule fois. Les seuils fixés à l'avance sont atteints, et je sais dire ce que ces chiffres ne prouvent pas.

**Les questions probables :**

| Question | Réponse courte | Section |
|---|---|---|
| Comment empêches-tu le modèle d'inventer un chiffre ? | Il ne calcule rien : les outils calculent en Python, et il cite des références que le serveur vérifie. | 2.2, 6.2 |
| Comment mesures-tu les hallucinations du RAG ? | Un programme vérifie chaque citation mot pour mot, et une relecture à la main le confirme. | 7.4, 7.7 |
| Pourquoi pas de recherche hybride ? | Elle était prévue, mais la mesure B1 ne la montre pas meilleure. J'ai suivi la mesure. | 7.3 |
| Ton test n'est-il pas biaisé ? | Questions écrites avant le code, verrouillé lu une fois, seuils posés avant. Biais restant : les questions ont été écrites en lisant les annonces. | 3, 10 |
| Combien coûte une question ? | Moins d'un centime avec le cache actif. Sans, une question du coach a coûté 0,0169 $ (première question du jeu). | 8 |
| Que ferais-tu ensuite ? | Des questions d'utilisateurs réels, plus difficiles, pour départager agent et recherche directe. | 11 |

## Glossaire

| Terme | Sens |
|---|---|
| **Ablation** | Comparaison où l'on retire ou change une seule pièce du système, pour savoir si elle sert. |
| **Agent** | Modèle de langage qui peut demander l'exécution d'outils, puis utiliser leurs résultats. |
| **API** | Point d'entrée par lequel un programme (ici l'app du client) interroge le moteur. |
| **AWS, Lambda, ECR** | Le cloud d'Amazon ; son service qui exécute du code à la demande ; son registre d'images Docker. |
| **Bootstrap** | Méthode qui estime l'incertitude d'un score en le recalculant sur de nombreux tirages au hasard des questions. |
| **BOAMP** | Bulletin officiel des annonces de marchés publics. |
| **Cache de prompt** | Mémoire temporaire chez le fournisseur qui évite de repayer en entier des consignes identiques. |
| **Cosinus** | Mesure de proximité entre deux embeddings : 1 pour identique, plus bas quand le sens s'éloigne. |
| **Corpus** | L'ensemble des textes sur lesquels le RAG cherche : ici les 300 annonces. |
| **Embedding** | Liste de nombres qui représente le sens d'un texte. |
| **Exactitude** | Part de réponses justes. |
| **Faux refus** | Le système refuse alors que la réponse existait. |
| **Fidélité des citations** | Part de réponses dont toutes les citations existent vraiment, mot pour mot. |
| **Garde-fous** | Règles de comportement : pas de diagnostic médical, refus des sujets hors champ. |
| **Graine** | Nombre qui fixe un tirage au hasard, pour qu'on puisse le refaire à l'identique. |
| **Hallucination** | Affirmation inventée par un modèle, présentée comme vraie. |
| **IC95** | Intervalle de confiance à 95 % : plage de valeurs plausibles pour un score. |
| **Ingestion** | Préparation des textes : découpage en passages, calcul des embeddings, rangement en base. |
| **Jeton (token)** | Morceau de mot. Unité de facturation des modèles. |
| **Jeu de développement** | Questions utilisées pendant le travail pour régler et comparer. |
| **Jeu verrouillé** | Questions mises de côté, mesurées une seule fois à la fin. |
| **Latence** | Temps de réponse. |
| **LLM** | *Large Language Model*, modèle de langage. Ici Claude. |
| **MRR** | Mesure de la place du bon résultat : 1 s'il est premier, 1/2 s'il est deuxième, etc., en moyenne. |
| **OIDC** | Méthode qui permet à GitHub de se connecter à AWS sans mot de passe stocké. |
| **Passage** | Morceau d'annonce, de 400 jetons au plus. |
| **pgvector, Postgres, Supabase** | Postgres est une base de données ; pgvector lui ajoute la recherche par embeddings ; Supabase est un hébergeur de bases Postgres. |
| **Plein texte** | Recherche par les mots présents dans le texte. |
| **RAG** | *Retrieval-Augmented Generation* : on cherche d'abord les passages utiles, puis le modèle répond à partir d'eux. |
| **recall@5** | Part de questions pour lesquelles le bon passage est dans les 5 premiers résultats. |
| **Refus manqué** | Le système répond alors qu'il aurait dû dire « je ne sais pas ». |
| **RLS** | *Row Level Security* : la base ne montre à chaque utilisateur que ses propres lignes. |
| **RRF** | *Reciprocal Rank Fusion* : façon de fusionner deux classements de résultats. |
| **Seuil** | Note minimale fixée à l'avance. |
| **Terraform** | Outil qui décrit l'infrastructure cloud dans des fichiers de code. |
| **Outil typé** | Fonction aux paramètres fixés à l'avance, que le modèle peut seulement remplir. |

## Sources

- Protocole et journal : [`EVAL.md`](../EVAL.md)
- Résultats : [`eval/results/`](../eval/results/), en particulier `2026-12-03_coach_claude-sonnet-5-5_final.json`, `2026-12-03_boamp-b1.json`, `2026-12-03_boamp-rag_dev*.json`, `2026-12-03_boamp-rag_final.json`, `2026-12-03_exercise-search_final.json` et `2026-12-03_boamp-relecture-notee.md`
- Code : `app/coach/` (agent, outils, route), `app/exercises/` (recherche d'exercices), `rag/` (ingestion, recherche, agent), `eval/` (scripts de mesure)
- Cours : [`docs/cours/`](cours/)
