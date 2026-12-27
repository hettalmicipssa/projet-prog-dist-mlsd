#!/usr/bin/env bash
set -euo pipefail

export PATH="$HOME/.local/bin:$PATH"

echo "=== 1. Pods, Services et PVC (namespace mlbench) ==="
kubectl get pods,svc,pvc -n mlbench -o wide

echo ""
echo "=== 2. Gateway Istio, mTLS STRICT, AuthorizationPolicy & NetworkPolicies ==="
kubectl get gateway,virtualservice,peerauthentication,authorizationpolicy,networkpolicy -n mlbench

echo ""
echo "=== 3. Verification RBAC Kubernetes ==="
echo -n "mlbench-observer-sa list pods   : "
kubectl auth can-i list pods -n mlbench --as=system:serviceaccount:mlbench:mlbench-observer-sa || true
echo -n "mlbench-observer-sa get secrets : "
kubectl auth can-i get secrets -n mlbench --as=system:serviceaccount:mlbench:mlbench-observer-sa || true
echo -n "dataset-api-sa delete pods      : "
kubectl auth can-i delete pods -n mlbench --as=system:serviceaccount:mlbench:dataset-api-sa || true

echo ""
echo "=== 4. Absence de token API Kubernetes dans le conteneur applicatif ==="
kubectl exec -n mlbench deploy/dataset-api -c dataset-api -- sh -c \
  "ls /var/run/secrets/kubernetes.io/serviceaccount 2>&1 || echo 'OK: token API K8s non monte'"

echo ""
echo "=== 5. Verification HTTPS TLS sur la Gateway Istio (port 8443 -> 443) ==="
curl -skI https://localhost:8443/api/health | head -n 6
echo "GET https://localhost:8443/api/health"
curl -sk https://localhost:8443/api/health
echo ""
echo "GET https://localhost:8443/api/algorithms (via gRPC eval-service)"
curl -sk https://localhost:8443/api/algorithms
echo ""
echo "GET https://localhost:8443/events/health"
curl -sk https://localhost:8443/events/health
echo ""

echo ""
echo "=== 6. Verification Redis CLI (injection manuelle d'un evenement sous seuil) ==="
kubectl exec -n mlbench deploy/redis -c redis -- redis-cli LPUSH mlbench:events \
  '{"event_type":"EVALUATION_COMPLETED","source":"redis-cli","payload":{"dataset_name":"test_cli","algorithm":"knn","primary_metric":"f1_score","primary_score":0.55}}'
sleep 2
echo "Alertes consommees par alert-service :"
curl -sk "https://localhost:8443/events/alerts?limit=3"
echo ""

echo ""
echo "=== 7. Verification Istio mTLS STRICT (istioctl x describe pod) ==="
POD_NAME="$(kubectl -n mlbench get pod -l app=dataset-api -o jsonpath='{.items[0].metadata.name}')"
istioctl x describe pod "${POD_NAME}.mlbench"
