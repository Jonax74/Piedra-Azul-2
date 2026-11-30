$ErrorActionPreference = "Stop"

function Get-EnvValue([string]$Name) {
    $line = Get-Content .env | Where-Object { $_ -match "^$Name=" } | Select-Object -First 1
    if (-not $line) {
        throw "Falta $Name en .env"
    }

    return ($line -replace "^$Name=", "")
}

$repositoryRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Push-Location $repositoryRoot
try {
    $backupDirectory = Join-Path $repositoryRoot "backups\zap"
    New-Item -ItemType Directory -Force -Path $backupDirectory | Out-Null

    $databaseUser = Get-EnvValue "POSTGRES_USER"
    $databases = @(
        (Get-EnvValue "POSTGRES_DB"),
        (Get-EnvValue "KEYCLOAK_DB")
    )
    $timestamp = Get-Date -Format "yyyyMMdd-HHmmss"

    foreach ($database in $databases) {
        $containerFile = "/tmp/piedrazul-zap-$timestamp-$database.dump"
        $localFile = Join-Path $backupDirectory "$database-before-scan-$timestamp.dump"

        docker compose exec -T postgres pg_dump `
            --format=custom `
            --username $databaseUser `
            --dbname $database `
            --file $containerFile
        if ($LASTEXITCODE -ne 0) {
            throw "pg_dump falló para la base $database."
        }

        try {
            docker compose exec -T postgres pg_restore --list $containerFile | Out-Null
            if ($LASTEXITCODE -ne 0) {
                throw "pg_restore no pudo validar la copia de $database."
            }

            docker compose cp "postgres:$containerFile" $localFile
            if ($LASTEXITCODE -ne 0) {
                throw "No se pudo copiar el respaldo de $database al equipo."
            }

            $remoteHashOutput = docker compose exec -T postgres sha256sum $containerFile
            if ($LASTEXITCODE -ne 0) {
                throw "No se pudo verificar el respaldo de $database."
            }
            $remoteHash = ($remoteHashOutput -split "\s+")[0]
            $localHash = (Get-FileHash -LiteralPath $localFile -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($remoteHash -ne $localHash) {
                throw "La verificación SHA-256 falló para $database."
            }

            Write-Host "Respaldo verificado: $localFile"
        }
        finally {
            docker compose exec -T postgres rm -f $containerFile | Out-Null
        }
    }
}
finally {
    Pop-Location
}
