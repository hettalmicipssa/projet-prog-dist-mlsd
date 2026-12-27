#!/usr/bin/env bash
set -euo pipefail

GATEWAY_IP="$(kubectl -n istio-system get svc istio-ingressgateway -o jsonpath='{.status.loadBalancer.ingress[0].ip}')"

echo "=== 1. Pods, Services, PVC (namespace mlbench) ==="
kubectl get pods,svc,pvc,hpa -n mlbench -o wide

echo ""
echo "=== 2. Politiques Istio & NetworkPolicies ==="
kubectl get gateway,virtualservice,peerauthentication,authorizationpolicy,networkpolicy -n mlbench

echo ""
echo "=== 3. Verification RBAC Kubernetes ==="
echo -n "observer list pods    : "
kubectl auth can-i list pods -n mlbench --as=system:serviceaccount:mlbench:mlbench-observer-sa || true
echo -n "observer get secrets  : "
kubectl auth can-i get secrets -n mlbench --as=system:serviceaccount:mlbench:mlbench-observer-sa || true
echo -n "dataset-api del pods  : "
kubectl auth can-i delete pods -n mlbench --as=system:serviceaccount:mlbench:dataset-api-sa || true

echo ""
echo "=== 4. Verification absence de token API K8s dans le conteneur applicatif ==="
kubectl exec -n mlbench deploy/dataset-api -c dataset-api -- sh -c \
  "ls /var/run/secrets/kubernetes.io/serviceaccount 2>&1 || echo 'OK: token non monte'"

echo ""
echo "=== 5. Verification HTTPS et redirection HTTP -> HTTPS ==="
curl -sI "http://${GATEWAY_IP}/" | head -n 5
echo ""
echo "GET https://${GATEWAY_IP}/api/health"
curl -sk "https://${GATEWAY_IP}/api/health"
echo ""
echo "GET https://${GATEWAY_IP}/api/algorithms (via gRPC eval-service)"
curl -sk "https://${GATEWAY_IP}/api/algorithms"
echo ""
echo "GET https://${GATEWAY_IP}/events/health"
curl -sk "https://${GATEWAY_IP}/events/health"
echo ""

echo ""
echo "=== 6. Verification file d'evenements Redis ==="
kubectl exec -n mlbench deploy/redis -c redis -- redis-cli LLEN mlbench:events:processed
echo "Test manuel d'injection d'un evenement via redis-cli :"
kubectl exec -n mlbench deploy/redis -c redis -- redis-cli LPUSH mlbench:events \
  '{"event_type":"EVALUATION_COMPLETED","source":"redis-cli","payload":{"dataset_name":"test_cli","algorithm":"knn","primary_metric":"f1_score","primary_score":0.55}}'
sleep 2
curl -sk "https://${GATEWAY_IP}/events/alerts?limit=3"
echo ""

if command -v istioctl >/dev/null 2>&1; then
  echo ""
  echo "=== 7. Verification Istio mTLS (describe pod dataset-api) ==="
  POD_NAME="$(kubectl -n mlbench get pod -l app=dataset-api -o jsonpath='{.items[0].metadata.name}')"
  istioctl x describe pod "${POD_NAME}.mlbench"
fi
