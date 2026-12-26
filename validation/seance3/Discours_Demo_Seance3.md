# CampusBot — Discours de la démo live (Séance 3, 4 minutes)

Support : `CampusBot_Seance3_Demo_Brique_IA.pdf` (7 slides). Le terminal est l'élément principal :
les slides 1 à 4 servent d'introduction, la 5 sert de secours, les slides 6 et 7 servent à conclure.

Répartition proposée (à adapter) :

- **Zied** : minute 1 (contexte, donnée source)
- **Ahmed** : minutes 2 et 3 (exécution live, il tient le clavier)
- **Mohamed Amine** : minute 4 (cas limites, chiffres)

---

## Avant de passer (5 minutes avant)

```bash
cd projet-federateur-campusbot/ai-service
source .venv/bin/activate            # ou : python -m venv .venv && pip install -r requirements.txt
python poc_inference.py -q "test"     # charge les modèles et vérifie la clé Groq
clear
```

- Terminal en **grande police** (Cmd + plusieurs fois), fond sombre.
- Le PDF `data/raw/Reglement_des_etudes_2026-2027.pdf` est ouvert **à la page 7**, dans une autre fenêtre.
- **Ne lancez pas le benchmark juste avant** : le quota gratuit de Groq est de 8 000 jetons par minute
  (environ 5 questions). Les deux commandes de la démo restent en dessous.
- Si le Wi-Fi tombe : montrez la slide 5 (vraie sortie du 19/12) et lancez quand même `--edge`.
  Les cas limites 1, 2 et 4 marchent sans réseau, et le 5 montre justement la panne du LLM.

---

## Minute 1 — Contexte et donnée source (Zied) · slides 1 et 2

> Bonjour. Nous sommes l'équipe CampusBot : Ahmed, Mohamed Amine et moi, Zied.
>
> Le problème de départ : les étudiants posent toujours les mêmes questions à la scolarité. Les
> absences, le rattrapage, les frais… La réponse existe toujours, mais elle est cachée dans des PDF
> de plusieurs pages.
>
> Notre brique IA est un **RAG** : elle cherche les bons passages dans les documents officiels, puis
> un LLM rédige la réponse **en citant le document et la page**.
>
> *(montrer le PDF ouvert à la page 7)* Voici notre donnée réelle : le règlement des études, page 7,
> article 41. « En cas d'abandon notifié avant le 31 octobre, 70 % des frais sont remboursés.
> Aucun remboursement après cette date. »
>
> Notre question test sera : « Si j'abandonne le 5 novembre, est-ce que je suis remboursé ? » Elle
> est volontairement difficile : aucune phrase du document ne répond directement. Le modèle doit
> **comparer une date à un délai**.

*(slide 3, 10 secondes)* Le pipeline suit les 4 étapes du cours : entrée validée, recherche hybride
avec reranking, LLM, puis validation Pydantic avec mesure de la latence.

---

## Minutes 2 et 3 — Exécution live (Ahmed)

```bash
python poc_inference.py --nominal
```

Pendant le chargement (5 à 8 s) :

> Le script est autonome : pas de base de données, pas de serveur. Il lit les 3 PDF de `data/raw`,
> les découpe en 34 passages et calcule leurs embeddings en mémoire. C'est **exactement le même
> code** que notre API : seul PostgreSQL est remplacé par un index en mémoire. La clé Groq est lue
> dans le fichier `.env`, jamais dans le code.

**Test 1 (remboursement) :**

> Réponse : **non**, car le 5 novembre est après le 31 octobre. Le modèle a bien appliqué la règle.
> Il cite **[1]** : règlement des études, **page 7**, c'est l'article qu'on vient de voir.
>
> En dessous, le JSON validé par notre classe Pydantic **AIAnalysisResult** : le statut `answered`,
> la langue, les citations avec document, page et extrait, la confiance entre 0 et 1, et les
> mesures.
>
> **Latence : environ 700 ms au total**, dont environ 250 ms de recherche et 500 ms de LLM. On est
> très en dessous des 5 secondes.

**Test 2 (stage) :**

> Deuxième question : la durée du stage de fin d'études. La réponse vient d'un **autre document**,
> le guide des stages : 16 semaines minimum, page 1. La recherche trouve le bon fichier toute seule.

**Test 3 (anglais) :**

> Troisième question, **en anglais** : « Can I enter the exam room if I arrive 40 minutes late? »
> Les documents sont en français. On traduit d'abord la question pour la recherche, puis le modèle
> répond en anglais : non, la limite est de 30 minutes. La source reste la page 3 du règlement.

*(slide 4, si le temps le permet, 15 secondes)*

> Le schéma ne fait pas confiance au LLM. Si le modèle cite un passage [9] qu'on ne lui a jamais
> donné, la sortie est **rejetée**. Une réponse trouvée doit citer au moins une source, et un refus
> n'en cite aucune.

---

## Minute 4 — Cas limites et conclusion (Mohamed Amine)

```bash
python poc_inference.py --edge
```

> Maintenant, la robustesse. Cinq cas limites, et le script ne plante jamais :
>
> 1. **Question vide** : refusée en 1 ms par Pydantic, avant d'appeler le modèle. On renvoie un JSON
>    d'erreur propre, `INVALID_INPUT`.
> 2. **Question de 5 000 caractères** : refusée aussi, la limite est de 1 000.
> 3. **Question hors des documents**, le mot de passe du Wi-Fi : le bot répond « les documents ne
>    permettent pas de répondre ». Aucune source, rien d'inventé.
> 4. **PDF corrompu et PDF vide** : ignorés avec la raison, les autres documents restent indexés.
> 5. **LLM trop lent** : on force un timeout de 1 ms. Au lieu de bloquer, on renvoie un résultat
>    `degraded` avec les 5 passages les plus pertinents. L'étudiant a toujours quelque chose.

*(slide 7)*

> Sur 10 questions réelles : **660 ms de latence moyenne, 805 ms au maximum, 10 sorties sur 10
> valides et 10 réponses justes**, avec la bonne page. Tout est dans `docs/ai_benchmark.md`, et la
> classe `AIService` est prête pour la séance 4. Merci, nous sommes prêts pour vos questions.

---

## Questions probables de l'enseignant (30 s)

**Pourquoi un RAG et pas un fine-tuning ?**
Les règlements changent chaque année. Avec un RAG, il suffit d'ajouter le nouveau PDF, sans
réentraîner. Et on peut citer la page, ce qu'un modèle fine-tuné ne sait pas faire.

**Comment évitez-vous les hallucinations ?**
Quatre mécanismes :

- le prompt impose de répondre seulement avec les extraits ;
- le refus est détecté ;
- le validateur rejette une citation inventée ;
- sur 58 questions de test, la faithfulness mesurée par un LLM juge est de 0,95 à 1.

**À quoi sert la confiance ?**
C'est le score du reranker ramené entre 0 et 1. Il est calibré sur notre jeu de test : le bon
passage obtient toujours au moins 0,64. Il mesure la pertinence du passage, pas la vérité de la
réponse.

**Pourquoi une recherche hybride ?**
Les embeddings trouvent le sens (« abandon » / « quitter l'école »). BM25 trouve les mots exacts
(« PFE », « 3e année »). La fusion RRF combine les deux, puis le reranker trie les 10 meilleurs
passages. Sur notre jeu de test, le Recall@5 atteint 100 % en français.

**Et si l'API Groq est en panne ou si le quota est atteint ?**
Le timeout est de 10 s. On fait un nouvel essai sur les erreurs 429 et 5xx. Ensuite, on renvoie un
résultat `degraded` avec les passages. En production, le cache Redis répond sans appeler le LLM
quand la question a déjà été posée.

**Coût ?**
Gratuit avec l'offre Groq. Une question consomme environ 1 300 jetons, soit environ 0,25 $ pour
1 000 questions au tarif payant.

**Et les données personnelles ?**
Les documents sont publics. Seule la question est envoyée au LLM, et la clé n'est jamais dans Git.

---

## Pour la séance 4 (déjà fait, sur `develop` via la PR #15)

| Livrable | Fichier |
| :--- | :--- |
| Service IA réutilisable | `ai-service/app/ai_service.py` : `AIService.analyze(QuestionInput) -> AIAnalysisResult` |
| Rapport de benchmark | `docs/ai_benchmark.md` |
| Dépendances figées | `ai-service/requirements.txt` (versions épinglées) |
| Script PoC | `ai-service/poc_inference.py` |
