#!/usr/bin/env bash
# Remet CampusBot à zéro : base vide, 0 document, 2 comptes (mot de passe Password123!)
set -euo pipefail
cd "$(dirname "$0")/../.."
rm -f data/raw/*.pdf
docker compose exec -T db psql -q -U campusbot -d campusbot -c "TRUNCATE messages, conversations, users, chunks, documents RESTART IDENTITY CASCADE;"
docker compose exec -T redis redis-cli FLUSHALL >/dev/null
docker compose restart ai-service backend >/dev/null 2>&1
echo -n "Redémarrage"; until [ "$(docker inspect -f '{{.State.Health.Status}}' projet-federateur-campusbot-ai-service-1)" = healthy ]; do echo -n .; sleep 3; done; sleep 2; echo
B=http://localhost:14000/api
curl -sf -XPOST $B/auth/register -H 'content-type: application/json' -d '{"email":"admin@ecole.tn","password":"Password123!","fullName":"Admin École"}' >/dev/null
curl -sf -XPOST $B/auth/register -H 'content-type: application/json' -d '{"email":"etudiant@ecole.tn","password":"Password123!","fullName":"Sarra Ben Ali"}' >/dev/null
echo "OK : base vide, comptes admin@ecole.tn et etudiant@ecole.tn (Password123!)"
