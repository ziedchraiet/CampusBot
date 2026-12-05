# Déploiement Kubernetes

Option « excellence » de la séance 7. Les manifests sont dans [`k8s/`](../k8s/) et validés
automatiquement dans la CI (kustomize + kubeconform, schémas Kubernetes 1.30).

## Architecture

```mermaid
flowchart LR
    U[Navigateur] --> I[Ingress NGINX<br/>campusbot.local]
    I -- /api --> B[backend<br/>Deployment ×2–6 + HPA]
    I -- / --> F[frontend<br/>Deployment ×2–4 + HPA]
    B --> A[ai-service<br/>Deployment ×1]
    B --> DB[(db<br/>StatefulSet + volume 5 Go)]
    A --> DB
    A --> R[(redis<br/>cache)]
    A --> L[LLM Groq]
```

| Fichier | Contenu |
| :--- | :--- |
| `namespace.yaml` | Namespace `campusbot` |
| `config.yaml` | ConfigMap : configuration non secrète (modèles, URL internes) |
| `postgres.yaml` | StatefulSet PostgreSQL 16 + pgvector, volume persistant, schéma monté depuis `database/init.sql` |
| `redis.yaml` | Cache Redis (64 Mo, sans persistance) |
| `ai-service.yaml` | Service IA, volumes pour les PDF et les modèles, sondes `startup` / `readiness` / `liveness` |
| `backend.yaml` | Backend Express ×2, HPA (CPU 70 %, 2 à 6 pods), PodDisruptionBudget |
| `frontend.yaml` | Interface nginx ×2, HPA (2 à 4 pods) |
| `ingress.yaml` | `/api` → backend (tampon désactivé pour le streaming SSE), `/` → frontend |
| `secret.example.env` | Modèle des secrets ; le vrai fichier `secret.env` n'est jamais commité |
| `deploy.sh` | Crée les secrets et le schéma SQL, applique les manifests, attend les pods |

## Choix

- **Secrets hors Git** : `deploy.sh` crée le Secret `campusbot-secrets` à partir de
  `k8s/secret.env` (ignoré par git). `DATABASE_URL` est construite dans le pod à partir du mot de
  passe (`$(POSTGRES_PASSWORD)`), il n'apparaît dans aucun fichier versionné.
- **Backend et frontend sans état** : plusieurs répliques et autoscaling (HPA). Un
  PodDisruptionBudget garde au moins un backend pendant une maintenance du cluster.
- **Service IA à une seule réplique**, volontairement : les PDF envoyés sont sur un volume
  `ReadWriteOnce`, et l'index BM25 est en mémoire (reconstruit par le pod qui reçoit le document).
  Pour plusieurs répliques, il faudrait stocker les PDF dans un stockage objet (S3 / MinIO) et
  l'index lexical dans PostgreSQL. Stratégie `Recreate` pour ne jamais monter le volume deux fois.
- **Premier démarrage** : le service IA télécharge ~1 Go de modèles ; la sonde `startupProbe`
  lui laisse 10 minutes. Les modèles restent sur le volume `hf-cache`.
- **Sécurité** : conteneurs non root (`runAsNonRoot`), `allowPrivilegeEscalation: false`, limites
  mémoire sur chaque conteneur ; seuls l'Ingress et ses deux routes sont exposés.

## Essai en local avec kind

```bash
# 1. Cluster local avec un Ingress NGINX
brew install kind   # ou https://kind.sigs.k8s.io
cat <<'KIND' | kind create cluster --name campusbot --config=-
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
nodes:
  - role: control-plane
    kubeadmConfigPatches:
      - |
        kind: InitConfiguration
        nodeRegistration:
          kubeletExtraArgs:
            node-labels: "ingress-ready=true"
    extraPortMappings:
      - containerPort: 80
        hostPort: 80
KIND
kubectl apply -f https://kind.sigs.k8s.io/examples/ingress/deploy-ingress-nginx.yaml
kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/latest/download/components.yaml
# kind : le metrics-server doit accepter les certificats du kubelet
kubectl -n kube-system patch deployment metrics-server --type=json \
  -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'

# 2. Images construites localement puis chargées dans le cluster
for s in ai-service backend frontend; do
  docker build -t campusbot/$s:latest ./$s && kind load docker-image campusbot/$s:latest --name campusbot
done

# 3. Secrets puis déploiement
cp k8s/secret.example.env k8s/secret.env   # remplir les valeurs
./k8s/deploy.sh

# 4. Accès : ajouter « 127.0.0.1 campusbot.local » dans /etc/hosts, puis http://campusbot.local
kubectl -n campusbot get pods,svc,ingress,hpa
```

Pour la démonstration devant le jury : `kubectl -n campusbot get pods,svc,ingress,hpa`, puis
supprimer un pod backend (`kubectl -n campusbot delete pod <nom>`) et montrer qu'il est recréé
pendant que l'application continue de répondre.

## Sur un cluster cloud

Publier les images dans un registre (GitHub Container Registry par exemple), remplacer
`campusbot/<service>:latest` par l'adresse du registre dans les manifests, changer
`campusbot.local` et `CORS_ORIGIN` par le vrai domaine, puis lancer `./k8s/deploy.sh`.
