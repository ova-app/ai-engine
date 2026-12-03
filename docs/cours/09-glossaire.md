# Glossaire

Le numéro renvoie au cours qui explique le mot.

| Mot | Définition simple | Cours |
| --- | --- | --- |
| Ablation | Changer une seule pièce du système pour mesurer si elle sert | 4 |
| Agent | LLM qui enchaîne des appels d'outils jusqu'à pouvoir répondre | 2 |
| Appel d'outils (*tool use*) | Le modèle demande l'exécution d'une fonction décrite par un schéma ; notre code l'exécute | 2 |
| Bootstrap | Rééchantillonner les résultats avec remise, des milliers de fois, pour estimer l'incertitude | 4 |
| Bootstrap apparié | Bootstrap sur les différences question par question entre deux variantes | 4 |
| Cache de prompt | Le serveur garde le début d'une requête 5 minutes et le relit 20 fois moins cher | 7 |
| CI (intégration continue) | Vérifications automatiques à chaque modification (ici : ruff et pytest) | 6 |
| Citation | Référence au passage qui soutient une affirmation | 8 |
| CPV | Code européen qui classe les types de marchés publics | 8 |
| Démarrage à froid | Délai du premier appel d'une Lambda restée inactive | 6 |
| Découpage (*chunking*) | Couper un document en passages pour la recherche | 8 |
| Déterministe | Toujours le même résultat pour la même entrée (un contrôle en Python, pas un LLM) | 2, 8 |
| Distance cosinus | Mesure de l'angle entre deux vecteurs : proche de 0 si le sens est proche | 3 |
| Docker, image | Boîte qui contient le programme et ses dépendances, et tourne pareil partout | 6 |
| ECR | Entrepôt d'images Docker sur AWS | 6 |
| Effort | Réglage qui dit au modèle combien raisonner avant de répondre | 2 |
| Embedding | Liste de nombres qui représente le sens d'un texte | 3 |
| Empreinte sha256 | Résumé unique des octets d'un fichier : il change si un seul caractère change | 4 |
| Exactitude | La valeur donnée est la valeur attendue, à la tolérance prévue | 4 |
| Faux refus | Refuser une question à laquelle il fallait répondre | 5, 8 |
| Fidélité (*faithfulness*) | Tout ce que dit la réponse est soutenu par les passages fournis | 8 |
| Filtre | Condition stricte sur une métadonnée (département, date) | 3, 8 |
| Function URL | Adresse HTTPS publique d'une fonction Lambda | 6 |
| Garde-fou | Règle de comportement du modèle (refus, prudence), testée | 5 |
| Graine | Nombre qui fixe un tirage au hasard, pour le rendre reproductible | 4 |
| IAM, rôle | Droits AWS donnés à une pièce du système | 6 |
| Intervalle de confiance à 95 % | Fourchette plausible pour la vraie valeur d'une mesure | 4 |
| Jeton (*token*) d'un LLM | Morceau de texte que le modèle lit ou écrit ; unité de facturation | 2, 7 |
| Jeton (JWT) d'un utilisateur | Preuve signée de l'identité d'un utilisateur | 5 |
| Jeu de développement | Questions qui servent à régler et comparer | 4 |
| Jeu verrouillé | Questions mesurées une seule fois, en fin de phase : l'examen | 4 |
| Journal (d'`EVAL.md`) | Liste datée de toutes les modifications du protocole, jamais réécrite | 4 |
| Lambda | Service AWS qui lance le code à chaque requête et facture à la durée | 6 |
| Lambda Web Adapter | Pont entre les événements Lambda et une application web classique | 6 |
| LLM | Grand modèle de langage : prédit la suite d'un texte (Claude, Mistral) | 2 |
| LLM juge | Second modèle qui note les réponses du premier | 8 |
| Métadonnée | Information sur un passage (avis, date, département) plutôt que son texte | 8 |
| Moindre privilège | Ne donner à chaque pièce que les droits dont elle a besoin | 6 |
| MRR | Moyenne de 1 / rang du premier bon résultat | 3 |
| OIDC | Prouver son identité avec un jeton temporaire, sans mot de passe stocké | 6 |
| Outil typé | Fonction aux paramètres précis et contrôlés que l'agent peut appeler | 2 |
| Passage | Morceau de document, unité de recherche d'un RAG | 8 |
| pgvector | Extension de Postgres qui stocke et compare des vecteurs | 3 |
| Plein texte | Recherche par mots, avec racines et mots vides, dans Postgres | 3 |
| Préfixe | Début commun de plusieurs requêtes, que le cache peut garder | 7 |
| Prompt système | Consignes envoyées au modèle avant la question | 2 |
| *Prompt injection* | Texte qui tente de faire ignorer ses consignes au modèle | 5 |
| RAG | Chercher des passages, puis répondre à partir d'eux en les citant | 8 |
| RAG agentique | RAG où le modèle décide quand et comment chercher | 8 |
| recall@5 | Part des requêtes dont un bon résultat est dans les 5 premiers | 3 |
| Recherche hybride | Combiner recherche par mots et recherche par vecteurs | 8 |
| Refus manqué | Répondre alors qu'il fallait refuser | 8 |
| Reranker | Second modèle qui reclasse les résultats d'une recherche | 8 |
| RLS | Sécurité par ligne : chaque utilisateur ne voit que ses lignes | 5 |
| RRF | Fusion de classements par la somme de 1 / (k + rang) | 8 |
| Température | Réglage du hasard d'un modèle ; refusé par l'API sur les modèles actuels | 2, 4 |
| Terraform | Outil qui décrit et crée l'infrastructure à partir de fichiers | 6 |
| Trigramme | Groupe de 3 lettres, pour comparer des mots même avec une faute | 3 |
| 95e centile (p95) | Valeur sous laquelle tombent 95 % des mesures | 4 |
