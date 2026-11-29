from datetime import date, datetime, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from appointments.models import (
    ESTADOS_OCUPADOS,
    Cita,
    ConfiguracionSistema,
)
from persons.models import (
    Medico,
    MedicoDisponibilidad,
    Paciente,
    Persona,
)
from users.models import Rol, Usuario, UsuarioRol


ZAP_USERS = (
    {
        "username": "paciente1",
        "role": "PACIENTE",
        "dni": 990000001,
        "persona": {
            "primer_nombre": "Paciente",
            "segundo_nombre": "Prueba",
            "primer_apellido": "ZAP",
            "segundo_apellido": "Uno",
            "genero": "OTRO",
            "fecha_nacimiento": date(1990, 1, 1),
            "telefono": "5550001001",
            "correo": "paciente1@piedrazul.local",
        },
    },
    {
        "username": "paciente2",
        "role": "PACIENTE",
        "dni": 990000002,
        "persona": {
            "primer_nombre": "Paciente",
            "segundo_nombre": "Prueba",
            "primer_apellido": "ZAP",
            "segundo_apellido": "Dos",
            "genero": "OTRO",
            "fecha_nacimiento": date(1990, 1, 2),
            "telefono": "5550001002",
            "correo": "paciente2@piedrazul.local",
        },
    },
    {"username": "agendador1", "role": "AGENDADOR"},
    {"username": "admin1", "role": "ADMIN"},
)

DAYS = ("LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES")


class Command(BaseCommand):
    help = "Prepara cuentas y citas sintéticas para pruebas locales con OWASP ZAP."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError(
                "Este comando solo se permite con DJANGO_DEBUG=True."
            )

        with transaction.atomic():
            users = {
                spec["username"]: self._ensure_user(spec)
                for spec in ZAP_USERS
            }

            patient_specs = (
                spec for spec in ZAP_USERS if spec["role"] == "PACIENTE"
            )
            for spec in patient_specs:
                patient = Paciente.objects.get(
                    persona__usuario__username=spec["username"],
                )
                self._ensure_appointment(
                    username=spec["username"],
                    user=users[spec["username"]],
                    patient=patient,
                )

        self.stdout.write(
            self.style.SUCCESS(
                "Datos listos: paciente1, paciente2, agendador1 y admin1; "
                "dos pacientes y dos citas sintéticas."
            )
        )

    def _ensure_user(self, spec):
        persona = None
        if spec["role"] == "PACIENTE":
            persona, _ = Persona.objects.get_or_create(
                dni=spec["dni"],
                defaults=spec["persona"],
            )
            if any(
                getattr(persona, field) != value
                for field, value in spec["persona"].items()
            ):
                raise CommandError(
                    f"El DNI sintético {spec['dni']} ya pertenece a otros datos."
                )
            Paciente.objects.get_or_create(persona=persona)

        user, _ = Usuario.objects.get_or_create(
            username=spec["username"],
            defaults={"persona": persona},
        )

        allowed_persona_ids = (None, persona.pk) if persona is not None else (None,)
        if user.persona_id not in allowed_persona_ids:
            raise CommandError(
                f"{spec['username']} ya está vinculado a otra persona."
            )
        if persona is None and user.persona_id is not None:
            raise CommandError(
                f"{spec['username']} debe ser una cuenta sin persona vinculada."
            )
        if persona is not None:
            linked_user = (
                Usuario.objects.filter(persona=persona)
                .exclude(pk=user.pk)
                .first()
            )
            if linked_user is not None:
                raise CommandError(
                    f"La persona sintética ya está vinculada a {linked_user.username}."
                )
            if user.persona_id is None:
                user.persona = persona
                user.save(update_fields=["persona"])

        role, _ = Rol.objects.get_or_create(nombre=spec["role"])
        UsuarioRol.objects.get_or_create(usuario=user, rol=role)
        if user.estado != "ACTIVO":
            user.estado = "ACTIVO"
            user.save(update_fields=["estado"])

        return user

    def _ensure_appointment(self, *, username, user, patient):
        marker = f"OWASP ZAP test appointment for {username}"
        existing = Cita.objects.filter(observacion=marker).first()
        if existing is not None:
            if existing.paciente_id != patient.persona_id or existing.usuario_id != user.pk:
                raise CommandError(
                    f"La cita marcada para {username} tiene vínculos inesperados."
                )
            return

        configuration = (
            ConfiguracionSistema.objects.filter(activo=True)
            .order_by("-actualizado_en", "-id")
            .first()
        )
        weeks = configuration.semanas_agendamiento if configuration else 4
        availabilities = list(
            MedicoDisponibilidad.objects.select_related(
                "medico",
                "disponibilidad",
            )
            .filter(medico__estado="ACTIVO")
            .order_by("medico_id", "disponibilidad_id")
        )
        now = timezone.now()
        local_today = timezone.localdate()
        tz = timezone.get_current_timezone()

        for offset in range(1, weeks * 7 + 1):
            day = local_today + timedelta(days=offset)
            day_name = DAYS[day.weekday()] if day.weekday() < len(DAYS) else None
            if day_name is None:
                continue

            for link in availabilities:
                availability = link.disponibilidad
                if availability.dia_semana != day_name:
                    continue

                slot = datetime.combine(day, availability.hora_inicio)
                end = datetime.combine(day, availability.hora_fin)
                while slot < end:
                    scheduled_at = timezone.make_aware(slot, tz)
                    if (
                        scheduled_at > now
                        and not Cita.objects.filter(
                            medico=link.medico,
                            fecha_hora=scheduled_at,
                            estado__in=ESTADOS_OCUPADOS,
                        ).exists()
                    ):
                        Cita.objects.create(
                            usuario=user,
                            paciente=patient,
                            medico=link.medico,
                            fecha_hora=scheduled_at,
                            estado="PROGRAMADA",
                            observacion=marker,
                        )
                        return
                    slot += timedelta(minutes=availability.intervalo)

        raise CommandError(
            f"No hay una franja disponible para crear la cita de {username}."
        )
