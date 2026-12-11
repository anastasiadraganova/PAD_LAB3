<#
.SYNOPSIS
  Lab 3 defence script: shows everything the assignment asks for, step by step.

.DESCRIPTION
  Steps (run all of them in order, or one with -Step <name>):
    overview  kubectl get pods / services / deployments / statefulsets / configmaps / secrets
    secrets   what is inside a Secret (base64, not encryption) and the admin password
    api       real requests through the gateway: status, catalogue, registration, an order that goes
              order -> payment -> delivery through RabbitMQ until DELIVERED
    scale     kubectl scale order-service 2 -> 3, requests are spread over 3 pods (X-Served-By header)
    heal      kubectl delete pod: the ReplicaSet creates a new pod by itself
    logs      kubectl logs of one pod and of all replicas of a Deployment
    probes    readiness vs liveness: RabbitMQ stopped -> pods NotReady but NOT restarted; back -> Ready

.EXAMPLE
  .\scripts\demo.ps1                 # everything, pauses between steps
  .\scripts\demo.ps1 -Step scale     # one step
  .\scripts\demo.ps1 -NoPause
#>
param(
    [ValidateSet('all', 'overview', 'secrets', 'api', 'scale', 'heal', 'logs', 'probes')]
    [string]$Step = 'all',
    [string]$Api = 'http://localhost:30090',
    [switch]$NoPause
)

$ErrorActionPreference = 'Stop'
$ns = 'foodhub'

function Title($text) { Write-Host "`n=== $text ===" -ForegroundColor Cyan }
function Show($command) {
    Write-Host "> $command" -ForegroundColor Yellow
    Invoke-Expression $command | Out-Host
}
function Wait-Key {
    if (-not $NoPause) { Read-Host "`n[Enter] next step" | Out-Null }
}
function Get-SecretName {
    # kustomize adds a content hash to the name: foodhub-secrets-<hash>
    (kubectl -n $ns get secret -o name | Where-Object { $_ -like 'secret/foodhub-secrets-*' } | Select-Object -First 1) -replace '^secret/', ''
}
function Get-SecretValue($key) {
    $b64 = kubectl -n $ns get secret (Get-SecretName) -o "jsonpath={.data.$key}"
    [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b64))
}
function Invoke-Api {
    param([string]$Method = 'GET', [string]$Path, $Body = $null, [string]$Token = $null, [hashtable]$Headers = @{})
    if ($Token) { $Headers['Authorization'] = "Bearer $Token" }
    $params = @{ Method = $Method; Uri = "$Api$Path"; Headers = $Headers; UseBasicParsing = $true }
    if ($null -ne $Body) {
        $params.Body = [Text.Encoding]::UTF8.GetBytes(($Body | ConvertTo-Json -Depth 5 -Compress))
        $params.ContentType = 'application/json; charset=utf-8'
    }
    $response = Invoke-WebRequest @params
    [pscustomobject]@{
        Status   = [int]$response.StatusCode
        ServedBy = (@($response.Headers['X-Served-By']) -join ', ')
        Json     = if ($response.Content) { $response.Content | ConvertFrom-Json } else { $null }
    }
}
function Get-AdminToken {
    $login = Invoke-Api -Method POST -Path '/api/auth/login' -Body @{ email = (Get-SecretValue 'ADMIN_EMAIL'); password = (Get-SecretValue 'ADMIN_PASSWORD') }
    $login.Json.access_token
}

# ------------------------------------------------------------------------------------------------
function Step-Overview {
    Title '1. Pods, Services, Deployments'
    Show "kubectl -n $ns get pods -o wide"
    Show "kubectl -n $ns get services"
    Show "kubectl -n $ns get deployments"
    Show "kubectl -n $ns get statefulsets,pvc"
    Show "kubectl -n $ns get configmaps,secrets"
}

function Step-Secrets {
    Title 'Secrets: base64 is an encoding, access is limited by RBAC'
    $name = Get-SecretName
    Show "kubectl -n $ns describe secret $name"
    Write-Host "ADMIN_EMAIL    = $(Get-SecretValue 'ADMIN_EMAIL')"
    Write-Host "ADMIN_PASSWORD = $(Get-SecretValue 'ADMIN_PASSWORD')"
    Write-Host 'Inside the pod the password is an environment variable, the URL is assembled by Kubernetes:'
    Show "kubectl -n $ns exec deploy/order-service -c order-service -- printenv DB_HOST DB_NAME DB_USER"
}

function Step-Api {
    Title '5. API: real requests through the gateway'
    $status = Invoke-Api -Path '/api/status'
    Write-Host "GET /api/status -> $($status.Status)"
    $status.Json.services.PSObject.Properties | ForEach-Object { '  {0,-13} {1,-6} {2} ms' -f $_.Name, $_.Value.status, $_.Value.latency_ms } | Out-Host

    $restaurants = Invoke-Api -Path '/api/restaurants?limit=10'
    Write-Host "`nGET /api/restaurants -> $($restaurants.Status), served by: $($restaurants.ServedBy)"
    $restaurants.Json.items | ForEach-Object { '  {0} ({1})' -f $_.name, $_.cuisine } | Out-Host

    $email = "demo-$([guid]::NewGuid().ToString('N').Substring(0, 8))@example.com"
    $register = Invoke-Api -Method POST -Path '/api/auth/register' -Body @{ email = $email; password = 'Demo12345'; full_name = 'K8s Demo' }
    Write-Host "`nPOST /api/auth/register $email -> $($register.Status)"
    $login = Invoke-Api -Method POST -Path '/api/auth/login' -Body @{ email = $email; password = 'Demo12345' }
    $token = $login.Json.access_token
    Write-Host "POST /api/auth/login -> $($login.Status), JWT $($token.Substring(0, 24))..."

    $restaurant = Invoke-Api -Path "/api/restaurants/$($restaurants.Json.items[0].id)"
    $dish = $restaurant.Json.menu_items | Where-Object { $_.is_available -and $_.stock -gt 0 } | Select-Object -First 1
    $order = Invoke-Api -Method POST -Path '/api/orders' -Token $token -Headers @{ 'Idempotency-Key' = [guid]::NewGuid().ToString() } -Body @{
        restaurant_id    = $restaurant.Json.id
        delivery_address = 'str. Stefan cel Mare 1'
        items            = @(@{ menu_item_id = $dish.id; quantity = 1 })
    }
    Write-Host "`nPOST /api/orders ($($dish.name)) -> $($order.Status), served by: $($order.ServedBy)"
    Write-Host "  order $($order.Json.id): $($order.Json.status), total $($order.Json.total) $($order.Json.currency)"

    Write-Host 'Waiting for the saga (order -> payment -> delivery over RabbitMQ)...'
    $last = ''
    for ($i = 0; $i -lt 45; $i++) {
        $current = (Invoke-Api -Path "/api/orders/$($order.Json.id)" -Token $token).Json
        if ($current.status -ne $last) { Write-Host "  $(Get-Date -Format 'HH:mm:ss') $($current.status) $($current.courier_name)"; $last = $current.status }
        if ($current.status -in 'DELIVERED', 'CANCELLED') { break }
        Start-Sleep -Seconds 2
    }
    $notifications = Invoke-Api -Path '/api/notifications' -Token $token
    Write-Host "`nGET /api/notifications -> $(@($notifications.Json.items).Count) notifications"
    $notifications.Json.items | Select-Object -First 5 | ForEach-Object { "  $($_.event_type): $($_.title)" } | Out-Host
}

function Step-Scale {
    Title '6. Horizontal scaling: order-service 2 -> 3 replicas'
    Show "kubectl -n $ns get deployment order-service"
    Show "kubectl -n $ns scale deployment order-service --replicas=3"
    Show "kubectl -n $ns rollout status deployment/order-service --timeout=120s"
    Show "kubectl -n $ns get pods -l app=order-service"
    Show "kubectl -n $ns get endpointslices -l kubernetes.io/service-name=order-service"

    Write-Host "`n15 requests GET /api/orders: which order-service pod answered (X-Served-By header)"
    $token = Get-AdminToken
    $hits = 1..15 | ForEach-Object { ((Invoke-Api -Path '/api/orders?limit=1' -Token $token).ServedBy -split ', ')[-1] }
    $hits | Group-Object | Sort-Object Name | ForEach-Object { '  {0,-40} {1} requests' -f $_.Name, $_.Count } | Out-Host

    if (-not $NoPause) {
        $answer = Read-Host "`nScale back to 2 replicas? [Y/n]"
        if ($answer -match '^n') { return }
    }
    Show "kubectl -n $ns scale deployment order-service --replicas=2"
}

function Step-Heal {
    Title '7. Self-healing: delete a pod'
    $pod = kubectl -n $ns get pods -l app=order-service -o jsonpath='{.items[0].metadata.name}'
    Show "kubectl -n $ns get pods -l app=order-service"
    Show "kubectl -n $ns delete pod $pod --wait=false"
    Start-Sleep -Seconds 2
    Show "kubectl -n $ns get pods -l app=order-service"
    Show "kubectl -n $ns rollout status deployment/order-service --timeout=120s"
    Show "kubectl -n $ns get pods -l app=order-service"
    Show "kubectl -n $ns get events --field-selector reason=SuccessfulCreate --sort-by=.lastTimestamp | Select-Object -Last 3"
}

function Step-Logs {
    Title '4. Logs (JSON, one line per request, with pod name and request id)'
    $pod = kubectl -n $ns get pods -l app=gateway -o jsonpath='{.items[0].metadata.name}'
    Show "kubectl -n $ns logs $pod --tail=5"
    Show "kubectl -n $ns logs -l app=order-service --prefix --tail=3 -c order-service"
    Show "kubectl -n $ns logs deploy/order-service -c migrate"
}

function Step-Probes {
    Title 'Health checks: readiness (/ready) vs liveness (/health)'
    Show "kubectl -n $ns get deployment payment-service -o jsonpath='{.spec.template.spec.containers[0].readinessProbe}'"
    Write-Host ''
    Show "kubectl -n $ns get deployment payment-service -o jsonpath='{.spec.template.spec.containers[0].livenessProbe}'"
    Write-Host "`nStopping RabbitMQ: /ready of the services that use it fails, /health still answers."
    Show "kubectl -n $ns scale statefulset rabbitmq --replicas=0"
    kubectl -n $ns wait --for=delete pod/rabbitmq-0 --timeout=120s | Out-Null
    Write-Host 'rabbitmq-0 is gone; readiness fails after 2 checks x 5 s...'
    Start-Sleep -Seconds 15
    Show "kubectl -n $ns get pods -l tier=backend"
    Write-Host '-> READY 0/1 (removed from the Service endpoints), RESTARTS unchanged (liveness is fine).'
    $status = Invoke-Api -Path '/api/status'
    $status.Json.services.PSObject.Properties | ForEach-Object { '  {0,-13} {1}' -f $_.Name, $_.Value.status } | Out-Host
    Show "kubectl -n $ns scale statefulset rabbitmq --replicas=1"
    Show "kubectl -n $ns rollout status statefulset/rabbitmq --timeout=180s"
    Write-Host 'Waiting for the services to reconnect...'
    kubectl -n $ns wait --for=condition=Ready pod -l tier=backend --timeout=180s | Out-Null
    Show "kubectl -n $ns get pods -l tier=backend"
}

$steps = [ordered]@{
    overview = { Step-Overview }; secrets = { Step-Secrets }; api = { Step-Api }; scale = { Step-Scale }
    heal = { Step-Heal }; logs = { Step-Logs }; probes = { Step-Probes }
}
if ($Step -eq 'all') {
    foreach ($name in $steps.Keys) { & $steps[$name]; Wait-Key }
} else {
    & $steps[$Step]
}
