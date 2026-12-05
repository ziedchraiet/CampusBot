# Backlog MoSCoW — CampusBot

Chaque user story est aussi une *issue* GitHub avec son étiquette MoSCoW, suivie dans le tableau
Kanban du projet (GitHub Projects).

## Must have — sans eux, le projet n'existe pas

| ID | User story | Critères d'acceptation | Séance |
| :-: | :--- | :--- | :-: |
| US-01 | En tant qu'**étudiant**, je souhaite **poser une question en langage naturel** afin d'obtenir une réponse sans chercher dans les PDF. | - Champ de saisie dans l'interface web.<br>- Une question vide ou de plus de 1 000 caractères est refusée (HTTP 400/422).<br>- La réponse s'affiche sans rechargement de page. | S4–S5 |
| US-02 | En tant qu'**étudiant**, je souhaite **une réponse fondée uniquement sur les documents officiels** afin de pouvoir m'y fier. | - Le LLM ne reçoit que les passages retrouvés.<br>- Si l'information est absente : « Les documents officiels ne permettent pas de répondre à cette question. »<br>- Faithfulness ≥ 0,85 sur le jeu de test. | S3–S4 |
| US-03 | En tant qu'**étudiant**, je souhaite **voir les sources (document et page)** de chaque réponse afin de vérifier l'information. | - Chaque réponse affiche des badges « [n] Document, p. X ».<br>- Un clic sur un badge affiche l'extrait exact. | S5 |
| US-04 | En tant que **scolarité**, je souhaite **importer et indexer les PDF officiels** afin que le bot les utilise. | - Les PDF de `data/raw` sont découpés et stockés avec document, page et position.<br>- Réindexer un fichier inchangé ne crée pas de doublons.<br>- Un PDF sans texte est signalé et ignoré. | S2 |
| US-05 | En tant qu'**étudiant**, je souhaite **que mes questions contenant une référence exacte (n° d'article, code de module) soient comprises** afin de ne pas recevoir de passages hors sujet. | - Recherche sémantique (pgvector) + lexicale (BM25) fusionnées par RRF.<br>- Recall@5 ≥ 80 % sur le jeu de test. | S3 |

## Should have — importants, non bloquants

| ID | User story | Critères d'acceptation | Séance |
| :-: | :--- | :--- | :-: |
| US-06 | En tant qu'**étudiant**, je souhaite **créer un compte et me connecter** afin de retrouver mon espace. | - Inscription (e-mail, nom, mot de passe ≥ 8 caractères) et connexion par JWT.<br>- Mot de passe haché (bcrypt).<br>- Routes protégées → 401 sans jeton. | S4 |
| US-07 | En tant qu'**étudiant**, je souhaite **retrouver l'historique de mes conversations** afin de relire une réponse. | - Liste des conversations, de la plus récente à la plus ancienne.<br>- Un étudiant ne voit jamais les conversations d'un autre (404). | S4–S5 |
| US-08 | En tant que **scolarité (admin)**, je souhaite **ajouter, consulter et supprimer les documents depuis l'application** afin de garder le corpus à jour sans toucher au serveur. | - Envoi de PDF par glisser-déposer (20 Mo max), indexé immédiatement.<br>- Un fichier non PDF ou sans texte est refusé avec un message clair.<br>- Tableau : titre, pages, passages, date d'ajout, boutons Ouvrir / Supprimer.<br>- Envoi et suppression réservés au rôle admin (403 sinon). | S5 |
| US-11 | En tant qu'**équipe**, je souhaite **mettre en cache les réponses déjà données** afin de répondre instantanément et de préserver le quota gratuit du LLM. | - Une question identique (casse, espaces, ponctuation près) ne rappelle pas le LLM.<br>- Envoyer ou supprimer un document invalide le cache.<br>- Redis en panne : le service répond quand même. | S6 |

## Could have — si le temps le permet

| ID | User story | Critères d'acceptation |
| :-: | :--- | :--- |
| US-09 | En tant qu'**étudiant étranger**, je souhaite **poser ma question en anglais** afin de comprendre les règles. | - Une question en anglais reçoit une réponse en anglais, avec les sources françaises. |
| US-10 | En tant qu'**étudiant**, je souhaite **indiquer si une réponse est utile ou non** afin d'aider à améliorer le bot. | - Boutons 👍 / 👎 sous chaque réponse.<br>- Le vote est enregistré en base, lié au message. |
| US-12 | En tant qu'**équipe**, je souhaite **des manifests Kubernetes** afin de déployer CampusBot sur un cluster avec autoscaling. | - Ingress (streaming SSE sans tampon), Deployments, HPA, StatefulSet PostgreSQL, Secrets hors Git.<br>- Manifests validés automatiquement dans la CI. |

## Won't have — exclus explicitement

- Application mobile native (l'interface web responsive suffit).
- Modification ou rédaction des documents officiels par le bot.
- Entraînement ou fine-tuning d'un LLM.
- Prise de rendez-vous ou messagerie avec la scolarité.
