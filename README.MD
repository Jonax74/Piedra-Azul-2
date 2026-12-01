## Inicio rápido para desarrollo

El proyecto se ejecuta con Docker Compose para que todos los integrantes usen
las mismas versiones de PostgreSQL, Keycloak, Django y Angular. No es necesario
instalar Python, Node.js ni las dependencias del proyecto en el equipo anfitrión.

### Requisitos

- Git.
- Docker Desktop con Docker Compose v2 (en Windows, usar contenedores Linux).
- PowerShell para los scripts de apoyo incluidos en `scripts/`.

### Servicios del entorno local

`docker-compose.yml` levanta la aplicación completa. No ejecutes Django ni
Angular directamente en el equipo anfitrión para el flujo normal de desarrollo:

| Servicio | URL o puerto local | Uso |
| --- | --- | --- |
| `frontend` | <http://localhost:4200> | Aplicación Angular; los cambios del código se recargan automáticamente. |
| `backend` | <http://localhost:8000/api/> | API Django; aplica migraciones al iniciar. |
| `keycloak` | <http://localhost:8080> | Inicio de sesión, realm `piedrazul` y usuarios. |
| `postgres` | `localhost:5432` | Base `piedra_db`; los datos se guardan en un volumen Docker. |

Las URLs son las predeterminadas. La aplicación que corre en el navegador usa
`localhost`; entre contenedores se usan los nombres DNS de Compose (`backend`,
`frontend`, `keycloak` y `postgres`).

### Preparar y levantar el proyecto

Desde la raíz del repositorio, crea `.env` a partir de la plantilla **solo si
aún no existe**. Luego construye e inicia los contenedores:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

En macOS/Linux, crea `.env` con:

```sh
[ -f .env ] || cp .env.example .env
```

`docker compose config --quiet` valida la configuración sin imprimir sus
valores. Si informa variables sin definir, confirma que `.env` esté en la raíz
y tenga los valores de `.env.example`.

La primera ejecución puede tardar mientras Docker descarga imágenes y construye
las dependencias. Espera a que `backend` figure como `healthy` y `frontend`
esté iniciado en `docker compose ps`. Django aplica las migraciones
automáticamente al iniciar. Keycloak importa el realm, el cliente público y los
roles iniciales. Después, abre:

- Aplicación Angular: <http://localhost:4200>
- API Django: <http://localhost:8000/api/>
- Keycloak: <http://localhost:8080>
- PostgreSQL: `localhost:5432` (base de datos `piedra_db`)

La base PostgreSQL conserva los datos en el volumen `postgres_data` entre
reinicios. El script `docker/postgres/init-databases.sql` se ejecuta únicamente
cuando PostgreSQL inicializa un volumen vacío; cambiarlo no recrea bases de
datos en un volumen ya existente.

Para activar el tema Piedrazul en el realm y crear los usuarios de prueba,
ejecuta una vez cada script desde la raíz:

```powershell
.\scripts\configure-keycloak-theme.ps1
.\scripts\provision-demo-users.ps1
```

Las cuentas de prueba usan la contraseña `Piedrazul123!`. Son únicamente para
desarrollo local; no reutilices estas credenciales en otros entornos.
El script local crea y asigna también el rol `AUDITOR` a `auditor.prueba`,
incluso si el realm ya existía antes de agregar ese rol al archivo de importación.
En producción, crea el rol en el realm existente desde la consola de Keycloak y
asígnalo únicamente a las cuentas autorizadas; no se aprovisiona una cuenta
demo de Auditor en ese entorno.

### Trabajo diario

- `docker compose up -d` inicia los servicios; `docker compose down` los detiene
  sin borrar los datos de PostgreSQL.
- Los cambios de código en `backend/` y `frontend-app/` se reflejan desde los
  volúmenes montados. Angular observa cambios también en Windows.
- Después de modificar `backend/requirements.txt`, reconstruye el backend con
  `docker compose up --build -d backend`.
- Después de modificar `frontend-app/package.json` o `package-lock.json`,
  actualiza las dependencias del volumen con
  `docker compose run --rm --no-deps frontend npm ci` y reinicia Angular con
  `docker compose restart frontend`.
- Django aplica las migraciones pendientes al iniciar. Para generarlas después
  de cambiar modelos, ejecuta
  `docker compose exec backend python manage.py makemigrations` y conserva los
  archivos de migración en el control de versiones.
- Para revisar registros: `docker compose logs -f backend frontend keycloak`.
- Para detener y **borrar permanentemente** los datos locales de la base de
  datos: `docker compose down -v`. No uses `-v` como parte del cierre habitual.

### Configuración y colaboración

- `.env` contiene configuración local y no se debe subir al repositorio.
  Comparte cambios de configuración actualizando `.env.example`, nunca
  publicando contraseñas o claves reales.
- Para iniciar Compose, la configuración que se lee es el `.env` de la raíz.
  Ahí se definen `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`,
  `KEYCLOAK_DB`, `KEYCLOAK_ADMIN`, `KEYCLOAK_ADMIN_PASSWORD`,
  `POSTGRES_PORT`, `KEYCLOAK_PORT`, `DJANGO_DEBUG`, `DJANGO_SECRET_KEY` y
  `DJANGO_ALLOWED_HOSTS`, además de los indicadores de proxy HTTPS. La plantilla
  `.env.example` contiene valores locales de ejemplo; no son credenciales seguras
  ni deben usarse en producción.
- `POSTGRES_PORT` y `KEYCLOAK_PORT` cambian los puertos publicados en el equipo.
  Los puertos de Django (`8000`) y Angular (`4200`) están definidos en
  `docker-compose.yml`; si se cambian, también hay que revisar las URLs que usa
  el frontend y el cliente de Keycloak.
- Los valores predeterminados de `.env.example` son solo para desarrollo local.
  Cambia las credenciales de prueba si expones los servicios en una red; no uses
  esta configuración para producción.
- Los puertos predeterminados son `4200` (Angular), `8000` (Django), `8080`
  (Keycloak) y `5432` (PostgreSQL). Si uno está ocupado, detén el servicio local
  que lo usa antes de iniciar Compose. Cambiar los puertos publicados de Angular,
  Django o Keycloak también requiere actualizar las URLs de desarrollo del
  frontend y los orígenes permitidos del cliente/servidor.
- Los nombres de servicio de Compose (`backend`, `frontend`, `postgres` y
  `keycloak`) son los nombres DNS dentro de la red Docker. El navegador usa
  `localhost`; no cambies las URLs internas por `localhost` en la configuración
  del backend.
- Este Compose está preparado para desarrollo: usa `start-dev` de Keycloak,
  `runserver` de Django y el servidor de desarrollo de Angular. No lo expongas
  como configuración de producción.
- `DJANGO_BEHIND_PROXY=True` y `HTTPS_BEHIND_PROXY=True` habilitan el tratamiento
  de HTTPS detrás de un proxy/ingress; úsalos solo cuando el proxy termine TLS y
  reenvíe correctamente el protocolo. HSTS se envía únicamente en esa
  configuración (y Django requiere además `DJANGO_DEBUG=False`). Déjalos en
  `False` para el entorno local HTTP.
- Si se agregan servicios, dependencias o variables necesarias para desarrollar,
  documenta y versiona sus archivos de configuración de ejemplo para que todos
  puedan reproducir el entorno.

## Usuarios demo

Con PostgreSQL y Keycloak levantados, ejecuta desde la raiz del proyecto:

```powershell
.\scripts\provision-demo-users.ps1
```

El script crea o actualiza las cuentas del realm `piedrazul`, asigna sus roles,
sincroniza sus IDs con PostgreSQL y deja la contrasena de prueba en
`Piedrazul123!`.

Las cuentas `medico.carlos` y `paciente.ana` quedan vinculadas a sus personas
correspondientes. La vinculacion tambien puede hacerse al crear o editar un
paciente o medico usando el campo opcional `usuario_id` en la API.

Para producción, primero crea las filas de PostgreSQL con el comando Django y
luego ejecuta el script que crea las cuentas de Keycloak y vincula sus IDs:

```powershell
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T backend python manage.py seed_demo_data
.\scripts\provision-demo-users.prod.ps1 -Password "<contraseña segura>"
```

`seed_demo_data` se puede ejecutar de nuevo sin duplicar registros y conserva
cualquier `keycloak_user_id` ya vinculado. Usa una contraseña segura y no la
reutilices en otros entornos.

## Preparar OWASP ZAP

Usar solo el entorno local de pruebas; no ejecutar un escaneo activo contra
produccion. La base `piedra_db` ya contiene datos de prueba. Desde PowerShell,
con Docker Compose iniciado, prepara las cuentas aisladas para ZAP:

```powershell
.\scripts\prepare-zap-test.ps1
```

El script crea o actualiza solo las cuentas `paciente1`, `paciente2`,
`agendador1` y `admin1` en el realm `piedrazul`, las vincula con roles y datos
locales sintéticos, valida el esquema OpenAPI y respalda `piedra_db` y
`keycloak_db` en `backups/zap/` antes del escaneo. La contraseña local por
defecto es `Piedrazul123!`; puedes pasar otra con `-Password`. No reutilices
esas cuentas o contraseñas en otros entornos.

En ZAP, importa `http://localhost:8000/api/schema/` con la opción de importar
OpenAPI y configura el Context para incluir `http://localhost:4200` y
`http://localhost:8000`. El esquema declara autenticación Bearer; para recorrer
endpoints protegidos configura en ZAP la autenticación/token de cada cuenta de
prueba. No incluyas `http://localhost:8080` (Keycloak) en este escaneo salvo que
también quieras evaluar el proveedor de identidad: la alerta anterior de token
anti-CSRF provenía de su formulario, no de la aplicación.

Ejecuta el escaneo activo solo contra esos servicios locales y conserva los
respaldos de PostgreSQL en `backups/zap/` hasta acabar. HSTS solo se envía en
conexiones HTTPS; el entorno local HTTP no permite confirmar esa cabecera.
Compruébala en un entorno HTTPS que termine TLS en el proxy configurado para
reenviar `X-Forwarded-Proto: https`.

El esquema y Swagger UI están disponibles solo con `DJANGO_DEBUG=True`:
<http://localhost:8000/api/schema/> y <http://localhost:8000/api/docs/>.

## Pruebas automatizadas

El proyecto tiene pruebas unitarias para backend y frontend. En la ultima
verificacion se ejecutaron correctamente 25 pruebas Django y 41 pruebas
Angular distribuidas en 22 archivos.

### Que cubren

- **Citas y agenda (backend):** alcance de citas por paciente, permisos de
	configuracion, generacion de franjas, dias festivos, horarios ocupados,
	intervalos medicos y limites de la ventana de agendamiento. Las pruebas
	estan en `backend/appointments/tests.py`.
- **Personas y usuarios (backend):** vinculacion de usuarios con pacientes o
	medicos, validacion de roles y sincronizacion de roles recibidos desde
	Keycloak. Las pruebas estan en `backend/persons/tests.py` y
	`backend/users/tests.py`.
- **Autenticacion (backend):** manejo del encabezado Bearer, configuracion del
	emisor, validacion del JWT y adaptacion de sus claims al usuario de DRF. Las
	pruebas estan en `backend/config/security/tests.py`.
- **Servicios frontend:** rutas, metodos HTTP, parametros, payloads y cache de
	las peticiones para citas, personas, medicos, configuracion y disponibilidad.
- **Acceso frontend:** inicializacion de autenticacion, permisos por rol y
	envio del token Bearer en solicitudes API.
- **Flujos de interfaz:** calendario y reserva de citas, configuracion de
	semanas, validacion de cruces de disponibilidad, filtros y paginacion de
	agenda, lista personal de citas, dashboard y busqueda de medicos.

Las pruebas frontend reemplazan las dependencias HTTP y de autenticacion con
dobles de prueba; no necesitan levantar Django ni Keycloak. Las pruebas JWT del
backend simulan el cliente JWKS y la decodificacion del token, por lo que
tampoco requieren conectarse a Keycloak. Django utiliza una base temporal para
sus pruebas y necesita poder conectarse al PostgreSQL configurado en
`backend/.env`.

### Como ejecutarlas

Desde la raiz del repositorio, en PowerShell:

```powershell
Push-Location backend
.\venv\Scripts\python.exe manage.py test
Pop-Location
```

Para ejecutar las pruebas del frontend:

```powershell
Push-Location frontend-app
npm install
npm test -- --watch=false
Pop-Location
```

El script de frontend ejecuta Angular/Vitest con `--isolate=false`, configurado
para evitar cierres inesperados de workers en Windows. Si solo se quieren
ejecutar pruebas especificas, Angular acepta `--include`; por ejemplo:

```powershell
npx ng test --include=src/app/pages/agendar-cita/agendar-cita.spec.ts --watch=false
```

`common`, `notifications` y la pagina `Citas` aun no tienen logica propia
significativa; por eso no se les atribuye cobertura de comportamiento adicional.

## Tema de inicio de sesion de Keycloak

Keycloak incluye el tema visual de Piedrazul desde `docker/keycloak/themes`.
El tema se monta al iniciar el contenedor. Actívalo en el realm `piedrazul`
(este script no modifica usuarios ni contraseñas):

```powershell
.\scripts\configure-keycloak-theme.ps1
```

El tema mantiene la autenticacion en Keycloak, aplica el logo y la paleta de
colores de la aplicacion y muestra sus textos en espanol. La pantalla de acceso
usa un diseno adaptable con el formulario y la marca Piedrazul en paneles
separados, controles mas claros y mensajes de seguridad.

## Registro de pacientes

La vista **Regístrate** está disponible desde la pantalla de inicio de sesión.
Al completar el formulario, el backend crea la cuenta en Keycloak con el rol
`PACIENTE` y registra en la base de datos su usuario, persona y perfil de
paciente. El usuario puede iniciar sesión inmediatamente con el nombre de
usuario y contraseña elegidos.

Los usuarios con rol `AGENDADOR` también pueden registrar pacientes desde la
navegación principal o desde **Resumen**, **Agendar cita** y **Agenda**. El
formulario reutiliza el mismo flujo de creación de cuenta y confirma el
resultado dentro de la aplicación.

Las migraciones se aplican automáticamente cuando inicia el contenedor backend.
También se pueden aplicar manualmente desde la raíz del proyecto:

```powershell
docker compose exec backend python manage.py migrate
```

Para el entorno local, el backend usa `KEYCLOAK_ADMIN` y
`KEYCLOAK_ADMIN_PASSWORD` del `.env` para aprovisionar la cuenta mediante la
API administrativa de Keycloak; esas credenciales nunca se envían al navegador.
En una instalación de producción, configura credenciales de servicio con los
permisos mínimos necesarios para administrar usuarios y asignar el rol
`PACIENTE`.

Los usuarios con rol `MEDICO` pueden consultar **Mi agenda** desde la pestaña
Agenda. La vista muestra exclusivamente citas del perfil médico vinculado y
permite filtrarlas por fecha.

Los usuarios con rol `AGENDADOR` pueden consultar la agenda por profesional y
fecha. El calendario solo habilita fechas con citas para el profesional
seleccionado, o fechas con citas de cualquier profesional cuando no hay uno
seleccionado. Al elegir ambos filtros aparece **Exportar CSV**, que descarga el
listado de pacientes con fecha, hora, nombre, documento, teléfono y estado; las
citas canceladas se excluyen del calendario y del archivo.
