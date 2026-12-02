from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction
from django.utils import timezone

from appointments.models import (
    Cita,
    ConfiguracionSistema,
)
from appointments.services import validar_cita_programable
from persons.models import (
    Disponibilidad,
    Medico,
    MedicoDisponibilidad,
    Paciente,
    Persona,
)
from users.models import Rol, Usuario, UsuarioRol


LOCAL_TIMEZONE = ZoneInfo("America/Bogota")
DAYS = ("LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES")
SLOTS = tuple(
    time(hour, minute)
    for hour in range(8, 12)
    for minute in (0, 30)
)
APPOINTMENT_SCENARIOS = (
    (
        "más de 5 días",
        timedelta(days=5),
        timedelta(weeks=4),
    ),
    (
        "más de 3 días",
        timedelta(days=3),
        timedelta(days=5),
    ),
    (
        "menos de 24 horas",
        timedelta(0),
        timedelta(hours=24),
    ),
)

DEMO_USERS = (
    {"username": "admin.prueba", "role": "ADMIN"},
    {"username": "agendador.prueba", "role": "AGENDADOR"},
    {
        "username": "medico.prueba",
        "role": "MEDICO",
        "profile": "medico",
        "persona": {
            "primer_nombre": "Medico",
            "primer_apellido": "Prueba",
            "genero": "OTRO",
            "fecha_nacimiento": date(1985, 1, 1),
            "telefono": "5550000101",
            "dni": 990000101,
            "correo": "medico@piedrazul.local",
        },
    },
    {
        "username": "medico.carlos",
        "role": "MEDICO",
        "profile": "medico",
        "persona": {
            "primer_nombre": "Carlos",
            "primer_apellido": "Mora",
            "genero": "HOMBRE",
            "fecha_nacimiento": date(1985, 1, 2),
            "telefono": "5550000102",
            "dni": 990000102,
            "correo": "carlos@piedrazul.local",
        },
    },
    {
        "username": "paciente.prueba",
        "role": "PACIENTE",
        "profile": "paciente",
        "persona": {
            "primer_nombre": "Paciente",
            "primer_apellido": "Prueba",
            "genero": "OTRO",
            "fecha_nacimiento": date(1990, 1, 1),
            "telefono": "5550000103",
            "dni": 990000103,
            "correo": "paciente@piedrazul.local",
        },
    },
    {
        "username": "paciente.ana",
        "role": "PACIENTE",
        "profile": "paciente",
        "persona": {
            "primer_nombre": "Ana",
            "primer_apellido": "Torres",
            "genero": "MUJER",
            "fecha_nacimiento": date(1990, 1, 2),
            "telefono": "5550000104",
            "dni": 990000104,
            "correo": "ana@piedrazul.local",
        },
    },
    {"username": "auditor.prueba", "role": "AUDITOR"},
)


class Command(BaseCommand):
    help = "Prepara en PostgreSQL los datos requeridos por provision-demo-users.prod.ps1."

    def handle(self, *args, **options):
        with transaction.atomic():
            for spec in DEMO_USERS:
                self._ensure_demo_user(spec)
            self._ensure_availability()
            self._ensure_booking_window()
            self._ensure_appointments()

        self.stdout.write(
            self.style.SUCCESS(
                "Datos listos para admin.prueba, agendador.prueba, "
                "medico.prueba, medico.carlos, paciente.prueba, paciente.ana "
                "y auditor.prueba."
            )
        )

    def _ensure_demo_user(self, spec):
        persona = self._ensure_persona(spec) if "persona" in spec else None
        self._ensure_profile(spec, persona)

        user, _ = Usuario.objects.get_or_create(
            username=spec["username"],
            defaults={"persona": persona},
        )

        if user.persona_id not in (None, persona.pk if persona else None):
            raise CommandError(
                f"{spec['username']} ya está vinculado a otra persona."
            )
        if persona is not None:
            linked_user = (
                Usuario.objects.filter(persona=persona)
                .exclude(pk=user.pk)
                .first()
            )
            if linked_user is not None:
                raise CommandError(
                    f"La persona de {spec['username']} ya está vinculada "
                    f"a {linked_user.username}."
                )
            if user.persona_id is None:
                user.persona = persona
                user.save(update_fields=["persona"])

        role, _ = Rol.objects.get_or_create(nombre=spec["role"])
        existing_roles = set(
            user.relaciones_rol.values_list("rol__nombre", flat=True)
        )
        unexpected_roles = existing_roles - {spec["role"]}
        if unexpected_roles:
            raise CommandError(
                f"{spec['username']} tiene roles inesperados: "
                f"{', '.join(sorted(unexpected_roles))}."
            )
        UsuarioRol.objects.get_or_create(usuario=user, rol=role)

        if user.estado != "ACTIVO":
            user.estado = "ACTIVO"
            user.save(update_fields=["estado"])

    def _ensure_persona(self, spec):
        persona_data = spec["persona"]
        persona, _ = Persona.objects.get_or_create(
            dni=persona_data["dni"],
            defaults=persona_data,
        )
        if any(
            getattr(persona, field) != value
            for field, value in persona_data.items()
        ):
            raise CommandError(
                f"El DNI sintético {persona_data['dni']} ya pertenece a otros datos."
            )
        return persona

    def _ensure_profile(self, spec, persona):
        if persona is None:
            return

        if spec["profile"] == "paciente":
            if Medico.objects.filter(persona=persona).exists():
                raise CommandError(
                    f"La persona de {spec['username']} ya tiene perfil de médico."
                )
            Paciente.objects.get_or_create(persona=persona)
            return

        if spec["profile"] == "medico":
            if Paciente.objects.filter(persona=persona).exists():
                raise CommandError(
                    f"La persona de {spec['username']} ya tiene perfil de paciente."
                )
            medico, _ = Medico.objects.get_or_create(
                persona=persona,
                defaults={
                    "tipo_profesional": "MEDICO",
                    "estado": "ACTIVO",
                },
            )
            if (
                medico.tipo_profesional != "MEDICO"
                or medico.estado != "ACTIVO"
            ):
                raise CommandError(
                    f"El perfil de {spec['username']} tiene datos inesperados."
                )
            return

        raise CommandError(f"Tipo de perfil desconocido: {spec['profile']}.")

    def _ensure_availability(self):
        doctors = Medico.objects.filter(
            persona__usuario__username__in=("medico.prueba", "medico.carlos"),
        )
        for doctor in doctors:
            for day in DAYS:
                availability = (
                    Disponibilidad.objects.filter(
                        dia_semana=day,
                        hora_inicio=time(8, 0),
                        hora_fin=time(12, 0),
                        intervalo=30,
                    )
                    .order_by("id")
                    .first()
                )
                if availability is None:
                    availability = Disponibilidad.objects.create(
                        dia_semana=day,
                        hora_inicio=time(8, 0),
                        hora_fin=time(12, 0),
                        intervalo=30,
                    )
                MedicoDisponibilidad.objects.get_or_create(
                    medico=doctor,
                    disponibilidad=availability,
                )

    def _ensure_booking_window(self):
        active_configurations = ConfiguracionSistema.objects.filter(
            activo=True,
        )
        if not active_configurations.exists():
            ConfiguracionSistema.objects.create(
                semanas_agendamiento=4,
                horas_cancelacion=48,
                activo=True,
            )
            return

        for configuration in active_configurations:
            if (
                configuration.semanas_agendamiento != 4
                or configuration.horas_cancelacion != 48
            ):
                configuration.semanas_agendamiento = 4
                configuration.horas_cancelacion = 48
                configuration.save(
                    update_fields=(
                        "semanas_agendamiento",
                        "horas_cancelacion",
                        "actualizado_en",
                    ),
                )

    def _ensure_appointments(self):
        patient_user = Usuario.objects.get(username="paciente.prueba")
        patient = Paciente.objects.get(persona=patient_user.persona)
        doctor = Medico.objects.get(
            persona__usuario__username="medico.prueba",
        )
        now = timezone.localtime(timezone.now(), LOCAL_TIMEZONE)
        booking_limit = now + timedelta(weeks=4)

        for description, minimum_offset, maximum_offset in APPOINTMENT_SCENARIOS:
            marker = f"Demo seed: cancelación {description}"
            marked_appointments = Cita.objects.filter(observacion=marker)
            if marked_appointments.exclude(
                usuario=patient_user,
                paciente=patient,
                medico=doctor,
            ).exists():
                raise CommandError(
                    f"La cita marcada para {description} tiene vínculos inesperados."
                )
            if marked_appointments.filter(estado="PROGRAMADA").exists():
                continue

            slot = self._find_appointment_slot(
                now=now,
                booking_limit=booking_limit,
                minimum_offset=minimum_offset,
                maximum_offset=maximum_offset,
                medico=doctor,
            )
            if slot is None:
                self.stderr.write(
                    self.style.WARNING(
                        f"Se omitió la cita de {description}: "
                        "no hay una franja disponible en ese rango."
                    )
                )
                continue

            try:
                with transaction.atomic():
                    Cita.objects.create(
                        usuario=patient_user,
                        paciente=patient,
                        medico=doctor,
                        fecha_hora=slot,
                        estado="PROGRAMADA",
                        observacion=marker,
                    )
            except IntegrityError:
                self.stderr.write(
                    self.style.WARNING(
                        f"Se omitió la cita de {description}: "
                        "la franja dejó de estar disponible."
                    )
                )

    def _find_appointment_slot(
        self,
        *,
        now,
        booking_limit,
        minimum_offset,
        maximum_offset,
        medico,
    ):
        earliest = now + minimum_offset
        latest = min(now + maximum_offset, booking_limit)
        day = now.date()
        while day <= latest.date():
            if day.weekday() < len(DAYS):
                for slot_time in SLOTS:
                    slot = timezone.make_aware(
                        datetime.combine(day, slot_time),
                        LOCAL_TIMEZONE,
                    )
                    if not earliest < slot < latest:
                        continue
                    try:
                        validar_cita_programable(
                            medico_id=medico.pk,
                            fecha_hora=slot,
                        )
                    except ValidationError:
                        continue
                    return slot
            day += timedelta(days=1)
        return None
