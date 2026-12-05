#!/usr/bin/env sh
# Déploie CampusBot sur le cluster courant (kubectl config current-context).
#   cp k8s/secret.example.env k8s/secret.env   # puis remplir
#   ./k8s/deploy.sh
set -eu
cd "$(dirname "$0")/.."

if [ ! -f k8s/secret.env ]; then
  echo "k8s/secret.env manquant : cp k8s/secret.example.env k8s/secret.env" >&2
  exit 1
fi

kubectl apply -f k8s/namespace.yaml
# Secrets et schéma SQL : créés (ou mis à jour) à partir des fichiers du dépôt
kubectl -n campusbot create secret generic campusbot-secrets --from-env-file=k8s/secret.env \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl -n campusbot create configmap db-init --from-file=database/init.sql \
  --dry-run=client -o yaml | kubectl apply -f -
kubectl apply -k k8s

kubectl -n campusbot rollout status statefulset/db --timeout=5m
kubectl -n campusbot rollout status deployment/ai-service --timeout=15m
kubectl -n campusbot rollout status deployment/backend --timeout=5m
kubectl -n campusbot get pods,svc,ingress,hpa
