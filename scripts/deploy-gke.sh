#!/usr/bin/env bash
set -euo pipefail

# Deploiement complet de MLBench sur Google Kubernetes Engine (GKE) depuis Cloud Shell
PROJECT_ID="${PROJECT_ID:-$(gcloud config get-value project 2>/dev/null || true)}"
ZONE="${ZONE:-europe-west1-b}"
CLUSTER_NAME="${CLUSTER_NAME:-mlbench-gke}"
ISTIO_VERSION="${ISTIO_VERSION:-1.24.2}"
DOCKERHUB_USER="${DOCKERHUB_USER:-hettalmicipssa}"
IMAGE_TAG="${IMAGE_TAG:-v1.0.0}"

if [ -z "$PROJECT_ID" ]; then
  echo "Erreur: definir PROJECT_ID (ex: export PROJECT_ID=mon-projet-gcp)" >&2
  exit 1
fi

echo "==> Projet GCP: ${PROJECT_ID} | Zone: ${ZONE} | Cluster: ${CLUSTER_NAME}"
gcloud config set project "$PROJECT_ID"
gcloud services enable container.googleapis.com

if ! gcloud container clusters describe "$CLUSTER_NAME" --zone "$ZONE" >/dev/null 2>&1; then
  echo "==> Creation du cluster GKE (2 noeuds e2-standard-2 + NetworkPolicy)..."
  gcloud container clusters create "$CLUSTER_NAME" \
    --zone "$ZONE" \
    --num-nodes 2 \
    --machine-type e2-standard-2 \
    --enable-network-policy \
    --release-channel regular
else
  echo "==> Cluster ${CLUSTER_NAME} deja existant, recuperation des identifiants..."
fi

gcloud container clusters get-credentials "$CLUSTER_NAME" --zone "$ZONE"

if ! command -v istioctl >/dev/null 2>&1; then
  echo "==> Installation d'istioctl ${ISTIO_VERSION}..."
  curl -sL https://istio.io/downloadIstio | ISTIO_VERSION="$ISTIO_VERSION" sh -
  export PATH="$PWD/istio-${ISTIO_VERSION}/bin:$PATH"
fi

echo "==> Installation du Service Mesh Istio (profil default)..."
istioctl install --set profile=default -y

echo "==> Attente de l'adresse IP externe de l'Istio Ingress Gateway..."
GATEWAY_IP=""
for _ in $(seq 1 40); do
  GATEWAY_IP="$(kubectl -n istio-system get svc istio-ingressgateway -o jsonpath='{.status.loadBalancer.ingress[0].ip}' 2>/dev/null || true)"
  if [ -n "$GATEWAY_IP" ]; then
    break
  fi
  sleep 5
done

if [ -z "$GATEWAY_IP" ]; then
  echo "Erreur: IP externe de istio-ingressgateway introuvable." >&2
  exit 1
fi
echo "==> Istio Ingress Gateway IP: ${GATEWAY_IP}"

echo "==> Creation du namespace mlbench et du secret PostgreSQL..."
kubectl apply -f k8s/base/namespace.yaml

if ! kubectl -n mlbench get secret postgres-secret >/dev/null 2>&1; then
  PG_PASS="$(openssl rand -hex 16)"
  kubectl -n mlbench create secret generic postgres-secret \
    --from-literal=POSTGRES_DB=mlbench \
    --from-literal=POSTGRES_USER=mlbench \
    --from-literal=POSTGRES_PASSWORD="$PG_PASS" \
    --from-literal=DATABASE_URL="postgresql+psycopg://mlbench:${PG_PASS}@postgres:5432/mlbench"
  echo "Secret postgres-secret cree avec un mot de passe aleatoire."
else
  echo "Secret postgres-secret deja present."
fi

echo "==> Generation du certificat TLS pour HTTPS (${GATEWAY_IP})..."
bash scripts/generate-tls.sh ./certs "mlbench.local" "$GATEWAY_IP"

echo "==> Application des manifests Kustomize (overlay GKE, images ${DOCKERHUB_USER}/*:${IMAGE_TAG})..."
TMP_DIR="$(mktemp -d)"
cp -r k8s "$TMP_DIR/k8s"
sed -i "s|hettalmicipssa/|${DOCKERHUB_USER}/|g; s|newTag: v1.0.0|newTag: ${IMAGE_TAG}|g" "$TMP_DIR/k8s/overlays/gke/kustomization.yaml"
kubectl apply -k "$TMP_DIR/k8s/overlays/gke"
rm -rf "$TMP_DIR"

echo "==> Attente du demarrage des workloads..."
kubectl -n mlbench rollout status statefulset/postgres --timeout=180s
kubectl -n mlbench rollout status deployment/redis --timeout=120s
kubectl -n mlbench rollout status deployment/eval-service --timeout=180s
kubectl -n mlbench rollout status deployment/dataset-api --timeout=180s
kubectl -n mlbench rollout status deployment/alert-service --timeout=180s
kubectl -n mlbench rollout status deployment/web-ui --timeout=120s

echo ""
echo "Deploiement termine."
echo "Interface HTTPS : https://${GATEWAY_IP}"
echo "Verification    : bash scripts/verify-cluster.sh"
