# Informe técnico de seguridad web — OWASP ZAP

**Piedrazul Web · versión 2 · 28 de noviembre de 2026**  
**OWASP Top 10:2025 · A01 Broken Access Control y A02 Security Misconfiguration**  
**Herramienta:** OWASP ZAP 2.17.0 · **Autor:** DEVCORE Software Studio

## 1. Resumen ejecutivo

Se revisaron las pruebas manuales de acceso entre pacientes y el escaneo pasivo de ZAP en el entorno local.

- **A01 — Broken Access Control:** en el escenario probado, `paciente1` recibió `404` al solicitar la cita de `paciente2`; su propia cita respondió `200`. No se observó acceso horizontal no autorizado. La conclusión se limita a ese endpoint, esos usuarios y el método `GET`.
- **A02 / H1 — CSP ausente:** confirmada en el frontend durante v1. En v2 se añadió la política CSP al servidor Angular y a los encabezados de `angular.json`; la respuesta HTML y el recurso `silent-check-sso.html` ya la incluyen. El informe HTML v2 conserva cinco alertas sobre respuestas `OPTIONS` de la API, no sobre documentos HTML.
- **Riesgo residual:** ZAP sigue señalando `unsafe-inline` en la CSP y divulgación de encabezados del servidor de desarrollo. Son mejoras pendientes, no evidencia de que la CSP falte en las páginas HTML.
- La alerta anti-CSRF y la redirección de Keycloak observadas anteriormente **no se reevaluaron** en v2. No se declaran corregidas.

El HTML final de ZAP informa **0 alertas altas, 3 medias, 4 bajas y 5 informativas** (12 tipos). Los detalles se valoran con contexto; una alerta automática no demuestra por sí sola explotabilidad.

## 2. Alcance y entorno

| Elemento | Detalle |
|---|---|
| Fecha de la prueba v1 | Noche del 31 de octubre de 2026, hora Colombia; informe del 1 de noviembre |
| Fecha de la prueba v2 | 28 de noviembre de 2026 |
| Aplicación | `http://localhost:4200` (Angular 22 con SSR, `ng serve`) y `http://localhost:8000` (Django 6.1, DRF, `DEBUG=True`) |
| Identidad y datos | Keycloak 26, PostgreSQL 16 y cuentas sintéticas por rol |
| Descubrimiento API | OpenAPI 3.0.3; 29 rutas declaradas en `/api/schema/` |
| Pruebas | Navegación con el navegador de ZAP, análisis pasivo y verificaciones manuales con el Solicitante |
| Fuera de alcance | Producción, dominios externos y evaluación de seguridad de Keycloak en v2 |

Se usaron datos sintéticos y se generaron respaldos de `piedra_db` y `keycloak_db`, validados con `pg_restore --list` y SHA-256. En la verificación de este informe, `manage.py check` y las 98 pruebas Django finalizaron correctamente. **No se ejecutó escaneo activo**; no se probaron todas las rutas, roles ni métodos HTTP.

## 3. A01:2025 — Broken Access Control

La verificación manual documentada comparó el acceso a citas con dos cuentas de paciente:

| Cuenta | Solicitud | Respuesta | Resultado |
|---|---|---:|---|
| `paciente2` | `GET /api/citas/` | 200 | Su lista incluye la cita `id=2`. |
| `paciente1` | `GET /api/citas/1/` | 200 | Puede consultar su propia cita (`id=1`), control positivo. |
| `paciente1` | `GET /api/citas/2/` | 404 | No obtiene la cita de `paciente2`; no se revela el recurso. |

**Resultado: sin vulnerabilidad observada en este caso de prueba.** La API filtra el recurso según el usuario autenticado. No debe interpretarse como una certificación de todos los endpoints o roles. Las capturas ocultan visualmente los tokens Bearer.

![Prueba con paciente2: consulta de su cita](./figura_1.png)

![Control positivo: paciente1 consulta su propia cita](./figura_2.png)

![Control de acceso: paciente1 recibe 404 para la cita de paciente2](./figura_3.png)

## 4. A02:2025 — Security Misconfiguration

### H1 — Cabecera Content-Security-Policy

**v1: confirmado, riesgo medio en ZAP.** La respuesta HTML de `/login?returnUrl=%2Fdashboard` devolvía `200 OK` sin `Content-Security-Policy`.

**Corrección y retest v2.** Se añadió la política en [server.ts](../frontend-app/src/server.ts) y en los encabezados del servidor de desarrollo de [angular.json](../frontend-app/angular.json). La respuesta de `/login` devuelve ahora `Content-Security-Policy`; después del ajuste de `angular.json`, también la envía `/assets/silent-check-sso.html`. ZAP dejó de alertar sobre ese documento y sobre la ruta HTML del frontend.

| Hito | Resultado de CSP ausente |
|---|---|
| v1 | 8 instancias en el alcance original |
| v2, primera pasada | 6: una en `silent-check-sso.html` y cinco respuestas `OPTIONS` del API |
| v2, tras el ajuste de Angular | 5 respuestas `OPTIONS` del API: `/api/citas/`, `/api/configuracion/`, `/api/especialidades/`, `/api/me/profile/` y `/api/medicos/` |
| HTML final de ZAP | CSP ausente: grupo sistémico en esas cinco respuestas `OPTIONS`; ninguna instancia reportada en páginas HTML del frontend |

La CSP protege documentos renderizados por el navegador. Las cinco solicitudes pendientes son preflight `OPTIONS` de la API, no páginas HTML; por ello se documentan como observación contextual del escáner, no como prueba de que el frontend siga sin CSP.

La política incluye `default-src 'self'`, `object-src 'none'`, `frame-ancestors 'self'` y `form-action 'self'`. ZAP señala además `unsafe-inline` en `script-src` y `style-src` (4 instancias por directiva, riesgo medio). Es una **debilidad residual de endurecimiento**: se mantuvo para no romper los flujos actuales. Para producción, migrar a nonces o hashes y retirar `unsafe-inline`.

![Panel ZAP durante el retest inicial de CSP](./figura_6.png)

![Panel ZAP tras el ajuste de encabezados de Angular](./figura_8.png)

Las capturas del panel son de momentos distintos de la sesión; sus contadores (14 y 13) no son el resumen del HTML final. El recuento de alertas de este informe se toma del HTML exportado.

### Hallazgos anteriores de Keycloak

- **Ausencia de token anti-CSRF (H2):** ZAP la señaló en el formulario de inicio de sesión de Keycloak (`localhost:8080`), no en una vista propia de la aplicación. La solicitud de autorización incluía parámetros de sesión y el flujo empleaba `state`, `nonce` y PKCE. La alerta no se reevaluó en v2, porque Keycloak quedó fuera del alcance. No se afirma que haya sido corregida ni se concluye que sea explotable.
- **Off-site Redirect (v1, alto según ZAP):** observado en el cierre de sesión de Keycloak; el destino reportado era la ruta local de inicio de sesión de la aplicación. No se reevaluó en v2. Validar por separado la lista de URI permitidas para el cliente de Keycloak antes de considerar este punto cerrado.

## 5. Otras alertas del HTML final de ZAP

El HTML final agrupa 12 tipos: 3 medios, 4 bajos y 5 informativos. “Systemic” es la clasificación de instancias del reporte, no un número exacto. Aunque sus estadísticas registran tráfico incidental a `localhost:8080`, los hallazgos de Keycloak no se evaluaron en v2.

| Alerta | Riesgo / instancias | Contexto y tratamiento |
|---|---|---|
| CSP: `script-src unsafe-inline` | Medio · 4 | Frontend. Residual; retirar con nonces o hashes al endurecer la política. |
| CSP: `style-src unsafe-inline` | Medio · 4 | Frontend. Residual; retirar cuando el estilo de la aplicación lo permita. |
| CSP no configurada | Medio · grupo sistémico | 5 preflight `OPTIONS` de la API; el frontend HTML sí envía CSP. |
| Divulgación de marcas de tiempo Unix | Bajo · grupo sistémico | Coincidencias en caché/paquetes de desarrollo Angular-Vite; no se identificó dato de negocio expuesto. |
| Divulgación mediante `X-Powered-By` | Bajo · 3 | Respuestas HTML de Express (`localhost:4200`). Suprimir el encabezado en el servidor/proxy. |
| Divulgación de versión en `Server` | Bajo · grupo sistémico | API con `WSGIServer/0.2 CPython/3.13.18`, propio de `runserver`; producción debe usar servidor WSGI y proxy configurados. |
| Falta `X-Content-Type-Options` | Bajo · grupo sistémico | Recursos del frontend. Revisar y añadir `nosniff` en el servidor de desarrollo o proxy. |
| Aplicación web moderna | Informativo · 1 | Identificación de SPA; sin acción correctiva. |
| Información sensible en URL | Informativo · 1 | Se detectó el nombre de parámetro `token`; su valor se omite. Verificar que no se transmitan tokens reales en URLs. |
| Comentarios sospechosos | Informativo · 4 | Coincidencias en código/bibliotecas servidas por el entorno de desarrollo; revisar antes de atribuirlas a comentarios sensibles propios. |
| Información en `localStorage` | Informativo · 28 | Incluye datos del callback de Keycloak. Revisar el almacenamiento de credenciales/tokens; el HTML fuente no se reproduce aquí. |
| Petición de autenticación identificada | Informativo · 2 | Detección de campos de usuario/contraseña en endpoints de registro; no demuestra una vulnerabilidad. |

## 6. Conclusiones y acciones recomendadas

1. **A01:** el caso de acceso horizontal probado funcionó correctamente; ampliar pruebas a otros recursos y roles si se requiere cobertura mayor.
2. **CSP:** la ausencia inicial en el frontend se corrigió y se verificó en las respuestas HTML. Se mantienen cinco alertas de preflight API y el uso de `unsafe-inline`.
3. **Endurecimiento:** retirar `X-Powered-By`, revisar `X-Content-Type-Options` y evitar exponer la versión del servidor de desarrollo.
4. **Producción:** reemplazar dominios de ejemplo y `localhost`, usar configuración de producción y verificar HSTS detrás de HTTPS. HSTS no puede validarse con este entorno HTTP.
5. **Keycloak:** reevaluar en un alcance separado H2 y la URI de cierre de sesión; la ausencia de esas alertas en el HTML v2 no acredita una corrección.

**Limitaciones y manejo del reporte.** El análisis fue local, pasivo y con servidores de desarrollo. No se ejecutó escaneo activo. El HTML de ZAP contiene datos de autenticación y valores de callback; este informe omite esos valores. No distribuir ni subir el HTML crudo sin revisarlo y sanitizarlo.
