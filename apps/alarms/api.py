"""API de solo lectura para que otros sistemas consulten las alarmas abiertas.

Se autentica con `Authorization: Token <ALARMS_API_TOKEN>`; sin token
configurado el endpoint queda cerrado (403) en vez de abierto.
"""

import hmac

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_GET

from .models import Alarm, Severity

# El breach de SLA es una alarma interna sobre otra alarma: no es del proyecto.
EXCLUDED_RULES = ("alarm_sla_breach",)


def _authorized(request) -> bool:
    token = settings.ALARMS_API_TOKEN
    header = request.headers.get("Authorization", "")
    return bool(token) and hmac.compare_digest(header, f"Token {token}")


def _detail(alarm: Alarm) -> str:
    """Texto corto de la evidencia: su `detail` si lo trae, o sus pares clave: valor."""
    evidence = alarm.last_evidence or alarm.evidence or {}
    if evidence.get("detail"):
        return str(evidence["detail"])[:300]
    pairs = []
    for key, value in evidence.items():
        if isinstance(value, list):
            value = ", ".join(map(str, value))
        if value is None or isinstance(value, dict):
            continue
        pairs.append(f"{key}: {value}")
    return " · ".join(pairs)[:300]


def serialize(alarm: Alarm) -> dict:
    return {
        "id": alarm.id,
        "project_external_id": alarm.project.external_id,
        "project_name": alarm.project.name,
        "rule_code": alarm.rule.code,
        "rule_name": alarm.rule.name,
        "category": alarm.rule.category,
        "severity": alarm.severity,
        "severity_rank": Severity.rank(alarm.severity),
        "status": alarm.status,
        "component_type": alarm.component_type,
        "component": alarm.inverter.dev_name if alarm.inverter else alarm.component_id,
        "triggered_at": alarm.triggered_at.isoformat(),
        "last_seen_at": alarm.last_seen_at.isoformat(),
        "acknowledged_by": alarm.acknowledged_by,
        "detail": _detail(alarm),
    }


@require_GET
def open_alarms(request):
    if not _authorized(request):
        return JsonResponse({"detail": "no autorizado"}, status=403)
    alarms = (
        Alarm.objects.exclude(status=Alarm.Status.RESOLVED)
        .exclude(rule__code__in=EXCLUDED_RULES)
        .filter(project__is_minifarm=True)
        .select_related("rule", "project", "inverter")
        .order_by("project__name", "triggered_at")
    )
    return JsonResponse({"alarms": [serialize(a) for a in alarms]})
