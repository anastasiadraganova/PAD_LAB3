<#
.SYNOPSIS
  Builds the FoodHub images and deploys the whole system to Kubernetes.

.DESCRIPTION
  1. builds 9 images (foodhub/<service>:1.0.0) with docker compose build;
  2. generates secrets that are not in Git (.env, k8s/secrets/secrets.env, k8s/secrets/jwt_private.pem);
  3. kubectl apply -k k8s  (Namespace, ConfigMaps, Secrets, StatefulSets, Deployments, Services);
  4. waits until every pod is Ready and prints the URLs.

  Docker Desktop Kubernetes (kubeadm): the cluster uses the same Docker engine, so locally built
  images are visible to it directly (imagePullPolicy: IfNotPresent).
  Minikube: pass -Minikube, images are then built inside minikube's own Docker daemon.

.EXAMPLE
  .\scripts\deploy.ps1
  .\scripts\deploy.ps1 -Minikube
  .\scripts\deploy.ps1 -SkipBuild
#>
param(
    [switch]$Minikube,
    [switch]$SkipBuild
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$ns = 'foodhub'

function Step($text) { Write-Host "`n==> $text" -ForegroundColor Cyan }
function Invoke-Checked {
    param([scriptblock]$Command)
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "Command failed (exit $LASTEXITCODE): $Command" }
}

Step 'Checking tools'
foreach ($tool in 'docker', 'kubectl') {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "$tool not found in PATH" }
}
if ($Minikube) {
    if (-not (Get-Command minikube -ErrorAction SilentlyContinue)) { throw 'minikube not found in PATH' }
    Invoke-Checked { minikube status | Out-Null }
    Invoke-Checked { kubectl config use-context minikube }
    # Build straight into minikube's Docker daemon: no registry and no `minikube image load` needed.
    & minikube -p minikube docker-env --shell powershell | Invoke-Expression
}
Invoke-Checked { docker info --format 'Docker {{.ServerVersion}}' }
Invoke-Checked { kubectl cluster-info | Select-Object -First 1 }
Write-Host "kubectl context: $(kubectl config current-context)"

if (-not $SkipBuild) {
    Step 'Building images (docker compose build)'
    if (-not (Test-Path .env)) { Copy-Item .env.example .env }   # compose needs the variables to parse
    Invoke-Checked { docker compose build }
}

Step 'Generating secrets (kept out of Git)'
# Runs inside the auth-service image: it already has Python and the cryptography package.
Invoke-Checked { docker run --rm -v "${root}:/work" -w /work foodhub/auth-service:1.0.0 python scripts/init_secrets.py }

Step 'Applying manifests: kubectl apply -k k8s'
Invoke-Checked { kubectl apply -k k8s }

Step 'Waiting for databases, broker and cache'
foreach ($sts in 'auth-db', 'user-db', 'restaurant-db', 'order-db', 'payment-db', 'delivery-db', 'notification-db', 'rabbitmq') {
    Invoke-Checked { kubectl -n $ns rollout status "statefulset/$sts" --timeout=300s }
}

Step 'Waiting for the services'
Invoke-Checked { kubectl -n $ns wait --for=condition=Available deployment --all --timeout=420s }

Step 'Deployed'
kubectl -n $ns get deployments,statefulsets
kubectl -n $ns get pods -o wide
kubectl -n $ns get services

if ($Minikube) {
    $site = (minikube service -n $ns frontend --url | Select-Object -First 1)
    $api = (minikube service -n $ns gateway --url | Select-Object -First 1)
} else {
    $site = 'http://localhost:30080'
    $api = 'http://localhost:30090'
}
Write-Host ''
Write-Host "Site     $site" -ForegroundColor Green
Write-Host "Swagger  $api/docs" -ForegroundColor Green
Write-Host "Status   $api/api/status" -ForegroundColor Green
Write-Host 'RabbitMQ kubectl -n foodhub port-forward svc/rabbitmq 15672  ->  http://localhost:15672'
Write-Host 'Admin login is in .env (ADMIN_EMAIL / ADMIN_PASSWORD), or read it from the Secret:'
Write-Host '  .\scripts\demo.ps1 -Step secrets'
