#!/usr/bin/env bash
# Prueba de restauracion: restaura un respaldo en una base TEMPORAL y compara el
# numero de filas por tabla con la base original. No modifica las bases reales.
# Uso: bash scripts/restore-check.sh <archivo.dump> <nombre_base> [regex_tablas_a_ignorar]
set -euo pipefail

DUMP="${1:?Uso: restore-check.sh <archivo.dump> <nombre_base> [regex_a_ignorar]}"
DB="${2:?Falta el nombre de la base original}"
EXCLUDE="${3:-^\$}"

ENV_FILE="${ENV_FILE:-.env.prod}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"

dcp() { docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"; }
get_env() { grep -E "^$1=" "$ENV_FILE" | head -n 1 | cut -d= -f2-; }

[ -f "$DUMP" ] || { echo "No existe $DUMP" >&2; exit 1; }

PG_USER="$(get_env POSTGRES_ADMIN_USER)"
TEMP_DB="${DB}_restore_test"

psql_admin() { dcp exec -T postgres psql -U "$PG_USER" -v ON_ERROR_STOP=1 "$@"; }
cleanup() { psql_admin -d postgres -q -c "DROP DATABASE IF EXISTS \"$TEMP_DB\";" > /dev/null 2>&1 || true; }
trap cleanup EXIT

# Cuenta las filas de cada tabla del esquema public (excluye las que coincidan con el regex).
COUNT_SQL="SELECT table_name || ' ' || (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I', table_schema, table_name), false, true, '')))[1]::text FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE' AND table_name !~ '$EXCLUDE' ORDER BY table_name;"

started=$(date +%s)
echo "Creando la base temporal $TEMP_DB ..."
cleanup
psql_admin -d postgres -q -c "CREATE DATABASE \"$TEMP_DB\";"

echo "Restaurando $(basename "$DUMP") ..."
if ! dcp exec -T postgres pg_restore -U "$PG_USER" -d "$TEMP_DB" --no-owner --no-privileges < "$DUMP"; then
  echo "FALLO: pg_restore reporto errores" >&2
  exit 1
fi
elapsed=$(( $(date +%s) - started ))

original="$(psql_admin -d "$DB" -At -c "$COUNT_SQL")"
restored="$(psql_admin -d "$TEMP_DB" -At -c "$COUNT_SQL")"
tables=$(echo "$restored" | wc -l)

echo "$restored" | head -n 20
if [ "$original" == "$restored" ]; then
  echo "RESTAURACION VERIFICADA: $tables tablas con las mismas filas que la original ($elapsed s)."
else
  echo "DIFERENCIAS entre la base original (<) y la restaurada (>):" >&2
  diff <(echo "$original") <(echo "$restored") >&2 || true
  exit 1
fi