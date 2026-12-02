param(
    [Parameter(Mandatory = $true)][string]$Password,
    [string]$EnvFile = ".env.prod",
    [string]$ComposeFile = "docker-compose.prod.yml",
    [string]$KeycloakUrl = "http://localhost:8080"
)

$ErrorActionPreference = "Stop"

if ($Password.Length -lt 12) {
    throw "Usa una contraseña de al menos 12 caracteres."
}

function Get-EnvValue([string]$Name) {
    $line = Get-Content $EnvFile | Where-Object { $_ -match "^$Name=" } | Select-Object -First 1
    if (-not $line) {
        throw "Falta $Name en $EnvFile"
    }
    return ($line -replace "^$Name=", "").Trim()
}

function Invoke-Compose {
    docker compose --env-file $EnvFile -f $ComposeFile @args
}

$adminUsername = Get-EnvValue 'KEYCLOAK_ADMIN'
$adminPassword = Get-EnvValue 'KEYCLOAK_ADMIN_PASSWORD'
$appDbUser = Get-EnvValue 'APP_DB_USER'
$appDbName = Get-EnvValue 'APP_DB_NAME'
$realm = "piedrazul"

function Get-AdminHeaders {
    $tokenResponse = Invoke-RestMethod -Method Post `
        -Uri "$KeycloakUrl/realms/master/protocol/openid-connect/token" `
        -Body @{
            username = $adminUsername
            password = $adminPassword
            grant_type = "password"
            client_id = "admin-cli"
        }
    return @{ Authorization = "Bearer $($tokenResponse.access_token)" }
}

$demoUsers = @(
    @{ Username = "admin.prueba"; FirstName = "Admin"; LastName = "Prueba"; Email = "admin@piedrazul.local"; Role = "ADMIN" },
    @{ Username = "agendador.prueba"; FirstName = "Agendador"; LastName = "Prueba"; Email = "agendador@piedrazul.local"; Role = "AGENDADOR" },
    @{ Username = "medico.prueba"; FirstName = "Medico"; LastName = "Prueba"; Email = "medico@piedrazul.local"; Role = "MEDICO" },
    @{ Username = "medico.carlos"; FirstName = "Carlos"; LastName = "Mora"; Email = "carlos@piedrazul.local"; Role = "MEDICO" },
    @{ Username = "paciente.prueba"; FirstName = "Paciente"; LastName = "Prueba"; Email = "paciente@piedrazul.local"; Role = "PACIENTE" },
    @{ Username = "paciente.ana"; FirstName = "Ana"; LastName = "Torres"; Email = "ana@piedrazul.local"; Role = "PACIENTE" },
    @{ Username = "auditor.prueba"; FirstName = "Auditor"; LastName = "Prueba"; Email = "auditor@piedrazul.local"; Role = "AUDITOR" }
)

foreach ($demoUser in $demoUsers) {
    $headers = Get-AdminHeaders
    $encodedUsername = [Uri]::EscapeDataString($demoUser.Username)
    $users = Invoke-RestMethod -Headers $headers `
        -Uri "$KeycloakUrl/admin/realms/$realm/users?username=$encodedUsername"
    $user = $users | Where-Object { $_.username -eq $demoUser.Username } | Select-Object -First 1

    if (-not $user) {
        Invoke-RestMethod -Method Post -Headers $headers `
            -Uri "$KeycloakUrl/admin/realms/$realm/users" `
            -ContentType "application/json" `
            -Body (@{
                username = $demoUser.Username
                firstName = $demoUser.FirstName
                lastName = $demoUser.LastName
                email = $demoUser.Email
                enabled = $true
                emailVerified = $true
            } | ConvertTo-Json)

        $users = Invoke-RestMethod -Headers $headers `
            -Uri "$KeycloakUrl/admin/realms/$realm/users?username=$encodedUsername"
        $user = $users | Where-Object { $_.username -eq $demoUser.Username } | Select-Object -First 1
    }

    Invoke-RestMethod -Method Put -Headers $headers `
        -Uri "$KeycloakUrl/admin/realms/$realm/users/$($user.id)" `
        -ContentType "application/json" `
        -Body (@{
            username = $demoUser.Username
            firstName = $demoUser.FirstName
            lastName = $demoUser.LastName
            email = $demoUser.Email
            enabled = $true
            emailVerified = $true
            requiredActions = @()
        } | ConvertTo-Json)

    Invoke-RestMethod -Method Put -Headers $headers `
        -Uri "$KeycloakUrl/admin/realms/$realm/users/$($user.id)/reset-password" `
        -ContentType "application/json" `
        -Body (@{
            type = "password"
            value = $Password
            temporary = $false
        } | ConvertTo-Json)

    try {
        $role = Invoke-RestMethod -Headers $headers `
            -Uri "$KeycloakUrl/admin/realms/$realm/roles/$($demoUser.Role)"
    }
    catch {
        if ([int]$_.Exception.Response.StatusCode -ne 404) { throw }
        Invoke-RestMethod -Method Post -Headers $headers -ContentType "application/json" `
            -Uri "$KeycloakUrl/admin/realms/$realm/roles" `
            -Body (@{ name = $demoUser.Role } | ConvertTo-Json)
        $role = Invoke-RestMethod -Headers $headers `
            -Uri "$KeycloakUrl/admin/realms/$realm/roles/$($demoUser.Role)"
    }
    $rolePayload = ConvertTo-Json -InputObject ([array]$role) -Depth 5
    Invoke-RestMethod -Method Post -Headers $headers `
        -Uri "$KeycloakUrl/admin/realms/$realm/users/$($user.id)/role-mappings/realm" `
        -ContentType "application/json" `
        -Body $rolePayload

    # RETURNING permite saber si la fila existía; sin ella, el vínculo no se crea.
    $sql = "UPDATE usuario SET keycloak_user_id = '$($user.id)' WHERE username = '$($demoUser.Username)' RETURNING username;"
    $updated = Invoke-Compose exec -T postgres psql -q -U $appDbUser -d $appDbName -t -A -c $sql
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo vincular $($demoUser.Username) con su cuenta de Keycloak."
    }
    if (-not $updated) {
        Write-Warning "No existe la fila '$($demoUser.Username)' en la tabla usuario: la cuenta de Keycloak se creó pero NO quedó vinculada."
    }
    Write-Host "Configurado: $($demoUser.Username) [$($demoUser.Role)]"
}

Write-Host "Listo. Guarda la contraseña en un lugar seguro; no se vuelve a mostrar."