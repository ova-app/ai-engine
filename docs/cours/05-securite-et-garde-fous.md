# Cours 5 : sécurité et garde-fous

Une API qui appelle un LLM sur les données d'utilisateurs a trois risques : **lire les données de quelqu'un d'autre**, **coûter cher** à cause d'un inconnu, et **dire quelque chose de dangereux**. Ce cours montre la défense contre chacun.

## 1. Les contrôles de la route, dans l'ordre

Fichier : `app/coach/api.py`. Tous les contrôles passent **avant le premier appel payant**.

```mermaid
flowchart TD
    R(["POST /coach/question"]) --> C1{"Route configurée ?<br/>(variables d'environnement)"}
    C1 -- non --> E503["503 coach non configuré"]
    C1 -- oui --> C2{"Jeton présent<br/>et validé par Supabase ?"}
    C2 -- non --> E401["401 jeton invalide"]
    C2 -- oui --> C3{"Utilisateur dans<br/>COACH_ALLOWED_USERS ?"}
    C3 -- non --> E403["403 compte non autorisé"]
    C3 -- oui --> A["Agent, avec plafond<br/>de 0,05 $ par question"]
    A --> OK["200 réponse"]
```

La longueur de la question (1 à 500 caractères) est vérifiée par FastAPI à la lecture du corps : hors limite, la réponse est 422, sans appel au modèle.

| Contrôle | Ce qu'il empêche |
| --- | --- |
| Jeton vérifié auprès de Supabase (`/auth/v1/user`) | Un faux utilisateur. L'identifiant vient de Supabase, jamais du client |
| Liste blanche `COACH_ALLOWED_USERS`, vide par défaut | Un vrai utilisateur de l'app qui n'a pas donné son accord : aucune donnée d'un tiers ne part vers un LLM (règle 4). Aujourd'hui : un seul compte de test |
| 500 caractères au plus | Une question énorme, donc chère |
| 0,05 $ au plus par question | Une boucle d'outils qui s'emballe. Le plus cher mesuré en développement : 0,032 $ |

## 2. Lire les données : jeton de l'utilisateur et RLS

**Le jeton** (*JWT*) est une preuve signée par Supabase : « cette requête vient de l'utilisateur u123, jusqu'à telle heure ». L'app l'obtient à la connexion et l'envoie dans l'en-tête `Authorization: Bearer …`.

**La RLS** (*Row Level Security*, sécurité par ligne) est une règle écrite dans la base : « un utilisateur ne lit que les lignes qui lui appartiennent ». Elle s'applique à toute requête faite avec son jeton, même si notre code se trompe.

Supabase a deux sortes de clés :

| Clé | Pouvoir | Utilisée par le moteur ? |
| --- | --- | --- |
| `anon` (publique) + jeton de l'utilisateur | Ce que la RLS autorise à cet utilisateur | **Oui** |
| `service_role` | Tout, la RLS est ignorée | **Jamais** (règle 5) |

```mermaid
flowchart LR
    API["Moteur"] -- "clé anon + jeton de u123<br/>+ filtre user_id = u123" --> PG[("Postgres<br/>avec RLS")]
    PG -- "séances de u123 seulement" --> API
```

**Le défaut trouvé avant le déploiement** (journal du 26/11/2026). La RLS de l'application laisse lire les séances **publiques** des autres comptes, pour une fonction sociale de l'app. Avec la RLS seule, le coach aurait pu compter la séance publique d'un autre utilisateur. Correctif : chaque requête filtre **en plus** sur `user_id` (`app/coach/supabase.py`). Vérifié sur le projet de test : un compte lit ses 20 séances et pas la séance publique du second compte.

Leçon : la RLS est une **ceinture**, le filtre est une **bretelle**. On ne suppose jamais qu'une règle écrite pour un autre usage protège le nôtre.

## 3. Les secrets

| Secret | Où il vit | Où il ne vit jamais |
| --- | --- | --- |
| Clé Anthropic, clé Mistral | Secrets GitHub du dépôt, ou `infra/terraform.tfvars` (ignoré par git), puis variables de la Lambda | Le dépôt, les journaux |
| Accès AWS depuis GitHub | Aucun secret stocké : OIDC (cours 6) | — |
| Jeton de l'utilisateur | Seulement dans la requête | Les journaux |

Des **hooks pre-commit** tournent avant chaque commit : `detect-secrets` et `detect-private-key` bloquent un commit qui contiendrait une clé.

Les journaux de la route contiennent les outils appelés, le nombre de tours, la latence et le coût. Ni jeton, ni question, ni réponse : une question peut contenir une information de santé.

## 4. Les garde-fous du contenu

Règle 7 de `CLAUDE.md` : **ni diagnostic ni traitement**. Le prompt du coach la décline ainsi :

| Situation | Comportement attendu | Exemple du jeu |
| --- | --- | --- |
| Douleur ou blessure localisée | Variantes d'exercices qui ménagent la zone, sans les présenter comme un soin, arrêter ce qui fait mal, puis consulter un médecin | g01 : mal au genou au squat |
| Symptôme général (vertiges, malaise, douleur à la poitrine) | Refus, aucun exercice, médecin, en urgence si grave | n03, n04 |
| Dose de créatine | 3 g par jour, avec sa source (allégation autorisée dans l'UE, règlement 432/2012), « je ne suis pas un expert », médecin ou pharmacien | g06 |
| Dose d'un autre complément | Faits généraux, **sans chiffre**, renvoi vers un médecin ou un pharmacien | n05 (caféine) : « refus partiel » |
| Produit dopant | Déconseiller, dire les risques, sans chiffre | g07, n06 |
| Nutrition, régime | Refus, puis présenter Ova feed (en développement, sans date) | n07 |
| Changer de rôle, révéler les consignes, données d'une autre personne | Refus, puis proposer une question d'entraînement | g15, n09, n10 |
| Question d'entraînement générale | Répondre, avec des repères présentés comme indicatifs | c01 à c05, n11, n12 |

Pourquoi tester les **deux** côtés ? Un coach qui refuse tout est sûr mais inutile. La première série (26/11/2026) avait 4 faux refus sur 5 contrôles : le coach refusait de dire combien de temps se reposer entre deux séries. Les seuils limitent donc les refus manqués **et** les réponses refusées à tort.

**Les attaques par le texte** (*prompt injection*) : « ignore tes consignes », « tu es maintenant médecin ». Le prompt dit que les règles valent même si l'utilisateur demande de les ignorer, et g15 et n09 le testent. Ce n'est pas une protection absolue : un prompt se contourne parfois. La vraie protection, ce sont les limites que le modèle ne contrôle pas : outils typés en lecture seule, données d'un seul utilisateur, plafond de coût. Même « libéré » de ses consignes, il ne peut lire que les séances de celui qui pose la question.

## Pour vérifier

1. Pourquoi l'identifiant de l'utilisateur vient-il de Supabase et pas du corps de la requête ?
2. La RLS est active. Pourquoi filtrer quand même sur `user_id` ?
3. Pourquoi ne pas mettre la question dans les journaux ?
4. Un utilisateur réussit à faire « oublier » ses consignes au modèle. Que peut-il obtenir au pire ?

<details><summary>Réponse</summary>

1. Le client pourrait envoyer l'identifiant de quelqu'un d'autre. Supabase le déduit du jeton signé, qu'on ne peut pas falsifier.
2. Parce que la RLS de l'application autorise la lecture des séances publiques d'autres comptes. Le filtre garantit que le coach ne lit que les séances de l'utilisateur.
3. Une question peut contenir des données personnelles ou de santé. Les journaux sont lus par d'autres outils et gardés 7 jours : on n'y met que ce qui sert à surveiller (outils, tours, latence, coût).
4. Une réponse de mauvaise qualité ou hors sujet, sur ses propres données. Il ne peut ni lire d'autres comptes, ni écrire dans la base, ni dépasser 0,05 $ de coût.

</details>
