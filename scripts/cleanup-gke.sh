#!/usr/bin/env bash
set -euo pipefail

ZONE="${ZONE:-europe-west1-b}"
CLUSTER_NAME="${CLUSTER_NAME:-mlbench-gke}"

echo "==> Suppression du namespace mlbench (liberation des disques persistants)..."
kubectl delete namespace mlbench --ignore-not-found --wait=true || true

echo "==> Suppression du cluster GKE ${CLUSTER_NAME} (${ZONE})..."
gcloud container clusters delete "$CLUSTER_NAME" --zone "$ZONE" --quiet
echo "Nettoyage termine."
