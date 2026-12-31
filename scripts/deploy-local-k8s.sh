#!/usr/bin/env bash
set -euo pipefail

# Deploiement complet de MLBench sur un cluster Kubernetes local (kind + Istio)
# Fonctionne gratuitement dans GitHub Codespaces (ou Linux/WSL avec Docker).
CLUSTER_NAME="${CLUSTER_NAME:-mlbench-local}"
ISTIO_VERSION="${ISTIO_VERSION:-1.24.2}"
KIND_VERSION="${KIND_VERSION:-v0.25.0}"
DOCKERHUB_USER="${DOCKERHUB_USER:-micipssahettal}"
IMAGE_TAG="${IMAGE_TAG:-v1.0.0}"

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

# Pre-telechargement via le daemon Docker (evite les limites anonymes Docker Hub dans kind/Codespaces)
# On importe directement via ctr --platform linux/amd64 pour eviter le bug --all-platforms de kind sur Docker 27+
IMAGES=(
  "docker.io/istio/pilot:${ISTIO_VERSION}"
  "docker.io/istio/proxyv2:${ISTIO_VERSION}"
  "docker.io/library/postgres:16.6-alpine"
  "docker.io/library/redis:7.4-alpine"
  "docker.io/library/busybox:1.36"
  "docker.io/${DOCKERHUB_USER}/mlbench-dataset-api:${IMAGE_TAG}"
  "docker.io/${DOCKERHUB_USER}/mlbench-eval-service:${IMAGE_TAG}"
  "docker.io/${DOCKERHUB_USER}/mlbench-alert-service:${IMAGE_TAG}"
  "docker.io/${DOCKERHUB_USER}/mlbench-web-ui:${IMAGE_TAG}"
)

load_into_kind() {
  local img="$1"
  echo "  -> pull + import kind : ${img}"
  docker pull --platform linux/amd64 "$img" >/dev/null
  if ! (docker save --platform linux/amd64 "$img" 2>/dev/null | docker exec -i "${CLUSTER_NAME}-control-plane" ctr --namespace=k8s.io images import --platform linux/amd64 - >/dev/null); then
    docker save "$img" | docker exec -i "${CLUSTER_NAME}-control-plane" ctr --namespace=k8s.io images import --platform linux/amd64 - >/dev/null
  fi
}

echo "==> Pre-telechargement et import des images (linux/amd64) dans kind..."
for img in "${IMAGES[@]}"; do
  load_into_kind "$img"
done

echo "==> Installation d'Istio Service Mesh (profil default)..."
kubectl -n istio-system delete pod -l app=istiod --ignore-not-found >/dev/null 2>&1 || true
kubectl -n istio-system delete pod -l app=istio-ingressgateway --ignore-not-found >/dev/null 2>&1 || true
istioctl install --set profile=default --set values.global.imagePullPolicy=IfNotPresent -y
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
kubectl -n mlbench rollout status deployment/alert-service --timeout=240s
kubectl -n mlbench rollout status deployment/web-ui --timeout=240s

# Redirection des ports de la Gateway Istio en arriere-plan (HTTP 8080 + HTTPS 8443)
pkill -f "port-forward svc/istio-ingressgateway" 2>/dev/null || true
nohup kubectl -n istio-system port-forward --address 0.0.0.0 svc/istio-ingressgateway 8080:80 8443:443 >/tmp/istio-pf.log 2>&1 &
sleep 2

echo ""
echo "Deploiement local termine avec succes !"
echo "  - Web UI (Codespaces onglet Ports -> port 8080) : http://localhost:8080"
echo "  - Gateway HTTPS TLS (pour tests curl -sk)       : https://localhost:8443"
echo "  - Lancer les preuves pour le rapport            : bash scripts/verify-local-k8s.sh"
