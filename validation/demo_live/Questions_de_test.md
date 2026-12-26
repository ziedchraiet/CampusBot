# Questions de test pour les PDF de démonstration

Envoyez les PDF depuis l'application : compte admin → **Documents** → **Choisir des PDF**.

## Questions simples (réponse dans une seule phrase)

| Question | Réponse attendue | Source |
| :--- | :--- | :--- |
| Quelle est la date limite pour candidater à une mobilité à l'étranger ? | 15 février 2027 à 23h59 | Guide mobilité, p. 1 |
| Combien coûte un duplicata de carte d'étudiant ? | 20 dinars, délai de 10 jours ouvrables | Procédures scolarité, p. 1 |
| Combien de pages puis-je imprimer gratuitement ? | 300 pages par semestre | Charte informatique, p. 1 |
| Combien de membres faut-il pour créer un club ? | Au moins 7 étudiants | Vie associative, p. 1 |
| Quelle est la taille de mon espace de stockage personnel ? | 50 Go | Charte informatique, p. 1 |

## Questions avec raisonnement (il faut appliquer une règle)

| Question | Réponse attendue | Source |
| :--- | :--- | :--- |
| J'ai 12,5 de moyenne et un niveau B2 en français, puis-je partir à l'Université Laval ? | Non : le Canada exige au moins 14/20 | Guide mobilité, p. 2 |
| Je suis en 1re année, puis-je partir un semestre en Espagne ? | Non, pour les études ; c'est possible seulement pour le stage ouvrier | Guide mobilité, p. 1 |
| J'ai imprimé 400 pages ce semestre, combien je paie ? | 100 pages × 0,050 = 5 dinars | Charte informatique, p. 1 |
| J'ai eu 12,8 en 1re année, puis-je changer de filière ? | Non : il faut au moins 13/20 à la session principale | Procédures scolarité, p. 1 |
| Mon frère peut-il retirer mon diplôme avec une procuration ? | Non : retrait en personne uniquement (ou envoi recommandé, 40 dinars, si je réside à l'étranger) | Procédures scolarité, p. 1 |
| Notre club scientifique reçoit combien en novembre au maximum ? | 60 % de 3 000 = 1 800 dinars | Vie associative, p. 1 |
| Je me suis trompé 5 fois de mot de passe, que se passe-t-il ? | Compte bloqué 30 minutes | Charte informatique, p. 1 |

## Questions qui croisent deux documents

| Question | Réponse attendue |
| :--- | :--- |
| Est-ce que présider un club m'aide à partir en mobilité ? | Oui : l'engagement associatif vaut 10 points sur 100 dans le classement (Vie associative p. 2 et Guide mobilité p. 1) |
| Pendant ma mobilité, est-ce que je paie les frais de l'université d'accueil ? | Non : je paie seulement mes frais habituels à l'école (Guide mobilité p. 2) |

## Questions en anglais

| Question | Réponse attendue |
| :--- | :--- |
| What is the deadline to apply for an exchange semester? | February 15, 2027 |
| How much does it cost to replace a lost student card? | 20 dinars |

## Questions hors des documents (le bot doit refuser)

- Quel est le mot de passe du wifi de l'école ?
- Quels sont les horaires de la bibliothèque ?
- Quel est le montant de la bourse Erasmus ? (le guide dit qu'il est fixé par l'agence nationale, sans montant)

## Cas limite : PDF scanné

Envoyez `Document_scanne_sans_texte.pdf`. Il doit être **refusé** avec le message « aucun texte
(PDF scanné ?) », et les autres documents restent intacts.
