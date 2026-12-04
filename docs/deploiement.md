# Déploiement en ligne (démo S7)

CampusBot tourne sur n'importe quel serveur Linux avec Docker. Caddy obtient automatiquement un
certificat HTTPS (Let's Encrypt) ; seuls les ports 80 et 443 sont ouverts.

## 1. Serveur

| Besoin | Minimum | Conseillé |
| :--- | :---: | :---: |
| Mémoire | 2 Go | 4 Go (modèle d'embeddings + reranker) |
| Disque | 15 Go | 25 Go |
| Système | Ubuntu 22.04 / 24.04 | |

Offres gratuites pour étudiants :

- **Azure for Students** : 100 $ de crédit, sans carte bancaire (adresse e-mail de l'école).
  Une VM `B2s` (2 vCPU, 4 Go) suffit.
- **GitHub Student Developer Pack** : crédit DigitalOcean (Droplet 4 Go).
- **Oracle Cloud Always Free** : VM ARM jusqu'à 24 Go, gratuite sans limite de durée (carte
  bancaire demandée à l'inscription, non débitée).

Ouvrir les ports **22, 80 et 443** dans le pare-feu du fournisseur.

## 2. Nom de domaine

Sans nom de domaine, utiliser [sslip.io](https://sslip.io) : `20.50.10.5.sslip.io` pointe
automatiquement vers l'adresse IP `20.50.10.5`.

## 3. Installation

```bash
# Sur le serveur
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER && newgrp docker

git clone https://github.com/abbassi-ahmed/projet-federateur-campusbot.git
cd projet-federateur-campusbot
cp .env.example .env
nano .env
```

Dans `.env`, changer **obligatoirement** :

- `POSTGRES_PASSWORD` et `JWT_SECRET` (générer avec `openssl rand -hex 32`) ;
- `LLM_API_KEY` (clé Groq) ;
- `ADMIN_EMAILS` (compte de la scolarité) ;
- `DOMAIN`, par exemple `20.50.10.5.sslip.io`.

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.yml -f docker-compose.prod.yml ps
```

L'application est disponible sur `https://<DOMAIN>`. Créer le compte admin (adresse de
`ADMIN_EMAILS`), puis ajouter les PDF depuis **Documents**.

## 4. Mise à jour

```bash
git pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

Les données (base, PDF dans `data/raw`, certificats) sont conservées.

## 5. Sauvegarde

```bash
docker compose exec db pg_dump -U campusbot campusbot | gzip > sauvegarde-$(date +%F).sql.gz
tar czf documents-$(date +%F).tar.gz data/raw
```

## Sécurité en production

- La base, le service IA et le backend ne sont pas exposés : seul Caddy (80/443) l'est.
- HTTPS obligatoire (redirection automatique), en-tête HSTS.
- Le fichier `.env` reste sur le serveur et n'est jamais commité.
- Changer la clé Groq si elle a été partagée.
