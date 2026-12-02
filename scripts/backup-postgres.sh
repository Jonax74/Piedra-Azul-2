#!/usr/bin/env bash
# Respaldo logico de las dos bases de datos (formato custom, comprimido).
# Se ejecuta en la VM desde la raiz del repositorio. No imprime credenciales.
set -euo pipefail

ENV_FILE="${ENV_FILE:-.env.prod}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
BACKUP_DIR="${BACKUP_DIR:-$HOME/backups}"
KEEP="${KEEP:-7}"

dcp() { docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"; }
get_env() { grep -E "^$1=" "$ENV_FILE" | head -n 1 | cut -d= -f2-; }

PG_USER="$(get_env POSTGRES_ADMIN_USER)"
DBS=("$(get_env APP_DB_NAME)" "$(get_env KEYCLOAK_DB_NAME)")
STAMP="$(date +%Y%m%d_%H%M%S)"

umask 077
mkdir -p "$BACKUP_DIR"

for db in "${DBS[@]}"; do
  file="$BACKUP_DIR/${db}_${STAMP}.dump"
  started=$(date +%s)
  if ! dcp exec -T postgres pg_dump -U "$PG_USER" -d "$db" -Fc > "$file"; then
    rm -f "$file"
    echo "FALLO: no se pudo respaldar $db" >&2
    exit 1
  fi
  # Comprueba que el archivo se pueda leer como un respaldo valido.
  if ! dcp exec -T postgres pg_restore --list < "$file" > /dev/null; then
    echo "FALLO: el respaldo de $db no es valido" >&2
    exit 1
  fi
  echo "OK  $db -> $file ($(du -h "$file" | cut -f1), $(( $(date +%s) - started )) s)"
done

( cd "$BACKUP_DIR" && sha256sum ./*"_${STAMP}.dump" > "SHA256_${STAMP}.txt" )

# Retencion: conserva solo los KEEP respaldos mas recientes de cada base.
for db in "${DBS[@]}"; do
  ls -1t "$BACKUP_DIR/${db}_"*.dump 2>/dev/null | tail -n +"$((KEEP + 1))" | xargs -r rm -f --
done
ls -1t "$BACKUP_DIR"/SHA256_*.txt 2>/dev/null | tail -n +"$((KEEP + 1))" | xargs -r rm -f --

echo "Respaldo completado ($STAMP)."