from datetime import date, datetime, time, timedelta
from io import StringIO
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.core.management.base import CommandError
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from rest_framework.test import APIClient
from unittest.mock import patch

from appointments.models import Cita, ConfiguracionSistema
from persons.models import (
	Disponibilidad,
	Medico,
	MedicoDisponibilidad,
	Paciente,
	Persona,
)
from users.models import Rol, Usuario, UsuarioRol
from users.registration import registrar_medico
from users.services import sincronizar_usuario_keycloak


class SincronizarUsuarioKeycloakTests(TestCase):
	def test_creates_user_and_ignores_unknown_roles(self):
		usuario = sincronizar_usuario_keycloak(
			keycloak_user_id="keycloak-user-1",
			username="usuario-con-nombre-largo",
			roles=["ADMIN", "ROL_DESCONOCIDO"],
		)

		self.assertEqual(usuario.username, "usuario-con-nombre-l")
		self.assertEqual(usuario.estado, "ACTIVO")
		self.assertEqual(
			list(
				usuario.relaciones_rol
				.order_by("rol__nombre")
				.values_list("rol__nombre", flat=True)
			),
			["ADMIN"],
		)

	def test_updates_existing_user_and_replaces_old_roles(self):
		usuario = sincronizar_usuario_keycloak(
			keycloak_user_id="keycloak-user-2",
			username="paciente",
			roles=["PACIENTE"],
		)
		usuario.estado = "INACTIVO"
		usuario.save(update_fields=["estado"])

		usuario_actualizado = sincronizar_usuario_keycloak(
			keycloak_user_id="keycloak-user-2",
			username="administrador",
			roles=["ADMIN"],
		)

		self.assertEqual(usuario_actualizado.pk, usuario.pk)
		self.assertEqual(usuario_actualizado.username, "administrador")
		self.assertEqual(usuario_actualizado.estado, "ACTIVO")
		self.assertEqual(
			list(
				usuario_actualizado.relaciones_rol
				.values_list("rol__nombre", flat=True)
			),
			["ADMIN"],
		)

	def test_removes_existing_roles_when_keycloak_returns_none(self):
		usuario = sincronizar_usuario_keycloak(
			keycloak_user_id="keycloak-user-3",
			username="usuario",
			roles=["PACIENTE"],
		)

		sincronizar_usuario_keycloak(
			keycloak_user_id="keycloak-user-3",
			username="usuario",
			roles=[],
		)

		self.assertFalse(usuario.relaciones_rol.exists())


class RegistroMedicoTests(TestCase):
	@patch(
		"users.registration._create_keycloak_user",
		return_value=("keycloak-medico-nuevo", "test-token"),
	)
	def test_creates_medico_and_linked_user_with_medico_role(self, create_user):
		persona_data = {
			"primer_nombre": "Luis",
			"primer_apellido": "Mendez",
			"genero": "HOMBRE",
			"fecha_nacimiento": date(1985, 1, 1),
			"telefono": "3000000001",
			"dni": 98765432,
			"correo": "luis.mendez@example.com",
		}

		medico = registrar_medico(
			username="medico.luis",
			password="ClaveSegura123",
			persona=persona_data,
			tipo_profesional="MEDICO",
			estado="ACTIVO",
		)

		usuario = Usuario.objects.get(username="medico.luis")
		self.assertEqual(Medico.objects.get().persona_id, medico.persona_id)
		self.assertEqual(usuario.persona_id, medico.persona_id)
		self.assertEqual(usuario.keycloak_user_id, "keycloak-medico-nuevo")
		self.assertTrue(
			usuario.relaciones_rol.filter(rol__nombre="MEDICO").exists()
		)
		create_user.assert_called_once_with(
			username="medico.luis",
			persona=persona_data,
			password="ClaveSegura123",
			role_name="MEDICO",
		)


class RegistroPacienteApiTests(TestCase):
	def setUp(self):
		self.client = APIClient()
		self.payload = {
			"username": "paciente.nuevo",
			"password": "ClaveSegura123",
			"password_confirmation": "ClaveSegura123",
			"persona": {
				"primer_nombre": "Ana",
				"segundo_nombre": "Maria",
				"primer_apellido": "Torres",
				"segundo_apellido": "Lopez",
				"genero": "MUJER",
				"fecha_nacimiento": "1995-04-20",
				"telefono": "3001234567",
				"dni": 987654321,
				"correo": "ana.torres@example.com",
			},
		}

	@patch(
		"users.registration._create_keycloak_user",
		return_value=("keycloak-paciente-nuevo", "test-token"),
	)
	def test_registration_creates_linked_patient_and_role(self, create_user):
		response = self.client.post(
			"/api/registro/",
			self.payload,
			format="json",
		)

		self.assertEqual(response.status_code, 201)
		usuario = Usuario.objects.get(username="paciente.nuevo")
		paciente = Paciente.objects.get(persona=usuario.persona)
		self.assertEqual(paciente.persona.dni, 987654321)
		self.assertEqual(usuario.keycloak_user_id, "keycloak-paciente-nuevo")
		self.assertTrue(
			usuario.relaciones_rol.filter(rol__nombre="PACIENTE").exists()
		)
		self.assertNotIn("password", response.data)
		create_user.assert_called_once()

	@patch("users.registration._create_keycloak_user")
	def test_registration_rejects_mismatched_passwords_before_keycloak(self, create_user):
		self.payload["password_confirmation"] = "OtraClave123"

		response = self.client.post(
			"/api/registro/",
			self.payload,
			format="json",
		)

		self.assertEqual(response.status_code, 400)
		self.assertIn("password_confirmation", response.data)
		self.assertFalse(Persona.objects.exists())
		create_user.assert_not_called()


	@patch("users.registration._create_keycloak_user")
	def test_registration_explains_short_password_before_keycloak(self, create_user):
		self.payload["password"] = "corta"
		self.payload["password_confirmation"] = "corta"

		response = self.client.post(
			"/api/registro/",
			self.payload,
			format="json",
		)

		self.assertEqual(response.status_code, 400)
		self.assertEqual(
			response.data["password"][0],
			"La contraseña debe tener al menos 8 caracteres.",
		)
		create_user.assert_not_called()

	def test_local_frontend_origins_are_allowed_to_read_api_responses(self):
		for origin in ("http://localhost:4200", "http://127.0.0.1:4200"):
			with self.subTest(origin=origin):
				response = self.client.options(
					"/api/registro/",
					HTTP_ORIGIN=origin,
					HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
					HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type",
				)

				self.assertEqual(
					response.headers.get("Access-Control-Allow-Origin"),
					origin,
				)


class SeedDemoDataTests(TestCase):
	@patch(
		"users.management.commands.seed_demo_data.timezone.now",
		return_value=datetime(
			2026,
			11,
			30,
			10,
			tzinfo=ZoneInfo("America/Bogota"),
		),
	)
	def test_creates_expected_rows_and_can_be_repeated_before_keycloak_linking(
		self,
		_now,
	):
		call_command("seed_demo_data", stdout=StringIO(), stderr=StringIO())

		self.assertEqual(Usuario.objects.count(), 7)
		self.assertEqual(Persona.objects.count(), 4)
		self.assertEqual(Paciente.objects.count(), 2)
		self.assertEqual(Medico.objects.count(), 2)
		self.assertEqual(UsuarioRol.objects.count(), 7)
		self.assertEqual(Rol.objects.count(), 5)
		self.assertEqual(Disponibilidad.objects.count(), 5)
		self.assertEqual(MedicoDisponibilidad.objects.count(), 10)
		self.assertEqual(
			ConfiguracionSistema.objects.filter(
				activo=True,
				semanas_agendamiento=4,
				horas_cancelacion=48,
			).count(),
			1,
		)
		self.assertEqual(Cita.objects.count(), 3)
		self.assertEqual(
			set(Disponibilidad.objects.values_list("dia_semana", flat=True)),
			{"LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES"},
		)
		for availability in Disponibilidad.objects.all():
			self.assertEqual(availability.hora_inicio, time(8, 0))
			self.assertEqual(availability.hora_fin, time(12, 0))
			self.assertEqual(availability.intervalo, 30)
		for username in ("medico.prueba", "medico.carlos"):
			self.assertEqual(
				MedicoDisponibilidad.objects.filter(
					medico__persona__usuario__username=username,
				).count(),
				5,
			)

		expected_roles = {
			"admin.prueba": "ADMIN",
			"agendador.prueba": "AGENDADOR",
			"medico.prueba": "MEDICO",
			"medico.carlos": "MEDICO",
			"paciente.prueba": "PACIENTE",
			"paciente.ana": "PACIENTE",
			"auditor.prueba": "AUDITOR",
		}
		self.assertEqual(Rol.objects.get(nombre="AUDITOR").nombre, "AUDITOR")
		for username, role in expected_roles.items():
			with self.subTest(username=username):
				user = Usuario.objects.get(username=username)
				self.assertEqual(
					list(
						user.relaciones_rol.values_list(
							"rol__nombre",
							flat=True,
						)
					),
					[role],
				)
				self.assertEqual(user.estado, "ACTIVO")
				self.assertIsNone(user.keycloak_user_id)

		self.assertEqual(
			Usuario.objects.get(username="medico.prueba")
			.persona.medico.tipo_profesional,
			"MEDICO",
		)
		self.assertTrue(
			Usuario.objects.get(username="paciente.prueba")
			.persona.paciente
		)

		patient = Usuario.objects.get(username="paciente.prueba")
		doctor = Usuario.objects.get(username="medico.prueba")
		appointments = list(
			Cita.objects.filter(paciente__persona=patient.persona)
			.order_by("observacion")
		)
		self.assertEqual(len(appointments), 3)
		for appointment in appointments:
			self.assertEqual(appointment.usuario, patient)
			self.assertEqual(appointment.medico.persona, doctor.persona)
			self.assertEqual(appointment.estado, "PROGRAMADA")
			local_time = timezone.localtime(
				appointment.fecha_hora,
				ZoneInfo("America/Bogota"),
			)
			self.assertLess(local_time.weekday(), 5)
			self.assertGreaterEqual(local_time.hour, 8)
			self.assertLess(local_time.hour, 12)
			self.assertIn(local_time.minute, (0, 30))

		now = datetime(
			2026,
			11,
			30,
			10,
			tzinfo=ZoneInfo("America/Bogota"),
		)
		appointments_by_marker = {
			appointment.observacion: appointment
			for appointment in appointments
		}
		more_than_five_days = appointments_by_marker[
			"Demo seed: cancelación más de 5 días"
		]
		more_than_three_days = appointments_by_marker[
			"Demo seed: cancelación más de 3 días"
		]
		less_than_one_day = appointments_by_marker[
			"Demo seed: cancelación menos de 24 horas"
		]
		self.assertGreater(
			more_than_five_days.fecha_hora,
			now + timedelta(days=5),
		)
		self.assertGreater(
			more_than_three_days.fecha_hora,
			now + timedelta(days=3),
		)
		self.assertLess(
			more_than_three_days.fecha_hora,
			now + timedelta(days=5),
		)
		self.assertLess(
			less_than_one_day.fecha_hora,
			now + timedelta(hours=24),
		)
		self.assertGreater(less_than_one_day.fecha_hora, now)

		user = Usuario.objects.get(username="paciente.ana")
		user.keycloak_user_id = "keycloak-demo-user"
		user.save(update_fields=["keycloak_user_id"])
		configuration = ConfiguracionSistema.objects.get(activo=True)
		configuration.semanas_agendamiento = 8
		configuration.horas_cancelacion = 72
		configuration.save(
			update_fields=["semanas_agendamiento", "horas_cancelacion"],
		)

		call_command("seed_demo_data", stdout=StringIO(), stderr=StringIO())

		self.assertEqual(Usuario.objects.count(), 7)
		self.assertEqual(Persona.objects.count(), 4)
		self.assertEqual(Paciente.objects.count(), 2)
		self.assertEqual(Medico.objects.count(), 2)
		self.assertEqual(UsuarioRol.objects.count(), 7)
		self.assertEqual(Disponibilidad.objects.count(), 5)
		self.assertEqual(MedicoDisponibilidad.objects.count(), 10)
		self.assertEqual(Cita.objects.count(), 3)
		self.assertEqual(
			ConfiguracionSistema.objects.get(activo=True).semanas_agendamiento,
			4,
		)
		self.assertEqual(
			ConfiguracionSistema.objects.get(activo=True).horas_cancelacion,
			48,
		)
		self.assertEqual(
			Usuario.objects.get(username="paciente.ana").keycloak_user_id,
			"keycloak-demo-user",
		)

	def test_conflicting_user_data_raises_command_error(self):
		conflicting_persona = Persona.objects.create(
			primer_nombre="Demo",
			primer_apellido="Conflicto",
			genero="OTRO",
			fecha_nacimiento=date(1990, 1, 1),
			telefono="5550000199",
			dni=990000199,
		)
		Usuario.objects.create(
			username="admin.prueba",
			persona=conflicting_persona,
		)

		with self.assertRaises(CommandError):
			call_command("seed_demo_data", stdout=StringIO(), stderr=StringIO())

		self.assertEqual(Usuario.objects.count(), 1)
		self.assertEqual(Disponibilidad.objects.count(), 0)
		self.assertEqual(Cita.objects.count(), 0)

	@patch(
		"users.management.commands.seed_demo_data.validar_cita_programable",
		side_effect=ValidationError("La franja ya está ocupada."),
	)
	@patch(
		"users.management.commands.seed_demo_data.timezone.now",
		return_value=datetime(
			2026,
			11,
			30,
			10,
			tzinfo=ZoneInfo("America/Bogota"),
		),
	)
	def test_unavailable_appointment_slots_are_skipped_with_warnings(
		self,
		_now,
		_validate_appointment,
	):
		stderr = StringIO()
		call_command("seed_demo_data", stdout=StringIO(), stderr=stderr)

		self.assertEqual(Cita.objects.count(), 0)
		self.assertEqual(stderr.getvalue().count("Se omitió la cita"), 3)
