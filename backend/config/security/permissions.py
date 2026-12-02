from rest_framework.permissions import SAFE_METHODS, BasePermission


class AuditorReadOnly(BasePermission):
    message = "El rol Auditor solo tiene permisos de lectura."

    def has_permission(self, request, view):
        roles = getattr(request.user, "roles", [])
        return "AUDITOR" not in roles or request.method in SAFE_METHODS


class IsAgendadorOrAdmin(BasePermission):
    message = "No tienes permisos para consultar la agenda."

    def has_permission(self, request, view):
        roles = getattr(request.user, "roles", [])

        return bool({"AGENDADOR", "ADMIN", "AUDITOR"}.intersection(roles))


class IsAgendadorDoctorOrAdmin(BasePermission):
    message = "No tienes permisos para consultar el historial del paciente."

    def has_permission(self, request, view):
        roles = getattr(request.user, "roles", [])
        return bool(
            {"AGENDADOR", "MEDICO", "ADMIN", "AUDITOR"}.intersection(roles)
        )


class IsDoctorRole(BasePermission):
    message = "Solo un médico puede consultar su propia agenda."

    def has_permission(self, request, view):
        return "MEDICO" in getattr(request.user, "roles", [])


class IsDoctorOrScheduler(BasePermission):
    message = "Solo médicos, agendadores y auditores pueden consultar este reporte."

    def has_permission(self, request, view):
        roles = getattr(request.user, "roles", [])
        return bool({"MEDICO", "AGENDADOR", "AUDITOR"}.intersection(roles))


class IsAdminRole(BasePermission):
    message = "Solo un administrador puede realizar esta operación."

    def has_permission(self, request, view):
        roles = getattr(request.user, "roles", [])
        return "ADMIN" in roles    