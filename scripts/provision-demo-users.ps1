param(
    [string]$Password = "Piedrazul123!",
    [switch]$ZapOnly
)

$ErrorActionPreference = "Stop"

function Get-EnvValue([string]$Name) {
    $line = Get-Content .env | Where-Object { $_ -match "^$Name=" } | Select-Object -First 1
    if (-not $line) {
        throw "Falta $Name en .env"
    }

    return ($line -replace "^$Name=", "")
}

$keycloakUrl = "http://localhost:$((Get-EnvValue 'KEYCLOAK_PORT'))"
$adminUsername = Get-EnvValue 'KEYCLOAK_ADMIN'
$adminPassword = Get-EnvValue 'KEYCLOAK_ADMIN_PASSWORD'
$realm = "piedrazul"

$tokenResponse = Invoke-RestMethod -Method Post `
    -Uri "$keycloakUrl/realms/master/protocol/openid-connect/token" `
    -Body @{
        username = $adminUsername
        password = $adminPassword
        grant_type = "password"
        client_id = "admin-cli"
    }
$headers = @{ Authorization = "Bearer $($tokenResponse.access_token)" }

function Ensure-RealmRole([string]$RoleName) {
    $roleUri = "$keycloakUrl/admin/realms/$realm/roles/$RoleName"
    try {
        return Invoke-RestMethod -Headers $headers -Uri $roleUri
    }
    catch {
        $statusCode = 0
        if ($_.Exception.Response) {
            $statusCode = [int]$_.Exception.Response.StatusCode
        }
        if ($statusCode -ne 404) {
            throw
        }
    }

    Invoke-RestMethod -Method Post -Headers $headers `
        -Uri "$keycloakUrl/admin/realms/$realm/roles" `
        -ContentType "application/json" `
        -Body (@{ name = $RoleName } | ConvertTo-Json)

    return Invoke-RestMethod -Headers $headers `
        -Uri $roleUri
}

Ensure-RealmRole "AUDITOR" | Out-Null

if ($ZapOnly) {
    docker compose exec -T backend python manage.py seed_zap_test_data
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudieron preparar los datos locales de prueba para ZAP."
    }

    $demoUsers = @(
        @{ Username = "paciente1"; FirstName = "Paciente"; LastName = "Uno"; Email = "paciente1@piedrazul.local"; Role = "PACIENTE" },
        @{ Username = "paciente2"; FirstName = "Paciente"; LastName = "Dos"; Email = "paciente2@piedrazul.local"; Role = "PACIENTE" },
        @{ Username = "agendador1"; FirstName = "Agendador"; LastName = "ZAP"; Email = "agendador1@piedrazul.local"; Role = "AGENDADOR" },
        @{ Username = "admin1"; FirstName = "Administrador"; LastName = "ZAP"; Email = "admin1@piedrazul.local"; Role = "ADMIN" }
    )
}
else {
    $demoUsers = @(
        @{ Username = "admin.prueba"; FirstName = "Admin"; LastName = "Prueba"; Email = "admin@piedrazul.local"; Role = "ADMIN" },
        @{ Username = "agendador.prueba"; FirstName = "Agendador"; LastName = "Prueba"; Email = "agendador@piedrazul.local"; Role = "AGENDADOR" },
        @{ Username = "medico.prueba"; FirstName = "Medico"; LastName = "Prueba"; Email = "medico@piedrazul.local"; Role = "MEDICO" },
        @{ Username = "medico.carlos"; FirstName = "Carlos"; LastName = "Mora"; Email = "carlos@piedrazul.local"; Role = "MEDICO" },
        @{ Username = "paciente.prueba"; FirstName = "Paciente"; LastName = "Prueba"; Email = "paciente@piedrazul.local"; Role = "PACIENTE" },
        @{ Username = "paciente.ana"; FirstName = "Ana"; LastName = "Torres"; Email = "ana@piedrazul.local"; Role = "PACIENTE" },
        @{ Username = "auditor.prueba"; FirstName = "Auditor"; LastName = "Prueba"; Email = "auditor@piedrazul.local"; Role = "AUDITOR" }
    )
}

foreach ($demoUser in $demoUsers) {
    $encodedUsername = [Uri]::EscapeDataString($demoUser.Username)
    $users = Invoke-RestMethod -Headers $headers `
        -Uri "$keycloakUrl/admin/realms/$realm/users?username=$encodedUsername"
    $user = $users | Where-Object { $_.username -eq $demoUser.Username } | Select-Object -First 1

    if (-not $user) {
        Invoke-RestMethod -Method Post -Headers $headers `
            -Uri "$keycloakUrl/admin/realms/$realm/users" `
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
            -Uri "$keycloakUrl/admin/realms/$realm/users?username=$encodedUsername"
        $user = $users | Where-Object { $_.username -eq $demoUser.Username } | Select-Object -First 1
    }

    Invoke-RestMethod -Method Put -Headers $headers `
        -Uri "$keycloakUrl/admin/realms/$realm/users/$($user.id)" `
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
        -Uri "$keycloakUrl/admin/realms/$realm/users/$($user.id)/reset-password" `
        -ContentType "application/json" `
        -Body (@{
            type = "password"
            value = $Password
            temporary = $false
        } | ConvertTo-Json)

    $role = Invoke-RestMethod -Headers $headers `
        -Uri "$keycloakUrl/admin/realms/$realm/roles/$($demoUser.Role)"
    $rolePayload = ConvertTo-Json -InputObject ([array]$role) -Depth 5
    Invoke-RestMethod -Method Post -Headers $headers `
        -Uri "$keycloakUrl/admin/realms/$realm/users/$($user.id)/role-mappings/realm" `
        -ContentType "application/json" `
        -Body $rolePayload

    $sql = "UPDATE usuario SET keycloak_user_id = '$($user.id)' WHERE username = '$($demoUser.Username)';"
    docker compose exec -T postgres psql -U (Get-EnvValue 'POSTGRES_USER') -d (Get-EnvValue 'POSTGRES_DB') -c $sql | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "No se pudo vincular $($demoUser.Username) con su cuenta de Keycloak."
    }
    Write-Host "Configurado: $($demoUser.Username) [$($demoUser.Role)]"
}

Write-Host "Contrasena de prueba para todas las cuentas: $Password"