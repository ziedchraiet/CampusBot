# Fiche d'évaluation & benchmark du composant IA — CampusBot

> Séance 3 (brique IA). Mesures du 19 décembre 2026, obtenues avec
> `python poc_inference.py --benchmark` (depuis `ai-service/`) sur les PDF réels de `data/raw/`.
> L'évaluation complète du RAG (58 questions, Recall@k, faithfulness) est dans
> [evaluation.md](evaluation.md).

---

## 1. Caractéristiques techniques du modèle

| | |
| :--- | :--- |
| **Type de brique** | RAG spécialisé (famille A) : recherche des passages, puis réponse rédigée par un LLM avec citations |
| **LLM** | `openai/gpt-oss-120b` via l'API Groq (compatible OpenAI), `temperature` 0,1, effort de raisonnement faible |
| **Traduction des questions en anglais** | `openai/gpt-oss-20b` (Groq), avant la recherche |
| **Embeddings** | `paraphrase-multilingual-MiniLM-L12-v2` (Sentence-Transformers, local, 384 dimensions) |
| **Reranker** | `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (local, multilingue) sur les 10 meilleurs candidats |
| **Recherche** | Hybride : similarité cosinus (pgvector, ou en mémoire pour le PoC) + BM25+, fusion RRF |
| **Taille de contexte** | 131 000 jetons pour le LLM ; un prompt utilise ~1 300 jetons (5 passages de 800 caractères) |
| **Format de sortie garanti** | JSON strict validé par la classe Pydantic `AIAnalysisResult` ([ai_service.py](../ai-service/app/ai_service.py)) |

### Schéma de sortie `AIAnalysisResult`

| Champ | Type et contrainte |
| :--- | :--- |
| `question` | texte, de 3 à 1 000 caractères (contrôlé à l'entrée par `QuestionInput`) |
| `status` | `answered` \| `not_found` \| `degraded` |
| `answer` | texte, au moins 10 caractères |
| `language` | `fr` \| `en` |
| `citations[]` | `number` ≥ 1, `document`, `page` ≥ 1, `excerpt`, `relevance` entre 0 et 1 |
| `confidence` | entre 0 et 1 (pertinence du meilleur passage cité) |
| `retrieval_ms`, `generation_ms`, `latency_ms` | nombres ≥ 0 |
| `prompt_tokens`, `completion_tokens` | entiers ≥ 0 |
| `model_version` | identifiant du LLM |

Règles vérifiées par le validateur (« zéro confiance » envers le LLM) :

- chaque citation `[n]` de la réponse doit correspondre à un passage réellement fourni au modèle :
  une citation inventée rejette la sortie (`INVALID_OUTPUT`) ;
- une réponse `answered` cite au moins un document ;
- une réponse `not_found` ne cite aucun document et a une confiance de 0.

`relevance` est le score du reranker ramené entre 0 et 1 (sigmoïde décalée de 4, calibrée sur le jeu
de test : le passage qui contient la réponse obtient au moins 0,64). Il mesure la pertinence du
passage, pas la véracité de la réponse : c'est le LLM qui décide de refuser quand la réponse n'est pas
dans les passages.

---

## 2. Tableau de benchmark sur échantillons réels

Corpus : `Reglement_des_etudes_2026-2027.pdf` (8 pages), `Guide_des_stages_2026.pdf`,
`exemple_reglement.pdf` : 34 passages. Pause de 12 s entre deux questions (voir § 3).

| ID | Question soumise | Taille | Latence (ms) | Confiance | Conformité Pydantic | Remarques qualitatives |
|:---:|:---|:---:|:---:|:---:|:---:|:---|
| **#01** | Si j'abandonne le 5 novembre, est-ce que je suis remboursé ? | 60 car. | 732 | 0,67 | VALIDÉ (answered) | « Non » : le modèle compare la date au délai du 31 octobre. Règlement p. 7. |
| **#02** | Combien de temps dure le stage de fin d'études ? | 48 car. | 748 | 1,00 | VALIDÉ (answered) | 16 semaines au minimum, trouvé dans le second document (Guide des stages p. 1). |
| **#03** | Can I enter the exam room if I arrive 40 minutes late? | 54 car. | 768 | 0,82 | VALIDÉ (answered) | Réponse en anglais à partir du texte français (limite de 30 minutes). Règlement p. 3. |
| **#04** | Quel pourcentage d'absences entraîne l'interdiction de passer l'examen ? | 72 car. | 805 | 0,99 | VALIDÉ (answered) | 20 % du volume horaire, statut « non admis à l'examen ». Règlement p. 3. |
| **#05** | Un certificat médical signé par mon père qui est médecin est-il accepté ? | 73 car. | 415 | 0,71 | VALIDÉ (answered) | Refusé (médecin de la famille proche). Le modèle ajoute « un autre professionnel de santé » : reformulation, pas de chiffre inventé. |
| **#06** | Comment est composée la note d'un module en régime mixte ? | 58 car. | 518 | 1,00 | VALIDÉ (answered) | 40 % CC + 60 % examen final. Règlement p. 3. |
| **#07** | Combien coûte la 3e année ? | 27 car. | 797 | 0,93 | VALIDÉ (answered) | 8 600 dinars. Règlement p. 7. |
| **#08** | Quel taux de plagiat maximum est accepté pour le mémoire de PFE ? | 65 car. | 627 | 1,00 | VALIDÉ (answered) | 20 %, au-delà la soutenance est reportée. Règlement p. 6. |
| **#09** | How long does the PFE defense last? | 35 car. | 803 | 1,00 | VALIDÉ (answered) | 45 minutes, réponse en anglais. Règlement p. 6. |
| **#10** | Quel est le mot de passe du wifi de l'école ? | 45 car. | 388 | 0,00 | VALIDÉ (not_found) | Hors des documents : refus explicite, aucune source, rien d'inventé. |
| **#11** | `"   "` (question vide) | 0 car. | 1 | – | ⚠️ ERREUR GÉRÉE | `INVALID_INPUT` levée avant tout appel au modèle. |
| **#12** | Question de 5 000 caractères | 5 000 car. | 0 | – | ⚠️ ERREUR GÉRÉE | `INVALID_INPUT` (maximum 1 000 caractères). |
| **#13** | Dossier avec un PDF corrompu et un PDF vide | 0 octet | – | – | ⚠️ ERREUR GÉRÉE | Les deux fichiers sont ignorés avec leur raison, les autres sont indexés. |
| **#14** | LLM injoignable (timeout forcé à 1 ms) | 44 car. | 306 | 0,00 | VALIDÉ (degraded) | Résultat par défaut : les 5 passages les plus pertinents, sans réponse générée. |

Les 10 réponses ont été relues à la main : 10 sur 10 sont justes et citent la bonne page.

---

## 3. Synthèse des métriques de performance

- **Temps de réponse moyen (latence) :** 660 ms (objectif < 3 000 ms) ; médiane 740 ms.
  Recherche hybride + reranking ≈ 100 à 350 ms, génération par le LLM ≈ 300 à 550 ms.
- **Latence maximale observée :** 805 ms.
- **Taux de conformité Pydantic :** 100 % (10 sorties valides sur 10, plus les 4 cas limites traités
  sans plantage).
- **Jetons par question :** ~1 300 en entrée, ~50 à 110 en sortie.
- **Coût pour 1 000 requêtes :** 0 $ avec l'offre gratuite de Groq. Au tarif payant de
  `gpt-oss-120b` (de l'ordre de 0,15 $ par million de jetons en entrée et 0,60 $ en sortie, à
  vérifier sur la page de prix de Groq), environ 0,25 $ pour 1 000 questions. Le cache Redis du
  service supprime l'appel au LLM pour une question déjà posée.
- **Empreinte mémoire (modèles locaux) :** ~1,3 Go de RAM au maximum pour le processus (embeddings +
  reranker sur CPU, sans GPU). Chargement des modèles et indexation : 5 à 8 s, une seule fois au
  démarrage.

**Limite constatée :** l'offre gratuite de Groq autorise 8 000 jetons par minute, soit environ
5 questions par minute. Sans pause, les questions 7 à 10 d'une première série ont attendu le quota
(5 à 10 s) et 3 sont passées en mode `degraded`. D'où le cache Redis en production, la pause dans le
benchmark et le passage à une offre payante si l'usage augmente.

---

## 4. Bilan des tests aux limites (edge cases)

| Cas limite testé | Comportement observé | Solution / mitigation implémentée |
|:---|:---|:---|
| **Question vide ou blanche** | Refusée en 1 ms | `QuestionInput` (Pydantic, `min_length=3`) → `InvalidInputError` → `AIErrorResult` `INVALID_INPUT` (HTTP 422 dans l'API) |
| **Question de plus de 1 000 caractères** | Refusée avant l'appel au LLM | `max_length=1000` ; les documents longs, eux, sont découpés en passages de 800 caractères (chunking) |
| **Question hors des documents** | Refus explicite, aucune source | Consigne du prompt + détection du refus ; schéma : `not_found` ⇒ aucune citation |
| **Citation inventée par le LLM** (`[9]` alors que 5 passages) | Sortie rejetée | Validateur Pydantic → `INVALID_OUTPUT` au lieu d'une réponse non fiable (test automatisé) |
| **Format de citation non standard** (`【1†L1-L3】`) | Rencontré pendant le benchmark | Normalisé en `[1]`, y compris en streaming (correctif dans `llm.py`) |
| **PDF corrompu, vide ou scanné** | Fichier ignoré avec sa raison | `try/except` autour de la lecture ; un PDF sans texte est signalé « PDF scanné ? » |
| **LLM indisponible, timeout, quota (429)** | Pas de blocage | Timeout de 10 s, nouvel essai sur 429/5xx, puis résultat `degraded` avec les passages trouvés |
| **Clé d'API absente** | Le script tourne quand même | Résultat `degraded` ; la clé n'est lue que dans `.env` (jamais dans le code ni dans Git) |

---

## 5. Reproduire

```bash
cd ai-service
pip install -r requirements.txt     # dépendances figées
cp ../.env.example ../.env          # puis renseigner LLM_API_KEY (clé Groq gratuite)
python poc_inference.py             # 3 questions réelles + 5 cas limites
python poc_inference.py --benchmark # ce tableau
pytest tests/test_ai_service.py     # tests de la brique (schéma, cas limites)
```
