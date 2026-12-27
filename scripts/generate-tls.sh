#!/usr/bin/env bash
set -euo pipefail

# Genere un certificat TLS auto-signe et cree le Secret Kubernetes lu par Istio Ingress Gateway
CERT_DIR="${1:-./certs}"
HOST_NAME="${2:-mlbench.local}"
GATEWAY_IP="${3:-}"

mkdir -p "$CERT_DIR"

SAN="DNS:${HOST_NAME},DNS:localhost,IP:127.0.0.1"
if [ -n "$GATEWAY_IP" ]; then
  SAN="${SAN},IP:${GATEWAY_IP}"
fi

openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
  -keyout "${CERT_DIR}/tls.key" \
  -out "${CERT_DIR}/tls.crt" \
  -subj "/CN=${HOST_NAME}/O=MLBench-MLSD" \
  -addext "subjectAltName=${SAN}"

kubectl create secret tls mlbench-tls-cert \
  --namespace istio-system \
  --key="${CERT_DIR}/tls.key" \
  --cert="${CERT_DIR}/tls.crt" \
  --dry-run=client -o yaml | kubectl apply -f -

echo "Secret TLS mlbench-tls-cert applique dans le namespace istio-system (SAN=${SAN})."
