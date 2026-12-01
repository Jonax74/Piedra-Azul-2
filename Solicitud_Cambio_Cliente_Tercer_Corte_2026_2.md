# Ingeniería de Software III

## Teoría y Laboratorio

### Solicitud de Cambio del Cliente - Tercer Corte 2026.2

**Fecha creación:** 27 Noviembre 2026  
**Tiempo de implementación:** 2 días

## Contexto

En los proyectos reales el cliente cambia los requisitos cuando el software ya está en marcha. La Red de Servicios Médicos Piedrazul revisó el sistema y solicita ajustes de última hora. Un sistema bien diseñado debe absorber estos cambios tocando pocas partes del código, sin romper lo que ya funciona y pasando por el flujo de CI/CD hasta su despliegue.

Cada grupo implementa **dos cambios:** el cambio obligatorio CR-01 y un cambio sorteado entre CR-02 y CR-05. Los cambios aparecen en color verde, como las historias de usuario de la guía de entregables.

## Cambio obligatorio para todos los grupos

### CR-01. Regla de cancelación configurable

Yo como administrador necesito definir con cuántas horas de anticipación un paciente puede cancelar una cita, y que la justificación se elija de una lista, para adaptar la política de cancelación sin pedir cambios al equipo de desarrollo.

**Criterios de aceptación:**

1. El administrador configura el plazo mínimo de cancelación en horas. Valor por defecto: 48 horas.
2. El paciente solo puede cancelar si faltan al menos las horas configuradas; si no, el sistema muestra un mensaje claro con el plazo vigente.
3. La justificación se elige de una lista: Viaje, Salud, Trabajo u Otro. Si elige «Otro», debe escribir el motivo.
4. Si el administrador cambia el plazo, la nueva regla aplica de inmediato, sin volver a desplegar.
5. La cita cancelada libera la franja para otro paciente.

**Qué se evalúa:** que la regla los 2 días esté quemada en el código (modificabilidad), las pruebas unitarias de la regla con varios plazos y que el cambio pase por el pipeline de CI/CD.

## Cambios para sortear (uno por grupo)

### CR-02. Nuevo formato de exportación

Yo como médico/terapista/agendador necesito exportar las citas de una fecha y un médico también en Excel (.xlsx) o PDF, además del CSV, para imprimir el listado de la jornada o abrirlo directamente en Excel.

**Criterios de aceptación:**

1. En la pantalla de exportación se puede elegir el formato: CSV, Excel o PDF.
2. El archivo nuevo trae las mismas columnas y los mismos datos que el CSV.
3. El CSV sigue funcionando igual que antes.

**Qué se evalúa:** si los patrones documentados (Strategy, Factory y otro) son reales: agregar un formato debería ser agregar una clase, no modificar todo el módulo.

### CR-03. Nuevo estado «No asistió»

Yo como médico/terapista necesito marcar una cita como «No asistió» cuando el paciente no llega para que el reporte refleje la realidad de la consulta.

**Criterios de aceptación:**

1. Solo se puede marcar «No asistió» en citas del día o de días pasados.
2. El historial por cédula (RF5) muestra el nuevo estado.
3. El reporte gráfico de RF-6 diferencia las citas atendidas, canceladas y no asistidas.

**Qué se evalúa:** el impacto del cambio en el dominio, la persistencia, los servicios y el reporte, y si el modelo de estados de la cita estaba bien diseñado.

### CR-04. Nuevo rol «Auditor»

Yo como gerente de Piedrazul necesito un usuario auditor que pueda consultar las citas, el historial y el reporte gráfico sin poder crear, modificar ni cancelar nada para supervisar la operación.

**Criterios de aceptación:**

1. El rol «Auditor» se crea y se asigna en Keycloak.
2. El auditor ve las consultas y el reporte, pero no las opciones de crear, editar, cancelar ni configurar.
3. Si el auditor intenta modificar algo llamando directamente a la API, el backend responde 403 (evidencia en Postman).

**Qué se evalúa:** cómo se maneja la autorización por roles en Keycloak, en el backend y en el frontend.

### CR-05. Límite de citas por paciente

Yo como agendador necesito que el sistema limite las citas de cada paciente para evitar que una persona acapare franjas que otros pacientes necesitan.

**Criterios de aceptación:**

1. Un paciente no puede tener más de 2 citas activas (futuras y no canceladas).
2. Un paciente no puede tener dos citas el mismo día con el mismo médico/terapista.
3. Si se incumple una regla, el sistema explica el motivo y no crea la cita.
4. Las reglas aplican tanto al agendamiento web como al que hace el agendador.

**Qué se evalúa:** dónde se ubica la regla de negocio (dominio, no controlador ni frontend) y las pruebas unitarias y de aceptación de la regla.
