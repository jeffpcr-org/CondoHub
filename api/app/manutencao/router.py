import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, or_, select

from app.body import Payload, form_or_json, openapi_body
from app.context import CtxDep
from app.enums import (
    OPEN_INCIDENT_STATUSES,
    IncidentOrigin,
    IncidentPriority,
    IncidentStatus,
    PreventiveTrigger,
    ProviderKind,
)
from app.manutencao import service
from app.manutencao.models import (
    Incident,
    MaintenanceLocation,
    MaintenanceType,
    PreventiveMaintenance,
    ServiceProvider,
    ServiceProviderSpecialty,
)
from app.manutencao.schemas import (
    ApproveIn,
    AssignIn,
    AttachmentCreate,
    AttachmentOut,
    CalendarOut,
    FinishIn,
    HistoryGroup,
    HistoryOut,
    IncidentCreate,
    IncidentDetail,
    IncidentOut,
    IncidentSummary,
    JobResult,
    LocationCreate,
    LocationOut,
    NamedItemCreate,
    NamedItemOut,
    NamedItemUpdate,
    PreventiveCreate,
    PreventiveOut,
    PreventiveUpdate,
    ProviderCreate,
    ProviderDetail,
    ProviderOut,
    ProviderUpdate,
    RateIn,
    RejectIncidentIn,
    ScheduledIncidentCreate,
    StartIn,
)

router = APIRouter(prefix="/condominiums/{condominium_id}")
CATALOG = "Manutenção · cadastros"
INCIDENTS = "Manutenção · ocorrências"
HISTORY = "Manutenção · histórico"
PROVIDERS = "Manutenção · prestadores"
PREVENTIVE = "Manutenção · preventivas"
INCIDENT_SORT = {
    "created_at": Incident.created_at,
    "due_at": Incident.due_at,
    "priority": Incident.priority,
    "scheduled_start_at": Incident.scheduled_start_at,
    "updated_at": Incident.updated_at,
    "code": Incident.code,
}
PHOTO_ERRORS = (
    "Fotos: `invalid_file_type` (415: só JPG, PNG ou WebP, e o conteúdo precisa corresponder à extensão), "
    "`file_too_large` (413, padrão 10 MB por foto), `empty_file` (422), `too_many_files` (422, máximo 5)."
)
incident_payload = form_or_json(IncidentCreate, files={"photos": service.MAX_PHOTOS}, list_fields=("photo_urls",))
attachment_payload = form_or_json(AttachmentCreate, files={"file": 1})
MONTH = Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", examples=["2026-11"])]


# ---------------------------------------------------------------- tipos e locais


@router.get("/maintenance-types", response_model=list[NamedItemOut], tags=[CATALOG], summary="Tipos de manutenção")
def list_types(ctx: CtxDep, active: bool | None = None):
    query = select(MaintenanceType).where(MaintenanceType.condominium_id == ctx.condominium_id).order_by(MaintenanceType.name)
    if active is not None:
        query = query.where(MaintenanceType.is_active == active)
    return ctx.db.scalars(query).all()


@router.post("/maintenance-types", response_model=NamedItemOut, status_code=201, tags=[CATALOG], summary="Cadastrar tipo")
def create_type(ctx: CtxDep, data: NamedItemCreate):
    item = MaintenanceType(condominium_id=ctx.condominium_id, name=data.name)
    ctx.db.add(item)
    ctx.db.flush()
    ctx.db.refresh(item)
    return item


@router.patch("/maintenance-types/{type_id}", response_model=NamedItemOut, tags=[CATALOG], summary="Editar ou desativar tipo")
def update_type(ctx: CtxDep, type_id: uuid.UUID, data: NamedItemUpdate):
    item = service._get(ctx, MaintenanceType, type_id, "Tipo de manutenção")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    ctx.db.flush()
    return item


@router.get("/maintenance-locations", response_model=list[LocationOut], tags=[CATALOG], summary="Locais de manutenção")
def list_locations(ctx: CtxDep, active: bool | None = None):
    query = (
        select(MaintenanceLocation)
        .where(MaintenanceLocation.condominium_id == ctx.condominium_id)
        .order_by(MaintenanceLocation.name)
    )
    if active is not None:
        query = query.where(MaintenanceLocation.is_active == active)
    return ctx.db.scalars(query).all()


@router.post("/maintenance-locations", response_model=LocationOut, status_code=201, tags=[CATALOG], summary="Cadastrar local")
def create_location(ctx: CtxDep, data: LocationCreate):
    item = MaintenanceLocation(condominium_id=ctx.condominium_id, **data.model_dump())
    ctx.db.add(item)
    ctx.db.flush()
    ctx.db.refresh(item)
    return item


@router.patch("/maintenance-locations/{location_id}", response_model=LocationOut, tags=[CATALOG], summary="Editar ou desativar local")
def update_location(ctx: CtxDep, location_id: uuid.UUID, data: NamedItemUpdate):
    item = service._get(ctx, MaintenanceLocation, location_id, "Local")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    ctx.db.flush()
    return item


# ---------------------------------------------------------------- ocorrências


@router.get(
    "/incidents",
    response_model=list[IncidentOut],
    tags=[INCIDENTS],
    summary="Listar ocorrências",
    description=(
        "Painel do síndico e lista do morador. `mine=true` traz só as abertas pelo usuário do X-User-Id; "
        "`open=true` exclui done/rejected.\n\n"
        "**Paginação:** `limit` e `offset`. O total de registros que atendem aos filtros vem no cabeçalho "
        "`X-Total-Count`.\n\n"
        "**Ordenação:** `sort` (`created_at`, `due_at`, `priority`, `scheduled_start_at`, `updated_at`, `code`) e "
        "`order` (`asc`/`desc`). Valores vazios ficam sempre no fim; o desempate é pela abertura mais recente (protocolo maior)."
    ),
    responses={200: {"headers": {"X-Total-Count": {"description": "Total que atende aos filtros", "schema": {"type": "integer"}}}}},
)
def list_incidents(
    ctx: CtxDep,
    response: Response,
    mine: bool = False,
    open_: Annotated[bool | None, Query(alias="open")] = None,
    status: Annotated[list[IncidentStatus] | None, Query()] = None,
    priority: Annotated[list[IncidentPriority] | None, Query()] = None,
    without_priority: Annotated[bool, Query(description="Inclui as sem prioridade (filtro 'Sem prioridade')")] = False,
    origin: Annotated[list[IncidentOrigin] | None, Query()] = None,
    location_id: uuid.UUID | None = None,
    maintenance_type_id: uuid.UUID | None = None,
    provider_id: uuid.UUID | None = None,
    created_from: datetime | None = None,
    created_to: datetime | None = None,
    sort: Literal["created_at", "due_at", "priority", "scheduled_start_at", "updated_at", "code"] = "created_at",
    order: Literal["asc", "desc"] = "desc",
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    query = service.incident_select(ctx)
    if mine:
        query = query.where(Incident.requested_by_user_id == ctx.require_user())
    if open_ is True:
        query = query.where(Incident.status.in_(OPEN_INCIDENT_STATUSES))
    elif open_ is False:
        query = query.where(Incident.status.not_in(OPEN_INCIDENT_STATUSES))
    if status:
        query = query.where(Incident.status.in_(status))
    if priority or without_priority:
        conditions = []
        if priority:
            conditions.append(Incident.priority.in_(priority))
        if without_priority:
            conditions.append(Incident.priority.is_(None))
        query = query.where(or_(*conditions))
    if origin:
        query = query.where(Incident.origin.in_(origin))
    if location_id:
        query = query.where(Incident.location_id == location_id)
    if maintenance_type_id:
        query = query.where(Incident.maintenance_type_id == maintenance_type_id)
    if provider_id:
        query = query.where(Incident.assigned_provider_id == provider_id)
    if created_from:
        query = query.where(Incident.created_at >= created_from)
    if created_to:
        query = query.where(Incident.created_at < created_to)

    total = ctx.db.scalar(select(func.count()).select_from(query.with_only_columns(Incident.id).subquery()))
    response.headers["X-Total-Count"] = str(total)

    column = INCIDENT_SORT[sort]
    key = column.asc() if order == "asc" else column.desc()
    query = query.order_by(key.nulls_last(), Incident.created_at.desc(), Incident.code.desc()).limit(limit).offset(offset)
    return [service.to_out(row) for row in ctx.db.execute(query)]


@router.get("/incidents/summary", response_model=IncidentSummary, tags=[INCIDENTS], summary="Indicadores do painel")
def incidents_summary(ctx: CtxDep):
    return service.summary(ctx)


@router.post(
    "/incidents",
    response_model=IncidentDetail,
    status_code=201,
    tags=[INCIDENTS],
    summary="Abrir solicitação (morador)",
    description=(
        "Nasce como `submitted`. O protocolo (MNT-0001) é gerado pelo banco. "
        "Aceita `application/json` ou `multipart/form-data` com os mesmos campos e até 5 imagens em `photos` "
        "(repita o campo para cada foto); elas voltam em `attachments`. " + PHOTO_ERRORS
    ),
    openapi_extra=openapi_body(IncidentCreate, {"photos": (service.MAX_PHOTOS, "Fotos do problema: JPG, PNG ou WebP")}),
)
def create_incident(ctx: CtxDep, payload: Annotated[Payload[IncidentCreate], Depends(incident_payload)]):
    incident = service.create_resident_incident(ctx, payload.data, payload.files.get("photos", []))
    return service.incident_detail(ctx, incident.id)


@router.post(
    "/incidents/scheduled",
    response_model=IncidentDetail,
    status_code=201,
    tags=[INCIDENTS],
    summary="Agendar manutenção avulsa (síndico)",
    description="Nasce como `approved`, sem passar por análise. Exige X-User-Id de síndico/admin (`manager_required`).",
)
def create_scheduled_incident(ctx: CtxDep, data: ScheduledIncidentCreate):
    return service.incident_detail(ctx, service.create_scheduled_incident(ctx, data).id)


@router.get(
    "/incidents/{incident_id}",
    response_model=IncidentDetail,
    tags=[INCIDENTS],
    summary="Detalhe com linha do tempo",
    description="Inclui `location_context`: última manutenção concluída e as agendadas no mesmo local.",
)
def get_incident(ctx: CtxDep, incident_id: uuid.UUID):
    return service.incident_detail(ctx, incident_id)


@router.post(
    "/incidents/{incident_id}/review",
    response_model=IncidentDetail,
    tags=[INCIDENTS],
    summary="Colocar em análise",
    description="submitted → under_review. Chamar ao abrir a solicitação no painel, antes de aprovar. Exige X-User-Id de síndico/admin (`manager_required`).",
)
def review_incident(ctx: CtxDep, incident_id: uuid.UUID):
    service.review_incident(ctx, service.get_incident(ctx, incident_id))
    return service.incident_detail(ctx, incident_id)


@router.post(
    "/incidents/{incident_id}/approve",
    response_model=IncidentDetail,
    tags=[INCIDENTS],
    summary="Aprovar e atribuir",
    description=(
        "under_review → approved. O prazo (due_at) é calculado pela prioridade. "
        "Exige X-User-Id de síndico/admin (`manager_required`), gravado como `reviewed_by`."
    ),
)
def approve_incident(ctx: CtxDep, incident_id: uuid.UUID, data: ApproveIn):
    service.approve_incident(ctx, service.get_incident(ctx, incident_id), data)
    return service.incident_detail(ctx, incident_id)


@router.post(
    "/incidents/{incident_id}/reject",
    response_model=IncidentDetail,
    tags=[INCIDENTS],
    summary="Recusar e notificar morador",
    description=(
        "submitted/under_review → rejected. A justificativa (`note`) é obrigatória e não pode ser vazia. "
        "Com `already_scheduled`, informe `related_incident_id`. "
        "Exige X-User-Id de síndico/admin (`manager_required`), gravado como `reviewed_by`."
    ),
)
def reject_incident(ctx: CtxDep, incident_id: uuid.UUID, data: RejectIncidentIn):
    service.reject_incident(ctx, service.get_incident(ctx, incident_id), data)
    return service.incident_detail(ctx, incident_id)


@router.post(
    "/incidents/{incident_id}/assignment",
    response_model=IncidentDetail,
    tags=[INCIDENTS],
    summary="Atribuir ou trocar responsável",
    description=(
        "Vincula um prestador externo ou funcionário ao protocolo de uma manutenção `approved` ou `in_progress`, "
        "sem mudar o status. A primeira atribuição é feita em `/approve`. A troca entra na linha do tempo e o "
        "morador é notificado. Exige X-User-Id de síndico/admin (`manager_required`). Outros erros: "
        "`not_assignable` (status), `already_assigned`, `rule_violation` (prestador inativo ou sem a especialidade)."
    ),
)
def assign_incident(ctx: CtxDep, incident_id: uuid.UUID, data: AssignIn):
    service.assign_incident(ctx, service.get_incident(ctx, incident_id), data)
    return service.incident_detail(ctx, incident_id)


@router.post("/incidents/{incident_id}/start", response_model=IncidentDetail, tags=[INCIDENTS], summary="Iniciar execução")
def start_incident(ctx: CtxDep, incident_id: uuid.UUID, data: StartIn | None = None):
    service.start_incident(ctx, service.get_incident(ctx, incident_id), data.started_at if data else None)
    return service.incident_detail(ctx, incident_id)


@router.post("/incidents/{incident_id}/finish", response_model=IncidentDetail, tags=[INCIDENTS], summary="Concluir")
def finish_incident(ctx: CtxDep, incident_id: uuid.UUID, data: FinishIn | None = None):
    service.finish_incident(ctx, service.get_incident(ctx, incident_id), data or FinishIn())
    return service.incident_detail(ctx, incident_id)


@router.post("/incidents/{incident_id}/rating", response_model=IncidentDetail, tags=[INCIDENTS], summary="Avaliar serviço (morador)")
def rate_incident(ctx: CtxDep, incident_id: uuid.UUID, data: RateIn):
    service.rate_incident(ctx, service.get_incident(ctx, incident_id), data)
    return service.incident_detail(ctx, incident_id)


@router.post(
    "/incidents/{incident_id}/attachments",
    response_model=AttachmentOut,
    status_code=201,
    tags=[INCIDENTS],
    summary="Anexar foto",
    description="Envie a imagem em `file` (multipart/form-data) ou, em JSON, o endereço já armazenado em `file_url`. "
    + PHOTO_ERRORS,
    openapi_extra=openapi_body(AttachmentCreate, {"file": (1, "Foto: JPG, PNG ou WebP")}),
)
def add_attachment(ctx: CtxDep, incident_id: uuid.UUID, payload: Annotated[Payload[AttachmentCreate], Depends(attachment_payload)]):
    incident = service.get_incident(ctx, incident_id)
    return service.add_attachment(ctx, incident, payload.data.file_url, payload.first("file"))


# ---------------------------------------------------------------- histórico


@router.get(
    "/maintenance-history/groups",
    response_model=list[HistoryGroup],
    tags=[HISTORY],
    summary="Contagem por local ou tipo",
    description="Manutenções concluídas no período (padrão: últimos 12 meses).",
)
def history_groups(ctx: CtxDep, by: Literal["location", "type"] = "location", start: date | None = None, end: date | None = None):
    return service.history_groups(ctx, by, start, end)


@router.get("/maintenance-history", response_model=HistoryOut, tags=[HISTORY], summary="Registros de um local ou tipo")
def history(
    ctx: CtxDep,
    location_id: uuid.UUID | None = None,
    maintenance_type_id: uuid.UUID | None = None,
    start: date | None = None,
    end: date | None = None,
):
    return service.history(ctx, location_id, maintenance_type_id, start, end)


# ---------------------------------------------------------------- prestadores


@router.get("/service-providers", response_model=list[ProviderOut], tags=[PROVIDERS], summary="Listar prestadores e equipe")
def list_providers(
    ctx: CtxDep,
    kind: ProviderKind | None = None,
    active: bool | None = None,
    maintenance_type_id: Annotated[
        uuid.UUID | None, Query(description="Só quem atende este tipo (lista de responsáveis ao aprovar)")
    ] = None,
):
    query = select(ServiceProvider).where(ServiceProvider.condominium_id == ctx.condominium_id).order_by(ServiceProvider.name)
    if kind:
        query = query.where(ServiceProvider.kind == kind)
    if active is not None:
        query = query.where(ServiceProvider.is_active == active)
    if maintenance_type_id:
        query = query.where(
            ServiceProvider.id.in_(
                select(ServiceProviderSpecialty.service_provider_id).where(
                    ServiceProviderSpecialty.maintenance_type_id == maintenance_type_id
                )
            )
        )
    return service.provider_out(ctx, list(ctx.db.scalars(query)))


@router.post("/service-providers", response_model=ProviderDetail, status_code=201, tags=[PROVIDERS], summary="Cadastrar prestador")
def create_provider(ctx: CtxDep, data: ProviderCreate):
    return service.provider_detail(ctx, service.create_provider(ctx, data))


@router.get(
    "/service-providers/{provider_id}",
    response_model=ProviderDetail,
    tags=[PROVIDERS],
    summary="Detalhe com escala",
    description="`schedule.incidents`: ocorrências em aberto; `schedule.preventive_rules`: regras ativas sob sua responsabilidade.",
)
def get_provider(ctx: CtxDep, provider_id: uuid.UUID):
    return service.provider_detail(ctx, service.get_provider(ctx, provider_id))


@router.patch("/service-providers/{provider_id}", response_model=ProviderDetail, tags=[PROVIDERS], summary="Editar ou desativar prestador")
def update_provider(ctx: CtxDep, provider_id: uuid.UUID, data: ProviderUpdate):
    return service.provider_detail(ctx, service.update_provider(ctx, service.get_provider(ctx, provider_id), data))


# ---------------------------------------------------------------- preventivas


@router.get("/preventive-maintenances", response_model=list[PreventiveOut], tags=[PREVENTIVE], summary="Regras preventivas")
def list_preventives(ctx: CtxDep, active: bool | None = None, trigger_type: PreventiveTrigger | None = None):
    query = service.preventive_select(ctx).order_by(PreventiveMaintenance.name)
    if active is not None:
        query = query.where(PreventiveMaintenance.is_active == active)
    if trigger_type:
        query = query.where(PreventiveMaintenance.trigger_type == trigger_type)
    return [service.preventive_out(row) for row in ctx.db.execute(query)]


@router.post("/preventive-maintenances", response_model=PreventiveOut, status_code=201, tags=[PREVENTIVE], summary="Nova regra")
def create_preventive(ctx: CtxDep, data: PreventiveCreate):
    return service.preventive_detail(ctx, service.create_preventive(ctx, data).id)


@router.get("/preventive-maintenances/{rule_id}", response_model=PreventiveOut, tags=[PREVENTIVE], summary="Detalhe da regra")
def get_preventive(ctx: CtxDep, rule_id: uuid.UUID):
    return service.preventive_detail(ctx, rule_id)


@router.patch(
    "/preventive-maintenances/{rule_id}",
    response_model=PreventiveOut,
    tags=[PREVENTIVE],
    summary="Editar, pausar ou reativar regra",
)
def update_preventive(ctx: CtxDep, rule_id: uuid.UUID, data: PreventiveUpdate):
    rule = service._get(ctx, PreventiveMaintenance, rule_id, "Manutenção preventiva")
    service.update_preventive(ctx, rule, data)
    return service.preventive_detail(ctx, rule_id)


@router.get(
    "/maintenance-calendar",
    response_model=CalendarOut,
    tags=[PREVENTIVE],
    summary="Agenda do mês",
    description="Ocorrências agendadas no mês e as próximas execuções previstas das regras recorrentes (`projected`).",
)
def maintenance_calendar(ctx: CtxDep, month: MONTH):
    year, mon = (int(p) for p in month.split("-"))
    return service.calendar_month(ctx, year, mon)


@router.post(
    "/jobs/preventive-maintenance/run",
    response_model=JobResult,
    tags=[PREVENTIVE],
    summary="Gerar ocorrências preventivas (POC)",
    description=(
        "Gera as ocorrências das regras recorrentes vencidas e das reservas encerradas/canceladas. "
        "Em produção roda num agendador. `now` permite simular uma data na POC."
    ),
)
def run_preventive_job(ctx: CtxDep, now: datetime | None = None):
    return service.run_preventive_job(ctx, now)

