param(
    [string]$Password = "Piedrazul123!"
)

$ErrorActionPreference = "Stop"

$repositoryRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Push-Location $repositoryRoot
try {
    $runningServices = docker compose ps --services --filter status=running
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo consultar Docker Compose."
    }

    foreach ($service in @("postgres", "keycloak", "backend", "frontend")) {
        if ($runningServices -notcontains $service) {
            throw "El servicio $service no está iniciado. Ejecuta docker compose up -d."
        }
    }

    & (Join-Path $PSScriptRoot "provision-demo-users.ps1") `
        -ZapOnly `
        -Password $Password
    if ($LASTEXITCODE -ne 0) {
        throw "Falló la creación de usuarios o datos sintéticos."
    }

    $schema = Invoke-RestMethod `
        -Uri "http://localhost:8000/api/schema/" `
        -Headers @{ Accept = "application/vnd.oai.openapi+json" } `
        -TimeoutSec 30
    $pathCount = @($schema.paths.PSObject.Properties).Count
    if (-not $schema.openapi -or $pathCount -eq 0) {
        throw "El esquema OpenAPI no contiene rutas utilizables por ZAP."
    }
    Write-Host "OpenAPI listo: $pathCount rutas en http://localhost:8000/api/schema/"

    & (Join-Path $PSScriptRoot "backup-zap-databases.ps1")
    if ($LASTEXITCODE -ne 0) {
        throw "Falló la creación de los respaldos previos al escaneo."
    }

    Write-Host "Preparación completa. Contraseña local de prueba: $Password"
    Write-Host "Usa el realm piedrazul y las cuentas paciente1, paciente2, agendador1 y admin1."
}
finally {
    Pop-Location
}
