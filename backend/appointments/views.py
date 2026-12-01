import csv
from datetime import datetime, time
from io import StringIO

from django.db.models import Count
from django.db.models.functions import TruncMonth
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.utils import timezone
from django.utils.text import slugify
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from appointments.models import (
    Cita,
    ConfiguracionSistema,
    ESTADOS_HISTORIAL,
    ESTADOS_OCUPADOS,
)
from appointments.serializers import (
    CitaSerializer,
    ConfiguracionSistemaSerializer,
    FranjaDisponibleSerializer,
)
from appointments.services import (
    obtener_fechas_disponibles,
    obtener_franjas_disponibles,
)
from config.security.permissions import (
    AuditorReadOnly,
    IsAdminRole,
    IsAgendadorDoctorOrAdmin,
    IsAgendadorOrAdmin,
    IsDoctorOrScheduler,
    IsDoctorRole,
)
from persons.models import Medico, Paciente


def _safe_spreadsheet_text(value):
    if value and value.lstrip(" \t\r\n")[:1] in {"=", "+", "-", "@"}:
        return f"'{value}"
    return value


def _appointment_csv_response(citas, medico, fecha):
    zona_horaria = timezone.get_current_timezone()
    persona_medico = medico.persona
    nombre_medico = " ".join(
        filter(
            None,
            [
                persona_medico.primer_nombre,
                persona_medico.segundo_nombre,
                persona_medico.primer_apellido,
                persona_medico.segundo_apellido,
            ],
        ),
    )

    output = StringIO()
    output.write("\ufeff")
    writer = csv.writer(output, delimiter=";")
    writer.writerow(
        [f"Citas médico {nombre_medico} - fecha {fecha.isoformat()}"],
    )
    writer.writerow([])
    writer.writerow(
        ["Fecha", "Hora", "Paciente", "Documento", "Teléfono", "Estado"],
    )
    for cita in citas:
        paciente = cita.paciente.persona
        fecha_hora = timezone.localtime(cita.fecha_hora, zona_horaria)
        writer.writerow(
            [
                fecha_hora.strftime("%Y-%m-%d"),
                fecha_hora.strftime("%H:%M"),
                _safe_spreadsheet_text(
                    " ".join(
                        filter(
                            None,
                            [
                                paciente.primer_nombre,
                                paciente.segundo_nombre,
                                paciente.primer_apellido,
                                paciente.segundo_apellido,
                            ],
                        ),
                    ),
                ),
                paciente.dni,
                _safe_spreadsheet_text(paciente.telefono),
                cita.get_estado_display(),
            ],
        )

    response = HttpResponse(
        output.getvalue(),
        content_type="text/csv; charset=utf-8",
    )
    filename_medico = slugify(nombre_medico) or f"medico-{medico.pk}"
    response["Content-Disposition"] = (
        f'attachment; filename="citas-{filename_medico}-{fecha.isoformat()}.csv"'
    )
    return response


class ConfiguracionSistemaView(generics.RetrieveUpdateAPIView):
    serializer_class = ConfiguracionSistemaSerializer
    permission_classes = [IsAuthenticated]

    def get_permissions(self):
        permission_class = (
            IsAdminRole
            if self.request.method in {"PUT", "PATCH"}
            else IsAuthenticated
        )
        return [permission_class(), AuditorReadOnly()]

    def get_object(self):
        configuracion = (
            ConfiguracionSistema.objects
            .order_by("-actualizado_en", "-id")
            .first()
        )

        if configuracion is None:
            configuracion = ConfiguracionSistema.objects.create(
                semanas_agendamiento=4,
                activo=True,
            )

        return configuracion

class CitaListCreateView(generics.ListCreateAPIView):
    queryset = (
        Cita.objects
        .select_related(
            "paciente__persona",
            "medico__persona",
            "usuario",
        )
        .all()
    )
    serializer_class = CitaSerializer
    permission_classes = [IsAuthenticated, AuditorReadOnly]

    def get_queryset(self):
        queryset = super().get_queryset()
        roles = set(getattr(self.request.user, "roles", []))

        if "PACIENTE" in roles and not roles.intersection(
            {"ADMIN", "AGENDADOR", "MEDICO"},
        ):
            return queryset.filter(
                paciente__persona__usuario__keycloak_user_id=self.request.user.user_id,
            )

        return queryset


class CitaDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = (
        Cita.objects
        .select_related(
            "paciente__persona",
            "medico__persona",
            "usuario",
        )
        .all()
    )
    serializer_class = CitaSerializer
    permission_classes = [IsAuthenticated, AuditorReadOnly]

    def get_queryset(self):
        queryset = super().get_queryset()
        roles = set(getattr(self.request.user, "roles", []))

        if "PACIENTE" in roles and not roles.intersection(
            {"ADMIN", "AGENDADOR", "MEDICO"},
        ):
            return queryset.filter(
                paciente__persona__usuario__keycloak_user_id=(
                    self.request.user.user_id
                ),
            )

        return queryset

class AgendaCitasView(APIView):
    permission_classes = [IsAgendadorOrAdmin]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "seccion",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                enum=["agenda", "historial"],
                required=False,
            ),
            OpenApiParameter(
                "medico",
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                required=False,
            ),
            OpenApiParameter(
                "fecha",
                OpenApiTypes.DATE,
                OpenApiParameter.QUERY,
                required=False,
            ),
        ],
        responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        seccion = request.query_params.get("seccion", "agenda")
        if seccion not in {"agenda", "historial"}:
            return Response(
                {"detail": "seccion debe ser agenda o historial."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        medico_id = request.query_params.get("medico")
        fecha_texto = request.query_params.get("fecha")

        estados = (
            ESTADOS_OCUPADOS
            if seccion == "agenda"
            else ESTADOS_HISTORIAL
        )
        filtros = {}
        fecha = None

        if medico_id:
            try:
                filtros["medico_id"] = int(medico_id)
            except ValueError:
                return Response(
                    {"detail": "medico debe ser numérico."},
                    status=400,
                )
        if fecha_texto:
            try:
                fecha = datetime.strptime(
                    fecha_texto,
                    "%Y-%m-%d",
                ).date()
            except ValueError:
                return Response(
                    {
                        "detail": (
                            "fecha debe usar el formato YYYY-MM-DD."
                        ),
                    },
                    status=400,
                )

            zona_horaria = timezone.get_current_timezone()
            filtros["fecha_hora__gte"] = timezone.make_aware(
                datetime.combine(fecha, time.min),
                zona_horaria,
            )
            filtros["fecha_hora__lte"] = timezone.make_aware(
                datetime.combine(fecha, time.max),
                zona_horaria,
            )

        citas = (
            Cita.objects
            .select_related(
                "paciente__persona",
                "medico__persona",
                "usuario",
            )
            .filter(**filtros)
            .filter(estado__in=estados)
            .order_by("fecha_hora")
        )

        return Response(
            {
                "cantidad": citas.count(),
                "resultados": CitaSerializer(
                    citas,
                    many=True,
                ).data,
            },
        )


class HistorialPacienteView(APIView):
    permission_classes = [IsAgendadorDoctorOrAdmin]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "cedula",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                required=True,
            ),
        ],
        responses={
            200: OpenApiTypes.OBJECT,
            400: OpenApiTypes.OBJECT,
            404: OpenApiTypes.OBJECT,
        },
    )
    def get(self, request):
        documento = request.query_params.get("cedula", "").strip()
        if not documento.isdigit():
            return Response(
                {"detail": "La cédula debe contener únicamente números."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        paciente = (
            Paciente.objects
            .select_related("persona")
            .filter(persona__dni=int(documento))
            .first()
        )
        if paciente is None:
            return Response(
                {"detail": "No se encontró un paciente con esa cédula."},
                status=status.HTTP_404_NOT_FOUND,
            )

        persona = paciente.persona
        citas = (
            Cita.objects
            .select_related("medico__persona")
            .filter(paciente=paciente)
            .order_by("-fecha_hora")
        )
        zona_horaria = timezone.get_current_timezone()

        return Response(
            {
                "paciente": {
                    "nombre": " ".join(
                        filter(
                            None,
                            [
                                persona.primer_nombre,
                                persona.segundo_nombre,
                                persona.primer_apellido,
                                persona.segundo_apellido,
                            ],
                        ),
                    ),
                    "cedula": persona.dni,
                    "fecha_nacimiento": persona.fecha_nacimiento.isoformat(),
                    "genero": persona.get_genero_display(),
                    "telefono": persona.telefono,
                    "correo": persona.correo,
                },
                "cantidad": citas.count(),
                "citas": [
                    {
                        "id": cita.pk,
                        "fecha_hora": timezone.localtime(
                            cita.fecha_hora,
                            zona_horaria,
                        ).isoformat(),
                        "medico": " ".join(
                            filter(
                                None,
                                [
                                    cita.medico.persona.primer_nombre,
                                    cita.medico.persona.segundo_nombre,
                                    cita.medico.persona.primer_apellido,
                                    cita.medico.persona.segundo_apellido,
                                ],
                            ),
                        ),
                        "tipo_profesional": cita.medico.tipo_profesional,
                        "estado": cita.get_estado_display(),
                    }
                    for cita in citas
                ],
            },
        )


class ReporteCitasPorMedicoView(APIView):
    permission_classes = [IsDoctorOrScheduler]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "anio",
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                required=True,
            ),
            OpenApiParameter(
                "medico",
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                required=False,
            ),
        ],
        responses={
            200: OpenApiTypes.OBJECT,
            400: OpenApiTypes.OBJECT,
            404: OpenApiTypes.OBJECT,
        },
    )
    def get(self, request):
        anio_texto = request.query_params.get("anio")
        try:
            anio = int(anio_texto)
        except (TypeError, ValueError):
            return Response(
                {"detail": "anio es obligatorio y debe ser un año válido."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        anio_actual = timezone.localdate().year
        if anio < 1 or anio > anio_actual:
            return Response(
                {"detail": "Solo se permiten el año actual y años anteriores."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        roles = set(getattr(request.user, "roles", []))
        profesionales = Medico.objects.select_related("persona").all()
        medico_id = request.query_params.get("medico")

        if roles.intersection({"AGENDADOR", "AUDITOR"}):
            if medico_id:
                try:
                    medico_id = int(medico_id)
                except ValueError:
                    return Response(
                        {"detail": "medico debe ser un identificador numérico."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                profesionales = profesionales.filter(pk=medico_id)
        else:
            user_id = getattr(request.user, "user_id", None)
            if not user_id:
                return Response(
                    {"detail": "Tu cuenta no está vinculada a un perfil médico."},
                    status=status.HTTP_404_NOT_FOUND,
                )
            profesionales = profesionales.filter(
                persona__usuario__keycloak_user_id=user_id,
            )

        profesionales = list(
            profesionales.order_by(
                "persona__primer_nombre",
                "persona__primer_apellido",
                "persona_id",
            ),
        )
        consulta_global = bool(roles.intersection({"AGENDADOR", "AUDITOR"}))
        if consulta_global and medico_id and not profesionales:
            return Response(
                {"detail": "No se encontró el profesional solicitado."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if not consulta_global and not profesionales:
            return Response(
                {"detail": "Tu cuenta no está vinculada a un perfil médico."},
                status=status.HTTP_404_NOT_FOUND,
            )

        profesional_ids = [profesional.pk for profesional in profesionales]
        zona_horaria = timezone.get_current_timezone()
        inicio = timezone.make_aware(datetime(anio, 1, 1), zona_horaria)
        fin = timezone.make_aware(datetime(anio + 1, 1, 1), zona_horaria)

        conteos = (
            Cita.objects
            .filter(
                medico_id__in=profesional_ids,
                fecha_hora__gte=inicio,
                fecha_hora__lt=fin,
            )
            .annotate(
                mes_local=TruncMonth("fecha_hora", tzinfo=zona_horaria),
            )
            .values("mes_local", "medico_id", "estado")
            .annotate(cantidad=Count("pk"))
            .order_by("mes_local", "medico_id", "estado")
        )
        conteos_por_grupo = {
            (
                conteo["mes_local"].month,
                conteo["medico_id"],
                conteo["estado"],
            ): conteo["cantidad"]
            for conteo in conteos
        }

        estados = [
            {"codigo": codigo, "nombre": nombre}
            for codigo, nombre in Cita.ESTADO_CHOICES
        ]
        resultados = []
        for profesional in profesionales:
            persona = profesional.persona
            nombre = " ".join(
                filter(
                    None,
                    [
                        persona.primer_nombre,
                        persona.segundo_nombre,
                        persona.primer_apellido,
                        persona.segundo_apellido,
                    ],
                ),
            )
            for mes in range(1, 13):
                for estado, _ in Cita.ESTADO_CHOICES:
                    resultados.append(
                        {
                            "anio": anio,
                            "mes": mes,
                            "medico_id": profesional.pk,
                            "medico": nombre,
                            "tipo_profesional": profesional.tipo_profesional,
                            "estado": estado,
                            "cantidad": conteos_por_grupo.get(
                                (mes, profesional.pk, estado),
                                0,
                            ),
                        },
                    )

        return Response(
            {
                "anio": anio,
                "meses": list(range(1, 13)),
                "estados": estados,
                "profesionales": [
                    {
                        "medico_id": profesional.pk,
                        "medico": " ".join(
                            filter(
                                None,
                                [
                                    profesional.persona.primer_nombre,
                                    profesional.persona.segundo_nombre,
                                    profesional.persona.primer_apellido,
                                    profesional.persona.segundo_apellido,
                                ],
                            ),
                        ),
                        "tipo_profesional": profesional.tipo_profesional,
                    }
                    for profesional in profesionales
                ],
                "cantidad_total": sum(conteos_por_grupo.values()),
                "resultados": resultados,
            },
        )


class FechasAgendaCitasView(APIView):
    permission_classes = [IsAgendadorOrAdmin]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "seccion",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                enum=["agenda", "historial"],
                required=False,
            ),
            OpenApiParameter(
                "mes",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                description="Mes en formato YYYY-MM.",
                required=True,
            ),
            OpenApiParameter(
                "medico",
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                required=False,
            ),
        ],
        responses={200: OpenApiTypes.OBJECT, 400: OpenApiTypes.OBJECT},
    )
    def get(self, request):
        seccion = request.query_params.get("seccion", "agenda")
        if seccion not in {"agenda", "historial"}:
            return Response(
                {"detail": "seccion debe ser agenda o historial."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        estados = (
            ESTADOS_OCUPADOS
            if seccion == "agenda"
            else ESTADOS_HISTORIAL
        )
        month_text = request.query_params.get("mes", "")
        medico_id = request.query_params.get("medico")

        try:
            month = datetime.strptime(month_text, "%Y-%m").date().replace(day=1)
        except ValueError:
            return Response(
                {"detail": "mes es obligatorio y debe usar el formato YYYY-MM."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        filtros = {}
        if medico_id:
            try:
                filtros["medico_id"] = int(medico_id)
            except ValueError:
                return Response(
                    {"detail": "medico debe ser numérico."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        next_month = (
            month.replace(year=month.year + 1, month=1)
            if month.month == 12
            else month.replace(month=month.month + 1)
        )
        zona_horaria = timezone.get_current_timezone()
        fechas = (
            Cita.objects
            .filter(
                **filtros,
                fecha_hora__gte=timezone.make_aware(
                    datetime.combine(month, time.min),
                    zona_horaria,
                ),
                fecha_hora__lt=timezone.make_aware(
                    datetime.combine(next_month, time.min),
                    zona_horaria,
                ),
            )
            .filter(estado__in=estados)
            .annotate(fecha_local=TruncDate("fecha_hora", tzinfo=zona_horaria))
            .values_list("fecha_local", flat=True)
            .distinct()
            .order_by("fecha_local")
        )

        return Response(
            {
                "mes": month.strftime("%Y-%m"),
                "fechas": [fecha.isoformat() for fecha in fechas],
            },
        )


class ExportarAgendaCitasView(APIView):
    permission_classes = [IsAgendadorOrAdmin]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "seccion",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                enum=["agenda", "historial"],
                required=False,
            ),
            OpenApiParameter(
                "medico",
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                required=True,
            ),
            OpenApiParameter(
                "fecha",
                OpenApiTypes.DATE,
                OpenApiParameter.QUERY,
                required=True,
            ),
        ],
        responses={
            (200, "text/csv"): OpenApiTypes.BINARY,
            400: OpenApiTypes.OBJECT,
            404: OpenApiTypes.OBJECT,
        },
    )
    def get(self, request):
        seccion = request.query_params.get("seccion", "agenda")
        if seccion not in {"agenda", "historial"}:
            return Response(
                {"detail": "seccion debe ser agenda o historial."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        estados = (
            ESTADOS_OCUPADOS
            if seccion == "agenda"
            else ESTADOS_HISTORIAL
        )
        medico_id = request.query_params.get("medico", "")
        fecha_texto = request.query_params.get("fecha", "")
        try:
            medico_id = int(medico_id)
        except ValueError:
            return Response(
                {"detail": "Debes seleccionar un médico o terapista válido."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            fecha = datetime.strptime(fecha_texto, "%Y-%m-%d").date()
        except ValueError:
            return Response(
                {"detail": "fecha es obligatoria y debe usar el formato YYYY-MM-DD."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not Medico.objects.filter(pk=medico_id, estado="ACTIVO").exists():
            return Response(
                {"detail": "El médico o terapista seleccionado no está activo."},
                status=status.HTTP_404_NOT_FOUND,
            )

        zona_horaria = timezone.get_current_timezone()
        inicio = timezone.make_aware(datetime.combine(fecha, time.min), zona_horaria)
        fin = timezone.make_aware(datetime.combine(fecha, time.max), zona_horaria)
        citas = (
            Cita.objects
            .select_related("paciente__persona", "medico__persona")
            .filter(
                medico_id=medico_id,
                fecha_hora__gte=inicio,
                fecha_hora__lte=fin,
            )
            .filter(estado__in=estados)
            .order_by("fecha_hora")
        )
        medico = Medico.objects.select_related("persona").get(pk=medico_id)
        return _appointment_csv_response(citas, medico, fecha)


class ExportarAgendaMedicoView(APIView):
    permission_classes = [IsDoctorRole]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "seccion",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                enum=["agenda", "historial"],
                required=False,
            ),
            OpenApiParameter(
                "fecha",
                OpenApiTypes.DATE,
                OpenApiParameter.QUERY,
                required=True,
            ),
        ],
        responses={
            (200, "text/csv"): OpenApiTypes.BINARY,
            400: OpenApiTypes.OBJECT,
            404: OpenApiTypes.OBJECT,
        },
    )
    def get(self, request):
        seccion = request.query_params.get("seccion", "agenda")
        if seccion not in {"agenda", "historial"}:
            return Response(
                {"detail": "seccion debe ser agenda o historial."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        estados = (
            ESTADOS_OCUPADOS
            if seccion == "agenda"
            else ESTADOS_HISTORIAL
        )
        fecha_texto = request.query_params.get("fecha", "")
        try:
            fecha = datetime.strptime(fecha_texto, "%Y-%m-%d").date()
        except ValueError:
            return Response(
                {"detail": "fecha es obligatoria y debe usar el formato YYYY-MM-DD."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        medico = (
            Medico.objects
            .select_related("persona")
            .filter(
                persona__usuario__keycloak_user_id=request.user.user_id,
            )
            .first()
        )
        if medico is None:
            return Response(
                {"detail": "Tu cuenta no está vinculada a un perfil médico."},
                status=status.HTTP_404_NOT_FOUND,
            )

        zona_horaria = timezone.get_current_timezone()
        inicio = timezone.make_aware(datetime.combine(fecha, time.min), zona_horaria)
        fin = timezone.make_aware(datetime.combine(fecha, time.max), zona_horaria)
        citas = (
            Cita.objects
            .select_related("paciente__persona", "medico__persona")
            .filter(
                medico_id=medico.pk,
                fecha_hora__gte=inicio,
                fecha_hora__lte=fin,
            )
            .filter(estado__in=estados)
            .order_by("fecha_hora")
        )
        return _appointment_csv_response(citas, medico, fecha)


class AgendaMedicoView(APIView):
    permission_classes = [IsDoctorRole]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "seccion",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                enum=["agenda", "historial"],
                required=False,
            ),
            OpenApiParameter(
                "fecha",
                OpenApiTypes.DATE,
                OpenApiParameter.QUERY,
                required=False,
            ),
        ],
        responses={
            200: OpenApiTypes.OBJECT,
            400: OpenApiTypes.OBJECT,
            404: OpenApiTypes.OBJECT,
        },
    )
    def get(self, request):
        seccion = request.query_params.get("seccion", "agenda")
        if seccion not in {"agenda", "historial"}:
            return Response(
                {"detail": "seccion debe ser agenda o historial."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        estados = (
            ESTADOS_OCUPADOS
            if seccion == "agenda"
            else ESTADOS_HISTORIAL
        )
        keycloak_user_id = request.user.user_id
        fecha_texto = request.query_params.get("fecha")
        filtros = {
            "medico__persona__usuario__keycloak_user_id": keycloak_user_id,
        }

        if fecha_texto:
            try:
                fecha = datetime.strptime(fecha_texto, "%Y-%m-%d").date()
            except ValueError:
                return Response(
                    {"detail": "fecha debe usar el formato YYYY-MM-DD."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if not Medico.objects.filter(
            persona__usuario__keycloak_user_id=keycloak_user_id,
        ).exists():
            return Response(
                {"detail": "Tu cuenta no está vinculada a un perfil médico."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if fecha_texto:
            zona_horaria = timezone.get_current_timezone()
            filtros["fecha_hora__gte"] = timezone.make_aware(
                datetime.combine(fecha, time.min),
                zona_horaria,
            )
            filtros["fecha_hora__lte"] = timezone.make_aware(
                datetime.combine(fecha, time.max),
                zona_horaria,
            )

        citas = (
            Cita.objects
            .select_related(
                "paciente__persona",
                "medico__persona",
                "usuario",
            )
            .filter(**filtros)
            .filter(estado__in=estados)
            .order_by("fecha_hora")
        )

        return Response(
            {
                "cantidad": citas.count(),
                "resultados": CitaSerializer(citas, many=True).data,
            },
        )


class FranjasDisponiblesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "medico",
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                required=True,
            ),
            OpenApiParameter(
                "fecha",
                OpenApiTypes.DATE,
                OpenApiParameter.QUERY,
                required=True,
            ),
        ],
        responses={
            200: OpenApiTypes.OBJECT,
            400: OpenApiTypes.OBJECT,
            404: OpenApiTypes.OBJECT,
        },
    )
    def get(self, request):
        medico_id = request.query_params.get("medico")
        fecha_texto = request.query_params.get("fecha")

        if not medico_id or not fecha_texto:
            return Response(
                {
                    "detail": (
                        "Los parámetros medico y fecha son obligatorios."
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            medico_id = int(medico_id)
            fecha = datetime.strptime(
                fecha_texto,
                "%Y-%m-%d",
            ).date()
        except ValueError:
            return Response(
                {
                    "detail": (
                        "medico debe ser numérico y fecha debe usar "
                        "el formato YYYY-MM-DD."
                    ),
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not Medico.objects.filter(
            pk=medico_id,
            estado="ACTIVO",
        ).exists():
            return Response(
                {
                    "detail": "El médico no existe o está inactivo.",
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        franjas = obtener_franjas_disponibles(
            medico_id=medico_id,
            fecha=fecha,
        )

        serializer = FranjaDisponibleSerializer(
            franjas,
            many=True,
        )

        return Response(
            {
                "medico": medico_id,
                "fecha": fecha.isoformat(),
                "cantidad": len(franjas),
                "franjas": serializer.data,
            },
        )


class FechasDisponiblesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "medico",
                OpenApiTypes.INT,
                OpenApiParameter.QUERY,
                required=True,
            ),
            OpenApiParameter(
                "mes",
                OpenApiTypes.STR,
                OpenApiParameter.QUERY,
                description="Mes en formato YYYY-MM.",
                required=True,
            ),
        ],
        responses={
            200: OpenApiTypes.OBJECT,
            400: OpenApiTypes.OBJECT,
            404: OpenApiTypes.OBJECT,
        },
    )
    def get(self, request):
        medico_id = request.query_params.get("medico")
        mes_texto = request.query_params.get("mes")

        if not medico_id or not mes_texto:
            return Response(
                {"detail": "Los parámetros medico y mes son obligatorios."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            medico_id = int(medico_id)
            mes = datetime.strptime(mes_texto, "%Y-%m").date()
        except ValueError:
            return Response(
                {"detail": "medico debe ser numérico y mes debe usar YYYY-MM."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not Medico.objects.filter(
            pk=medico_id,
            estado="ACTIVO",
        ).exists():
            return Response(
                {"detail": "El médico no existe o está inactivo."},
                status=status.HTTP_404_NOT_FOUND,
            )

        fechas = obtener_fechas_disponibles(medico_id, mes)
        return Response(
            {
                "medico": medico_id,
                "mes": mes.strftime("%Y-%m"),
                "fechas": fechas,
            },
        )