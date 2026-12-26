# CampusBot — Validation du samedi 26 décembre 2026

**Passage : 11h25 · 10 minutes · tous les trois présents · arriver à 11h15**
L'application doit être **déjà lancée** quand on commence : tout retard est retiré de nos 10 minutes.

---

## La veille au soir (ou le matin, avant de partir)

- [ ] Ordinateur chargé, chargeur dans le sac
- [ ] Docker Desktop lancé, puis :
  ```bash
  cd ~/Documents/Polytech/federateur/projet-federateur-campusbot
  git checkout main && git pull
  docker compose up -d --build
  docker compose ps          # 5 conteneurs « Up », dont 3 « healthy »
  ```
- [ ] Le partage de connexion du téléphone fonctionne (au cas où le Wi-Fi de l'école bloque Groq)
- [ ] Chacun a relu ses notes dans le PowerPoint (Affichage → Mode Présentateur)

## À 11h10 : préparer l'écran

1. `docker compose ps` : tout est « Up ».
2. Une question de test **avec le compte `etudiant@ecole.tn`** (pas Sarra) pour réveiller le LLM.
3. Vider le cache, pour que les réponses de la démo s'affichent mot par mot :
   ```bash
   docker compose exec redis redis-cli INCR campusbot:corpus_version
   ```
4. Ouvrir dans Chrome, **dans cet ordre** :

| Onglet | Adresse | Connecté en tant que |
| :--- | :--- | :--- |
| 1 | PowerPoint, diapo 1, mode présentateur | — |
| 2 | http://localhost:13000 | **sarra@ecole.tn** (étudiante, historique vide) |
| 3 | http://localhost:13000 (fenêtre privée) | **admin@ecole.tn** |
| 4 | http://localhost:13000/api/docs | — (Swagger) |
| 5 | https://github.com/abbassi-ahmed/projet-federateur-campusbot/actions | — |
| 6 | Le PDF `Reglement_des_etudes_2026-2027.pdf`, ouvert à la page 7 | — |

5. Fermer `.env` dans l'éditeur, couper les notifications (Ne pas déranger), zoom du navigateur à 125 %.
6. Le Finder est ouvert sur `validation_26dec/pdf_demo/`, pour l'envoi du PDF.

**Mot de passe de tous les comptes : `CampusBot2026!`**

## Déroulé (≈ 8 min 30 + questions)

Pas de démo en direct : **la vidéo de la diapo 4 est la démo**, commentée par les trois.

| Temps | Qui | Diapo | Contenu |
| :--- | :--- | :--- | :--- |
| 0:00–1:00 | **Mohamed Amine** | 1–2 | Titre, équipe, problème et solution |
| 1:00–2:10 | **Zied** | 3 | Architecture et choix techniques |
| 2:10–4:40 | **Les trois** | 4 | **Vidéo (2 min 27)** : Ahmed 0:00–0:57 (étudiant) · Zied 0:57–1:38 (admin) · Mohamed Amine 1:38–2:27 (Swagger, tests, GitHub Actions) |
| 4:40–5:55 | **Ahmed** | 5 | Le RAG en 4 étapes et les résultats mesurés |
| 5:55–7:10 | **Mohamed Amine** | 6 | CI, CD, CT |
| 7:10–8:00 | **Zied** | 7 | Qualité, sécurité, limites |
| 8:00–8:15 | **Ahmed** | 8 | Merci → questions |

Temps de parole : Mohamed Amine ≈ 3 min · Zied ≈ 2 min 40 · Ahmed ≈ 2 min 30.
Le texte exact de chacun est dans les **notes du PowerPoint**. Pendant la vidéo : les écrans bleus « Partie 1 / 2 / 3 » sont le signal pour changer de personne.

**Important :** le mail demande que **l'application soit lancée** au début. Même sans démo en direct, gardez-la ouverte (http://localhost:13000, compte sarra@ecole.tn) : si le prof veut tester une question lui-même, vous êtes prêts.

## Si le prof demande un essai en direct (à copier-coller)

```
Si j'abandonne le 5 novembre, est-ce que je suis remboursé ?
Can I enter the exam room if I arrive 40 minutes late?
Quel est le mot de passe du wifi de l'école ?
Quelle est la date limite pour candidater à une mobilité à l'étranger ?
```

Réponses vérifiées le 25/12 (avec le compte etudiant@ecole.tn) :

| Question | Réponse | Source | Temps |
| :--- | :--- | :--- | :--- |
| Remboursement | Non, seulement avant le 31 octobre | Règlement p. 7 | ≈ 1,0 s |
| Anglais | No, not admitted after 30 minutes | Règlement p. 3 | ≈ 1,2 s |
| Wifi | « Les documents officiels ne permettent pas de répondre… » | aucune | ≈ 0,8 s |
| Mobilité (après l'envoi) | 15 février 2027 à 23h59 | Guide mobilité p. 1 | < 1 s |
| PDF scanné | « Document refusé : aucun texte (PDF scanné ?) » | — | immédiat |

Question bonus si le prof en veut une autre : *« J'ai imprimé 400 pages ce semestre, combien je paie ? »* → 5 dinars (calcul fait par le modèle, Charte informatique p. 1).

## Documents chargés dans l'application

- Déjà indexés : Règlement des études (8 pages), Procédures de scolarité, Charte informatique, Guide de la vie associative
- À envoyer **en direct** par Zied : `pdf_demo/Guide_mobilite_internationale_2026-2027.pdf` et `pdf_demo/Document_scanne_sans_texte.pdf`

**Après une répétition,** supprimer à nouveau le guide de mobilité (Documents → Supprimer), pour pouvoir le renvoyer en direct.

## Plan B

| Problème | Solution |
| :--- | :--- |
| La vidéo ne se lance pas dans PowerPoint | Ouvrir `CampusBot_Demo.mp4` directement (double-clic, QuickTime) |
| Le Wi-Fi bloque Groq / réponse « service saturé » | Partage de connexion du téléphone. Sinon, le mode « dégradé » affiche quand même les passages : le présenter comme une fonctionnalité de robustesse |
| Réponse lente (> 5 s) | Quota gratuit Groq (≈ 5 questions/min) : attendre 15 s, ne pas enchaîner les questions |
| Un conteneur est arrêté | `docker compose up -d` puis `docker compose ps` |
| L'admin ne voit pas « Documents » | Se reconnecter avec admin@ecole.tn |
| Le Swagger du service IA (`:18000/docs`) reste blanc | Il charge ses fichiers depuis Internet (jsdelivr) : montrer celui du backend (`/api/docs`, 100 % local) ou la vidéo |
| Le prof veut voir le PoC en terminal | `cd ai-service && source .venv/bin/activate && python poc_inference.py --edge` |
| Le prof veut voir la CT en local | `cd ai-service && python -m app.quality_gate` (≈ 30 s, sans LLM) |

## Ce qui est prêt dans le dépôt (version v1.0.0, branche main)

- Application complète : React, Express, FastAPI, PostgreSQL + pgvector, Redis, streaming SSE
- Swagger : backend `/api/docs`, service IA `:18000/docs`
- CI (lint, typage, 108 + 28 tests, Kubernetes), CD (images ghcr.io, déploiement SSH), CT (qualité du RAG)
- Docs : `docs/architecture.md`, `evaluation.md`, `ai_benchmark.md`, `ci_cd_ct.md`, `kubernetes.md`, `deploiement.md`
