<#
.SYNOPSIS
  Smoke test del despliegue de Piedrazul (se ejecuta en la VM, con PowerShell 7).
.DESCRIPTION
  Verifica salud de servicios, seguridad perimetral, inicio de sesión por rol y acceso
  a endpoints clave con cuentas y datos sintéticos. No imprime tokens ni contraseñas.
  Para obtener tokens crea un cliente temporal de Keycloak y lo elimina al terminar.
  La contraseña de las cuentas demo se lee de la variable de entorno SMOKE_PASSWORD.
#>
param(
    [string]$Password = $env:SMOKE_PASSWORD,
    [string]$EnvFile = ".env.prod",
    [string]$KeycloakAdminUrl = "http://127.0.0.1:8080",
    [string]$ReportPath = "smoke-report.txt"
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($Password)) {
    throw "Define la contraseña de las cuentas demo en la variable de entorno SMOKE_PASSWORD."
}

function Get-EnvValue([string]$Name) {
    $line = Get-Content $EnvFile | Where-Object { $_ -match "^$Name=" } | Select-Object -First 1
    if (-not $line) { throw "Falta $Name en $EnvFile" }
    return ($line -replace "^$Name=", "").Trim()
}

$scheme = Get-EnvValue 'PUBLIC_SCHEME'
$appUrl = "${scheme}://$(Get-EnvValue 'APP_HOST')"
$apiUrl = "${scheme}://$(Get-EnvValue 'API_HOST')"
$authUrl = "${scheme}://$(Get-EnvValue 'AUTH_HOST')"
$adminUser = Get-EnvValue 'KEYCLOAK_ADMIN'
$adminPass = Get-EnvValue 'KEYCLOAK_ADMIN_PASSWORD'
$realm = "piedrazul"

$results = [System.Collections.Generic.List[object]]::new()

function Add-Result([string]$Name, [bool]$Passed, [string]$Detail = "") {
    $status = if ($Passed) { "PASS" } else { "FAIL" }
    $script:results.Add([pscustomobject]@{ Check = $Name; Result = $status; Detail = $Detail })
    $color = if ($Passed) { "Green" } else { "Red" }
    Write-Host ("[{0}] {1} {2}" -f $status, $Name, $Detail) -ForegroundColor $color
}

function Test-Status {
    param([string]$Name, [int[]]$Expected, [string]$Uri, [hashtable]$Headers = @{})
    try {
        $r = Invoke-WebRequest -Uri $Uri -Headers $Headers -SkipHttpErrorCheck -TimeoutSec 30
        $ok = $Expected -contains [int]$r.StatusCode
        Add-Result $Name $ok "esperado $($Expected -join '/'), obtenido $($r.StatusCode)"
        return $r
    }
    catch {
        Add-Result $Name $false "sin respuesta: $($_.Exception.Message)"
        return $null
    }
}

# El token de administrador dura ~60 s: se pide uno nuevo cada vez que se necesita.
function Get-AdminHeaders {
    $resp = Invoke-RestMethod -Method Post `
        -Uri "$KeycloakAdminUrl/realms/master/protocol/openid-connect/token" `
        -Body @{
            username   = $adminUser
            password   = $adminPass
            grant_type = "password"
            client_id  = "admin-cli"
        }
    return @{ Authorization = "Bearer $($resp.access_token)" }
}

function Get-UserToken([string]$Username) {
    $resp = Invoke-WebRequest -Method Post -SkipHttpErrorCheck -TimeoutSec 30 `
        -Uri "$authUrl/realms/$realm/protocol/openid-connect/token" `
        -Body @{
            grant_type = "password"
            client_id  = $smokeClientId
            username   = $Username
            password   = $Password
        }
    if ($resp.StatusCode -ne 200) { return $null }
    return ($resp.Content | ConvertFrom-Json).access_token
}

Write-Host "Smoke test Piedrazul: $appUrl`n"

# ---------- 1. Disponibilidad de servicios ----------
Write-Host "== 1. Disponibilidad de servicios =="
$login = Test-Status -Name "Frontend sirve /login" -Expected 200 -Uri "$appUrl/login"
if ($login) {
    Add-Result "Frontend envía Content-Security-Policy" $login.Headers.ContainsKey("Content-Security-Policy")
    Add-Result "Frontend envía HSTS (solo con HTTPS)" $login.Headers.ContainsKey("Strict-Transport-Security")
}
Test-Status -Name "Frontend /healthz" -Expected 200 -Uri "$appUrl/healthz" | Out-Null
Test-Status -Name "API /api/health/" -Expected 200 -Uri "$apiUrl/api/health/" | Out-Null
Test-Status -Name "API /api/health/ready/ (base de datos)" -Expected 200 -Uri "$apiUrl/api/health/ready/" | Out-Null

$disc = Test-Status -Name "Keycloak discovery OIDC" -Expected 200 `
    -Uri "$authUrl/realms/$realm/.well-known/openid-configuration"
if ($disc -and $disc.StatusCode -eq 200) {
    $issuer = ($disc.Content | ConvertFrom-Json).issuer
    Add-Result "Issuer coincide con el dominio público" ($issuer -eq "$authUrl/realms/$realm") "issuer=$issuer"
}

# ---------- 2. Seguridad perimetral ----------
Write-Host "`n== 2. Seguridad perimetral =="
Test-Status -Name "Consola de administración de Keycloak bloqueada" -Expected 403 `
    -Uri "$authUrl/admin/master/console/" | Out-Null
Test-Status -Name "API rechaza petición sin token" -Expected 401, 403 `
    -Uri "$apiUrl/api/citas/medico/agenda/" | Out-Null
Test-Status -Name "API rechaza token inválido" -Expected 401, 403 `
    -Uri "$apiUrl/api/citas/medico/agenda/" -Headers @{ Authorization = "Bearer token.invalido.de.prueba" } | Out-Null

# ---------- 3. Autenticación y acceso por rol ----------
Write-Host "`n== 3. Autenticación y acceso por rol =="
$smokeClientId = "piedrazul-smoke-" + [guid]::NewGuid().ToString("N").Substring(0, 8)
$clientInternalId = $null
$tokens = @{}
$year = (Get-Date).Year

try {
    $adminHeaders = Get-AdminHeaders
    $clientBody = @{
        clientId                  = $smokeClientId
        enabled                   = $true
        publicClient              = $true
        directAccessGrantsEnabled = $true
        standardFlowEnabled       = $false
        protocol                  = "openid-connect"
    } | ConvertTo-Json
    Invoke-RestMethod -Method Post -Headers $adminHeaders -ContentType "application/json" `
        -Uri "$KeycloakAdminUrl/admin/realms/$realm/clients" -Body $clientBody | Out-Null
    $clientInternalId = @(Invoke-RestMethod -Headers $adminHeaders `
        -Uri "$KeycloakAdminUrl/admin/realms/$realm/clients?clientId=$smokeClientId")[0].id

    foreach ($user in "paciente.prueba", "medico.prueba", "agendador.prueba") {
        $token = Get-UserToken $user
        $tokens[$user] = $token
        Add-Result "Inicio de sesión de $user" ($null -ne $token)
    }

    $med = $tokens["medico.prueba"]
    if ($med) {
        $h = @{ Authorization = "Bearer $med" }
        Test-Status -Name "Médico consulta su agenda" -Expected 200 `
            -Uri "$apiUrl/api/citas/medico/agenda/?seccion=agenda" -Headers $h | Out-Null
        Test-Status -Name "Médico consulta el reporte anual" -Expected 200 `
            -Uri "$apiUrl/api/reportes/citas/por-medico/?anio=$year" -Headers $h | Out-Null
        Test-Status -Name "Reporte rechaza un año futuro" -Expected 400, 422 `
            -Uri "$apiUrl/api/reportes/citas/por-medico/?anio=$($year + 1)" -Headers $h | Out-Null
    }

    $age = $tokens["agendador.prueba"]
    if ($age) {
        $h = @{ Authorization = "Bearer $age" }
        Test-Status -Name "Agendador consulta el reporte anual" -Expected 200 `
            -Uri "$apiUrl/api/reportes/citas/por-medico/?anio=$year" -Headers $h | Out-Null
    }

    $pac = $tokens["paciente.prueba"]
    if ($pac) {
        $h = @{ Authorization = "Bearer $pac" }
        Test-Status -Name "Paciente no tiene acceso al reporte" -Expected 401, 403 `
            -Uri "$apiUrl/api/reportes/citas/por-medico/?anio=$year" -Headers $h | Out-Null
    }
}
catch {
    Add-Result "Preparación de la autenticación" $false $_.Exception.Message
}
finally {
    if ($clientInternalId) {
        try {
            $h = Get-AdminHeaders
            Invoke-RestMethod -Method Delete -Headers $h `
                -Uri "$KeycloakAdminUrl/admin/realms/$realm/clients/$clientInternalId" | Out-Null
            $left = @(Invoke-RestMethod -Headers $h `
                -Uri "$KeycloakAdminUrl/admin/realms/$realm/clients?clientId=$smokeClientId" |
                Where-Object { $_ })
            Add-Result "Cliente temporal de pruebas eliminado" ($left.Count -eq 0)
        }
        catch {
            Add-Result "Cliente temporal de pruebas eliminado" $false "elimínalo a mano: $smokeClientId"
        }
    }
}

# ---------- Resumen e informe (sin secretos) ----------
$failed = @($results | Where-Object { $_.Result -eq "FAIL" })
$total = $results.Count
$summaryColor = if ($failed.Count -eq 0) { "Green" } else { "Red" }
Write-Host ""
Write-Host ("Resultado: {0} de {1} verificaciones correctas." -f ($total - $failed.Count), $total) -ForegroundColor $summaryColor

$commit = try { (git rev-parse --short HEAD 2>$null) } catch { "desconocido" }
$header = "Smoke test Piedrazul`nFecha: $((Get-Date).ToString('yyyy-MM-dd HH:mm:ss zzz'))`nCommit: $commit`nURL: $appUrl`n`n"
($header + ($results | Format-Table -AutoSize -Wrap | Out-String -Width 200)) |
    Set-Content -Path $ReportPath -Encoding utf8
Write-Host "Informe guardado en $ReportPath"

if ($failed.Count -gt 0) { exit 1 }