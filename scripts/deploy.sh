#!/usr/bin/env sh
# Build the FoodHub images and deploy everything to Kubernetes (Linux / macOS / Git Bash).
#   ./scripts/deploy.sh              Docker Desktop Kubernetes (or any cluster that sees local images)
#   ./scripts/deploy.sh --minikube   build inside minikube's Docker daemon
# Same steps as scripts/deploy.ps1.
set -eu
cd "$(dirname "$0")/.."
NS=foodhub
MINIKUBE=false
[ "${1:-}" = "--minikube" ] && MINIKUBE=true

if $MINIKUBE; then
  kubectl config use-context minikube
  eval "$(minikube -p minikube docker-env)"
fi
echo "kubectl context: $(kubectl config current-context)"

echo "==> Building images"
[ -f .env ] || cp .env.example .env
docker compose build

echo "==> Generating secrets (not in Git)"
docker run --rm -v "$(pwd):/work" -w /work --user "$(id -u):$(id -g)" \
  foodhub/auth-service:1.0.0 python scripts/init_secrets.py

echo "==> kubectl apply -k k8s"
kubectl apply -k k8s

echo "==> Waiting for pods"
for sts in auth-db user-db restaurant-db order-db payment-db delivery-db notification-db rabbitmq; do
  kubectl -n "$NS" rollout status "statefulset/$sts" --timeout=300s
done
kubectl -n "$NS" wait --for=condition=Available deployment --all --timeout=420s

kubectl -n "$NS" get pods,services
if $MINIKUBE; then
  echo "Site:    $(minikube service -n $NS frontend --url)"
  echo "Swagger: $(minikube service -n $NS gateway --url)/docs"
else
  echo "Site:    http://localhost:30080"
  echo "Swagger: http://localhost:30090/docs"
fi
