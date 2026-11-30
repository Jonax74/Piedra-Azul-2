# Pirámide de pruebas — RNF-3

## Alcance

La suite automatizada cubre el agendamiento de citas con datos sintéticos. Se
complementan las pruebas unitarias ya existentes con un caso de integración,
uno de sistema y uno de aceptación en `backend/appointments/test_pyramid.py`.

| Nivel | Caso implementado | Qué valida |
|---|---|---|
| Unidad | Suite Django existente | Reglas de dominio, validaciones, permisos y componentes aislados. |
| Integración | `AppointmentIntegrationTests` | Servicio de disponibilidad integrado con horarios y citas persistidos; una cita ocupada no se ofrece de nuevo. |
| Sistema | `AppointmentSystemTests` | Solicitud HTTP a la API de disponibilidad, vista y servicio consultando configuración y datos relacionados. |
| Aceptación | `AppointmentAcceptanceTests` | Flujo del paciente: consultar franjas, elegir una, reservarla y verificar su persistencia como `PROGRAMADA`. |

Las pruebas usan SQLite temporal y `APIClient.force_authenticate` para
representar el rol `PACIENTE`; no requieren que PostgreSQL, Keycloak o Docker
estén activos. El reloj se congela y los registros son sintéticos para que el
resultado sea repetible. Por ello, estos casos no sustituyen una validación de
despliegue contra PostgreSQL/Keycloak ni una prueba manual con usuarios.

## Ejecución reproducible

Desde la raíz del repositorio, con las dependencias de `backend/requirements.txt`
instaladas en `.venv`:

```powershell
Set-Location backend
..\.venv\Scripts\python.exe manage.py test --settings=config.test_settings --verbosity=2
```

Para ejecutar solo los tres niveles agregados:

```powershell
..\.venv\Scripts\python.exe manage.py test appointments.test_pyramid --settings=config.test_settings --verbosity=2
```

`config.test_settings` usa una base SQLite temporal creada y eliminada por el
ejecutor de Django.

## Evidencia de ejecución

Ejecución realizada el **29 de noviembre de 2026**, en el entorno local con
Python 3.14.3 y Django 6.1.3:

```text
Command: manage.py test --settings=config.test_settings --verbosity=1
Found 79 test(s).
...
Ran 79 tests in 0.581s
OK
System check identified no issues (0 silenced).
```

Resultado de la ejecución focalizada:

```text
Command: manage.py test appointments.test_pyramid --settings=config.test_settings --verbosity=2
Found 3 test(s).
Ran 3 tests in 0.064s
OK
System check identified no issues (0 silenced).
```

La salida local incluyó una advertencia no bloqueante de WhiteNoise porque el
directorio `backend/staticfiles/` no existe en el entorno de pruebas; las 79
pruebas finalizaron correctamente.
