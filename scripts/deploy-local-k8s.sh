#!/usr/bin/env bash
set -euo pipefail

# Deploiement complet de MLBench sur un cluster Kubernetes local (kind + Istio)
# Fonctionne gratuitement dans GitHub Codespaces (ou Linux/WSL avec Docker).
CLUSTER_NAME="${CLUSTER_NAME:-mlbench-local}"
ISTIO_VERSION="${ISTIO_VERSION:-1.24.2}"
KIND_VERSION="${KIND_VERSION:-v0.25.0}"

mkdir -p "$HOME/.local/bin"
export PATH="$HOME/.local/bin:$PATH"

if ! command -v kubectl >/dev/null 2>&1; then
  echo "==> Installation de kubectl..."
  KUBE_VER="$(curl -sL https://dl.k8s.io/release/stable.txt)"
  curl -sLo "$HOME/.local/bin/kubectl" "https://dl.k8s.io/release/${KUBE_VER}/bin/linux/amd64/kubectl"
  chmod +x "$HOME/.local/bin/kubectl"
fi

if ! command -v kind >/dev/null 2>&1; then
  echo "==> Installation de kind ${KIND_VERSION}..."
  curl -sLo "$HOME/.local/bin/kind" "https://kind.sigs.k8s.io/dl/${KIND_VERSION}/kind-linux-amd64"
  chmod +x "$HOME/.local/bin/kind"
fi

if ! command -v istioctl >/dev/null 2>&1; then
  echo "==> Installation d'istioctl ${ISTIO_VERSION}..."
  curl -sL https://istio.io/downloadIstio | ISTIO_VERSION="$ISTIO_VERSION" sh -
  cp "istio-${ISTIO_VERSION}/bin/istioctl" "$HOME/.local/bin/istioctl"
  chmod +x "$HOME/.local/bin/istioctl"
fi

if ! kind get clusters | grep -qx "$CLUSTER_NAME"; then
  echo "==> Creation du cluster Kubernetes local (${CLUSTER_NAME})..."
  kind create cluster --name "$CLUSTER_NAME" --wait 120s
else
  echo "==> Cluster ${CLUSTER_NAME} deja present."
  kubectl config use-context "kind-${CLUSTER_NAME}"
fi

echo "==> Installation d'Istio Service Mesh (profil default)..."
istioctl install --set profile=default -y
kubectl -n istio-system rollout status deployment/istiod --timeout=180s
kubectl -n istio-system rollout status deployment/istio-ingressgateway --timeout=180s

echo "==> Creation du namespace mlbench et du secret PostgreSQL..."
kubectl apply -f k8s/base/namespace.yaml

if ! kubectl -n mlbench get secret postgres-secret >/dev/null 2>&1; then
  PG_PASS="$(openssl rand -hex 16)"
  kubectl -n mlbench create secret generic postgres-secret \
    --from-literal=POSTGRES_DB=mlbench \
    --from-literal=POSTGRES_USER=mlbench \
    --from-literal=POSTGRES_PASSWORD="$PG_PASS" \
    --from-literal=DATABASE_URL="postgresql+psycopg://mlbench:${PG_PASS}@postgres:5432/mlbench"
  echo "Secret postgres-secret cree."
fi

echo "==> Generation du certificat TLS auto-signe pour HTTPS..."
bash scripts/generate-tls.sh ./certs "mlbench.local" "127.0.0.1"

echo "==> Deploiement des manifests Kubernetes (k8s/overlays/local)..."
kubectl apply -k k8s/overlays/local

echo "==> Attente du demarrage de tous les microservices (2/2 avec sidecar Istio)..."
kubectl -n mlbench rollout status statefulset/postgres --timeout=240s
kubectl -n mlbench rollout status deployment/redis --timeout=180s
kubectl -n mlbench rollout status deployment/eval-service --timeout=240s
kubectl -n mlbench rollout status deployment/dataset-api --timeout=240s
kubectl -n mlbench rollout status deployment/alert-service --timeout=180s
kubectl -n mlbench rollout status deployment/web-ui --timeout=180s

# Redirection des ports de la Gateway Istio en arriere-plan (HTTP 8080 + HTTPS 8443)
pkill -f "port-forward svc/istio-ingressgateway" 2>/dev/null || true
nohup kubectl -n istio-system port-forward --address 0.0.0.0 svc/istio-ingressgateway 8080:80 8443:443 >/tmp/istio-pf.log 2>&1 &
sleep 2

echo ""
echo "Deploiement local termine avec succes !"
echo "  - Web UI (Codespaces onglet Ports -> port 8080) : http://localhost:8080"
echo "  - Gateway HTTPS TLS (pour tests curl -sk)       : https://localhost:8443"
echo "  - Lancer les preuves pour le rapport            : bash scripts/verify-local-k8s.sh"
