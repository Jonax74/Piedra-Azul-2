from datetime import date, datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.test import TestCase
from rest_framework.test import APIClient

from appointments.models import Cita, ConfiguracionSistema
from appointments.services import obtener_franjas_disponibles
from persons.models import (
    Disponibilidad,
    Medico,
    MedicoDisponibilidad,
    Paciente,
    Persona,
)
from users.models import Usuario


LOCAL_TIMEZONE = ZoneInfo("America/Bogota")
BASE_DATE = date(2098, 1, 1)
APPOINTMENT_DATE = BASE_DATE + timedelta(
    days=(0 - BASE_DATE.weekday()) % 7,
)
FROZEN_NOW = datetime.combine(
    APPOINTMENT_DATE - timedelta(days=1),
    time(7),
    tzinfo=LOCAL_TIMEZONE,
)


class AppointmentPyramidFixture(TestCase):
    def setUp(self):
        self.patient_person = Persona.objects.create(
            primer_nombre="Ana",
            primer_apellido="Paciente",
            genero="MUJER",
            fecha_nacimiento=date(1992, 1, 1),
            telefono="3000000000",
            dni=10000001,
        )
        self.patient = Paciente.objects.create(persona=self.patient_person)
        self.doctor_person = Persona.objects.create(
            primer_nombre="Carlos",
            primer_apellido="Medico",
            genero="HOMBRE",
            fecha_nacimiento=date(1985, 1, 1),
            telefono="3000000002",
            dni=90000001,
        )
        self.doctor = Medico.objects.create(
            persona=self.doctor_person,
            tipo_profesional="MEDICO",
        )
        self.user = Usuario.objects.create(
            username="paciente.piramide",
            keycloak_user_id="paciente-piramide",
            persona=self.patient_person,
        )
        self.identity = SimpleNamespace(
            user_id=self.user.keycloak_user_id,
            roles=["PACIENTE"],
            is_authenticated=True,
        )
        self.availability = Disponibilidad.objects.create(
            dia_semana="LUNES",
            hora_inicio=time(8),
            hora_fin=time(9),
            intervalo=30,
        )
        MedicoDisponibilidad.objects.create(
            medico=self.doctor,
            disponibilidad=self.availability,
        )
        ConfiguracionSistema.objects.create(semanas_agendamiento=52)
        self.client = APIClient()
        self.client.force_authenticate(user=self.identity)
        self.frozen_time = patch(
            "appointments.services.timezone.now",
            return_value=FROZEN_NOW,
        )
        self.frozen_time.start()
        self.addCleanup(self.frozen_time.stop)


class AppointmentIntegrationTests(AppointmentPyramidFixture):
    def test_existing_booking_is_removed_from_database_backed_availability(self):
        booked_time = datetime.combine(
            APPOINTMENT_DATE,
            time(8),
            tzinfo=LOCAL_TIMEZONE,
        )
        Cita.objects.create(
            usuario=self.user,
            paciente=self.patient,
            medico=self.doctor,
            fecha_hora=booked_time,
        )

        slots = obtener_franjas_disponibles(
            medico_id=self.doctor.pk,
            fecha=APPOINTMENT_DATE,
        )

        self.assertEqual(
            [slot["hora"] for slot in slots],
            ["08:30"],
        )

    def test_cancelling_an_appointment_releases_its_time_slot(self):
        booked_time = datetime.combine(
            APPOINTMENT_DATE,
            time(8),
            tzinfo=LOCAL_TIMEZONE,
        )
        cita = Cita.objects.create(
            usuario=self.user,
            paciente=self.patient,
            medico=self.doctor,
            fecha_hora=booked_time,
        )
        configuracion = ConfiguracionSistema.objects.get()
        configuracion.horas_cancelacion = 24
        configuracion.save()

        before_cancellation = self.client.get(
            "/api/citas/disponibles/",
            {
                "medico": self.doctor.pk,
                "fecha": APPOINTMENT_DATE.isoformat(),
            },
        )
        self.assertEqual(
            [slot["hora"] for slot in before_cancellation.data["franjas"]],
            ["08:30"],
        )

        cancellation = self.client.patch(
            f"/api/citas/{cita.pk}/",
            {
                "estado": "CANCELADA",
                "tipo_motivo_cancelacion": "VIAJE",
            },
            format="json",
        )

        self.assertEqual(cancellation.status_code, 200, cancellation.data)
        cita.refresh_from_db()
        self.assertEqual(cita.estado, "CANCELADA")

        after_cancellation = self.client.get(
            "/api/citas/disponibles/",
            {
                "medico": self.doctor.pk,
                "fecha": APPOINTMENT_DATE.isoformat(),
            },
        )

        self.assertEqual(after_cancellation.status_code, 200, after_cancellation.data)
        self.assertEqual(
            [slot["hora"] for slot in after_cancellation.data["franjas"]],
            ["08:00", "08:30"],
        )


class AppointmentSystemTests(AppointmentPyramidFixture):
    def test_availability_endpoint_returns_slots_from_configured_schedule(self):
        response = self.client.get(
            "/api/citas/disponibles/",
            {
                "medico": self.doctor.pk,
                "fecha": APPOINTMENT_DATE.isoformat(),
            },
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["cantidad"], 2)
        self.assertEqual(
            [slot["hora"] for slot in response.data["franjas"]],
            ["08:00", "08:30"],
        )


class AppointmentAcceptanceTests(AppointmentPyramidFixture):
    def test_patient_can_select_an_available_slot_and_book_it(self):
        availability = self.client.get(
            "/api/citas/disponibles/",
            {
                "medico": self.doctor.pk,
                "fecha": APPOINTMENT_DATE.isoformat(),
            },
        )
        self.assertEqual(availability.status_code, 200, availability.data)
        selected_slot = availability.data["franjas"][0]

        booking = self.client.post(
            "/api/citas/",
            {
                "paciente": self.patient.pk,
                "medico": self.doctor.pk,
                "fecha_hora": selected_slot["fecha_hora"],
            },
            format="json",
        )

        self.assertEqual(booking.status_code, 201, booking.data)
        self.assertEqual(booking.data["estado"], "PROGRAMADA")
        self.assertEqual(booking.data["paciente"], self.patient.pk)
        self.assertEqual(booking.data["medico"], self.doctor.pk)
        self.assertTrue(
            Cita.objects.filter(
                pk=booking.data["id"],
                usuario=self.user,
                paciente=self.patient,
                medico=self.doctor,
                fecha_hora=selected_slot["fecha_hora"],
                estado="PROGRAMADA",
            ).exists(),
        )
