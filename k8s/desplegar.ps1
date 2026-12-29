# Despliega el bloque A (gateway + camaras) en minikube.
# Uso (desde la raiz del repo):
#   powershell -ExecutionPolicy Bypass -File k8s\desplegar.ps1              -> modo real (sube a S3)
#   powershell -ExecutionPolicy Bypass -File k8s\desplegar.ps1 -ModoPrueba  -> sin AWS (no sube nada)
#   powershell -ExecutionPolicy Bypass -File k8s\desplegar.ps1 -Bucket epis-fotos-123456789012
# Vuelve a ejecutarlo cada vez que arranques el Learner Lab (renueva las credenciales).
param(
    [string]$Bucket = "",
    [switch]$ModoPrueba
)
$ErrorActionPreference = "Stop"
$raiz  = Split-Path -Parent $PSScriptRoot
$zonas = "andamios,corte,almacen"

minikube status | Out-Null
if ($LASTEXITCODE -ne 0) { throw "minikube no esta arrancado. Ejecuta: minikube start" }

# 1. Credenciales del Learner Lab -> Secret
$credFile = Join-Path $HOME ".aws\credentials"
if (Test-Path $credFile) {
    $cred = Get-Content $credFile
    function Leer($clave) {
        $linea = $cred | Where-Object { $_ -match "^\s*$clave\s*=" } | Select-Object -First 1
        if (-not $linea) { return "" }
        return ($linea -replace "^\s*$clave\s*=\s*", "").Trim()
    }
    kubectl create secret generic aws-credentials `
        --from-literal=AWS_ACCESS_KEY_ID="$(Leer 'aws_access_key_id')" `
        --from-literal=AWS_SECRET_ACCESS_KEY="$(Leer 'aws_secret_access_key')" `
        --from-literal=AWS_SESSION_TOKEN="$(Leer 'aws_session_token')" `
        --dry-run=client -o yaml | kubectl apply -f -
    Write-Host "Secret aws-credentials actualizado" -ForegroundColor Green
} elseif (-not $ModoPrueba) {
    throw "No encuentro $credFile. Copia ahi las credenciales de 'AWS Details' del Learner Lab."
}

# 2. Configuracion -> ConfigMap
if ($ModoPrueba) {
    $Bucket = "modo-prueba"; $modo = "1"
} else {
    $modo = "0"
    if (-not $Bucket) {
        Push-Location (Join-Path $raiz "infra")
        $Bucket = (terraform output -raw bucket_fotos)
        Pop-Location
    }
    if (-not $Bucket) { throw "No se pudo obtener el bucket. Pasalo con -Bucket <nombre>" }
}
kubectl create configmap epis-config `
    --from-literal=BUCKET="$Bucket" `
    --from-literal=AWS_REGION="us-east-1" `
    --from-literal=ZONAS="$zonas" `
    --from-literal=MODO_PRUEBA="$modo" `
    --from-literal=GATEWAY_URL="http://epis-gateway" `
    --dry-run=client -o yaml | kubectl apply -f -
Write-Host "ConfigMap epis-config: bucket=$Bucket, modo_prueba=$modo" -ForegroundColor Green

# 3. Imagenes (se construyen dentro de minikube, no hace falta Docker Hub)
minikube image build -t epis-gateway:1.0 (Join-Path $raiz "gateway")
minikube image build -t epis-camaras:1.0 (Join-Path $raiz "camaras")

# 4. Manifiestos
kubectl apply -f $PSScriptRoot
kubectl rollout restart deployment/epis-gateway
kubectl rollout status deployment/epis-gateway --timeout=180s

kubectl get pods -l app=epis-gateway -o wide
Write-Host "Listo. Las camaras envian fotos cada minuto. Ver: kubectl logs -l app=epis-gateway -f" -ForegroundColor Green
