# Plan: CR-01 - Regla de cancelacion configurable

## Summary

Implementar la solicitud CR-01 sin alterar el comportamiento existente fuera de la cancelacion:

- agregar `horas_cancelacion` a la configuracion persistida;
- aplicar ese valor en tiempo real desde el backend;
- reemplazar el texto libre obligatorio del paciente por una justificacion con opciones;
- mantener el horario liberado al cancelar;
- cubrir distintos plazos con pruebas unitarias;
- organizar el trabajo en commits independientes aptos para CI/CD.

## Technical Context

- Backend: Django REST Framework en `backend/`.
- Persistencia: Django ORM, PostgreSQL y migraciones.
- Frontend: Angular standalone con RxJS en `frontend-app/`.
- Regla de cancelacion actual:
  - backend quemado a 48 horas en `backend/appointments/serializers.py`;
  - frontend quemado a 48 horas en `frontend-app/src/app/shared/components/appointment-actions/appointment-actions.ts`;
- Configuracion existente: `ConfiguracionSistema` ya contiene `semanas_agendamiento` y `activo`.
- La liberacion de franjas depende de `ESTADOS_OCUPADOS` en `backend/appointments/models.py`: una cita `CANCELADA` ya queda fuera de ese conjunto.

## Constitution Check

- La regla vigente debe resolverse desde la persistencia, no desde el controlador.
- El backend es autoritativo: el frontend solo mejora la experiencia y nunca reemplaza la validacion.
- La configuracion debe tener valor por defecto 48 y una regla disponible inmediatamente.
- Mantener compatibilidad con el motivo existente `motivo_cancelacion`.

## Applied Guidelines

- Agregar un campo nuevo mediante migracion Django.
- Consultar la configuracion activa al validar cada cancelacion.
- Validar las opciones y el detalle `Otro` en serializer, no solo en Angular.
- Usar pruebas parametrizadas o casos separados para 48, plazos menores y exactitud del limite.
- Preservar el flujo de CI/CD existente en `.github/workflows/ci.yml`.

## Implementation Steps

### Step 1: [G1] Extender la configuracion persistida

- Agregar `horas_cancelacion` a `ConfiguracionSistema`, con default `48`, minimo `1` y sin limite definido por la guia. Para evitar valores negativos o excesivos sin especificacion, validar un rango entero conservador de `1` a `720` horas.
- Agregar migracion Django.
- Incluir el campo en el serializer existente.
- Actualizar el modelo Angular `ConfiguracionSistema`.
- Map REQ: REQ-001, REQ-004.

### Step 2: [G1] Incorporar el plazo configurable a cancelacion

- Crear una funcion de dominio o servicio que obtenga la configuracion activa y calcule el limite:
  `fecha_hora_cita < timezone.now() + timedelta(hours=horas_cancelacion)`.
- Reemplazar el literal 48 del backend por esa funcion.
- Emitir el mensaje vigente, por ejemplo:
  `Solo puedes cancelar una cita con al menos {horas} horas de anticipacion.`
- Map REQ: REQ-002, REQ-004.

### Step 3: [G1] Validar la lista de justificaciones

- Agregar el campo `tipo_motivo_cancelacion` con valores:
  `VIAJE`, `SALUD`, `TRABAJO`, `OTRO`.
- Mantener `motivo_cancelacion` para el detalle escrito.
- Para pacientes, exigir el tipo en toda cancelacion.
- Si el tipo es `OTRO`, exigir texto no vacio en `motivo_cancelacion`.
- Para los demas tipos, normalizar y guardar el detalle opcional si existe.
- Para compatibilidad, aceptar el campo anterior `motivo_cancelacion` como texto solo si no se envia tipo; no permitir un texto arbitrario como sustituto de la nueva regla.
- Map REQ: REQ-003.

### Step 4: [G2] Mostrar la configuracion en el panel administrativo

- Agregar al formulario de administracion un campo `Horas minimas de cancelacion`.
- Validar entero entre `1` y `720` antes de llamar al backend.
- Mostrar el valor cargado desde la API y guardar junto con los demas parametros existentes.
- Actualizar las pruebas del componente de configuracion.
- Map REQ: REQ-001.

### Step 5: [G2] Actualizar el dialogo de cancelacion

- Consultar la configuracion vigente al abrir la accion de cancelar.
- Eliminar el bloque duro de 48 horas en el frontend.
- Calcular el bloque con `horas_cancelacion`.
- Mostrar el plazo vigente y la fecha limite calculada.
- Reemplazar el textarea libre por una lista desplegable:
  Viaje, Salud, Trabajo, Otro.
- Mostrar el campo de texto solo para `Otro`.
- Enviar `tipo_motivo_cancelacion` y `motivo_cancelacion`.
- Map REQ: REQ-002, REQ-003, REQ-004.

### Step 6: [G1] Verificar liberacion de la franja

- Ejecutar una prueba de API que cancela una cita y confirma que la franja vuelve a ser disponible.
- Verificar que `ESTADOS_OCUPADOS` sigue excluyendo `CANCELADA`.
- Añadir solo ajustes necesarios si la consulta de disponibilidad no incluye citas canceladas.
- Map REQ: REQ-005.

### Step 7: [Cross-cutting] Pruebas y CI/CD

- Ejecutar pruebas focalizadas del backend y frontend.
- Ejecutar `makemigrations --check --dry-run`.
- Ejecutar build de Angular.
- Confirmar que el pipeline existente ejecuta backend, frontend y Docker.
- Preparar evidencias para la sustentacion: pantalla administrativa, pantalla paciente, respuesta 400 por plazo insuficiente y cambio inmediato.
- Map REQ: todos.

## Commit Plan

Los commits deben ser pequenos y separados por una responsabilidad.

1. `feat(cr01): add configurable cancellation hours model`
   - migracion, modelo, serializer y modelo Angular de configuracion.
2. `feat(cr01): enforce configurable patient cancellation deadline`
   - reemplazo del literal 48 y pruebas unitarias backend por varios plazos.
3. `feat(cr01): add cancellation justification choices`
   - campo de tipo, validacion backend y pruebas de Viaje/Salud/Trabajo/Otro.
4. `feat(cr01): expose cancellation deadline in admin settings`
   - campo en pantalla administrativa y pruebas Angular.
5. `feat(cr01): update patient cancellation dialog`
   - plazo desde API, selector de justificacion y campo Otro.
6. `test(cr01): verify slot release and CI behavior`
   - pruebas de disponibilidad y ajustes de evidencias o documentacion.

No subir varios cambios no relacionados dentro del mismo commit.

## Task Breakdown

### Phase 1: [G1] Modelo y persistencia

- [ ] T001 [G1] [Plan:1.1] Agregar `horas_cancelacion = 48` y validadores a `backend/appointments/models.py`.
- [ ] T002 [G1] [Plan:1.1] Crear la migracion con `python manage.py makemigrations appointments`.
- [ ] T003 [G1] [Plan:1.1] Agregar `horas_cancelacion` a `backend/appointments/serializers.py#ConfiguracionSistemaSerializer`.
- [ ] T004 [G1] [P] [Plan:1.1] Actualizar `frontend-app/src/app/shared/models/configuracion.model.ts`.

### Phase 2: [G1] Regla de cancelacion backend

- [ ] T005 [G1] [Plan:2.1] Extraer la consulta del plazo activo a una funcion reutilizable en `backend/appointments/services.py`.
- [ ] T006 [G1] [Plan:2.1] Reemplazar las 48 horas quemadas en `backend/appointments/serializers.py#CitaSerializer.validate`.
- [ ] T007 [G1] [Plan:2.1] Agregar casos para exactamente el limite, por debajo y con 24/48/72 horas en `backend/appointments/tests.py`.

### Phase 3: [G1] Justificacion

- [ ] T008 [G1] [Plan:3.1] Agregar `tipo_motivo_cancelacion` al modelo y a la migracion.
- [ ] T009 [G1] [Plan:3.1] Validar Viaje/Salud/Trabajo/Otro y exigir detalle solo para Otro en `backend/appointments/serializers.py`.
- [ ] T010 [G1] [Plan:3.1] Agregar pruebas backend para todas las opciones y para Otro sin detalle.

### Phase 4: [G2] Pantalla administrativa

- [ ] T011 [G2] [Plan:4.1] Agregar el campo horas a `frontend-app/src/app/pages/configuracion/configuracion.ts`.
- [ ] T012 [G2] [P] [Plan:4.1] Agregar el control HTML a `frontend-app/src/app/pages/configuracion/configuracion.html`.
- [ ] T013 [G2] [P] [Plan:4.1] Actualizar `frontend-app/src/app/pages/configuracion/configuracion.spec.ts`.

### Phase 5: [G2] Dialogo del paciente

- [ ] T014 [G2] [Plan:5.1] Consultar `horas_cancelacion` al abrir cancelacion en `frontend-app/src/app/shared/components/appointment-actions/appointment-actions.ts`.
- [ ] T015 [G2] [Plan:5.1] Reemplazar el texto quemado por el valor vigente y el selector de justificacion en `frontend-app/src/app/shared/components/appointment-actions/appointment-actions.html`.
- [ ] T016 [G2] [Plan:5.1] Enviar los nuevos campos desde `frontend-app/src/app/core/services/citas.service.ts`.
- [ ] T017 [G2] [Plan:5.1] Agregar pruebas de 24/48 horas, Viaje/Salud/Trabajo y Otro en `frontend-app/src/app/shared/components/appointment-actions/appointment-actions.spec.ts`.

### Phase 6: [G1] Liberacion y verificacion

- [ ] T018 [G1] [Plan:6.1] Agregar prueba de cancelacion que libera la franja a `backend/appointments/tests.py`.
- [ ] T019 [G1] [Plan:6.1] Agregar prueba de cambio inmediato del plazo sin redeploy.
- [ ] T020 [Cross-cutting] [Plan:7.1] Ejecutar backend, frontend y validaciones del pipeline.
- [ ] T021 [Cross-cutting] [Plan:7.1] Preparar una lista breve de evidencias para sustentar el cambio.

## Requirement Mapping

| REQ ID | Description | Plan Items | Implementation Evidence |
|--------|-------------|------------|------------------------|
| REQ-001 | El administrador configura el plazo minimo en horas, con default 48 | 1.1, 4.1 | `ConfiguracionSistema`, migracion, serializer y formulario Angular |
| REQ-002 | Solo cancelar con el plazo vigente y mostrar un mensaje claro | 2.1, 5.1 | `CitaSerializer.validate`, dialogo Angular y prueba del limite |
| REQ-003 | Justificacion por lista y detalle obligatorio para Otro | 3.1, 5.1 | `tipo_motivo_cancelacion`, validacion DRF y selector Angular |
| REQ-004 | El cambio aplica inmediatamente sin redesplegar | 2.1, 4.1, 5.1 | Lectura de configuracion activa por cada cancelacion |
| REQ-005 | Cancelar libera la franja para otro paciente | 6.1 | Transicion a `CANCELADA` y exclusion de `ESTADOS_OCUPADOS` |
