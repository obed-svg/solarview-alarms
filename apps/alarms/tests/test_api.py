import pytest
from django.utils import timezone

from apps.alarms.models import Alarm, AlarmRule
from apps.plants.models import Project

TOKEN = "secreto-de-prueba"
AUTH = {"HTTP_AUTHORIZATION": f"Token {TOKEN}"}


@pytest.fixture
def token(settings):
    settings.ALARMS_API_TOKEN = TOKEN


def _alarm(project, code="recloser_comm_lost", status=Alarm.Status.ACTIVE, evidence=None):
    rule = AlarmRule.objects.get(code=code)
    now = timezone.now()
    return Alarm.objects.create(
        rule=rule,
        project=project,
        component_type=rule.component_type,
        severity=rule.default_severity,
        status=status,
        dedup_key=f"{code}:{project.id}:{status}",
        triggered_at=now,
        last_seen_at=now,
        evidence=evidence or {},
    )


def _project(external_id, minifarm=True):
    return Project.objects.create(
        external_id=external_id,
        name=f"Planta {external_id}",
        is_minifarm=minifarm,
        synced_at=timezone.now(),
    )


@pytest.mark.django_db
def test_sin_token_configurado_queda_cerrado(client, settings):
    settings.ALARMS_API_TOKEN = ""
    assert client.get("/api/alarms/open/", HTTP_AUTHORIZATION="Token ").status_code == 403


@pytest.mark.django_db
def test_token_equivocado_es_403(client, token):
    response = client.get("/api/alarms/open/", HTTP_AUTHORIZATION="Token otro")
    assert response.status_code == 403


@pytest.mark.django_db
def test_lista_solo_abiertas_de_minigranjas(client, token):
    granja = _project(11)
    _alarm(granja, evidence={"detail": "reconectador sin timestamp"})
    _alarm(
        granja,
        code="pr_inputs_missing",
        status=Alarm.Status.ACKNOWLEDGED,
        evidence={"period": "2026-12-16", "missing_inputs": ["solarview_pr"]},
    )
    _alarm(granja, code="meter_comm_lost", status=Alarm.Status.RESOLVED)
    _alarm(granja, code="alarm_sla_breach")
    _alarm(_project(99, minifarm=False))

    alarms = client.get("/api/alarms/open/", **AUTH).json()["alarms"]

    assert {a["rule_code"] for a in alarms} == {"recloser_comm_lost", "pr_inputs_missing"}
    assert {a["project_external_id"] for a in alarms} == {11}
    detalles = {a["rule_code"]: a["detail"] for a in alarms}
    assert detalles["recloser_comm_lost"] == "reconectador sin timestamp"
    assert detalles["pr_inputs_missing"] == "period: 2026-12-16 · missing_inputs: solarview_pr"
