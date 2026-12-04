# Choix de la base vectorielle : pgvector

## Options étudiées

| Critère | **pgvector** (PostgreSQL) | Qdrant | Milvus |
| :--- | :--- | :--- | :--- |
| Type | Extension de PostgreSQL | Base vectorielle dédiée (Rust) | Base vectorielle distribuée |
| Index ANN | HNSW, IVFFlat | HNSW | HNSW, IVF, DiskANN… |
| Volume adapté | jusqu'à quelques millions de vecteurs | dizaines de millions | milliards |
| Filtres sur métadonnées | SQL complet (JOIN, WHERE) | filtres riches (payload) | filtres scalaires |
| Services à déployer | **aucun en plus** (même base que l'application) | 1 conteneur en plus | plusieurs composants (etcd, MinIO…) |
| Transactions avec les données métier | oui (ACID) | non | non |

## Décision

Nous retenons **PostgreSQL 16 + pgvector** avec un index **HNSW** (distance cosinus) :

1. **Volume :** 20 à 50 PDF donnent quelques milliers de passages. pgvector répond en quelques
   millisecondes à ce volume ; la puissance de Milvus ou Qdrant n'apporterait rien de mesurable.
2. **Une seule base :** utilisateurs, conversations, documents et vecteurs vivent dans la même base.
   Un document et ses passages sont remplacés dans **une seule transaction**, sans risque de
   désynchronisation entre deux systèmes.
3. **Simplicité de déploiement :** un conteneur de moins à configurer, surveiller et sauvegarder
   (`pg_dump` sauvegarde tout).
4. **Jointures SQL :** les sources (titre du document, page) sont obtenues par un simple `JOIN`.

## Quand changer ?

Si le corpus dépasse plusieurs millions de passages, ou si la latence de recherche dépasse 100 ms,
nous migrerons vers **Qdrant** : le code d'accès est isolé dans `ai-service/app/repository.py`, seule
cette couche serait à réécrire.
