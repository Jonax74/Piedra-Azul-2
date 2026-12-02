<#
.SYNOPSIS
  Pruebas de flujos de negocio del despliegue: agendar y cancelar citas.
  Se ejecuta en la VM con PowerShell 7, usando solo cuentas y datos sinteticos.
.DESCRIPTION
  Crea un cliente temporal de Keycloak para obtener tokens (se elimina al terminar),
  prepara datos con el shell de Django y elimina las citas de prueba al final.
  La contrasena de las cuentas demo se lee de la variable de entorno SMOKE_PASSWORD.
#>
param(
    [string]$Password = $env:SMOKE_PASSWORD,
    [string]$EnvFile = ".env.prod",
    [string]$ComposeFile = "docker-compose.prod.yml",
    [string]$KeycloakAdminUrl = "http://127.0.0.1:8080",
    [string]$ReportPath = "smoke-flows-report.txt",
    [switch]$KeepData
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($Password)) {
    throw "Define la contrasena de las cuentas demo en la variable de entorno SMOKE_PASSWORD."
}

function Get-EnvValue([string]$Name) {
    $line = Get-Content $EnvFile | Where-Object { $_ -match "^$Name=" } | Select-Object -First 1
    if (-not $line) { throw "Falta $Name en $EnvFile" }
    return ($line -replace "^$Name=", "").Trim()
}

$scheme = Get-EnvValue 'PUBLIC_SCHEME'
$apiUrl = "${scheme}://$(Get-EnvValue 'API_HOST')"
$authUrl = "${scheme}://$(Get-EnvValue 'AUTH_HOST')"
$adminUser = Get-EnvValue 'KEYCLOAK_ADMIN'
$adminPass = Get-EnvValue 'KEYCLOAK_ADMIN_PASSWORD'
$realm = "piedrazul"

$results = [System.Collections.Generic.List[object]]::new()

function Add-Result([string]$Name, [string]$Status, [string]$Detail = "") {
    $script:results.Add([pscustomobject]@{ Check = $Name; Result = $Status; Detail = $Detail })
    $color = switch ($Status) { "PASS" { "Green" } "FAIL" { "Red" } default { "Yellow" } }
    Write-Host ("[{0}] {1} {2}" -f $Status, $Name, $Detail) -ForegroundColor $color
}

function Add-Bool([string]$Name, [bool]$Ok, [string]$Detail = "") {
    Add-Result $Name $(if ($Ok) { "PASS" } else { "FAIL" }) $Detail
}

function Check-Api([string]$Name, $Resp, [int[]]$Expected) {
    $ok = $Expected -contains $Resp.Status
    Add-Bool $Name $ok "esperado $($Expected -join '/'), obtenido $($Resp.Status)"
}

# El token de administrador dura ~60 s: se pide uno nuevo cada vez.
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

# Ejecuta codigo Python en el shell de Django del contenedor y devuelve el JSON
# de la linea que empieza por RESULT:. El codigo viaja en base64 para evitar
# problemas de comillas.
function Invoke-BackendPython([string]$Code) {
    $b64 = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($Code))
    $cmd = "import base64;exec(base64.b64decode('$b64').decode())"
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        $out = docker compose --env-file $EnvFile -f $ComposeFile exec -T backend `
            python manage.py shell -c $cmd 2>&1
    }
    finally { $ErrorActionPreference = $previous }
    $line = $out | ForEach-Object { "$_" } | Where-Object { $_ -like "RESULT:*" } | Select-Object -First 1
    if (-not $line) {
        $text = ($out | ForEach-Object { "$_" }) -join " "
        throw "El shell de Django no devolvio resultado: $($text.Substring(0, [Math]::Min(300, $text.Length)))"
    }
    return ($line.Substring(7) | ConvertFrom-Json)
}

function Invoke-Api {
    param([string]$Method, [string]$Path, [string]$Token, $Body = $null)
    $params = @{
        Uri                = "$apiUrl$Path"
        Method             = $Method
        SkipHttpErrorCheck = $true
        TimeoutSec         = 30
        Headers            = @{ Authorization = "Bearer $Token" }
    }
    if ($null -ne $Body) {
        $params.Body = ($Body | ConvertTo-Json -Depth 5)
        $params.ContentType = "application/json"
    }
    $r = Invoke-WebRequest @params
    $json = $null
    try { $json = $r.Content | ConvertFrom-Json } catch { }
    return [pscustomobject]@{ Status = [int]$r.StatusCode; Json = $json }
}

# Busca una franja libre (8 a 28 dias adelante), crea una cita a ~30 h (solo para
# probar la regla de 48 horas) y devuelve los identificadores necesarios.
$PrepareCode = @'
import json
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo
from django.core.exceptions import ValidationError
from django.utils import timezone
from appointments.models import Cita
from appointments.services import validar_cita_programable
from persons.models import Medico, Paciente
from users.models import Usuario

TZ = ZoneInfo("America/Bogota")
MARCA = "Smoke test"
Cita.objects.filter(observacion__startswith=MARCA).delete()

now = timezone.localtime(timezone.now(), TZ)
paciente_user = Usuario.objects.get(username="paciente.prueba")
otro_user = Usuario.objects.get(username="paciente.ana")
paciente = Paciente.objects.get(persona=paciente_user.persona)
otro = Paciente.objects.get(persona=otro_user.persona)
medico = Medico.objects.get(persona__usuario__username="medico.prueba")

slot = None
day = now.date() + timedelta(days=8)
limite = now.date() + timedelta(days=27)
while slot is None and day <= limite:
    if day.weekday() < 5:
        for hour in (8, 9, 10, 11):
            for minute in (0, 30):
                candidato = datetime.combine(day, time(hour, minute), tzinfo=TZ)
                try:
                    validar_cita_programable(medico_id=medico.pk, fecha_hora=candidato)
                except ValidationError:
                    continue
                slot = candidato
                break
            if slot is not None:
                break
    day += timedelta(days=1)

cercana_id = None
try:
    cercana = Cita.objects.create(
        usuario=paciente_user,
        paciente=paciente,
        medico=medico,
        fecha_hora=now + timedelta(hours=30, minutes=7),
        estado="PROGRAMADA",
        observacion=MARCA + ": cancelacion con menos de 48 horas",
    )
    cercana_id = cercana.pk
except Exception:
    cercana_id = None

print("RESULT:" + json.dumps({
    "paciente_id": paciente.pk,
    "otro_paciente_id": otro.pk,
    "medico_id": medico.pk,
    "slot": slot.strftime("%Y%m%d%H%M") if slot else None,
    "cercana_id": cercana_id,
}))
'@

$CleanupCode = @'
import json
from appointments.models import Cita
total, _ = Cita.objects.filter(observacion__startswith="Smoke test").delete()
print("RESULT:" + json.dumps({"eliminadas": total}))
'@

Write-Host "Pruebas de flujos de negocio: $apiUrl`n"

$smokeClientId = "piedrazul-smoke-" + [guid]::NewGuid().ToString("N").Substring(0, 8)
$clientInternalId = $null
$prepared = $false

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

    $pac = Get-UserToken "paciente.prueba"
    $otro = Get-UserToken "paciente.ana"
    Add-Bool "Inicio de sesion de paciente.prueba" ($null -ne $pac)
    Add-Bool "Inicio de sesion de paciente.ana" ($null -ne $otro)
    if (-not $pac -or -not $otro) { throw "Faltan tokens: revisa la contrasena y los usuarios demo." }

    $ctx = Invoke-BackendPython $PrepareCode
    $prepared = $true

    $slotText = [string]$ctx.slot
    $slotIso = $null
    if ($slotText) {
        $slotIso = "{0}-{1}-{2}T{3}:{4}:00-05:00" -f $slotText.Substring(0, 4), $slotText.Substring(4, 2),
            $slotText.Substring(6, 2), $slotText.Substring(8, 2), $slotText.Substring(10, 2)
    }
    $citaId = $null

    # ---------- Agendamiento ----------
    Write-Host "`n== Agendamiento =="
    if (-not $slotIso) {
        Add-Result "Agendar una cita en una franja libre" "SKIP" "no hay franjas libres en la ventana de agendamiento"
    }
    else {
        $body = @{
            paciente   = $ctx.paciente_id
            medico     = $ctx.medico_id
            fecha_hora = $slotIso
            observacion = "Smoke test: agendamiento valido"
        }
        $r = Invoke-Api POST "/api/citas/" $pac $body
        Check-Api "Paciente agenda una cita en una franja libre" $r @(201)
        if ($r.Status -eq 201) { $citaId = $r.Json.id }

        Check-Api "Rechaza agendar la misma franja dos veces" (Invoke-Api POST "/api/citas/" $pac $body) @(400, 409)

        $ajeno = @{ paciente = $ctx.otro_paciente_id; medico = $ctx.medico_id; fecha_hora = $slotIso }
        Check-Api "Rechaza agendar a nombre de otro paciente" (Invoke-Api POST "/api/citas/" $pac $ajeno) @(400, 403)

        $pasada = @{ paciente = $ctx.paciente_id; medico = $ctx.medico_id; fecha_hora = "2020-01-01T08:00:00-05:00" }
        Check-Api "Rechaza agendar en una fecha pasada" (Invoke-Api POST "/api/citas/" $pac $pasada) @(400)

        Check-Api "Rechaza agendar sin datos obligatorios" (Invoke-Api POST "/api/citas/" $pac @{}) @(400)
    }

    # ---------- Cancelacion ----------
    Write-Host "`n== Cancelacion =="
    $stillScheduled = $false
    if ($citaId) {
        $url = "/api/citas/$citaId/"
        Check-Api "Rechaza cancelar sin elegir una justificacion" `
            (Invoke-Api PATCH $url $pac @{ estado = "CANCELADA" }) @(400)
        Check-Api "Rechaza una justificacion que no existe" `
            (Invoke-Api PATCH $url $pac @{ estado = "CANCELADA"; tipo_motivo_cancelacion = "INEXISTENTE" }) @(400)
        Check-Api "Rechaza la justificacion Otro sin texto" `
            (Invoke-Api PATCH $url $pac @{ estado = "CANCELADA"; tipo_motivo_cancelacion = "OTRO" }) @(400)
        Check-Api "Rechaza la justificacion Otro con texto en blanco" `
            (Invoke-Api PATCH $url $pac @{ estado = "CANCELADA"; tipo_motivo_cancelacion = "OTRO"; motivo_cancelacion = "   " }) @(400)
        Check-Api "Rechaza un motivo de mas de 500 caracteres" `
            (Invoke-Api PATCH $url $pac @{ estado = "CANCELADA"; tipo_motivo_cancelacion = "OTRO"; motivo_cancelacion = ("x" * 501) }) @(400)
        Check-Api "Un paciente no puede cancelar la cita de otro" `
            (Invoke-Api PATCH $url $otro @{ estado = "CANCELADA"; tipo_motivo_cancelacion = "SALUD" }) @(403, 404)

        $g = Invoke-Api GET $url $pac
        $stillScheduled = ($g.Status -eq 200 -and $g.Json.estado -eq "PROGRAMADA")
        Add-Bool "Los intentos rechazados no cambiaron la cita" $stillScheduled "estado=$($g.Json.estado)"
    }
    else {
        Add-Result "Pruebas de cancelacion sobre la cita agendada" "SKIP" "no se pudo agendar la cita de prueba"
    }

    if ($ctx.cercana_id) {
        $nearUrl = "/api/citas/$($ctx.cercana_id)/"
        Check-Api "Rechaza cancelar fuera del plazo configurado" `
            (Invoke-Api PATCH $nearUrl $pac @{ estado = "CANCELADA"; tipo_motivo_cancelacion = "SALUD" }) @(400)
        $g = Invoke-Api GET $nearUrl $pac
        Add-Bool "La cita fuera de plazo sigue programada" `
            ($g.Status -eq 200 -and $g.Json.estado -eq "PROGRAMADA") "estado=$($g.Json.estado)"
    }
    else {
        Add-Result "Rechaza cancelar fuera del plazo configurado" "SKIP" "no se pudo crear la cita de prueba"
    }

    if ($citaId -and $stillScheduled) {
        $url = "/api/citas/$citaId/"
        $motivo = "Prueba de humo: cancelacion valida"
        Check-Api "Paciente cancela con la justificacion Otro y su texto" `
            (Invoke-Api PATCH $url $pac @{ estado = "CANCELADA"; tipo_motivo_cancelacion = "OTRO"; motivo_cancelacion = $motivo }) @(200)
        $g = Invoke-Api GET $url $pac
        Add-Bool "La cita queda CANCELADA con su justificacion y su texto" `
            ($g.Json.estado -eq "CANCELADA" -and $g.Json.tipo_motivo_cancelacion -eq "OTRO" -and $g.Json.motivo_cancelacion -eq $motivo) `
            "estado=$($g.Json.estado)"
        Check-Api "Una cita cancelada no se puede reactivar" `
            (Invoke-Api PATCH $url $pac @{ estado = "PROGRAMADA" }) @(400)

        $r2 = Invoke-Api POST "/api/citas/" $pac $body
        Check-Api "La franja cancelada vuelve a estar disponible" $r2 @(201)
        if ($r2.Status -eq 201) {
            $url2 = "/api/citas/$($r2.Json.id)/"
            Check-Api "Paciente cancela con una justificacion predefinida (sin texto)" `
                (Invoke-Api PATCH $url2 $pac @{ estado = "CANCELADA"; tipo_motivo_cancelacion = "SALUD" }) @(200)
            $g2 = Invoke-Api GET $url2 $pac
            Add-Bool "La cita queda CANCELADA con la justificacion Salud" `
                ($g2.Json.estado -eq "CANCELADA" -and $g2.Json.tipo_motivo_cancelacion -eq "SALUD") `
                "estado=$($g2.Json.estado)"
        }
    }
    elseif ($citaId) {
        Add-Result "Cancelacion valida y liberacion de la franja" "SKIP" "la cita ya no estaba programada"
    }

    # ---------- Rol Auditor (solo lectura) ----------
    Write-Host "`n== Rol Auditor =="
    $aud = Get-UserToken "auditor.prueba"
    Add-Bool "Inicio de sesion de auditor.prueba" ($null -ne $aud)
    if ($aud) {
        $anio = (Get-Date).Year
        Check-Api "Auditor consulta la agenda" (Invoke-Api GET "/api/citas/agenda/" $aud) @(200)
        Check-Api "Auditor consulta el reporte anual" `
            (Invoke-Api GET "/api/reportes/citas/por-medico/?anio=$anio" $aud) @(200)
        if ($slotIso) {
            Check-Api "Auditor no puede agendar citas" `
                (Invoke-Api POST "/api/citas/" $aud @{
                    paciente = $ctx.paciente_id; medico = $ctx.medico_id
                    fecha_hora = $slotIso; observacion = "Smoke test: intento del auditor"
                }) @(403)
        }
        if ($ctx.cercana_id) {
            Check-Api "Auditor no puede cancelar citas" `
                (Invoke-Api PATCH "/api/citas/$($ctx.cercana_id)/" $aud @{ estado = "CANCELADA"; tipo_motivo_cancelacion = "SALUD" }) @(403)
        }
        Check-Api "Auditor no puede modificar la configuracion" `
            (Invoke-Api PATCH "/api/configuracion/" $aud @{}) @(403)
    }
}
catch {
    Add-Result "Ejecucion de las pruebas" "FAIL" $_.Exception.Message
}
finally {
    if ($prepared -and -not $KeepData) {
        try {
            $c = Invoke-BackendPython $CleanupCode
            Add-Result "Datos de prueba eliminados" "PASS" "$($c.eliminadas) registros"
        }
        catch { Add-Result "Datos de prueba eliminados" "FAIL" $_.Exception.Message }
    }
    if ($clientInternalId) {
        try {
            $h = Get-AdminHeaders
            Invoke-RestMethod -Method Delete -Headers $h `
                -Uri "$KeycloakAdminUrl/admin/realms/$realm/clients/$clientInternalId" | Out-Null
            $left = @(Invoke-RestMethod -Headers $h `
                -Uri "$KeycloakAdminUrl/admin/realms/$realm/clients?clientId=$smokeClientId" | Where-Object { $_ })
            Add-Bool "Cliente temporal de pruebas eliminado" ($left.Count -eq 0)
        }
        catch { Add-Result "Cliente temporal de pruebas eliminado" "FAIL" "eliminalo a mano: $smokeClientId" }
    }
}

# ---------- Resumen e informe (sin secretos) ----------
$passed = @($results | Where-Object { $_.Result -eq "PASS" }).Count
$failed = @($results | Where-Object { $_.Result -eq "FAIL" }).Count
$skipped = @($results | Where-Object { $_.Result -eq "SKIP" }).Count
$color = if ($failed -eq 0) { "Green" } else { "Red" }
Write-Host ""
Write-Host ("Resultado: {0} correctas, {1} fallidas, {2} omitidas." -f $passed, $failed, $skipped) -ForegroundColor $color

$commit = try { (git rev-parse --short HEAD 2>$null) } catch { "desconocido" }
$header = "Pruebas de flujos Piedrazul`nFecha: $((Get-Date).ToString('yyyy-MM-dd HH:mm:ss zzz'))`nCommit: $commit`nAPI: $apiUrl`n`n"
($header + ($results | Format-Table -AutoSize -Wrap | Out-String -Width 200)) |
    Set-Content -Path $ReportPath -Encoding utf8
Write-Host "Informe guardado en $ReportPath"

if ($failed -gt 0) { exit 1 }