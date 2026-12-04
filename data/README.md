# Corpus documentaire

Déposez ici les **documents officiels de l'école au format PDF** (20 à 50 documents) :
règlement des études, règlement intérieur, procédures de la scolarité, calendrier universitaire,
conditions d'absence et de rattrapage, guides d'inscription…

```
data/
└── raw/
    ├── reglement_des_etudes.pdf
    ├── calendrier_universitaire_2026_2027.pdf
    └── ...
```

- Les PDF doivent contenir du **texte** (pas seulement des images scannées), sinon ils sont ignorés.
- Le nom du fichier sert de titre affiché dans les sources : choisissez des noms explicites.
- Le plus simple : compte admin → **Documents** → **Choisir des PDF**. Le fichier est enregistré ici et
  indexé immédiatement.
- Fichiers copiés à la main dans ce dossier : `docker compose exec ai-service python -m app.cli`.
- Seuls les fichiers nouveaux ou modifiés sont réindexés (comparaison par empreinte SHA-256).

> Les PDF sont exclus de Git par défaut (`.gitignore`). Si les documents sont publics, retirez la règle
> `data/raw/**/*.pdf` pour les versionner.
