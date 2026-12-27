"""Versioned contracts shared by intake, design, rendering, and review."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


type Identifier = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]*$")]


class ContractModel(BaseModel):
    """Strict base for persisted and agent-produced contracts."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class AttachmentRole(StrEnum):
    EVIDENCE = "evidence"
    VISUAL_REFERENCE = "visual-reference"
    PUBLICATION_REQUIREMENTS = "publication-requirements"


class SourceKind(StrEnum):
    PROMPT = "prompt"
    PASSAGE = "passage"
    MARKDOWN = "markdown"
    HTML = "html"
    CSV = "csv"
    IMAGE = "image"
    DOCUMENT_EXCERPT = "document-excerpt"


class SourceAsset(ContractModel):
    id: Identifier
    kind: SourceKind
    role: AttachmentRole
    path: str = Field(min_length=1)
    archive_member: str | None = None
    label: str | None = None
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    media_type: str | None = None


class LineRangeLocator(ContractModel):
    kind: Literal["line-range"] = "line-range"
    source_id: Identifier
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    excerpt: str | None = None

    @model_validator(mode="after")
    def validate_range(self) -> LineRangeLocator:
        if self.end_line < self.start_line:
            raise ValueError("end_line must be greater than or equal to start_line")
        return self


class CsvRangeLocator(ContractModel):
    kind: Literal["csv-range"] = "csv-range"
    source_id: Identifier
    start_row: int = Field(ge=1)
    end_row: int = Field(ge=1)
    columns: list[str] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_range(self) -> CsvRangeLocator:
        if self.end_row < self.start_row:
            raise ValueError("end_row must be greater than or equal to start_row")
        return self


class ImageRegionLocator(ContractModel):
    kind: Literal["image-region"] = "image-region"
    source_id: Identifier
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)
    description: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_bounds(self) -> ImageRegionLocator:
        if self.x + self.width > 1 or self.y + self.height > 1:
            raise ValueError("image region must fit inside normalized source bounds")
        return self


type SourceLocator = Annotated[
    LineRangeLocator | CsvRangeLocator | ImageRegionLocator,
    Field(discriminator="kind"),
]


class EvidenceKind(StrEnum):
    FACT = "fact"
    RELATIONSHIP = "relationship"
    COMPUTATION = "computation"
    AUTHOR_ASSERTION = "author-assertion"
    ILLUSTRATIVE = "illustrative"


class EvidenceStatus(StrEnum):
    LOCATED = "located"
    AUTHOR_CONFIRMED = "author-confirmed"
    NEEDS_SUPPORT = "needs-support"
    QUALIFIED = "qualified"


class EvidenceRecord(ContractModel):
    id: Identifier
    kind: EvidenceKind
    statement: str = Field(min_length=1)
    status: EvidenceStatus
    locator: SourceLocator | None = None
    calculation: str | None = None
    attribution: str | None = None
    qualifier: str | None = None

    @model_validator(mode="after")
    def require_basis(self) -> EvidenceRecord:
        if self.status == EvidenceStatus.LOCATED and self.locator is None:
            raise ValueError("located evidence requires a source locator")
        if self.status == EvidenceStatus.AUTHOR_CONFIRMED and not self.attribution:
            raise ValueError("author-confirmed evidence requires attribution")
        if self.status == EvidenceStatus.QUALIFIED and not self.qualifier:
            raise ValueError("qualified evidence requires a visible qualifier")
        return self


class Placement(StrEnum):
    WEB_ARTICLE_INLINE = "web-article-inline"
    NEWSLETTER_BODY = "newsletter-body"


class OutputFormat(StrEnum):
    PNG = "png"
    SVG = "svg"


class IntakeRequest(ContractModel):
    schema_version: Literal["tarsim.intake.v1"] = "tarsim.intake.v1"
    figure_id: Identifier
    prompt: str = Field(min_length=1)
    publication_target: str = "web-articles-and-newsletters"
    placement: Placement | None = None
    attachments: list[SourceAsset] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_sources(self) -> IntakeRequest:
        ids = [source.id for source in self.attachments]
        if len(ids) != len(set(ids)):
            raise ValueError("attachment IDs must be unique")
        return self


class DecisionOrigin(StrEnum):
    AUTHOR_INSTRUCTION = "author-instruction"
    DESIGNATED_REFERENCE = "designated-reference"
    FIGURE_CONTENT = "figure-content"
    PRESET_DEFAULT = "preset-default"
    AGENT_PROPOSAL = "agent-proposal"
    DIRECT_EDIT = "direct-edit"


class FieldDecision(ContractModel):
    field_path: str = Field(min_length=1)
    value: Any
    origin: DecisionOrigin
    reason: str = Field(min_length=1)
    source_id: Identifier | None = None
    locator: SourceLocator | None = None
    pinned: bool = False


class PresentationSettings(ContractModel):
    orientation: Literal["horizontal", "vertical", "adaptive"] = "adaptive"
    review_width_css_px: int = Field(default=360, ge=240)
    export_width_px: int = Field(default=1200, ge=320)
    output_formats: list[OutputFormat] = Field(min_length=1)
    label_style: Literal["direct", "legend", "mixed"] = "direct"


class WorkingBrief(ContractModel):
    schema_version: Literal["tarsim.working-brief.v1"] = "tarsim.working-brief.v1"
    figure_id: Identifier
    revision: int = Field(ge=1)
    status: Literal["proposed", "confirmed"]
    purpose: str = Field(min_length=1)
    audience: str = Field(min_length=1)
    placement: Placement
    source_ids: list[Identifier] = Field(default_factory=list)
    presentation: PresentationSettings
    placement_spacing: dict[Placement, Literal["compact", "comfortable", "spacious"]] = Field(default_factory=dict)
    placement_first_route: dict[Placement, Identifier] = Field(default_factory=dict)
    placement_detail_own_line: dict[Placement, list[Identifier]] = Field(default_factory=dict)
    decisions: list[FieldDecision] = Field(default_factory=list)
    confirmed_by: str | None = None
    confirmed_at: datetime | None = None

    @model_validator(mode="after")
    def validate_confirmation(self) -> WorkingBrief:
        if self.status == "confirmed" and (not self.confirmed_by or not self.confirmed_at):
            raise ValueError("confirmed briefs require confirmed_by and confirmed_at")
        return self


class ElementType(StrEnum):
    SHAPE = "shape"
    TEXT = "text"
    CONNECTOR = "connector"
    GROUP = "group"
    SCALE = "scale"
    DATA_MARK = "data-mark"
    ANNOTATION = "annotation"


class ElementStyle(ContractModel):
    fill: str | None = None
    stroke: str | None = None
    text_color: str | None = None
    font_family: str | None = None
    font_size_css_px: float | None = Field(default=None, gt=0)
    stroke_width: float | None = Field(default=None, ge=0)
    dashed_outline: bool = False
    inline_detail: bool = False


class LayoutConstraint(ContractModel):
    kind: Literal["align", "contain", "order", "pin", "same-size", "spacing"]
    targets: list[Identifier] = Field(min_length=1)
    axis: Literal["x", "y", "both"] | None = None
    value: float | str | None = None
    strength: Literal["required", "strong", "preferred"] = "strong"


class FigureElement(ContractModel):
    id: Identifier
    type: ElementType
    semantic_role: str = Field(min_length=1)
    label: str | None = None
    text: str | None = None
    latex: Annotated[str, Field(min_length=1, max_length=1000, pattern=r"\S")] | None = None
    parent_id: Identifier | None = None
    evidence_ids: list[Identifier] = Field(default_factory=list)
    data: dict[str, Any] = Field(default_factory=dict)
    style: ElementStyle = Field(default_factory=ElementStyle)


class FigureRelationship(ContractModel):
    id: Identifier
    source_id: Identifier
    target_id: Identifier
    kind: str = Field(min_length=1)
    direction: Literal["forward", "reverse", "bidirectional", "none"]
    label: str | None = None
    evidence_ids: list[Identifier] = Field(default_factory=list)


class TableColumn(ContractModel):
    label: str = Field(min_length=1, max_length=48, pattern=r"\S")
    emphasis: bool = False


class FigureTable(ContractModel):
    after_element_id: Identifier | None = None
    columns: list[TableColumn] = Field(min_length=2, max_length=8)
    rows: list[list[Identifier]] = Field(min_length=1, max_length=40)


class FigureProposal(ContractModel):
    """Content proposed by the Designer, before the application binds it to intake."""

    title: str = Field(min_length=1)
    caption: str = Field(min_length=1)
    alt_text: str = Field(min_length=1)
    layout: Literal["vertical", "three-column-branch"] = "vertical"
    table: FigureTable | None = None
    evidence: list[EvidenceRecord] = Field(default_factory=list)
    elements: list[FigureElement] = Field(min_length=1)
    relationships: list[FigureRelationship] = Field(default_factory=list)
    constraints: list[LayoutConstraint] = Field(default_factory=list)


class FigurePlan(FigureProposal):
    schema_version: Literal["tarsim.figure-plan.v1"] = "tarsim.figure-plan.v1"
    figure_id: Identifier
    revision: int = Field(ge=1)
    brief_revision: int = Field(ge=1)
    sources: list[SourceAsset] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_graph(self) -> FigurePlan:
        def unique_ids(items: list[Any], label: str) -> set[str]:
            ids = [item.id for item in items]
            if len(ids) != len(set(ids)):
                raise ValueError(f"{label} IDs must be unique")
            return set(ids)

        source_ids = unique_ids(self.sources, "source")
        evidence_ids = unique_ids(self.evidence, "evidence")
        element_ids = unique_ids(self.elements, "element")
        unique_ids(self.relationships, "relationship")

        if self.table:
            table = self.table
            if self.layout != "vertical":
                raise ValueError("tables require the vertical layout")
            labels = [column.label.strip().casefold() for column in table.columns]
            if len(set(labels)) != len(labels):
                raise ValueError("table column labels must be distinct")
            if any(len(row) != len(table.columns) for row in table.rows):
                raise ValueError("each table row must supply one cell per column")
            cells = [cell for row in table.rows for cell in row]
            cell_ids = set(cells)
            if len(cells) != len(cell_ids) or cell_ids - element_ids:
                raise ValueError("table cells must reference distinct existing elements")
            if table.after_element_id and (
                table.after_element_id not in element_ids or table.after_element_id in cell_ids
            ):
                raise ValueError("a table must follow a non-cell element in the same figure")
            for element in self.elements:
                if element.id in cell_ids and sum(bool(value and value.strip()) for value in (
                    element.label, element.text, element.latex,
                )) != 1:
                    raise ValueError("a table cell needs exactly one label, text, or LaTeX value")
            if any({relationship.source_id, relationship.target_id} & cell_ids for relationship in self.relationships):
                raise ValueError("table cells cannot be connector endpoints")

        for record in self.evidence:
            if record.locator and record.locator.source_id not in source_ids:
                raise ValueError(
                    f"evidence {record.id!r} references unknown source {record.locator.source_id!r}"
                )
        for element in self.elements:
            if element.parent_id and element.parent_id not in element_ids:
                raise ValueError(
                    f"element {element.id!r} references unknown parent {element.parent_id!r}"
                )
            missing = set(element.evidence_ids) - evidence_ids
            if missing:
                raise ValueError(f"element {element.id!r} references unknown evidence {sorted(missing)}")
        for relationship in self.relationships:
            if relationship.source_id not in element_ids or relationship.target_id not in element_ids:
                raise ValueError(
                    f"relationship {relationship.id!r} has an unknown endpoint"
                )
            missing = set(relationship.evidence_ids) - evidence_ids
            if missing:
                raise ValueError(
                    f"relationship {relationship.id!r} references unknown evidence {sorted(missing)}"
                )
        for constraint in self.constraints:
            missing = set(constraint.targets) - element_ids
            if missing:
                raise ValueError(f"constraint references unknown elements {sorted(missing)}")
        return self


class EditOperation(ContractModel):
    op: Literal["add", "replace", "remove"]
    path: str = Field(pattern=r"^/")
    value: Any | None = None

    @model_validator(mode="after")
    def validate_value(self) -> EditOperation:
        if self.op in {"add", "replace"} and self.value is None:
            raise ValueError(f"{self.op} operations require a value")
        if self.op == "remove" and self.value is not None:
            raise ValueError("remove operations cannot include a value")
        return self


class ProposedEdit(ContractModel):
    schema_version: Literal["tarsim.proposed-edit.v1"] = "tarsim.proposed-edit.v1"
    figure_id: Identifier
    base_revision: int = Field(ge=1)
    change_kind: Literal["content", "presentation"]
    reason: str = Field(min_length=1)
    operations: list[EditOperation] = Field(min_length=1)


class Bounds(ContractModel):
    x: float
    y: float
    width: float = Field(gt=0)
    height: float = Field(gt=0)


class TextRun(ContractModel):
    text: str
    x: float
    y: float
    font_family: str
    font_size: float = Field(gt=0)
    bold: bool | None = None


class MathPath(ContractModel):
    d: str = Field(min_length=1, pattern=r"^[MmLlHhVvCcSsQqTtAaZzEe0-9+.,\s-]+$")
    transform: str = Field(default="", pattern=r"^(?:(?:translate|scale|matrix|rotate|skewX|skewY)\([0-9eE+.,\s-]+\)\s*)*$")


class MathRun(ContractModel):
    bounds: Bounds
    view_box: tuple[float, float, float, float]
    paths: list[MathPath] = Field(min_length=1)
    accessible_label: str


class SceneObject(ContractModel):
    id: Identifier
    element_id: Identifier
    type: ElementType
    bounds: Bounds
    text_runs: list[TextRun] = Field(default_factory=list)
    math_run: MathRun | None = None
    style: ElementStyle = Field(default_factory=ElementStyle)
    corner_radius: float = Field(default=12, ge=0)


class ResolvedTable(ContractModel):
    bounds: Bounds
    headers: list[TextRun]
    row_rules: list[float] = Field(min_length=1)


class Point(ContractModel):
    x: float
    y: float


class SceneConnection(ContractModel):
    id: Identifier
    relationship_id: Identifier
    points: list[Point] = Field(min_length=2)


class ResolvedScene(ContractModel):
    schema_version: Literal["tarsim.resolved-scene.v1"] = "tarsim.resolved-scene.v1"
    figure_id: Identifier
    plan_revision: int = Field(ge=1)
    placement: Placement
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    background: str = "#ffffff"
    heading: list[TextRun] = Field(default_factory=list)
    table: ResolvedTable | None = None
    objects: list[SceneObject]
    connections: list[SceneConnection] = Field(default_factory=list)
    renderer_id: str = Field(min_length=1)
    font_fingerprints: dict[str, str] = Field(default_factory=dict)


class TextCapabilities(ContractModel):
    font_families: list[str] = Field(min_length=1)
    exact_line_breaks: bool
    math_text: bool


class AdapterCapabilityProfile(ContractModel):
    schema_version: Literal["tarsim.adapter-capabilities.v1"] = (
        "tarsim.adapter-capabilities.v1"
    )
    adapter_id: Identifier
    display_name: str = Field(min_length=1)
    output_formats: list[OutputFormat] = Field(min_length=1)
    primitives: list[ElementType] = Field(min_length=1)
    text: TextCapabilities
    asset_media_types: list[str] = Field(default_factory=list)
    supported_effects: list[str] = Field(default_factory=list)
    unsupported_effects: list[str] = Field(default_factory=list)
    table_layout: bool = False
    vector_output: bool
    raster_output: bool


class ConceptStatus(StrEnum):
    GENERATED = "generated"
    SKIPPED = "skipped"
    FAILED = "failed"


class ConceptArtifact(ContractModel):
    schema_version: Literal["tarsim.concept.v1"] = "tarsim.concept.v1"
    brief_revision: int = Field(ge=1)
    placement: Placement
    status: ConceptStatus
    prompt: str
    adapter_profile: AdapterCapabilityProfile
    asset_path: str | None = None
    provider: str
    model: str | None = None
    revised_prompt: str | None = None
    error: str | None = None


class FindingSeverity(StrEnum):
    BLOCKS_ALL_EXPORT = "blocks-all-export"
    BLOCKS_FINAL_EXPORT = "blocks-final-export"
    ADVISORY = "advisory"


class FindingStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"
    ACKNOWLEDGED = "acknowledged"


class ReviewFinding(ContractModel):
    id: Identifier
    rule_id: Identifier
    severity: FindingSeverity
    status: FindingStatus = FindingStatus.OPEN
    message: str = Field(min_length=1)
    element_ids: list[Identifier] = Field(default_factory=list)
    evidence_ids: list[Identifier] = Field(default_factory=list)
    acknowledged_reason: str | None = None

    @model_validator(mode="after")
    def validate_acknowledgement(self) -> ReviewFinding:
        if self.status == FindingStatus.ACKNOWLEDGED and not self.acknowledged_reason:
            raise ValueError("acknowledged findings require a reason")
        return self


class RenderVariant(ContractModel):
    schema_version: Literal["tarsim.render-variant.v1"] = "tarsim.render-variant.v1"
    placement: Placement
    plan_revision: int = Field(ge=1)
    scene: ResolvedScene
    preview_svg_path: str
    preview_png_path: str
    preview_png_sha256: str | None = None
    preview_svg_sha256: str | None = None
    renderer_id: str
    renderer_version: str
    font_fingerprints: dict[str, str] = Field(default_factory=dict)
    scene_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    findings: list[ReviewFinding] = Field(default_factory=list)


class ApprovalSnapshot(ContractModel):
    schema_version: Literal["tarsim.approval.v1"] = "tarsim.approval.v1"
    placement: Placement
    plan_revision: int = Field(ge=1)
    scene_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    renderer_id: str
    renderer_version: str
    font_fingerprints: dict[str, str] = Field(default_factory=dict)
    preview_png_sha256: str | None = None
    preview_svg_sha256: str | None = None
    approved_by: str = Field(min_length=1)
    approved_at: datetime


class ExportArtifact(ContractModel):
    schema_version: Literal["tarsim.export.v1"] = "tarsim.export.v1"
    placement: Placement
    plan_revision: int = Field(ge=1)
    format: OutputFormat
    status: Literal["draft", "approved"]
    path: str
    caption_path: str
    alt_text_path: str
    scene_hash: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class RepairAttempt(ContractModel):
    request_id: Identifier
    attempt: int = Field(ge=1, le=2)
    finding_ids: list[Identifier]
    proposed_edit: ProposedEdit | None = None
    outcome: Literal["resolved", "persisted", "needs-author"]


class ProjectStatus(StrEnum):
    INTAKE_PROPOSED = "intake-proposed"
    INTAKE_CONFIRMED = "intake-confirmed"
    DESIGNING = "designing"
    AUTHOR_REVIEW = "author-review"
    APPROVED = "approved"
    EXPORTED = "exported"


class TarsimProject(ContractModel):
    schema_version: Literal["tarsim.project.v2"] = "tarsim.project.v2"
    project_id: Identifier
    group_id: Identifier | None = None
    title: str = Field(min_length=1)
    created_at: datetime
    updated_at: datetime
    status: ProjectStatus
    thread_id: str
    intake: IntakeRequest
    briefs: list[WorkingBrief] = Field(min_length=1)
    current_brief_revision: int = Field(ge=1)
    concept: ConceptArtifact | None = None
    plans: list[FigurePlan] = Field(default_factory=list)
    current_plan_revision: int | None = None
    variants: dict[Placement, RenderVariant] = Field(default_factory=dict)
    approvals: dict[Placement, ApprovalSnapshot] = Field(default_factory=dict)
    exports: list[ExportArtifact] = Field(default_factory=list)
    repair_attempts: list[RepairAttempt] = Field(default_factory=list)
    pending_decision: str | None = None

    @property
    def current_brief(self) -> WorkingBrief:
        return next(
            brief for brief in self.briefs if brief.revision == self.current_brief_revision
        )

    @property
    def current_plan(self) -> FigurePlan | None:
        if self.current_plan_revision is None:
            return None
        return next(
            plan for plan in self.plans if plan.revision == self.current_plan_revision
        )

    @model_validator(mode="after")
    def validate_revisions(self) -> TarsimProject:
        brief_revisions = [brief.revision for brief in self.briefs]
        if len(brief_revisions) != len(set(brief_revisions)):
            raise ValueError("working brief revisions must be unique")
        if self.current_brief_revision not in brief_revisions:
            raise ValueError("current_brief_revision does not exist")
        plan_revisions = [plan.revision for plan in self.plans]
        if len(plan_revisions) != len(set(plan_revisions)):
            raise ValueError("figure plan revisions must be unique")
        if self.current_plan_revision is not None and self.current_plan_revision not in plan_revisions:
            raise ValueError("current_plan_revision does not exist")
        return self
