"""FastAPI surface for the first Tarsim contract slice."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from openai import APIConnectionError, APIStatusError
from pydantic import BaseModel, ConfigDict, Field

from .concepts import build_concept_prompt
from .contracts import (
    AdapterCapabilityProfile,
    FigurePlan,
    LineRangeLocator,
    OutputFormat,
    Placement,
    ProposedEdit,
    SourceAsset,
    TarsimProject,
    WorkingBrief,
)
from .projects import ProjectConflictError, ProjectGroup, ProjectNotFoundError, ProjectRequest
from .render import font_path
from .service import TarsimService, WorkflowError
from .sources import SourceResolutionError, resolve_line_locator
from .workflow import PrototypeWorkflow, workflow_result
from .workflow.conversation import ProjectConversation, TurnRequest


app = FastAPI(title="Tarsim local API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SERVICE = TarsimService(REPOSITORY_ROOT, REPOSITORY_ROOT / ".tarsim" / "projects")
WORKFLOW = PrototypeWorkflow(SERVICE, REPOSITORY_ROOT / ".tarsim" / "workflow.sqlite")
CONVERSATION = ProjectConversation(WORKFLOW)


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceResolutionRequest(ApiModel):
    sources: list[SourceAsset]
    locator: LineRangeLocator


class ConceptPromptRequest(ApiModel):
    brief: WorkingBrief
    capabilities: AdapterCapabilityProfile
    source_backed_content: list[str]


class ConfirmBriefRequest(ApiModel):
    author: str


class RenameProjectRequest(ApiModel):
    title: str = Field(min_length=1, max_length=160)


class GroupAssignment(ApiModel):
    group_id: str | None


class GenerateConceptRequest(ApiModel):
    provider: str = "deterministic"
    skip: bool = False


class DesignRequest(ApiModel):
    live: bool = False


class AcknowledgeFindingRequest(ApiModel):
    finding_id: str
    reason: str


class ApproveRequest(ApiModel):
    author: str
    expected_preview: str | None = None


class ExportRequest(ApiModel):
    format: OutputFormat
    draft: bool = False


class WorkflowStartRequest(ApiModel):
    author: str
    concept_provider: str = "reference"
    live_designer: bool = False


class WorkflowResumeRequest(ApiModel):
    decision: dict[str, Any]


class PlacementRevisionRequest(ApiModel):
    prompt: str
    base_brief_revision: int


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/v1/fonts/dejavu/{weight}.ttf")
def render_font(weight: str) -> FileResponse:
    if weight not in {"regular", "bold"}:
        raise HTTPException(status_code=404, detail="unknown font")
    return FileResponse(font_path(bold=weight == "bold"), media_type="font/ttf")


@app.post("/api/v1/contracts/figure-plan/validate")
async def validate_figure_plan(plan: FigurePlan) -> dict[str, object]:
    return {"valid": True, "plan": plan.model_dump(mode="json")}


@app.post("/api/v1/sources/resolve")
async def resolve_source(request: SourceResolutionRequest) -> dict[str, str]:
    try:
        excerpt = resolve_line_locator(Path.cwd(), request.sources, request.locator)
    except SourceResolutionError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"excerpt": excerpt}


@app.post("/api/v1/concepts/prompt")
async def concept_prompt(request: ConceptPromptRequest) -> dict[str, str]:
    return {
        "prompt": build_concept_prompt(
            request.brief,
            request.capabilities,
            request.source_backed_content,
        )
    }


def _workflow_http_error(error: Exception) -> HTTPException:
    if isinstance(error, ProjectNotFoundError):
        return HTTPException(status_code=404, detail="project not found")
    if isinstance(error, (ProjectConflictError, WorkflowError, ValueError)):
        return HTTPException(status_code=409, detail=str(error))
    if isinstance(error, APIConnectionError):
        return HTTPException(status_code=502, detail="Could not connect to OpenAI.")
    if isinstance(error, APIStatusError):
        code = error.code if isinstance(error.code, str) and error.code.isidentifier() else "request_failed"
        return HTTPException(status_code=502, detail=f"OpenAI returned {error.status_code} ({code}).")
    return HTTPException(status_code=500, detail=str(error))


@app.get("/api/v1/projects", response_model=list[TarsimProject])
async def list_projects() -> list[TarsimProject]:
    return SERVICE.list_projects()


@app.get("/api/v1/project-groups", response_model=list[ProjectGroup])
def list_project_groups() -> list[ProjectGroup]:
    return SERVICE.store.list_groups()


@app.post("/api/v1/project-groups", response_model=ProjectGroup)
def create_project_group(request: RenameProjectRequest) -> ProjectGroup:
    try:
        return SERVICE.store.create_group(request.title)
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.put("/api/v1/projects/{project_id}/group", response_model=TarsimProject)
def assign_project_group(project_id: str, request: GroupAssignment) -> TarsimProject:
    try:
        return SERVICE.store.assign_group(project_id, request.group_id)
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.post("/api/v1/projects", response_model=TarsimProject)
def create_project(request: ProjectRequest) -> TarsimProject:
    try:
        return SERVICE.create_project(request)
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.get("/api/v1/projects/{project_id}", response_model=TarsimProject)
async def get_project(project_id: str) -> TarsimProject:
    try:
        return SERVICE.load(project_id)
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.patch("/api/v1/projects/{project_id}", response_model=TarsimProject)
def rename_project(project_id: str, request: RenameProjectRequest) -> TarsimProject:
    try:
        return SERVICE.rename_project(project_id, request.title)
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.post("/api/v1/projects/{project_id}/confirm", response_model=TarsimProject)
async def confirm_brief(project_id: str, request: ConfirmBriefRequest) -> TarsimProject:
    try:
        return SERVICE.confirm_brief(project_id, request.author)
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.post("/api/v1/projects/{project_id}/concept", response_model=TarsimProject)
async def generate_concept(project_id: str, request: GenerateConceptRequest) -> TarsimProject:
    try:
        return SERVICE.generate_concept(
            project_id, provider=request.provider, skip=request.skip
        )
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.post("/api/v1/projects/{project_id}/design", response_model=TarsimProject)
async def design(project_id: str, request: DesignRequest) -> TarsimProject:
    try:
        return SERVICE.design(project_id, live=request.live)
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.post("/api/v1/projects/{project_id}/render", response_model=TarsimProject)
def render(project_id: str) -> TarsimProject:
    try:
        return SERVICE.render(project_id)
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.post("/api/v1/projects/{project_id}/render-repair", response_model=TarsimProject)
def render_and_repair(project_id: str) -> TarsimProject:
    try:
        return SERVICE.render_and_repair(project_id)
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.post("/api/v1/projects/{project_id}/edit", response_model=TarsimProject)
async def edit(project_id: str, request: ProposedEdit) -> TarsimProject:
    try:
        return SERVICE.apply_edit(project_id, request)
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.post("/api/v1/projects/{project_id}/revise/{placement}", response_model=TarsimProject)
def revise_placement(project_id: str, placement: Placement, request: PlacementRevisionRequest) -> TarsimProject:
    try:
        return SERVICE.revise_placement(
            project_id, placement, request.prompt, base_brief_revision=request.base_brief_revision,
        )
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.post(
    "/api/v1/projects/{project_id}/findings/{placement}/acknowledge",
    response_model=TarsimProject,
)
async def acknowledge_finding(
    project_id: str,
    placement: Placement,
    request: AcknowledgeFindingRequest,
) -> TarsimProject:
    try:
        return SERVICE.acknowledge_finding(
            project_id, placement, request.finding_id, request.reason
        )
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.post(
    "/api/v1/projects/{project_id}/approve/{placement}",
    response_model=TarsimProject,
)
async def approve(
    project_id: str,
    placement: Placement,
    request: ApproveRequest,
) -> TarsimProject:
    try:
        return SERVICE.approve(project_id, placement, request.author, expected_preview=request.expected_preview)
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.post(
    "/api/v1/projects/{project_id}/export/{placement}",
    response_model=TarsimProject,
)
def export(
    project_id: str,
    placement: Placement,
    request: ExportRequest,
) -> TarsimProject:
    try:
        return SERVICE.export(
            project_id, placement, request.format, draft=request.draft
        )
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.post("/api/v1/projects/{project_id}/workflow/start")
def start_workflow(project_id: str, request: WorkflowStartRequest) -> dict[str, Any]:
    try:
        return workflow_result(
            WORKFLOW.start(
                project_id,
                author=request.author,
                concept_provider=request.concept_provider,
                live_designer=request.live_designer,
            )
        )
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.post("/api/v1/projects/{project_id}/workflow/resume")
def resume_workflow(project_id: str, request: WorkflowResumeRequest) -> dict[str, Any]:
    try:
        return workflow_result(WORKFLOW.resume(project_id, request.decision))
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.get("/api/v1/projects/{project_id}/workflow")
def get_workflow(project_id: str) -> dict[str, Any] | None:
    try:
        return WORKFLOW.status(project_id)
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.get("/api/v1/projects/{project_id}/chat")
def chat_history(project_id: str) -> list[dict]:
    try:
        return CONVERSATION.history(project_id)
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.post("/api/v1/projects/{project_id}/chat")
def chat_turn(project_id: str, request: TurnRequest) -> dict:
    try:
        return CONVERSATION.send(project_id, request)
    except Exception as error:
        raise _workflow_http_error(error) from error


@app.get("/api/v1/projects/{project_id}/assets/{asset_path:path}")
async def project_asset(project_id: str, asset_path: str) -> FileResponse:
    try:
        directory = SERVICE.store.project_dir(project_id).resolve()
        path = (directory / asset_path).resolve()
        if not path.is_relative_to(directory) or not path.is_file():
            raise ProjectNotFoundError(asset_path)
        return FileResponse(path)
    except Exception as error:
        raise _workflow_http_error(error) from error
