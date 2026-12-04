# Fiche de cadrage — CampusBot

> Assistant IA (RAG) qui répond aux questions administratives des étudiants à partir des documents
> officiels de l'école, en citant le document et la page.

## 1. Fiche d'identité du projet

- **Nom du projet :** CampusBot
- **Classe :** ISIL3-1-TA — Institut Polytech Intl — Encadrant : Haythem Ghazouani
- **Membres de l'équipe :**
  1. Ahmed Abbassi — Lead Data & RAG (corpus, embeddings, recherche hybride, service FastAPI, évaluation)
  2. Zied Chraiet — Lead Backend & API (Node.js / Express, authentification, PostgreSQL)
  3. Mohamed Amine Sehiri — Lead Frontend & DevOps (React, Docker Compose, CI/CD)
- **Dépôt GitHub :** https://github.com/abbassi-ahmed/projet-federateur-campusbot
- **Branches :** `main` (protégée, versions validées) et `develop` (intégration), branches `feature/*`

## 2. Cadrage du problème métier

### 2.1 Persona et contexte

- **Persona principal :** l'étudiant qui a une question administrative précise (rattrapage, absences,
  inscription, calendrier, stages…).
  *Exemple : Sarra, étudiante en 2e année, absente à un examen pour maladie, ne sait pas si elle a droit
  au rattrapage ni dans quel délai fournir son certificat.*
- **Persona secondaire :** le personnel de la scolarité, qui reçoit chaque semaine les mêmes questions.
- **Point de douleur :** l'information existe, mais elle est répartie dans des dizaines de PDF
  (règlement des études, procédures, calendriers). L'étudiant doit chercher lui-même ou écrire à la
  scolarité et attendre parfois plusieurs jours.
- **Pourquoi l'IA :** l'étudiant formule sa question avec ses mots (« repasser un examen si j'étais
  malade ») alors que le règlement emploie d'autres termes (« session de rattrapage »,
  « absence justifiée »). Un Ctrl+F ou un filtre SQL échoue : c'est un problème de **sens**. À l'inverse,
  une recherche purement sémantique rate les références exactes (« article 27 ») : d'où la recherche
  **hybride**.

### 2.2 Proposition de valeur

> Grâce à CampusBot, un étudiant obtient une réponse fiable **en quelques secondes au lieu de plusieurs
> jours**, avec le document et la page cités pour vérifier ; la scolarité est déchargée des demandes
> répétitives.

## 3. Données et volumétrie

| Élément | Valeur |
| :--- | :--- |
| Format des sources | PDF texte (règlements, procédures, calendriers, guides) |
| Volumétrie initiale (S1–S3) | 20 à 50 PDF, environ 1 000 à 3 000 passages |
| Volumétrie cible | quelques centaines de PDF (tous les documents de l'école) |
| Mise à jour | statique, réindexation à chaque nouvelle version d'un document (bouton admin) |
| Source | documents publiés par l'école (site, espace étudiant, scolarité) |

## 4. Architecture technique et composants RAG

| Composant | Choix | Justification |
| :--- | :--- | :--- |
| Découpage (chunking) | Par page, puis découpage récursif ~800 caractères, chevauchement 150, coupe en fin de phrase | Le numéro de page est conservé pour la citation |
| Embeddings | `paraphrase-multilingual-MiniLM-L12-v2` (384 dimensions) | Multilingue (français), léger, tourne sur CPU |
| Base vectorielle | PostgreSQL 16 + **pgvector**, index HNSW cosinus | Voir [choix_base_vectorielle.md](choix_base_vectorielle.md) |
| Recherche lexicale | BM25+ en mémoire | Retrouve les références exactes (numéros d'articles) |
| Fusion | Reciprocal Rank Fusion (k = 60) | Combine les deux classements sans calibrer les scores |
| Reranker | Cross-Encoder `BAAI/bge-reranker-base` (activable) | Réordonne les 20 candidats, garde le top 5 |
| LLM | `llama-3.3-70b-versatile` via l'API Groq (compatible OpenAI) | Rapide et gratuit pour un prototype ; remplaçable par configuration |
| Format de sortie | JSON : `answer`, `found`, `sources[]` (`document`, `filename`, `page`, `excerpt`, `score`) | Affichage des sources cliquables |

Architecture applicative : **React** → **Node.js / Express** (métier, authentification, historique) →
**micro-service IA Python / FastAPI** (RAG) → **PostgreSQL + pgvector**. Détails :
[architecture.md](architecture.md).

## 5. Métriques quantitatives

| Métrique | Définition / outil | Objectif |
| :--- | :--- | :---: |
| Recall@5 | Le passage de référence figure dans les 5 premiers résultats (jeu de questions de test) | ≥ 80 % |
| Faithfulness (Ragas) | La réponse ne contient que des affirmations appuyées par les passages | ≥ 0,85 |
| Answer Relevance (Ragas) | La réponse répond directement à la question | ≥ 0,80 |
| Temps avant le premier mot (TTFT) | Avec streaming de la réponse | < 800 ms |
| Latence totale P95 | Question → réponse complète | < 5 s |

Jeu de test (« Golden Dataset ») : 30 à 50 questions réelles d'étudiants, chacune associée au document
et à la page qui contiennent la réponse.

## 6. Risques et garde-fous

- **Hallucinations :** le LLM reçoit uniquement les passages retrouvés, avec la consigne de répondre
  « Les documents officiels ne permettent pas de répondre à cette question. » si l'information est absente.
  Dans ce cas aucune source n'est affichée.
- **Injection de prompt :** la consigne système demande d'ignorer toute instruction contenue dans la
  question ou les extraits ; les extraits sont délimités et numérotés.
- **Documents obsolètes :** réindexation par empreinte SHA-256 ; le titre et la page sont toujours affichés
  pour que l'étudiant vérifie.
- **Secrets :** uniquement dans `.env` (ignoré par Git), modèle fourni dans `.env.example`.
- **Données personnelles :** mots de passe hachés (bcrypt), conversations visibles uniquement par leur
  auteur.
