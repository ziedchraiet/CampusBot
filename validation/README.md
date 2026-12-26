# Validation CampusBot

## `26dec/` · Validation du 26 décembre 2026

| Fichier | Contenu |
| :--- | :--- |
| `CampusBot_Validation_26dec.pptx` | Présentation (8 diapos), vidéo intégrée, script de chacun dans les notes |
| `CampusBot_Demo.mp4` | Vidéo de démonstration (2 min 27) : étudiant, admin, Swagger, PoC, GitHub Actions |
| `Checklist_jour_J.md` | Déroulé, répartition de la parole, plan B |

## `demo_live/` · Démo en direct, pas à pas

1. Lancer l'application : `docker compose up -d` (attendre `ai-service` *healthy*).
2. Repartir de zéro : `./validation/demo_live/reset_demo.sh`
   (base vide, 0 document, comptes `admin@ecole.tn` et `etudiant@ecole.tn`, mot de passe `Password123!`).
3. Ouvrir `Demo_live_etapes.html` et suivre les 15 étapes : questions à taper, PDF à uploader, réponse attendue.

Les PDF à uploader sont rangés par étape dans `PDF_a_uploader/`.
`Questions_de_test.md` contient d'autres questions avec leur réponse attendue.

## `seance3/` · Livrable de la séance 3

Présentation de la démo de la brique IA et discours associé.
