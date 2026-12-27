#!/usr/bin/env bash
set -euo pipefail

# Audit de securite des manifests Kubernetes et images Docker (Trivy + Kubescape)
DOCKERHUB_USER="${DOCKERHUB_USER:-micipssahettal}"
IMAGE_TAG="${IMAGE_TAG:-v1.0.0}"

echo "=== Audit IaC Kubernetes avec Trivy ==="
if command -v trivy >/dev/null 2>&1; then
  trivy config --severity MEDIUM,HIGH,CRITICAL k8s/base
  for svc in dataset-api eval-service alert-service web-ui; do
    echo "--- Trivy image: ${DOCKERHUB_USER}/mlbench-${svc}:${IMAGE_TAG} ---"
    trivy image --severity HIGH,CRITICAL "${DOCKERHUB_USER}/mlbench-${svc}:${IMAGE_TAG}" || true
  done
else
  echo "trivy non installe. Installation rapide: https://aquasecurity.github.io/trivy/"
fi

echo ""
echo "=== Audit Kubernetes NSA/CISA avec Kubescape ==="
if command -v kubescape >/dev/null 2>&1; then
  kubescape scan framework nsa k8s/base
else
  echo "kubescape non installe. Installation: curl -s https://raw.githubusercontent.com/kubescape/kubescape/master/install.sh | /bin/bash"
fi
