# Évaluation du RAG

Évaluation réalisée le 05/12/2026 avec `python -m app.evaluation` (voir le README pour la
relancer). Résultats bruts : `data/eval/` (non versionné).

## Méthode

**Jeu de test** : [`ai-service/evaluation/questions.json`](../ai-service/evaluation/questions.json),
58 questions sur un règlement des études **fictif** de 8 pages (43 articles, 5 tableaux, un
calendrier) : [`evaluation/corpus/`](../ai-service/evaluation/corpus/).

- 37 questions ont une réponse dans le document. Pour chacune, on note la **phrase de référence**
  qui contient la réponse et les **éléments attendus** dans la réponse (ex. « 15 octobre », « 50 »).
  Plusieurs questions demandent d'appliquer une règle à un cas (« j'ai 9 dans l'UE et 11 au
  semestre », « j'abandonne le 5 novembre »).
- 6 questions sont **hors corpus** (horaires de la bibliothèque, mot de passe du wifi…) : le bot
  doit refuser de répondre.
- 15 questions sont **en anglais** (13 avec réponse, 2 hors corpus, identifiants `E…`), alors que
  le corpus est en français (US-09).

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

Questions en français (37) :

| Configuration | Recall@1 | Recall@3 | Recall@5 | MRR@10 | Latence P50 |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Sens seul (pgvector) | 46 % | 76 % | 84 % | 0,62 | 14 ms |
| Mots-clés seuls (BM25) | 65 % | 89 % | 92 % | 0,76 | < 1 ms |
| Hybride (RRF) | 54 % | 81 % | 92 % | 0,71 | 15 ms |
| **Hybride + reranker** | **81 %** | **97 %** | **100 %** | **0,89** | 365 ms |

Reranker : `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (multilingue), appliqué aux 10 meilleurs
candidats de la recherche hybride.

**Choix du reranker** (mêmes questions) :

Questions en anglais (13), après traduction en français (voir § 3) :

| Configuration | Recall@1 | Recall@5 | MRR@10 |
| :--- | ---: | ---: | ---: |
| Sens seul (pgvector) | 23 % | 77 % | 0,46 |
| Mots-clés seuls (BM25) | 46 % | 85 % | 0,65 |
| Hybride (RRF) | 31 % | 85 % | 0,54 |
| **Hybride + reranker** | **69 %** | **92 %** | **0,76** |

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

| Métrique | Français | Anglais | Objectif (fiche de cadrage) |
| :--- | ---: | ---: | ---: |
| Réponses exactes | 100 % (37/37) | 100 % (13/13) | |
| Refus corrects hors corpus | 100 % (6/6) | 100 % (2/2) | |
| Citation vers le bon passage | 100 % | 85 à 92 % | |
| Faithfulness | 1,00 | 0,95 à 1,00 | ≥ 0,85 ✅ |
| Answer relevance | 1,00 | 1,00 | ≥ 0,80 ✅ |
| Recall@5 | 100 % | 92 % | ≥ 80 % ✅ |

Latence totale (58 questions) : **P50 0,9 s, P95 2,0 s** (objectif P95 < 5 s ✅). Temps avant le
premier mot : 0,6 à 1,0 s en français, 1,0 à 1,7 s en anglais (traduction) — objectif < 800 ms
atteint seulement en partie ❌ (voir plus bas).

Les réponses du LLM ne sont pas identiques d'une exécution à l'autre : pour l'anglais, nous donnons
la fourchette observée sur 2 exécutions de la version finale.

### Ce que l'évaluation a permis de corriger

| Version des consignes | Exactes | Faithfulness | Problème observé |
| :--- | ---: | ---: | :--- |
| 1. Consignes de départ | 97 % | 0,97 | Le modèle a inventé une année (« 15 octobre 2023 ») et oublié le plafond de 12/20 |
| 2. + « n'ajoute aucun chiffre absent des extraits, donne la règle complète » | 95 % | 1,00 | Trop prudent : 2 refus à tort (seuil d'absences, remboursement après le 31 octobre) |
| 3. + « applique la règle à la situation de l'étudiant au lieu de refuser » | **100 %** | **1,00** | — |

L'erreur de la version 1 (année inventée) n'était pas visible avec les mots-clés : c'est le LLM
juge qui l'a détectée.

### Temps avant le premier mot

**Un défaut trouvé grâce aux traces** : quand un étudiant restait quelques secondes sans poser de
question, la réponse suivante commençait après 4 à 5 s. Cause : le client HTTP arrêtait de lire le
flux du LLM au message `[DONE]`, sans lire la fin ; la connexion était alors fermée au lieu d'être
réutilisée, et chaque réponse repayait une nouvelle connexion TLS au fournisseur (jusqu'à 4 s
depuis Docker Desktop). Correction : lire le flux jusqu'au bout, garder les connexions 60 s et
ouvrir la connexion au démarrage. Un test vérifie que le flux est lu en entier.

Mesures après correction (questions espacées de 15 s, comme de vrais utilisateurs) : environ
350 ms de recherche (dont ~330 ms de reranking sur CPU) puis 250 à 600 ms avant le premier mot du
LLM, soit **0,6 à 1,0 s**. L'objectif de 800 ms est atteint pour une partie des questions seulement.
Pistes :

- désactiver le reranker (`RERANKER_ENABLED=false`) : ≈ 0,6 s, mais Recall@5 passe de 100 % à 92 % ;
- serveur avec GPU, ou reranker plus petit ;
- modèle de génération sans phase de raisonnement.

Nous gardons le reranker : une réponse juste un peu plus tard vaut mieux qu'une réponse rapide
fondée sur un mauvais passage. Le premier mot apparaît en moins d'une seconde et la réponse
complète en 1,2 s en médiane.

## 3. Questions en anglais (US-09)

Le corpus est en français. Quatre versions ont été mesurées sur les 15 questions en anglais
(configuration hybride + reranker, sauf la version 1\*) :

| Version | Réponses exactes | Recall@5 | Problème observé |
| :--- | ---: | ---: | :--- |
| 1. Consigne « réponds dans la langue de la question » | 54 %\* | 85 %\* | Réponses en français ; refus à tort quand il faut raisonner (« drop out » ↔ « abandon ») |
| 2. + langue imposée par le code, refus traduit en anglais | 77 % | 85 % | BM25 ne relie pas « refund » à « remboursement » ; 2 passages non retrouvés |
| 3. + traduction de la question avant la recherche | 85 à 100 % | 85 à 92 % | En test réel, « Can I get a refund if I drop out on November 5th? » refusé 4 fois sur 4 : posée en anglais, la question rend le modèle trop prudent |
| 4. + **la traduction est posée comme la question**, l'original sert seulement à fixer la langue de réponse | **100 %** (2 exécutions) | **92 %** | E08 : bonne réponse, mais justifiée par l'article sur l'exclusion (la phrase « Un seul redoublement est autorisé » n'est pas retrouvée) |

\* Version 1 mesurée par erreur avec la recherche hybride **sans** reranker : elle n'est pas
directement comparable aux suivantes, mais montre les deux défauts corrigés ensuite.

**Version finale** : une question détectée comme anglaise est traduite en français par un petit
modèle (`openai/gpt-oss-20b`, ~300 ms) avec le vocabulaire du règlement (« repeat a year » →
« redoublement »). La recherche utilise la traduction, et le LLM reçoit la traduction comme
question, avec l'original en anglais pour répondre en anglais. Si la traduction échoue, on cherche avec la question d'origine.
Les questions en français ne sont pas traduites (aucun coût supplémentaire).

## 4. Cache des réponses (Redis)

Une question déjà posée (même texte, à la casse et à la ponctuation près) est servie depuis Redis
en quelques millisecondes, sans recherche ni appel au LLM : le quota gratuit de Groq (8 000 jetons
par minute) est préservé. La clé contient la version du corpus, le modèle et les consignes : envoyer
ou supprimer un document invalide toutes les réponses. Les réponses servies par le cache sont
marquées `cached` dans les traces et comptées dans le panneau Statistiques. Si Redis tombe, le
service répond normalement, sans cache.

Seules les réponses fondées sur des sources sont mises en cache, jamais les refus : le test réel
de la version 3 a montré qu'un refus à tort aurait été resservi pendant 24 h. Mesure en conditions
réelles (backend → service IA) : **1 245 ms** pour la première question, **47 ms** pour la même
question reformulée en minuscules sans point d'interrogation, 0 jeton consommé.

## Limites

- **Corpus fictif et petit** (34 passages) : avec 20 à 50 vrais PDF, les scores de recherche
  baisseront. L'évaluation est à refaire sur le corpus réel.
- **Questions rédigées par l'équipe** à partir du document : elles reprennent souvent ses mots,
  ce qui avantage BM25. Il faudra ajouter de vraies questions d'étudiants, formulées autrement.
- **LLM juge** : un modèle de la même famille note les réponses ; c'est une estimation, pas une
  relecture humaine.
- **Réponse exacte** vérifiée par mots-clés : une réponse peut contenir les bons chiffres et être
  mal formulée (d'où le LLM juge en complément).
