#!/usr/bin/env bash
# Igual que desplegar.ps1, para Linux/macOS.
# Uso: ./k8s/desplegar.sh [--prueba] [--bucket NOMBRE]
set -euo pipefail
RAIZ="$(cd "$(dirname "$0")/.." && pwd)"
ZONAS="andamios,corte,almacen"
BUCKET=""; MODO="0"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --prueba) MODO="1"; BUCKET="modo-prueba"; shift ;;
    --bucket) BUCKET="$2"; shift 2 ;;
    *) echo "Opción desconocida: $1"; exit 1 ;;
  esac
done

minikube status >/dev/null || { echo "minikube no está arrancado: minikube start"; exit 1; }

CRED="$HOME/.aws/credentials"
leer() { grep -m1 -E "^\s*$1\s*=" "$CRED" | sed -E "s/^\s*$1\s*=\s*//" | tr -d '\r '; }
if [[ -f "$CRED" ]]; then
  kubectl create secret generic aws-credentials \
    --from-literal=AWS_ACCESS_KEY_ID="$(leer aws_access_key_id)" \
    --from-literal=AWS_SECRET_ACCESS_KEY="$(leer aws_secret_access_key)" \
    --from-literal=AWS_SESSION_TOKEN="$(leer aws_session_token)" \
    --dry-run=client -o yaml | kubectl apply -f -
elif [[ "$MODO" == "0" ]]; then
  echo "No encuentro $CRED"; exit 1
fi

if [[ "$MODO" == "0" && -z "$BUCKET" ]]; then
  BUCKET="$(cd "$RAIZ/infra" && terraform output -raw bucket_fotos)"
fi

kubectl create configmap epis-config \
  --from-literal=BUCKET="$BUCKET" \
  --from-literal=AWS_REGION="us-east-1" \
  --from-literal=ZONAS="$ZONAS" \
  --from-literal=MODO_PRUEBA="$MODO" \
  --from-literal=GATEWAY_URL="http://epis-gateway" \
  --dry-run=client -o yaml | kubectl apply -f -

minikube image build -t epis-gateway:1.0 "$RAIZ/gateway"
minikube image build -t epis-camaras:1.0 "$RAIZ/camaras"

kubectl apply -f "$RAIZ/k8s"
kubectl rollout restart deployment/epis-gateway
kubectl rollout status deployment/epis-gateway --timeout=180s
kubectl get pods -l app=epis-gateway -o wide
