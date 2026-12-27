export type Placement = "web-article-inline" | "newsletter-body";
export type OutputFormat = "png" | "svg";

export interface FieldDecision {
  field_path: string;
  value: unknown;
  origin: string;
  reason: string;
}

export interface WorkingBrief {
  revision: number;
  status: "proposed" | "confirmed";
  purpose: string;
  audience: string;
  placement: Placement;
  presentation: {
    orientation: string;
    review_width_css_px: number;
    export_width_px: number;
    output_formats: OutputFormat[];
  };
  decisions: FieldDecision[];
  placement_detail_own_line?: Partial<Record<Placement, string[]>>;
}

export interface EvidenceRecord {
  id: string;
  statement: string;
  status: string;
  locator?: {
    kind: string;
    source_id: string;
    start_line?: number;
    end_line?: number;
  };
}

export interface FigureElement {
  id: string;
  type: string;
  semantic_role: string;
  label?: string;
  text?: string;
  latex?: string | null;
  evidence_ids: string[];
}

export interface FigurePlan {
  figure_id: string;
  revision: number;
  title: string;
  caption: string;
  alt_text: string;
  evidence: EvidenceRecord[];
  elements: FigureElement[];
  table?: {
    after_element_id?: string | null;
    columns: Array<{ label: string; emphasis: boolean }>;
    rows: string[][];
  } | null;
}

export interface Bounds {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface SceneObject {
  id: string;
  element_id: string;
  bounds: Bounds;
  corner_radius?: number;
  math_run?: {
    bounds: Bounds;
    view_box: [number, number, number, number];
    paths: Array<{ d: string; transform: string }>;
    accessible_label: string;
  } | null;
  text_runs: Array<{
    text: string;
    x: number;
    y: number;
    font_family: string;
    font_size: number;
    bold?: boolean;
  }>;
  style: {
    fill?: string;
    stroke?: string;
    text_color?: string;
    stroke_width?: number;
    dashed_outline?: boolean;
    inline_detail?: boolean;
  };
}

export interface SceneConnection {
  id: string;
  relationship_id: string;
  points: Array<{ x: number; y: number }>;
}

export interface ReviewFinding {
  id: string;
  severity: "blocks-all-export" | "blocks-final-export" | "advisory";
  status: "open" | "resolved" | "acknowledged";
  message: string;
  element_ids: string[];
}

export interface RenderVariant {
  placement: Placement;
  plan_revision: number;
  preview_svg_path: string;
  preview_png_path: string;
  preview_png_sha256?: string;
  preview_svg_sha256?: string;
  renderer_id: string;
  scene_hash: string;
  scene: {
    width: number;
    height: number;
    background?: string;
    heading?: Array<SceneObject["text_runs"][number]>;
    table?: { bounds: Bounds; headers: SceneObject["text_runs"]; row_rules: number[] } | null;
    objects: SceneObject[];
    connections: SceneConnection[];
  };
  findings: ReviewFinding[];
}

export interface ConceptArtifact {
  status: string;
  asset_path?: string;
  provider: string;
  prompt: string;
}

export interface ExportArtifact {
  placement: Placement;
  format: OutputFormat;
  status: string;
  path: string;
}

export interface TarsimProject {
  project_id: string;
  group_id?: string | null;
  intake?: { attachments: Array<{ id: string; label?: string; role: string }> };
  created_at: string;
  title: string;
  status: string;
  current_brief_revision: number;
  briefs: WorkingBrief[];
  concept?: ConceptArtifact;
  current_plan_revision?: number;
  plans: FigurePlan[];
  variants: Partial<Record<Placement, RenderVariant>>;
  approvals: Partial<Record<Placement, unknown>>;
  exports: ExportArtifact[];
  pending_decision?: string;
}

export interface WorkflowResult {
  phase?: string;
  interrupt?: {
    kind: "confirm-intake" | "review-concept" | "author-review";
    message: string;
  };
}

export interface ChatFigure {
  variant: RenderVariant;
  title: string;
  description: string;
  plan_revision: number;
  brief_revision: number;
  evidence: Record<string, string[]>;
}

export interface ChatMessage {
  id: string;
  role: "author" | "designer";
  text: string;
  figure?: ChatFigure;
  concept_path?: string;
  file_names?: string[];
  exports?: ExportArtifact[];
}

export interface ProjectGroup { id: string; title: string }
export interface IntakeFile { name: string; kind: "text" | "image"; content: string }

export interface ChatResult {
  messages: ChatMessage[];
  project: TarsimProject;
  workflow: WorkflowResult | null;
}
