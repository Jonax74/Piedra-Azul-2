import csv
from datetime import date, datetime, time, timedelta, timezone as datetime_timezone
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.core.exceptions import ValidationError as DjangoValidationError
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from appointments.models import Cita, ConfiguracionSistema
from appointments.services import obtener_fechas_disponibles
from appointments.serializers import CitaSerializer
from appointments.states import ESTADOS_CITA, obtener_estado_cita
from appointments.views import (
	AgendaCitasView,
	AgendaMedicoView,
	CitaDetailView,
	CitaListCreateView,
	ConfiguracionSistemaView,
	ExportarAgendaCitasView,
	ExportarAgendaMedicoView,
	FechasDisponiblesView,
	FechasAgendaCitasView,
	HistorialPacienteView,
	ReporteCitasPorMedicoView,
)
from persons.models import (
	Disponibilidad,
	Medico,
	MedicoDisponibilidad,
	Paciente,
	Persona,
)
from users.models import Rol, Usuario, UsuarioRol


class CitaStatePatternTests(SimpleTestCase):
	def test_each_persisted_status_has_a_concrete_state(self):
		self.assertEqual(
			set(ESTADOS_CITA),
			{estado for estado, _ in Cita.ESTADO_CHOICES},
		)

	def test_programmed_appointment_can_be_confirmed(self):
		cita = SimpleNamespace(estado="PROGRAMADA", fecha_hora="original")

		obtener_estado_cita(cita.estado).transicionar(
			cita,
			"CONFIRMADA",
		)

		self.assertEqual(cita.estado, "CONFIRMADA")
		self.assertEqual(cita.fecha_hora, "original")

	def test_rescheduled_state_requires_a_different_date(self):
		cita = SimpleNamespace(estado="PROGRAMADA", fecha_hora="original")
		estado = obtener_estado_cita(cita.estado)

		with self.assertRaises(DjangoValidationError):
			estado.transicionar(cita, "REAGENDADA")
		with self.assertRaises(DjangoValidationError):
			estado.transicionar(cita, "REAGENDADA", "original")

		estado.transicionar(cita, "REAGENDADA", "nueva")
		self.assertEqual(cita.estado, "REAGENDADA")
		self.assertEqual(cita.fecha_hora, "nueva")

	def test_attended_appointment_is_terminal(self):
		cita = SimpleNamespace(estado="ATENDIDA", fecha_hora="original")

		with self.assertRaises(DjangoValidationError):
			obtener_estado_cita(cita.estado).transicionar(
				cita,
				"CANCELADA",
			)

		self.assertEqual(cita.estado, "ATENDIDA")

	def test_cancelled_appointment_can_be_restored_using_state_transition(self):
		cita = SimpleNamespace(estado="CANCELADA", fecha_hora="original")

		obtener_estado_cita(cita.estado).transicionar(
			cita,
			"CONFIRMADA",
		)

		self.assertEqual(cita.estado, "CONFIRMADA")


class AuditorReadOnlyPermissionTests(TestCase):
	def setUp(self):
		self.factory = APIRequestFactory()
		persona_paciente = Persona.objects.create(
			primer_nombre="Ana",
			primer_apellido="Auditoria",
			genero="MUJER",
			fecha_nacimiento=date(1992, 1, 1),
			telefono="3000000000",
			dni=10000003,
		)
		self.paciente = Paciente.objects.create(persona=persona_paciente)
		persona_medico = Persona.objects.create(
			primer_nombre="Carlos",
			primer_apellido="Auditoria",
			genero="HOMBRE",
			fecha_nacimiento=date(1985, 1, 1),
			telefono="3000000001",
			dni=90000003,
		)
		self.medico = Medico.objects.create(
			persona=persona_medico,
			tipo_profesional="MEDICO",
		)
		self.usuario = Usuario.objects.create(
			username="paciente.auditoria",
			keycloak_user_id="paciente-auditoria",
			persona=persona_paciente,
		)
		self.cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
			estado="PROGRAMADA",
		)
		self.auditor = SimpleNamespace(
			roles=["AUDITOR"],
			user_id="auditor-test",
			is_authenticated=True,
		)

	def test_auditor_can_read_appointments_agenda_and_patient_history(self):
		request = self.factory.get("/api/citas/")
		force_authenticate(request, user=self.auditor)
		response = CitaListCreateView.as_view()(request)
		self.assertEqual(response.status_code, 200)
		self.assertEqual(len(response.data), 1)

		request = self.factory.get("/api/citas/agenda/")
		force_authenticate(request, user=self.auditor)
		response = AgendaCitasView.as_view()(request)
		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["cantidad"], 1)

		request = self.factory.get(
			"/api/citas/agenda/paciente/",
			{"cedula": str(self.paciente.persona.dni)},
		)
		force_authenticate(request, user=self.auditor)
		response = HistorialPacienteView.as_view()(request)
		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["cantidad"], 1)

	def test_auditor_cannot_create_update_or_delete_appointments(self):
		request = self.factory.post("/api/citas/", {}, format="json")
		force_authenticate(request, user=self.auditor)
		response = CitaListCreateView.as_view()(request)
		self.assertEqual(response.status_code, 403)

		for method in ("put", "patch", "delete"):
			with self.subTest(method=method):
				request = getattr(self.factory, method)(
					f"/api/citas/{self.cita.pk}/",
					{"estado": "CANCELADA"} if method != "delete" else None,
					format="json",
				)
				force_authenticate(request, user=self.auditor)
				response = CitaDetailView.as_view()(
					request,
					pk=self.cita.pk,
				)
				self.assertEqual(response.status_code, 403)

		self.cita.refresh_from_db()
		self.assertEqual(self.cita.estado, "PROGRAMADA")


class CitaPacienteScopeTests(TestCase):
	def setUp(self):
		self.persona_paciente = Persona.objects.create(
			primer_nombre="Ana",
			primer_apellido="Paciente",
			genero="MUJER",
			fecha_nacimiento=date(1992, 1, 1),
			telefono="3000000000",
			dni=10000001,
		)
		self.paciente = Paciente.objects.create(
			persona=self.persona_paciente,
		)
		self.persona_otro_paciente = Persona.objects.create(
			primer_nombre="Laura",
			primer_apellido="Paciente",
			genero="MUJER",
			fecha_nacimiento=date(1993, 1, 1),
			telefono="3000000001",
			dni=10000002,
		)
		self.otro_paciente = Paciente.objects.create(
			persona=self.persona_otro_paciente,
		)
		persona_medico = Persona.objects.create(
			primer_nombre="Carlos",
			primer_apellido="Medico",
			genero="HOMBRE",
			fecha_nacimiento=date(1985, 1, 1),
			telefono="3000000002",
			dni=90000001,
		)
		self.medico = Medico.objects.create(
			persona=persona_medico,
			tipo_profesional="MEDICO",
		)
		self.usuario = Usuario.objects.create(
			username="paciente.test",
			keycloak_user_id="paciente-test",
			persona=self.persona_paciente,
		)
		rol = Rol.objects.create(nombre="PACIENTE")
		UsuarioRol.objects.create(usuario=self.usuario, rol=rol)
		self.request = SimpleNamespace(
			user=SimpleNamespace(
				user_id="paciente-test",
				roles=["PACIENTE"],
				is_authenticated=True,
			),
		)

	def serializer_for(self, paciente):
		return CitaSerializer(
			data={
				"paciente": paciente.pk,
				"medico": self.medico.pk,
				"fecha_hora": (
					"2099-01-05T10:00:00Z"
				),
			},
			context={"request": self.request},
		)

	def create_section_test_appointments(self, same_date=False):
		estados = (
			"PROGRAMADA",
			"CONFIRMADA",
			"REAGENDADA",
			"ATENDIDA",
			"CANCELADA",
			"NO_ASISTIDA",
		)
		for offset, estado in enumerate(estados):
			day = 5 if same_date else 5 + offset
			hour = 15 + offset if same_date else 15
			Cita.objects.create(
				usuario=self.usuario,
				paciente=self.paciente,
				medico=self.medico,
				fecha_hora=f"2099-01-{day:02d}T{hour:02d}:00:00Z",
				estado=estado,
			)

	def linked_doctor_user(self):
		keycloak_user_id = "medico-seccion-test"
		Usuario.objects.create(
			username="medico.seccion.test",
			keycloak_user_id=keycloak_user_id,
			persona=self.medico.persona,
		)
		return SimpleNamespace(
			roles=["MEDICO"],
			user_id=keycloak_user_id,
		)

	@patch("appointments.serializers.validar_cita_programable")
	def test_patient_can_schedule_for_self(self, validar_cita):
		serializer = self.serializer_for(self.paciente)

		self.assertTrue(serializer.is_valid(), serializer.errors)
		self.assertEqual(serializer.validated_data["paciente"], self.paciente)

	@patch("appointments.serializers.validar_cita_programable")
	def test_scheduler_can_schedule_for_a_patient(self, validar_cita):
		scheduler = Usuario.objects.create(
			username="agendador.test",
			keycloak_user_id="agendador-test",
		)
		rol = Rol.objects.create(nombre="AGENDADOR")
		UsuarioRol.objects.create(usuario=scheduler, rol=rol)
		request = SimpleNamespace(
			user=SimpleNamespace(
				user_id="agendador-test",
				roles=["AGENDADOR"],
				is_authenticated=True,
			),
		)
		serializer = CitaSerializer(
			data={
				"paciente": self.paciente.pk,
				"medico": self.medico.pk,
				"fecha_hora": "2099-01-05T10:00:00Z",
			},
			context={"request": request},
		)

		self.assertTrue(serializer.is_valid(), serializer.errors)
		cita = serializer.save()

		self.assertEqual(cita.usuario, scheduler)
		self.assertEqual(cita.paciente, self.paciente)

	@patch("appointments.serializers.validar_cita_programable")
	def test_client_cannot_set_initial_appointment_status(self, validar_cita):
		serializer = CitaSerializer(
			data={
				"paciente": self.paciente.pk,
				"medico": self.medico.pk,
				"fecha_hora": "2099-01-05T10:00:00Z",
				"estado": "PROGRAMADA",
			},
			context={"request": self.request},
		)

		self.assertFalse(serializer.is_valid())
		self.assertIn("estado", serializer.errors)

	def test_patient_cannot_create_appointment_as_attended_or_no_show(self):
		for estado in ("ATENDIDA", "NO_ASISTIDA"):
			with self.subTest(estado=estado):
				request = APIRequestFactory().post(
					"/api/citas/",
					{
						"paciente": self.paciente.pk,
						"medico": self.medico.pk,
						"fecha_hora": "2099-01-05T10:00:00Z",
						"estado": estado,
					},
					format="json",
				)
				force_authenticate(request, user=self.request.user)

				response = CitaListCreateView.as_view()(request)

				self.assertEqual(response.status_code, 400, response.data)
				self.assertEqual(
					str(response.data["estado"][0]),
					"El estado inicial de una cita es PROGRAMADA.",
				)
				self.assertEqual(Cita.objects.count(), 0)

	@patch("appointments.serializers.validar_cita_programable")
	def test_patient_cannot_schedule_for_another_patient(self, validar_cita):
		serializer = self.serializer_for(self.otro_paciente)

		self.assertFalse(serializer.is_valid())
		self.assertIn("non_field_errors", serializer.errors)
		self.assertIn(
			"Un paciente solo puede agendar citas para sí mismo.",
			serializer.errors["non_field_errors"],
		)

	def test_patient_cannot_mark_appointment_attended_or_no_show(self):
		for hour, estado in (
			(10, "ATENDIDA"),
			(11, "NO_ASISTIDA"),
		):
			with self.subTest(estado=estado):
				cita = Cita.objects.create(
					usuario=self.usuario,
					paciente=self.paciente,
					medico=self.medico,
					fecha_hora=f"2099-01-05T{hour:02d}:00:00Z",
				)
				request = APIRequestFactory().patch(
					f"/api/citas/{cita.pk}/",
					{"estado": estado},
					format="json",
				)
				force_authenticate(request, user=self.request.user)

				response = CitaDetailView.as_view()(request, pk=cita.pk)

				self.assertEqual(response.status_code, 403)
				self.assertEqual(
					response.data["detail"],
					"No tiene permisos para realizar esta acción",
				)
				cita.refresh_from_db()
				self.assertEqual(cita.estado, "PROGRAMADA")

	def test_patient_can_update_other_fields_on_attended_appointment(self):
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
			estado="ATENDIDA",
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{"observacion": "Nota de seguimiento."},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 200, response.data)
		self.assertNotIn(
			"Solo el personal puede marcar una cita como atendida o no asistida.",
			str(response.data),
		)
		cita.refresh_from_db()
		self.assertEqual(cita.estado, "ATENDIDA")
		self.assertEqual(cita.observacion, "Nota de seguimiento.")

	def test_staff_can_mark_appointment_attended_or_no_show(self):
		staff_user_id = "staff-estados"
		Usuario.objects.create(
			username="staff.estados",
			keycloak_user_id=staff_user_id,
		)
		staff = SimpleNamespace(
			user_id=staff_user_id,
			roles=["AGENDADOR"],
			is_authenticated=True,
		)

		for hour, estado in (
			(10, "ATENDIDA"),
			(11, "NO_ASISTIDA"),
		):
			with self.subTest(estado=estado):
				cita = Cita.objects.create(
					usuario=self.usuario,
					paciente=self.paciente,
					medico=self.medico,
					fecha_hora=f"2099-01-05T{hour:02d}:00:00Z",
				)
				request = APIRequestFactory().patch(
					f"/api/citas/{cita.pk}/",
					{"estado": estado},
					format="json",
				)
				force_authenticate(request, user=staff)

				response = CitaDetailView.as_view()(request, pk=cita.pk)

				self.assertEqual(response.status_code, 200, response.data)
				cita.refresh_from_db()
				self.assertEqual(cita.estado, estado)

	def test_patient_can_still_cancel_with_a_reason(self):
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{
				"estado": "CANCELADA",
				"motivo_cancelacion": "No puedo asistir.",
				"tipo_motivo_cancelacion": "OTRO",
			},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 200, response.data)
		cita.refresh_from_db()
		self.assertEqual(cita.estado, "CANCELADA")
		self.assertEqual(cita.motivo_cancelacion, "No puedo asistir.")
		self.assertEqual(cita.tipo_motivo_cancelacion, "OTRO")

	def test_patient_can_cancel_with_predefined_reasons_without_extra_text(self):
		for tipo_motivo in ("VIAJE", "SALUD", "TRABAJO"):
			with self.subTest(tipo_motivo=tipo_motivo):
				cita = Cita.objects.create(
					usuario=self.usuario,
					paciente=self.paciente,
					medico=self.medico,
					fecha_hora="2099-01-05T10:00:00Z",
				)
				request = APIRequestFactory().patch(
					f"/api/citas/{cita.pk}/",
					{
						"estado": "CANCELADA",
						"tipo_motivo_cancelacion": tipo_motivo,
					},
					format="json",
				)
				force_authenticate(request, user=self.request.user)

				response = CitaDetailView.as_view()(request, pk=cita.pk)

				self.assertEqual(response.status_code, 200, response.data)
				cita.refresh_from_db()
				self.assertEqual(
					cita.tipo_motivo_cancelacion,
					tipo_motivo,
				)
				self.assertIsNone(cita.motivo_cancelacion)

	def test_patient_must_write_a_reason_when_selecting_other(self):
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{
				"estado": "CANCELADA",
				"tipo_motivo_cancelacion": "OTRO",
			},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 400)
		self.assertIn("motivo_cancelacion", response.data)
		cita.refresh_from_db()
		self.assertEqual(cita.estado, "PROGRAMADA")

	def test_patient_cannot_cancel_with_an_unknown_reason_type(self):
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{
				"estado": "CANCELADA",
				"tipo_motivo_cancelacion": "OTRO_MOTIVO",
			},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 400)
		self.assertIn("tipo_motivo_cancelacion", response.data)
		cita.refresh_from_db()
		self.assertEqual(cita.estado, "PROGRAMADA")

	def test_patient_can_cancel_appointment_exactly_48_hours_ahead(self):
		now = datetime(2099, 1, 1, 10, tzinfo=datetime_timezone.utc)
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora=now + timedelta(hours=48),
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{
				"estado": "CANCELADA",
				"motivo_cancelacion": "No puedo asistir.",
				"tipo_motivo_cancelacion": "OTRO",
			},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		with patch("appointments.serializers.timezone.now", return_value=now):
			response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 200)
		cita.refresh_from_db()
		self.assertEqual(cita.estado, "CANCELADA")
		self.assertEqual(cita.motivo_cancelacion, "No puedo asistir.")
		self.assertEqual(
			response.data["motivo_cancelacion"],
			"No puedo asistir.",
		)

	def test_patient_cannot_cancel_appointment_less_than_48_hours_ahead(self):
		now = datetime(2099, 1, 1, 10, tzinfo=datetime_timezone.utc)
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora=now + timedelta(hours=48) - timedelta(seconds=1),
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{
				"estado": "CANCELADA",
				"motivo_cancelacion": "No puedo asistir.",
				"tipo_motivo_cancelacion": "OTRO",
			},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		with patch("appointments.serializers.timezone.now", return_value=now):
			response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 400)
		self.assertIn("estado", response.data)
		cita.refresh_from_db()
		self.assertEqual(cita.estado, "PROGRAMADA")

	def test_patient_cancellation_uses_configured_hours_at_exact_boundary(self):
		now = datetime(2099, 1, 1, 10, tzinfo=datetime_timezone.utc)
		configuracion = ConfiguracionSistema.objects.create()

		for horas in (24, 48, 72):
			with self.subTest(horas=horas):
				configuracion.horas_cancelacion = horas
				configuracion.save()
				cita = Cita.objects.create(
					usuario=self.usuario,
					paciente=self.paciente,
					medico=self.medico,
					fecha_hora=now + timedelta(hours=horas),
				)
				request = APIRequestFactory().patch(
					f"/api/citas/{cita.pk}/",
					{
						"estado": "CANCELADA",
						"motivo_cancelacion": "No puedo asistir.",
						"tipo_motivo_cancelacion": "OTRO",
					},
					format="json",
				)
				force_authenticate(request, user=self.request.user)

				with patch(
					"appointments.serializers.timezone.now",
					return_value=now,
				):
					response = CitaDetailView.as_view()(
						request,
						pk=cita.pk,
					)

				self.assertEqual(response.status_code, 200, response.data)

	def test_patient_cancellation_error_includes_configured_hours(self):
		now = datetime(2099, 1, 1, 10, tzinfo=datetime_timezone.utc)
		configuracion = ConfiguracionSistema.objects.create(
			horas_cancelacion=72,
		)
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora=now + timedelta(hours=72) - timedelta(seconds=1),
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{
				"estado": "CANCELADA",
				"motivo_cancelacion": "No puedo asistir.",
				"tipo_motivo_cancelacion": "OTRO",
			},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		with patch(
			"appointments.serializers.timezone.now",
			return_value=now,
		):
			response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 400)
		self.assertIn("72 horas", str(response.data["estado"]))
		cita.refresh_from_db()
		self.assertEqual(cita.estado, "PROGRAMADA")
		self.assertEqual(configuracion.horas_cancelacion, 72)

	def test_cancellation_uses_updated_configuration_immediately(self):
		now = datetime(2099, 1, 1, 10, tzinfo=datetime_timezone.utc)
		configuracion = ConfiguracionSistema.objects.create(
			horas_cancelacion=72,
		)
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora=now + timedelta(hours=60),
		)

		def cancelar_cita():
			request = APIRequestFactory().patch(
				f"/api/citas/{cita.pk}/",
				{
					"estado": "CANCELADA",
					"motivo_cancelacion": "No puedo asistir.",
					"tipo_motivo_cancelacion": "OTRO",
				},
				format="json",
			)
			force_authenticate(request, user=self.request.user)
			return CitaDetailView.as_view()(request, pk=cita.pk)

		with patch(
			"appointments.serializers.timezone.now",
			return_value=now,
		):
			response = cancelar_cita()
			self.assertEqual(response.status_code, 400)

			configuracion.horas_cancelacion = 48
			configuracion.save()
			response = cancelar_cita()

		self.assertEqual(response.status_code, 200, response.data)
		cita.refresh_from_db()
		self.assertEqual(cita.estado, "CANCELADA")

	def test_patient_cannot_cancel_without_a_reason(self):
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{"estado": "CANCELADA"},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 400)
		self.assertIn("tipo_motivo_cancelacion", response.data)
		cita.refresh_from_db()
		self.assertEqual(cita.estado, "PROGRAMADA")
		self.assertIsNone(cita.motivo_cancelacion)

	def test_patient_cannot_cancel_with_a_whitespace_only_reason(self):
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{
				"estado": "CANCELADA",
				"motivo_cancelacion": "   ",
				"tipo_motivo_cancelacion": "OTRO",
			},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 400)
		self.assertIn("motivo_cancelacion", response.data)

	def test_patient_reason_is_trimmed_before_it_is_saved(self):
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{
				"estado": "CANCELADA",
				"motivo_cancelacion": "  No puedo asistir.  ",
				"tipo_motivo_cancelacion": "OTRO",
			},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 200, response.data)
		cita.refresh_from_db()
		self.assertEqual(cita.motivo_cancelacion, "No puedo asistir.")
		self.assertEqual(cita.tipo_motivo_cancelacion, "OTRO")

	def test_cita_includes_patient_and_medico_names(self):
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)

		data = CitaSerializer(cita).data

		self.assertEqual(
			data["paciente_detalle"]["persona"]["primer_nombre"],
			"Ana",
		)
		self.assertEqual(
			data["medico_detalle"]["persona"]["primer_nombre"],
			"Carlos",
		)

	def test_patient_can_change_appointment_to_confirmed_or_cancelled(self):
		for hora, estado in (
			("10:00:00", "CONFIRMADA"),
			("11:00:00", "CANCELADA"),
		):
			cita = Cita.objects.create(
				usuario=self.usuario,
				paciente=self.paciente,
				medico=self.medico,
				fecha_hora=f"2099-01-05T{hora}Z",
			)
			request = APIRequestFactory().patch(
				f"/api/citas/{cita.pk}/",
				{
					"estado": estado,
					**(
						{
							"motivo_cancelacion": "No puedo asistir.",
							"tipo_motivo_cancelacion": "OTRO",
						}
						if estado == "CANCELADA"
						else {}
					),
				},
				format="json",
			)
			force_authenticate(request, user=self.request.user)

			response = CitaDetailView.as_view()(request, pk=cita.pk)

			self.assertEqual(response.status_code, 200, response.data)
			self.assertEqual(response.data["estado"], estado)

	def test_patient_can_reschedule_own_appointment(self):
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)
		nueva_fecha_hora = "2099-01-06T10:00:00Z"
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{
				"estado": "REAGENDADA",
				"fecha_hora": nueva_fecha_hora,
			},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		with patch("appointments.serializers.validar_cita_programable") as validar:
			response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 200, response.data)
		self.assertEqual(response.data["estado"], "REAGENDADA")
		self.assertEqual(
			response.data["fecha_hora"],
			"2099-01-06T05:00:00-05:00",
		)
		validar.assert_called_once()
		self.assertEqual(validar.call_args.kwargs["cita_id"], cita.pk)

	def test_reactivating_cancelled_appointment_checks_availability(self):
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
			estado="CANCELADA",
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{"estado": "CONFIRMADA"},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		with patch(
			"appointments.serializers.validar_cita_programable",
			side_effect=DjangoValidationError(
				"El médico ya tiene una cita en ese horario.",
			),
		) as validar:
			response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 400)
		validar.assert_called_once()
		self.assertEqual(validar.call_args.kwargs["cita_id"], cita.pk)
		self.assertIn("non_field_errors", response.data)

	def test_cancelled_appointment_releases_its_time_slot(self):
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
			estado="CANCELADA",
		)

		nueva_cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.otro_paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)

		self.assertEqual(nueva_cita.estado, "PROGRAMADA")

	def test_rescheduling_requires_a_new_future_date(self):
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{"estado": "REAGENDADA"},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 400)
		self.assertIn("fecha_hora", response.data)

		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{
				"estado": "REAGENDADA",
				"fecha_hora": "2020-01-05T10:00:00Z",
			},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 400)
		self.assertIn("fecha_hora", response.data)

	def test_changing_appointment_date_requires_rescheduled_state(self):
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{"fecha_hora": "2099-01-06T10:00:00Z"},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 400)
		self.assertIn("estado", response.data)

	def test_attended_appointment_cannot_be_reopened(self):
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
			estado="ATENDIDA",
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{"estado": "CONFIRMADA"},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 400)
		self.assertIn("estado", response.data)

	def test_patient_cannot_reschedule_to_the_current_date_or_another_patient(self):
		cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{cita.pk}/",
			{
				"estado": "REAGENDADA",
				"fecha_hora": "2099-01-05T10:00:00Z",
			},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		response = CitaDetailView.as_view()(request, pk=cita.pk)

		self.assertEqual(response.status_code, 400)
		self.assertIn("fecha_hora", response.data)

		otra_cita = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.otro_paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T11:00:00Z",
		)
		request = APIRequestFactory().patch(
			f"/api/citas/{otra_cita.pk}/",
			{"estado": "CANCELADA"},
			format="json",
		)
		force_authenticate(request, user=self.request.user)

		response = CitaDetailView.as_view()(request, pk=otra_cita.pk)

		self.assertEqual(response.status_code, 404)

	def test_agenda_accepts_no_filters(self):
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)
		request = APIRequestFactory().get("/api/citas/agenda/")
		force_authenticate(
			request,
			user=SimpleNamespace(
				roles=["AGENDADOR"],
				user_id="agendador-test",
			),
		)

		response = AgendaCitasView.as_view()(request)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["cantidad"], 1)

	def test_agenda_sections_filter_appointments_by_status(self):
		estados = (
			"PROGRAMADA",
			"CONFIRMADA",
			"REAGENDADA",
			"ATENDIDA",
			"CANCELADA",
			"NO_ASISTIDA",
		)
		for offset, estado in enumerate(estados, start=5):
			Cita.objects.create(
				usuario=self.usuario,
				paciente=self.paciente,
				medico=self.medico,
				fecha_hora=f"2099-01-{offset:02d}T10:00:00Z",
				estado=estado,
			)

		user = SimpleNamespace(
			roles=["AGENDADOR"],
			user_id="agendador-test",
		)
		for seccion, estados_esperados in (
			("agenda", ["PROGRAMADA", "CONFIRMADA", "REAGENDADA"]),
			("historial", ["ATENDIDA", "CANCELADA", "NO_ASISTIDA"]),
		):
			request = APIRequestFactory().get(
				"/api/citas/agenda/",
				{"seccion": seccion},
			)
			force_authenticate(request, user=user)

			response = AgendaCitasView.as_view()(request)

			self.assertEqual(response.status_code, 200)
			self.assertEqual(
				[appointment["estado"] for appointment in response.data["resultados"]],
				estados_esperados,
			)
			self.assertEqual(response.data["cantidad"], len(estados_esperados))

	def test_agenda_rejects_invalid_section(self):
		request = APIRequestFactory().get(
			"/api/citas/agenda/",
			{"seccion": "otra"},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(
				roles=["AGENDADOR"],
				user_id="agendador-test",
			),
		)

		response = AgendaCitasView.as_view()(request)

		self.assertEqual(response.status_code, 400)
		self.assertIn("seccion", response.data["detail"])

	def test_scheduler_can_search_patient_by_document_and_get_all_appointments(self):
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
			estado="ATENDIDA",
		)
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-07T11:00:00Z",
			estado="CANCELADA",
		)
		request = APIRequestFactory().get(
			"/api/citas/agenda/paciente/",
			{"cedula": "10000001"},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(roles=["AGENDADOR"], user_id="agendador-test"),
		)

		response = HistorialPacienteView.as_view()(request)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["paciente"]["nombre"], "Ana Paciente")
		self.assertEqual(response.data["paciente"]["cedula"], 10000001)
		self.assertEqual(response.data["cantidad"], 2)
		self.assertEqual(
			[appointment["estado"] for appointment in response.data["citas"]],
			["Cancelada", "Atendida"],
		)
		self.assertEqual(response.data["citas"][0]["medico"], "Carlos Medico")
		self.assertNotIn("observacion", response.data["citas"][0])

	def test_patient_history_rejects_invalid_or_unknown_documents(self):
		user = SimpleNamespace(roles=["AGENDADOR"], user_id="agendador-test")
		factory = APIRequestFactory()

		for documento in ("", "   "):
			with self.subTest(documento=documento):
				request = factory.get(
					"/api/citas/agenda/paciente/",
					{"cedula": documento},
				)
				force_authenticate(request, user=user)
				response = HistorialPacienteView.as_view()(request)
				self.assertEqual(response.status_code, 400)
				self.assertIn("debe contener", response.data["detail"])

		request = factory.get(
			"/api/citas/agenda/paciente/",
			{"cedula": "abc"},
		)
		force_authenticate(request, user=user)
		response = HistorialPacienteView.as_view()(request)
		self.assertEqual(response.status_code, 400)
		self.assertIn("debe contener", response.data["detail"])

		request = factory.get(
			"/api/citas/agenda/paciente/",
			{"cedula": "10999999"},
		)
		force_authenticate(request, user=user)
		response = HistorialPacienteView.as_view()(request)
		self.assertEqual(response.status_code, 404)
		self.assertIn("No se encontró", response.data["detail"])

	def test_patient_history_trims_document_and_returns_empty_history(self):
		request = APIRequestFactory().get(
			"/api/citas/agenda/paciente/",
			{"cedula": " 10000001 "},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(roles=["AGENDADOR"], user_id="agendador-test"),
		)

		response = HistorialPacienteView.as_view()(request)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["paciente"]["cedula"], 10000001)
		self.assertEqual(response.data["cantidad"], 0)
		self.assertEqual(response.data["citas"], [])

	def test_patient_cannot_search_another_patients_history(self):
		request = APIRequestFactory().get(
			"/api/citas/agenda/paciente/",
			{"cedula": "10000001"},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(
				roles=["PACIENTE"],
				user_id="paciente-test",
				is_authenticated=True,
			),
		)

		response = HistorialPacienteView.as_view()(request)

		self.assertEqual(response.status_code, 403)

	def test_doctor_can_search_patient_history_by_document(self):
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
			estado="ATENDIDA",
		)
		request = APIRequestFactory().get(
			"/api/citas/agenda/paciente/",
			{"cedula": "10000001"},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(roles=["MEDICO"], user_id="medico-test"),
		)

		response = HistorialPacienteView.as_view()(request)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["paciente"]["cedula"], 10000001)
		self.assertEqual(response.data["cantidad"], 1)
		self.assertEqual(response.data["citas"][0]["estado"], "Atendida")

	def test_scheduler_calendar_dates_filter_by_optional_doctor_and_ignore_cancelled(self):
		other_persona = Persona.objects.create(
			primer_nombre="Mario",
			primer_apellido="Terapista",
			genero="HOMBRE",
			fecha_nacimiento=date(1988, 2, 1),
			telefono="3000000004",
			dni=90000003,
		)
		other_medico = Medico.objects.create(
			persona=other_persona,
			tipo_profesional="TERAPISTA",
		)
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
			estado="PROGRAMADA",
		)
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.otro_paciente,
			medico=self.medico,
			fecha_hora="2099-01-07T10:00:00Z",
			estado="CANCELADA",
		)
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.otro_paciente,
			medico=other_medico,
			fecha_hora="2099-01-07T11:00:00Z",
			estado="CONFIRMADA",
		)
		user = SimpleNamespace(roles=["AGENDADOR"], user_id="agendador-test")
		factory = APIRequestFactory()

		request = factory.get(
			"/api/citas/agenda/fechas/",
			{"mes": "2099-01", "medico": self.medico.pk},
		)
		force_authenticate(request, user=user)
		filtered_response = FechasAgendaCitasView.as_view()(request)

		request = factory.get(
			"/api/citas/agenda/fechas/",
			{"mes": "2099-01"},
		)
		force_authenticate(request, user=user)
		all_response = FechasAgendaCitasView.as_view()(request)

		self.assertEqual(filtered_response.status_code, 200)
		self.assertEqual(filtered_response.data["fechas"], ["2099-01-05"])
		self.assertEqual(all_response.data["fechas"], ["2099-01-05", "2099-01-07"])

	def test_scheduler_calendar_filters_sections_by_status(self):
		self.create_section_test_appointments()
		user = SimpleNamespace(roles=["AGENDADOR"], user_id="agendador-test")
		factory = APIRequestFactory()
		test_cases = (
			("agenda", ["2099-01-05", "2099-01-06", "2099-01-07"]),
			("historial", ["2099-01-08", "2099-01-09", "2099-01-10"]),
		)

		for seccion, fechas_esperadas in test_cases:
			with self.subTest(seccion=seccion):
				request = factory.get(
					"/api/citas/agenda/fechas/",
					{
						"mes": "2099-01",
						"medico": self.medico.pk,
						"seccion": seccion,
					},
				)
				force_authenticate(request, user=user)
				response = FechasAgendaCitasView.as_view()(request)

				self.assertEqual(response.status_code, 200)
				self.assertEqual(response.data["fechas"], fechas_esperadas)

		request = factory.get(
			"/api/citas/agenda/fechas/",
			{
				"mes": "2099-01",
				"medico": self.medico.pk,
				"seccion": "otra",
			},
		)
		force_authenticate(request, user=user)
		response = FechasAgendaCitasView.as_view()(request)

		self.assertEqual(response.status_code, 400)

	def test_scheduler_can_export_selected_doctor_and_date_as_csv(self):
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T15:00:00Z",
			estado="CONFIRMADA",
		)
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.otro_paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T16:00:00Z",
			estado="CANCELADA",
		)
		request = APIRequestFactory().get(
			"/api/citas/agenda/exportar/",
			{"medico": self.medico.pk, "fecha": "2099-01-05"},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(roles=["AGENDADOR"], user_id="agendador-test"),
		)

		response = ExportarAgendaCitasView.as_view()(request)
		rows = list(csv.reader(
			StringIO(response.content.decode("utf-8-sig")),
			delimiter=";",
		))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
		self.assertIn("attachment;", response["Content-Disposition"])
		self.assertIn("citas-carlos-medico-2099-01-05.csv", response["Content-Disposition"])
		self.assertEqual(rows[0], ["Citas médico Carlos Medico - fecha 2099-01-05"])
		self.assertEqual(rows[1], [])
		self.assertEqual(rows[2], ["Fecha", "Hora", "Paciente", "Documento", "Teléfono", "Estado"])
		self.assertEqual(len(rows[3]), 6)
		self.assertIn("Ana Paciente", rows[3])
		self.assertIn("Confirmada", rows[3])

	def test_scheduler_csv_filters_sections_by_status(self):
		self.create_section_test_appointments(same_date=True)
		user = SimpleNamespace(roles=["AGENDADOR"], user_id="agendador-test")
		factory = APIRequestFactory()
		test_cases = (
			("agenda", ["Programada", "Confirmada", "Reagendada"]),
			("historial", ["Atendida", "Cancelada", "No asistida"]),
		)

		for seccion, estados_esperados in test_cases:
			with self.subTest(seccion=seccion):
				request = factory.get(
					"/api/citas/agenda/exportar/",
					{
						"medico": self.medico.pk,
						"fecha": "2099-01-05",
						"seccion": seccion,
					},
				)
				force_authenticate(request, user=user)
				response = ExportarAgendaCitasView.as_view()(request)
				rows = list(csv.reader(
					StringIO(response.content.decode("utf-8-sig")),
					delimiter=";",
				))

				self.assertEqual(response.status_code, 200)
				self.assertEqual(
					[row[5] for row in rows[3:]],
					estados_esperados,
				)
				self.assertTrue(
					all(row[2] == "Ana Paciente" for row in rows[3:]),
				)

		request = factory.get(
			"/api/citas/agenda/exportar/",
			{
				"medico": self.medico.pk,
				"fecha": "2099-01-05",
				"seccion": "otra",
			},
		)
		force_authenticate(request, user=user)
		response = ExportarAgendaCitasView.as_view()(request)

		self.assertEqual(response.status_code, 400)

	def test_scheduler_csv_export_requires_doctor_and_valid_date(self):
		user = SimpleNamespace(roles=["AGENDADOR"], user_id="agendador-test")
		factory = APIRequestFactory()
		test_cases = (
			(
				{"fecha": "2099-01-05"},
				400,
				"Debes seleccionar un médico",
			),
			(
				{"medico": self.medico.pk},
				400,
				"YYYY-MM-DD",
			),
			(
				{"medico": self.medico.pk, "fecha": "no-es-fecha"},
				400,
				"YYYY-MM-DD",
			),
			(
				{"medico": 99999, "fecha": "2099-01-05"},
				404,
				"no está activo",
			),
		)

		for query, expected_status, expected_detail in test_cases:
			with self.subTest(query=query):
				request = factory.get("/api/citas/agenda/exportar/", query)
				force_authenticate(request, user=user)
				response = ExportarAgendaCitasView.as_view()(request)
				self.assertEqual(response.status_code, expected_status)
				self.assertIn(expected_detail, response.data["detail"])

	def test_scheduler_csv_escapes_spreadsheet_formulas_in_patient_fields(self):
		self.persona_paciente.primer_nombre = "=HYPERLINK(\"https://example.test\")"
		self.persona_paciente.telefono = "+1-555-0100"
		self.persona_paciente.save(update_fields=["primer_nombre", "telefono"])
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T15:00:00Z",
		)
		request = APIRequestFactory().get(
			"/api/citas/agenda/exportar/",
			{"medico": self.medico.pk, "fecha": "2099-01-05"},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(roles=["AGENDADOR"], user_id="agendador-test"),
		)

		response = ExportarAgendaCitasView.as_view()(request)
		rows = list(csv.reader(
			StringIO(response.content.decode("utf-8-sig")),
			delimiter=";",
		))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(
			rows[3][2],
			'\'=HYPERLINK("https://example.test") Paciente',
		)
		self.assertEqual(rows[3][4], "'+1-555-0100")

	def test_patient_sees_appointment_created_by_scheduler(self):
		scheduler = Usuario.objects.create(
			username="agendador.test",
			keycloak_user_id="agendador-test",
		)
		Cita.objects.create(
			usuario=scheduler,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)
		request = APIRequestFactory().get("/api/citas/")
		force_authenticate(request, user=self.request.user)

		response = CitaListCreateView.as_view()(request)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(len(response.data), 1)

	def test_doctor_sees_only_own_appointments_and_can_filter_by_date(self):
		other_persona_medico = Persona.objects.create(
			primer_nombre="Valentina",
			primer_apellido="Pabon",
			genero="MUJER",
			fecha_nacimiento=date(1990, 1, 1),
			telefono="3000000003",
			dni=90000002,
		)
		other_medico = Medico.objects.create(
			persona=other_persona_medico,
			tipo_profesional="MEDICO",
		)
		doctor_user = Usuario.objects.create(
			username="medico.valentina",
			keycloak_user_id="medico-valentina",
			persona=other_persona_medico,
		)
		doctor_role = Rol.objects.create(nombre="MEDICO")
		UsuarioRol.objects.create(usuario=doctor_user, rol=doctor_role)
		own_appointment = Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=other_medico,
			fecha_hora="2099-01-05T10:00:00Z",
		)
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.otro_paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T11:00:00Z",
		)
		request = APIRequestFactory().get(
			"/api/citas/medico/agenda/",
			{"fecha": "2099-01-05"},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(
				roles=["MEDICO"],
				user_id="medico-valentina",
			),
		)

		response = AgendaMedicoView.as_view()(request)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["cantidad"], 1)
		self.assertEqual(response.data["resultados"][0]["id"], own_appointment.id)

	def test_doctor_agenda_filters_sections_by_status(self):
		self.create_section_test_appointments()
		doctor_user = self.linked_doctor_user()
		factory = APIRequestFactory()
		test_cases = (
			("agenda", ["PROGRAMADA", "CONFIRMADA", "REAGENDADA"]),
			("historial", ["ATENDIDA", "CANCELADA", "NO_ASISTIDA"]),
		)

		for seccion, estados_esperados in test_cases:
			with self.subTest(seccion=seccion):
				request = factory.get(
					"/api/citas/medico/agenda/",
					{"seccion": seccion},
				)
				force_authenticate(request, user=doctor_user)
				response = AgendaMedicoView.as_view()(request)

				self.assertEqual(response.status_code, 200)
				self.assertEqual(
					[
						cita["estado"]
						for cita in response.data["resultados"]
					],
					estados_esperados,
				)
				self.assertEqual(
					response.data["cantidad"],
					len(estados_esperados),
				)

		request = factory.get(
			"/api/citas/medico/agenda/",
			{"seccion": "otra"},
		)
		force_authenticate(request, user=doctor_user)
		response = AgendaMedicoView.as_view()(request)

		self.assertEqual(response.status_code, 400)

	def test_doctor_agenda_rejects_invalid_date(self):
		request = APIRequestFactory().get(
			"/api/citas/medico/agenda/",
			{"fecha": "2026-31-12"},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(roles=["MEDICO"], user_id="medico-valentina"),
		)

		response = AgendaMedicoView.as_view()(request)

		self.assertEqual(response.status_code, 400)
		self.assertIn("YYYY-MM-DD", response.data["detail"])

	def test_non_doctor_cannot_access_doctor_agenda(self):
		request = APIRequestFactory().get("/api/citas/medico/agenda/")
		force_authenticate(
			request,
			user=SimpleNamespace(
				roles=["PACIENTE"],
				user_id="paciente-test",
				is_authenticated=True,
			),
		)

		response = AgendaMedicoView.as_view()(request)

		self.assertEqual(response.status_code, 403)

	def test_doctor_without_linked_profile_gets_clear_not_found(self):
		request = APIRequestFactory().get("/api/citas/medico/agenda/")
		force_authenticate(
			request,
			user=SimpleNamespace(roles=["MEDICO"], user_id="medico-sin-perfil"),
		)

		response = AgendaMedicoView.as_view()(request)

		self.assertEqual(response.status_code, 404)
		self.assertIn("vinculada a un perfil médico", response.data["detail"])

	@patch("appointments.views.obtener_fechas_disponibles")
	def test_available_dates_endpoint_returns_doctor_dates_for_month(
		self,
		obtener_fechas,
	):
		obtener_fechas.return_value = ["2099-01-05", "2099-01-12"]
		request = APIRequestFactory().get(
			"/api/citas/disponibles/fechas/",
			{"medico": self.medico.pk, "mes": "2099-01"},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(
				roles=["PACIENTE"],
				user_id="paciente-test",
				is_authenticated=True,
			),
		)

		response = FechasDisponiblesView.as_view()(request)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["medico"], self.medico.pk)
		self.assertEqual(response.data["mes"], "2099-01")
		self.assertEqual(response.data["fechas"], obtener_fechas.return_value)
		obtener_fechas.assert_called_once_with(
			self.medico.pk,
			date(2099, 1, 1),
		)

	def test_available_dates_endpoint_rejects_invalid_month(self):
		request = APIRequestFactory().get(
			"/api/citas/disponibles/fechas/",
			{"medico": self.medico.pk, "mes": "2099-13"},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(
				roles=["PACIENTE"],
				user_id="paciente-test",
				is_authenticated=True,
			),
		)

		response = FechasDisponiblesView.as_view()(request)

		self.assertEqual(response.status_code, 400)

	def test_available_dates_include_only_days_with_unoccupied_future_slots(self):
		disponibilidad = Disponibilidad.objects.create(
			dia_semana="MARTES",
			hora_inicio=time(9, 0),
			hora_fin=time(10, 0),
			intervalo=30,
		)
		MedicoDisponibilidad.objects.create(
			medico=self.medico,
			disponibilidad=disponibilidad,
		)
		for hora in ("14:00:00", "14:30:00"):
			Cita.objects.create(
				usuario=self.usuario,
				paciente=self.paciente,
				medico=self.medico,
				fecha_hora=f"2099-01-06T{hora}Z",
			)

		fechas = obtener_fechas_disponibles(
			self.medico.pk,
			date(2099, 1, 1),
		)

		self.assertNotIn("2099-01-06", fechas)
		self.assertEqual(fechas, ["2099-01-13", "2099-01-20", "2099-01-27"])

	def test_doctor_can_export_only_own_appointments_in_csv(self):
		doctor_persona = Persona.objects.create(
			primer_nombre="Valentina",
			primer_apellido="Pabon",
			genero="MUJER",
			fecha_nacimiento=date(1990, 1, 1),
			telefono="3000000003",
			dni=90000002,
		)
		doctor = Medico.objects.create(
			persona=doctor_persona,
			tipo_profesional="MEDICO",
		)
		Usuario.objects.create(
			username="medico.valentina",
			keycloak_user_id="medico-valentina-export",
			persona=doctor_persona,
		)
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=doctor,
			fecha_hora="2099-01-05T10:00:00Z",
			estado="PROGRAMADA",
		)
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.otro_paciente,
			medico=doctor,
			fecha_hora="2099-01-05T11:00:00Z",
			estado="CANCELADA",
		)
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.otro_paciente,
			medico=self.medico,
			fecha_hora="2099-01-05T12:00:00Z",
			estado="CONFIRMADA",
		)
		request = APIRequestFactory().get(
			"/api/citas/medico/agenda/exportar/",
			{"fecha": "2099-01-05"},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(
				roles=["MEDICO"],
				user_id="medico-valentina-export",
			),
		)

		response = ExportarAgendaMedicoView.as_view()(request)
		rows = list(csv.reader(
			StringIO(response.content.decode("utf-8-sig")),
			delimiter=";",
		))

		self.assertEqual(response.status_code, 200)
		self.assertEqual(
			response["Content-Disposition"],
			'attachment; filename="citas-valentina-pabon-2099-01-05.csv"',
		)
		self.assertEqual(rows[0], ["Citas médico Valentina Pabon - fecha 2099-01-05"])
		self.assertEqual(rows[2], ["Fecha", "Hora", "Paciente", "Documento", "Teléfono", "Estado"])
		self.assertEqual(len(rows), 4)
		self.assertIn("Ana Paciente", rows[3])
		self.assertNotIn("Laura Paciente", rows[3])

	def test_doctor_csv_filters_sections_by_status(self):
		self.create_section_test_appointments(same_date=True)
		doctor_user = self.linked_doctor_user()
		factory = APIRequestFactory()
		test_cases = (
			("agenda", ["Programada", "Confirmada", "Reagendada"]),
			("historial", ["Atendida", "Cancelada", "No asistida"]),
		)

		for seccion, estados_esperados in test_cases:
			with self.subTest(seccion=seccion):
				request = factory.get(
					"/api/citas/medico/agenda/exportar/",
					{"fecha": "2099-01-05", "seccion": seccion},
				)
				force_authenticate(request, user=doctor_user)
				response = ExportarAgendaMedicoView.as_view()(request)
				rows = list(csv.reader(
					StringIO(response.content.decode("utf-8-sig")),
					delimiter=";",
				))

				self.assertEqual(response.status_code, 200)
				self.assertEqual(
					[row[5] for row in rows[3:]],
					estados_esperados,
				)
				self.assertTrue(
					all(row[2] == "Ana Paciente" for row in rows[3:]),
				)

		request = factory.get(
			"/api/citas/medico/agenda/exportar/",
			{"fecha": "2099-01-05", "seccion": "otra"},
		)
		force_authenticate(request, user=doctor_user)
		response = ExportarAgendaMedicoView.as_view()(request)

		self.assertEqual(response.status_code, 400)

	def test_doctor_export_requires_linked_profile_and_valid_date(self):
		request = APIRequestFactory().get(
			"/api/citas/medico/agenda/exportar/",
			{"fecha": "2099-13-05"},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(roles=["MEDICO"], user_id="doctor-sin-perfil"),
		)

		response = ExportarAgendaMedicoView.as_view()(request)

		self.assertEqual(response.status_code, 400)
		self.assertIn("YYYY-MM-DD", response.data["detail"])

		request = APIRequestFactory().get(
			"/api/citas/medico/agenda/exportar/",
			{"fecha": "2099-01-05"},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(roles=["MEDICO"], user_id="doctor-sin-perfil"),
		)
		response = ExportarAgendaMedicoView.as_view()(request)

		self.assertEqual(response.status_code, 404)
		self.assertIn("vinculada a un perfil médico", response.data["detail"])

	def test_non_doctor_cannot_export_doctor_agenda(self):
		request = APIRequestFactory().get(
			"/api/citas/medico/agenda/exportar/",
			{"fecha": "2099-01-05"},
		)
		force_authenticate(
			request,
			user=SimpleNamespace(roles=["PACIENTE"], user_id="paciente-test"),
		)

		response = ExportarAgendaMedicoView.as_view()(request)

		self.assertEqual(response.status_code, 403)

class ConfiguracionSistemaPermissionTests(TestCase):
	def setUp(self):
		self.configuracion = ConfiguracionSistema.objects.create(
			semanas_agendamiento=8,
			activo=True,
		)

	def authenticated_user(self, roles):
		return SimpleNamespace(
			roles=roles,
			is_authenticated=True,
		)

	def test_authenticated_non_admin_can_read_configuration(self):
		request = APIRequestFactory().get("/api/configuracion/")
		force_authenticate(
			request,
			user=self.authenticated_user(["PACIENTE"]),
		)

		response = ConfiguracionSistemaView.as_view()(request)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(
			response.data["semanas_agendamiento"],
			self.configuracion.semanas_agendamiento,
		)

	def test_only_admin_can_update_configuration(self):
		factory = APIRequestFactory()
		for roles in (["AGENDADOR"], ["AUDITOR"]):
			with self.subTest(roles=roles):
				request = factory.patch(
					"/api/configuracion/",
					{"semanas_agendamiento": 12},
					format="json",
				)
				force_authenticate(
					request,
					user=self.authenticated_user(roles),
				)
				response = ConfiguracionSistemaView.as_view()(request)
				self.assertEqual(response.status_code, 403)

		request = factory.patch(
			"/api/configuracion/",
			{"semanas_agendamiento": 12},
			format="json",
		)
		force_authenticate(
			request,
			user=self.authenticated_user(["ADMIN"]),
		)

		response = ConfiguracionSistemaView.as_view()(request)
		self.configuracion.refresh_from_db()

		self.assertEqual(response.status_code, 200)
		self.assertEqual(self.configuracion.semanas_agendamiento, 12)

	def test_configuration_remains_readable_when_autonomous_booking_is_disabled(self):
		update_request = APIRequestFactory().patch(
			"/api/configuracion/",
			{
				"activo": False,
				"horas_cancelacion": 72,
			},
			format="json",
		)
		force_authenticate(
			update_request,
			user=self.authenticated_user(["ADMIN"]),
		)

		update_response = ConfiguracionSistemaView.as_view()(update_request)
		self.assertEqual(update_response.status_code, 200)

		read_request = APIRequestFactory().get("/api/configuracion/")
		force_authenticate(
			read_request,
			user=self.authenticated_user(["ADMIN"]),
		)

		read_response = ConfiguracionSistemaView.as_view()(read_request)

		self.assertEqual(read_response.status_code, 200)
		self.assertEqual(read_response.data["horas_cancelacion"], 72)
		self.assertFalse(read_response.data["activo"])

	def test_cancellation_hours_default_to_48(self):
		self.assertEqual(self.configuracion.horas_cancelacion, 48)

	def test_admin_can_update_cancellation_hours(self):
		request = APIRequestFactory().patch(
			"/api/configuracion/",
			{"horas_cancelacion": 72},
			format="json",
		)
		force_authenticate(
			request,
			user=self.authenticated_user(["ADMIN"]),
		)

		response = ConfiguracionSistemaView.as_view()(request)
		self.configuracion.refresh_from_db()

		self.assertEqual(response.status_code, 200)
		self.assertEqual(self.configuracion.horas_cancelacion, 72)

	def test_cancellation_hours_reject_values_outside_supported_range(self):
		for value in (0, 721):
			request = APIRequestFactory().patch(
				"/api/configuracion/",
				{"horas_cancelacion": value},
				format="json",
			)
			force_authenticate(
				request,
				user=self.authenticated_user(["ADMIN"]),
			)

			response = ConfiguracionSistemaView.as_view()(request)

			self.assertEqual(response.status_code, 400)
			self.assertIn("horas_cancelacion", response.data)


class ReporteCitasPorMedicoTests(TestCase):
	def setUp(self):
		self.anio = timezone.localdate().year - 1
		persona_paciente = Persona.objects.create(
			primer_nombre="Paciente",
			primer_apellido="Reporte",
			genero="OTRO",
			fecha_nacimiento=date(1990, 1, 1),
			telefono="3000000000",
			dni=70000001,
		)
		self.paciente = Paciente.objects.create(persona=persona_paciente)
		self.usuario = Usuario.objects.create(
			username="paciente.reporte",
			keycloak_user_id="paciente-reporte",
			persona=persona_paciente,
		)
		self.medico = self.crear_profesional(
			"medico.reporte",
			"medico-reporte",
			"MEDICO",
			90000001,
		)
		self.otro_medico = self.crear_profesional(
			"terapista.reporte",
			"terapista-reporte",
			"TERAPISTA",
			90000002,
		)

	def crear_profesional(self, username, user_id, tipo, dni):
		persona = Persona.objects.create(
			primer_nombre=username.split(".")[0].capitalize(),
			primer_apellido="Reporte",
			genero="OTRO",
			fecha_nacimiento=date(1985, 1, 1),
			telefono="3000000001",
			dni=dni,
		)
		medico = Medico.objects.create(
			persona=persona,
			tipo_profesional=tipo,
		)
		Usuario.objects.create(
			username=username,
			keycloak_user_id=user_id,
			persona=persona,
		)
		return medico

	def crear_cita(self, medico, estado, mes=1, dia=None):
		dia = dia or Cita.objects.count() + 1
		return Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=medico,
			fecha_hora=datetime(
				self.anio,
				mes,
				dia,
				15,
				tzinfo=datetime_timezone.utc,
			),
			estado=estado,
		)

	def consultar_reporte(self, roles, user_id=None, params=None):
		request = APIRequestFactory().get(
			"/api/reportes/citas/por-medico/",
			{"anio": self.anio} if params is None else params,
		)
		force_authenticate(
			request,
			user=SimpleNamespace(roles=roles, user_id=user_id),
		)
		return ReporteCitasPorMedicoView.as_view()(request)

	def test_scheduler_report_counts_all_states_and_returns_zero_filled_months(self):
		estados = [estado for estado, _ in Cita.ESTADO_CHOICES]
		for dia, estado in enumerate(estados, start=1):
			self.crear_cita(self.medico, estado, mes=1, dia=dia)
		self.crear_cita(self.otro_medico, "ATENDIDA", mes=12, dia=20)

		response = self.consultar_reporte(["AGENDADOR"])

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["anio"], self.anio)
		self.assertEqual(response.data["meses"], list(range(1, 13)))
		self.assertEqual(response.data["cantidad_total"], 7)
		self.assertEqual(len(response.data["resultados"]), 2 * 12 * 6)
		self.assertEqual(
			{
				resultado["estado"]: resultado["cantidad"]
				for resultado in response.data["resultados"]
				if resultado["medico_id"] == self.medico.pk
				and resultado["mes"] == 1
			},
			{estado: 1 for estado in estados},
		)
		self.assertEqual(
			{
				resultado["cantidad"]
				for resultado in response.data["resultados"]
				if resultado["medico_id"] == self.medico.pk
				and resultado["mes"] == 2
			},
			{0},
		)

	def test_scheduler_can_filter_report_by_professional(self):
		self.crear_cita(self.medico, "PROGRAMADA")
		self.crear_cita(self.otro_medico, "ATENDIDA", mes=2, dia=20)

		response = self.consultar_reporte(
			["AGENDADOR"],
			params={
				"anio": self.anio,
				"medico": self.otro_medico.pk,
			},
		)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["cantidad_total"], 1)
		self.assertEqual(
			[
				profesional["medico_id"]
				for profesional in response.data["profesionales"]
			],
			[self.otro_medico.pk],
		)

	def test_doctor_only_gets_own_report_even_when_other_id_is_requested(self):
		self.crear_cita(self.medico, "PROGRAMADA")
		self.crear_cita(self.otro_medico, "ATENDIDA", mes=2, dia=20)

		response = self.consultar_reporte(
			["MEDICO"],
			user_id="medico-reporte",
			params={
				"anio": self.anio,
				"medico": self.otro_medico.pk,
			},
		)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["cantidad_total"], 1)
		self.assertEqual(
			[
				profesional["medico_id"]
				for profesional in response.data["profesionales"]
			],
			[self.medico.pk],
		)

	def test_auditor_can_view_reports_for_all_professionals(self):
		self.crear_cita(self.medico, "PROGRAMADA")
		self.crear_cita(self.otro_medico, "ATENDIDA", mes=2, dia=20)

		response = self.consultar_reporte(["AUDITOR"])

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["cantidad_total"], 2)
		self.assertEqual(
			{
				profesional["medico_id"]
				for profesional in response.data["profesionales"]
			},
			{self.medico.pk, self.otro_medico.pk},
		)

	def test_report_uses_bogota_year_boundaries(self):
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora=datetime(
				self.anio + 1,
				1,
				1,
				4,
				59,
				tzinfo=datetime_timezone.utc,
			),
			estado="ATENDIDA",
		)
		Cita.objects.create(
			usuario=self.usuario,
			paciente=self.paciente,
			medico=self.medico,
			fecha_hora=datetime(
				self.anio + 1,
				1,
				1,
				5,
				0,
				tzinfo=datetime_timezone.utc,
			),
			estado="CANCELADA",
		)

		response = self.consultar_reporte(
			["AGENDADOR"],
			params={"anio": self.anio},
		)

		self.assertEqual(response.status_code, 200)
		self.assertEqual(response.data["cantidad_total"], 1)
		self.assertEqual(
			[
				resultado["cantidad"]
				for resultado in response.data["resultados"]
				if resultado["medico_id"] == self.medico.pk
				and resultado["mes"] == 12
				and resultado["estado"] == "ATENDIDA"
			],
			[1],
		)
		self.assertEqual(
			[
				resultado["cantidad"]
				for resultado in response.data["resultados"]
				if resultado["medico_id"] == self.medico.pk
				and resultado["mes"] == 1
				and resultado["estado"] == "CANCELADA"
			],
			[0],
		)

	def test_report_rejects_missing_invalid_and_future_years(self):
		for params in (
			{},
			{"anio": "abc"},
			{"anio": timezone.localdate().year + 1},
		):
			with self.subTest(params=params):
				response = self.consultar_reporte(["AGENDADOR"], params=params)
				self.assertEqual(response.status_code, 400)

	def test_scheduler_report_rejects_invalid_or_unknown_professional(self):
		for medico_id, expected_status in (
			("no-es-numero", 400),
			(999999, 404),
		):
			with self.subTest(medico_id=medico_id):
				response = self.consultar_reporte(
					["AGENDADOR"],
					params={"anio": self.anio, "medico": medico_id},
				)
				self.assertEqual(response.status_code, expected_status)

	def test_doctor_without_linked_profile_gets_not_found(self):
		response = self.consultar_reporte(
			["MEDICO"],
			user_id="medico-no-vinculado",
		)

		self.assertEqual(response.status_code, 404)
		self.assertIn("vinculada a un perfil médico", response.data["detail"])

	def test_other_roles_cannot_access_report(self):
		response = self.consultar_reporte(["PACIENTE"])

		self.assertEqual(response.status_code, 403)

	def test_report_endpoint_is_registered(self):
		self.assertEqual(
			reverse("reporte-citas-por-medico"),
			"/api/reportes/citas/por-medico/",
		)
