# Évaluation du RAG

Évaluation réalisée le 04/12/2026 avec `python -m app.evaluation` (voir le README pour la
relancer). Résultats bruts : `data/eval/` (non versionné).

## Méthode

**Jeu de test** : [`ai-service/evaluation/questions.json`](../ai-service/evaluation/questions.json),
43 questions sur un règlement des études **fictif** de 8 pages (43 articles, 5 tableaux, un
calendrier) : [`evaluation/corpus/`](../ai-service/evaluation/corpus/).

- 37 questions ont une réponse dans le document. Pour chacune, on note la **phrase de référence**
  qui contient la réponse et les **éléments attendus** dans la réponse (ex. « 15 octobre », « 50 »).
  Plusieurs questions demandent d'appliquer une règle à un cas (« j'ai 9 dans l'UE et 11 au
  semestre », « j'abandonne le 5 novembre »).
- 6 questions sont **hors corpus** (horaires de la bibliothèque, mot de passe du wifi…) : le bot
  doit refuser de répondre.

**Mesures**

| Mesure | Définition |
| :--- | :--- |
| Recall@k | Un passage contenant la phrase de référence est dans les k premiers résultats |
| MRR@10 | Moyenne de 1 / rang du premier passage pertinent |
| Réponse exacte | Tous les éléments attendus sont présents et le bot n'a pas refusé |
| Refus correct | Le bot répond « Les documents officiels ne permettent pas de répondre… » hors corpus |
| Citation correcte | Au moins une citation [n] de la réponse pointe vers un passage pertinent |
| Faithfulness | LLM juge (`openai/gpt-oss-20b`) : part des affirmations appuyées par les extraits (0 à 1), méthode inspirée de Ragas |
| Answer relevance | LLM juge : la réponse répond-elle directement à la question (0 à 1) |

Le corpus indexé compte 3 documents (le règlement + 2 petits documents de test), soit 34 passages.

## 1. Recherche des passages

| Configuration | Recall@1 | Recall@3 | Recall@5 | MRR@10 | Latence P50 |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Sens seul (pgvector) | 46 % | 76 % | 84 % | 0,62 | 14 ms |
| Mots-clés seuls (BM25) | 65 % | 89 % | 92 % | 0,76 | < 1 ms |
| Hybride (RRF) | 54 % | 81 % | 92 % | 0,71 | 15 ms |
| **Hybride + reranker** | **81 %** | **97 %** | **100 %** | **0,89** | 365 ms |

Reranker : `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (multilingue), appliqué aux 10 meilleurs
candidats de la recherche hybride.

**Choix du reranker** (mêmes questions) :

| Reranker | Candidats reclassés | Recall@5 | MRR@10 | Latence P50 (CPU) |
| :--- | ---: | ---: | ---: | ---: |
| `BAAI/bge-reranker-base` | 20 | 97 % | 0,87 | 2 542 ms |
| `mmarco-mMiniLMv2-L12` (multilingue) | 20 | 100 % | 0,89 | 1 161 ms |
| **`mmarco-mMiniLMv2-L12` (multilingue)** | **10** | **100 %** | **0,89** | **345 ms** |

Le modèle multilingue est meilleur sur le français et deux fois plus rapide ; reclasser 10
candidats au lieu de 20 garde la même qualité pour une latence divisée par trois. C'est la
configuration par défaut (`RERANKER_ENABLED=true`, `RETRIEVAL_CANDIDATES=10`).

## 2. Réponses générées

Configuration : hybride + reranker, 5 passages envoyés au LLM `openai/gpt-oss-120b` (Groq).

| Métrique | Résultat | Objectif (fiche de cadrage) |
| :--- | ---: | ---: |
| Réponses exactes | 100 % (37/37) | |
| Refus corrects hors corpus | 100 % (6/6) | |
| Citation vers le bon passage | 100 % | |
| Faithfulness | 1,00 | ≥ 0,85 ✅ |
| Answer relevance | 1,00 | ≥ 0,80 ✅ |
| Recall@5 | 100 % | ≥ 80 % ✅ |
| Latence totale P50 / P95 | 1,2 s / 2,9 s | P95 < 5 s ✅ |
| Temps avant le premier mot (streaming) | ≈ 0,9 s | < 800 ms ❌ |

### Ce que l'évaluation a permis de corriger

| Version des consignes | Exactes | Faithfulness | Problème observé |
| :--- | ---: | ---: | :--- |
| 1. Consignes de départ | 97 % | 0,97 | Le modèle a inventé une année (« 15 octobre 2023 ») et oublié le plafond de 12/20 |
| 2. + « n'ajoute aucun chiffre absent des extraits, donne la règle complète » | 95 % | 1,00 | Trop prudent : 2 refus à tort (seuil d'absences, remboursement après le 31 octobre) |
| 3. + « applique la règle à la situation de l'étudiant au lieu de refuser » | **100 %** | **1,00** | — |

L'erreur de la version 1 (année inventée) n'était pas visible avec les mots-clés : c'est le LLM
juge qui l'a détectée.

### Temps avant le premier mot

Mesuré sur les traces enregistrées (requêtes « à chaud ») : environ 350 ms de recherche
(dont ~330 ms de reranking sur CPU) puis 450 à 600 ms avant le premier mot du LLM, soit ≈ 0,9 s.
L'objectif de 800 ms n'est pas atteint. Pistes :

- désactiver le reranker (`RERANKER_ENABLED=false`) : ≈ 0,6 s, mais Recall@5 passe de 100 % à 92 % ;
- serveur avec GPU, ou reranker plus petit ;
- modèle de génération sans phase de raisonnement.

Nous gardons le reranker : une réponse juste un peu plus tard vaut mieux qu'une réponse rapide
fondée sur un mauvais passage. Le premier mot apparaît en moins d'une seconde et la réponse
complète en 1,2 s en médiane.

## Limites

- **Corpus fictif et petit** (34 passages) : avec 20 à 50 vrais PDF, les scores de recherche
  baisseront. L'évaluation est à refaire sur le corpus réel.
- **Questions rédigées par l'équipe** à partir du document : elles reprennent souvent ses mots,
  ce qui avantage BM25. Il faudra ajouter de vraies questions d'étudiants, formulées autrement.
- **LLM juge** : un modèle de la même famille note les réponses ; c'est une estimation, pas une
  relecture humaine.
- **Réponse exacte** vérifiée par mots-clés : une réponse peut contenir les bons chiffres et être
  mal formulée (d'où le LLM juge en complément).
