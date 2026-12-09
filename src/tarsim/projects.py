"""Local project persistence and author intake."""

from __future__ import annotations

import json
import base64
from io import BytesIO
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4
from PIL import Image
from pydantic import BaseModel, Field
from typing import Literal

from .contracts import (
    AttachmentRole,
    DecisionOrigin,
    FieldDecision,
    IntakeRequest,
    Placement,
    ProjectStatus,
    SourceAsset,
    SourceKind,
    TarsimProject,
    WorkingBrief,
)
from .presets import default_preset


class ProjectNotFoundError(FileNotFoundError):
    pass


class ProjectConflictError(ValueError):
    pass


class IntakeFile(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: Literal["text", "image"]
    content: str = Field(min_length=1, max_length=8_000_000)


class ProjectRequest(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    prompt: str = Field(min_length=1, max_length=12000)
    source_text: str = Field(default="", max_length=100000)
    reference_image: str | None = Field(default=None, max_length=8_000_000)
    placement: Placement = Placement.WEB_ARTICLE_INLINE
    group_id: str | None = None
    files: list[IntakeFile] = Field(default_factory=list, max_length=6)


class ProjectGroup(BaseModel):
    id: str
    title: str


def utc_now() -> datetime:
    return datetime.now(UTC)


class ProjectStore:
    def __init__(self, root: Path, repository_root: Path) -> None:
        self.root = root.resolve()
        self.repository_root = repository_root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def project_dir(self, project_id: str) -> Path:
        candidate = (self.root / project_id).resolve()
        if not candidate.is_relative_to(self.root):
            raise ProjectConflictError("project path escapes the project store")
        return candidate

    def save(self, project: TarsimProject) -> TarsimProject:
        project.updated_at = utc_now()
        directory = self.project_dir(project.project_id)
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / "project.json"
        temporary = directory / ".project.json.tmp"
        temporary.write_text(
            json.dumps(project.model_dump(mode="json"), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(target)
        return project

    def load(self, project_id: str) -> TarsimProject:
        path = self.project_dir(project_id) / "project.json"
        if not path.is_file():
            raise ProjectNotFoundError(project_id)
        return TarsimProject.model_validate_json(path.read_text(encoding="utf-8"))

    def list_projects(self) -> list[TarsimProject]:
        projects: list[TarsimProject] = []
        for path in sorted(self.root.glob("*/project.json")):
            projects.append(TarsimProject.model_validate_json(path.read_text(encoding="utf-8")))
        return projects

    def list_groups(self) -> list[ProjectGroup]:
        return [
            ProjectGroup.model_validate_json(path.read_text(encoding="utf-8"))
            for path in sorted((self.root / ".groups").glob("*.json"))
        ]

    def create_group(self, title: str) -> ProjectGroup:
        if not title.strip():
            raise ProjectConflictError("enter a project name")
        group = ProjectGroup(id=f"group-{uuid4().hex[:12]}", title=title.strip())
        directory = self.root / ".groups"
        directory.mkdir(exist_ok=True)
        (directory / f"{group.id}.json").write_text(group.model_dump_json(), encoding="utf-8")
        return group

    def check_group(self, group_id: str | None) -> None:
        if group_id is not None and all(group.id != group_id for group in self.list_groups()):
            raise ProjectConflictError("project group does not exist")

    def assign_group(self, project_id: str, group_id: str | None) -> TarsimProject:
        self.check_group(group_id)
        project = self.load(project_id)
        project.group_id = group_id
        return self.save(project)

    def asset_path(self, project_id: str, *parts: str) -> Path:
        directory = self.project_dir(project_id) / "assets"
        candidate = directory.joinpath(*parts).resolve()
        if not candidate.is_relative_to(directory.resolve()):
            raise ProjectConflictError("asset path escapes the project")
        candidate.parent.mkdir(parents=True, exist_ok=True)
        return candidate

    def create_project(self, request: ProjectRequest, *, project_id: str | None = None) -> TarsimProject:
        self.check_group(request.group_id)
        project_id = project_id or f"project-{uuid4().hex[:12]}"
        directory = self.project_dir(project_id)
        if (directory / "project.json").exists():
            raise ProjectConflictError(f"project already exists: {project_id}")
        if not request.title.strip() or not request.prompt.strip():
            raise ProjectConflictError("enter a project title and a figure request")

        files = list(request.files)
        if request.source_text.strip():
            files.insert(0, IntakeFile(name="Source passage", kind="text", content=request.source_text))
        if request.reference_image:
            files.append(IntakeFile(name="Visual reference", kind="image", content=request.reference_image))
        sources = self.save_intake_files(project_id, files)
        intake = IntakeRequest(figure_id=f"figure-{uuid4().hex[:12]}", prompt=request.prompt.strip(),
                               placement=request.placement, attachments=sources)
        preset = default_preset(self.repository_root)
        placement = request.placement
        presentation = preset.presentation_for(placement)
        brief = WorkingBrief(
            figure_id=intake.figure_id,
            revision=1,
            status="proposed",
            purpose=intake.prompt,
            audience="Technical readers of a web article or newsletter",
            placement=placement,
            source_ids=[source.id for source in sources],
            presentation=presentation,
            decisions=[
                FieldDecision(
                    field_path="placement",
                    value=placement.value,
                    origin=DecisionOrigin.AUTHOR_INSTRUCTION,
                    reason="Placement selected at intake.",
                ),
                FieldDecision(
                    field_path="presentation.label_style",
                    value="direct",
                    origin=DecisionOrigin.PRESET_DEFAULT,
                    reason="The initial publication preset favors direct labels.",
                ),
            ],
        )
        now = utc_now()
        return self.save(
            TarsimProject(
                project_id=project_id,
                group_id=request.group_id,
                title=request.title.strip(),
                created_at=now,
                updated_at=now,
                status=ProjectStatus.INTAKE_PROPOSED,
                thread_id=f"thread-{uuid4().hex}",
                intake=intake,
                briefs=[brief],
                current_brief_revision=1,
                pending_decision="Confirm the proposed brief and visual direction.",
            )
        )

    def confirm_brief(self, project_id: str, *, author: str) -> TarsimProject:
        project = self.load(project_id)
        brief = project.current_brief
        confirmed = brief.model_copy(
            update={
                "status": "confirmed",
                "confirmed_by": author,
                "confirmed_at": utc_now(),
            }
        )
        project.briefs = [
            confirmed if item.revision == confirmed.revision else item
            for item in project.briefs
        ]
        project.status = ProjectStatus.INTAKE_CONFIRMED
        project.pending_decision = None
        return self.save(project)

    def save_intake_files(
        self, project_id: str, files: list[IntakeFile], *, existing_count: int = 0,
    ) -> list[SourceAsset]:
        if existing_count + len(files) > 6:
            raise ProjectConflictError("attach up to six files or source passages per project")
        decoded = []
        for file in files:
            if file.kind == "text":
                if not file.content.strip() or len(file.content) > 100000:
                    raise ProjectConflictError("text attachments must contain 1–100,000 characters")
                decoded.append(file.content)
                continue
            try:
                with Image.open(BytesIO(base64.b64decode(file.content, validate=True))) as image:
                    if image.format not in {"PNG", "JPEG"} or max(image.size) > 4096:
                        raise ValueError("unsupported image")
                    decoded.append(image.convert("RGB"))
            except (ValueError, OSError, Image.DecompressionBombError) as error:
                raise ProjectConflictError("image attachments must be PNG or JPEG up to 4096 pixels per side") from error
        sources = []
        root = self.project_dir(project_id)
        for index, (file, content) in enumerate(zip(files, decoded, strict=True), existing_count + 1):
            if isinstance(content, str):
                source_id = "source" if index == 1 else f"source-{index}"
                path = self.asset_path(project_id, "intake", f"{source_id}.md")
                path.write_text(content, encoding="utf-8")
                role, kind, media_type = AttachmentRole.EVIDENCE, SourceKind.MARKDOWN, "text/markdown"
            else:
                source_id = f"visual-reference-{index}"
                path = self.asset_path(project_id, "intake", f"{source_id}.png")
                content.save(path)
                role, kind, media_type = AttachmentRole.VISUAL_REFERENCE, SourceKind.IMAGE, "image/png"
            sources.append(SourceAsset(
                id=source_id, kind=kind, role=role, path=path.relative_to(root).as_posix(),
                label=file.name, media_type=media_type,
            ))
        return sources

    def attach_intake_files(self, project_id: str, files: list[IntakeFile]) -> TarsimProject:
        project = self.load(project_id)
        if project.current_brief.status != "proposed":
            raise ProjectConflictError("attach new sources before confirming the brief")
        sources = self.save_intake_files(project_id, files, existing_count=len(project.intake.attachments))
        project.intake.attachments.extend(sources)
        project.current_brief.source_ids.extend(source.id for source in sources)
        return self.save(project)
