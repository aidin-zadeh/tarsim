import { createContext, useContext, useEffect, useState, type FormEvent } from "react";
import {
  AssistantRuntimeProvider, ComposerPrimitive, MessagePrimitive, ThreadPrimitive,
  useAuiState, useExternalStoreRuntime,
} from "@assistant-ui/react";
import { api } from "./api";
import { FigureCanvas } from "./FigureCanvas";
import type { ChatFigure, ChatMessage, IntakeFile, Placement, ProjectGroup, TarsimProject, WorkflowResult } from "./types";

const webPlacement: Placement = "web-article-inline";
const newsletterPlacement: Placement = "newsletter-body";
function TarsimMark() {
  return <img className="brand-mark" src="/tarsim-mark.svg" width="32" height="32" alt="" />;
}
const projectDate = new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
const collapsedChatCount = 4;

async function encodeFiles(files: File[]): Promise<IntakeFile[]> {
  if (files.length > 6) throw new Error("Choose up to six attachments.");
  return Promise.all(files.map(async (file) => {
    if (/\.(txt|md|csv)$/i.test(file.name)) {
      if (file.size > 400_000) throw new Error(`${file.name} is too large.`);
      return { name: file.name, kind: "text", content: await file.text() };
    }
    if (!/\.(png|jpe?g)$/i.test(file.name)) throw new Error("Supported files: TXT, Markdown, CSV, PNG, and JPEG.");
    if (file.size > 6_000_000) throw new Error(`${file.name} is too large. Choose an image under 6 MB.`);
    const content = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(",")[1]);
      reader.onerror = () => reject(new Error(`Could not read ${file.name}.`));
      reader.readAsDataURL(file);
    });
    return { name: file.name, kind: "image", content };
  }));
}

const artifactTypes = [
  { id: "text", label: "Plain text", accept: ".txt" },
  { id: "markdown", label: "Markdown", accept: ".md" },
  { id: "csv", label: "CSV table", accept: ".csv" },
  { id: "image", label: "Image", accept: ".png,.jpg,.jpeg" },
] as const;

function ArtifactIcon({ type }: { type: (typeof artifactTypes)[number]["id"] | "all" }) {
  return <svg className={`artifact-icon artifact-${type}`} viewBox="0 0 24 24" width="18" height="18"
    fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {type === "all" ? <path d="m9 13 6-6a2.8 2.8 0 0 1 4 4l-8 8a4.2 4.2 0 0 1-6-6l8-8" /> :
      type === "text" ? <path d="M6 3h8l4 4v14H6zM14 3v5h4M9 12h6m-6 4h6" /> :
      type === "markdown" ? <><rect x="3" y="5" width="18" height="14" rx="3" /><path d="M6 15V9l3 3 3-3v6m4-5v5m-2-2 2 2 2-2" /></> :
      type === "csv" ? <><rect x="4" y="5" width="16" height="14" rx="2" /><path d="M4 10h16M4 14h16M10 10v9m5-9v9" /></> :
      <><rect x="3" y="4" width="18" height="16" rx="3" /><path d="m4 17 5-5 4 4 3-3 4 4" /><circle cx="15.5" cy="8.5" r="1" /></>}
  </svg>;
}

function AttachmentPicker({ files, onChange, disabled }: {
  files: File[]; onChange: (files: File[]) => void; disabled: boolean;
}) {
  return <details className="attachment-picker">
    <summary aria-label="Add attachments" title="Add attachments">+</summary>
    <div className="attachment-popover">
      {[{ id: "all", label: "Add files", accept: ".txt,.md,.csv,.png,.jpg,.jpeg" } as const, ...artifactTypes].map((type) =>
        <label className="attachment-option" key={type.id}>
          <ArtifactIcon type={type.id} /><span>{type.label}</span>
          <input type="file" multiple disabled={disabled} accept={type.accept}
            onChange={(event) => {
              const added = Array.from(event.target.files ?? []);
              if (added.length) {
                onChange([...files, ...added]);
                event.currentTarget.closest("details")?.removeAttribute("open");
              }
              event.target.value = "";
            }} />
        </label>)}
    </div>
  </details>;
}

function AttachmentList({ files, onRemove }: { files: File[]; onRemove: (index: number) => void }) {
  return files.length > 0 && <ul className="attachment-list">
    {files.map((file, index) => {
      const suffix = file.name.split(".").at(-1)?.toLowerCase();
      const type = artifactTypes.find((item) => item.accept.split(",").includes(`.${suffix}`));
      return <li key={`${file.name}-${index}`}>
        <ArtifactIcon type={type?.id ?? "all"} />{file.name}
        <button type="button" aria-label={`Remove ${file.name}`} onClick={() => onRemove(index)}>×</button>
      </li>;
    })}
  </ul>;
}

type SendTurn = (text: string, extras?: Partial<Omit<Parameters<typeof api.chat>[1], "text">>) => Promise<boolean>;
const ChatContext = createContext<{
  project: TarsimProject;
  messages: ChatMessage[];
  onOpenCanvas: (message: ChatMessage) => void;
} | null>(null);

function hasPreview(message: ChatMessage): boolean {
  return Boolean(message.figure || message.concept_path);
}

function FormulaEditor({ latex, busy, onApply }: {
  latex: string; busy: boolean; onApply: (value: string) => void;
}) {
  const [draft, setDraft] = useState(latex);
  return <details className="formula-editor">
    <summary>Edit LaTeX</summary>
    <p>Current formula <code>{latex}</code></p>
    <label>Revised LaTeX <textarea value={draft} maxLength={1000} rows={3}
      onChange={(event) => setDraft(event.target.value)} /></label>
    <button type="button" disabled={busy || !draft.trim() || draft.trim() === latex}
      onClick={() => onApply(draft.trim())}>Confirm formula matches evidence and apply</button>
  </details>;
}

function FigurePanel({ figure, project, pending, busy, onSelect, onCompare, onApprove, onEditFormula }: {
  figure: ChatFigure;
  project: TarsimProject;
  pending: boolean;
  busy: boolean;
  onSelect: (placement: Placement, id: string) => void;
  onCompare: (figure: ChatFigure) => void;
  onApprove: (figure: ChatFigure) => void;
  onEditFormula: (figure: ChatFigure, id: string, latex: string) => void;
}) {
  const [selected, setSelected] = useState<string>();
  const [view, setView] = useState<"png" | "svg" | "inspect">("png");
  const { variant } = figure;
  const current = project.variants[variant.placement]?.preview_png_path === variant.preview_png_path;
  const approved = current && Boolean(project.approvals[variant.placement]);
  const latex = current && selected
    ? project.plans.find((plan) => plan.revision === figure.plan_revision)
      ?.elements.find((element) => element.id === selected)?.latex
    : null;
  const blocked = variant.findings.some((finding) => finding.status === "open" && finding.severity !== "advisory");
  function controls() {
    return <div className="figure-controls mode-controls" aria-label="Figure view">
      <button aria-label="Review PNG" aria-pressed={view === "png"} onClick={() => setView("png")}>PNG</button>
      {variant.placement === webPlacement && <button aria-label="Review SVG" aria-pressed={view === "svg"} onClick={() => setView("svg")}>SVG</button>}
      <button aria-label="Inspect evidence" aria-pressed={view === "inspect"} onClick={() => setView("inspect")}>Evidence</button>
    </div>;
  }
  return <section className="chat-figure" aria-label={`${variant.placement.replaceAll("-", " ")} preview`}>
    <header className="figure-toolbar">
      {controls()}
      <span>Figure {figure.plan_revision} · Brief {figure.brief_revision}{current ? "" : " · Earlier preview"}</span>
    </header>
    {view === "inspect" ? <FigureCanvas
      variant={variant} title={figure.title} description={figure.description}
      selectedElementId={selected} onSelect={(id) => {
        setSelected(id);
        if (current) onSelect(variant.placement, id);
      }}
    /> : <img className="review-image" alt={figure.description} width={360}
      src={api.assetUrl(project.project_id, view === "svg" ? variant.preview_svg_path : variant.preview_png_path)}
    />}
    {view === "inspect" && selected && <div className="evidence-card">
      {figure.evidence[selected]?.length
        ? figure.evidence[selected].map((statement) => <p key={statement}>{statement}</p>)
        : <p>No linked evidence.</p>}
      {latex && <FormulaEditor key={selected} latex={latex} busy={busy}
        onApply={(value) => onEditFormula(figure, selected, value)} />}
    </div>}
    {variant.findings.filter((finding) => finding.status === "open").map((finding) =>
      <p className="finding" key={finding.id}>{finding.message}</p>)}
    <div className="figure-controls figure-actions">
      <a href={api.assetUrl(project.project_id, variant.preview_png_path)} target="_blank" rel="noreferrer">Open full preview</a>
      {!current && <button disabled={busy} onClick={() => onCompare(figure)}>Compare with current</button>}
      {approved && <span className="success">Approved</span>}
      {current && pending && !approved && !blocked && view !== "inspect" &&
        <button className="primary" disabled={busy} onClick={() => onApprove(figure)}>Approve this preview and export</button>}
    </div>
  </section>;
}

function ChatBubble({ designer }: { designer: boolean }) {
  const context = useContext(ChatContext);
  const id = useAuiState((state) => state.message.id);
  if (!context) return null;
  const { project, messages, onOpenCanvas } = context;
  const message = messages.find((item) => item.id === id);
  return <MessagePrimitive.Root className={`chat-message ${designer ? "designer" : "author"}`}>
    <strong>{designer ? "Figure Designer" : "You"}</strong>
    <div className="message-text"><MessagePrimitive.Parts /></div>
    {message?.file_names?.map((name, index) => <small className="attachment-name" key={index}>{name}</small>)}
    {message && hasPreview(message) && <button className="canvas-link" onClick={() => onOpenCanvas(message)}>
      {message.figure ? `Open ${message.figure.variant.placement === newsletterPlacement ? "newsletter" : "web article"} figure` : "Open visual concept"}
    </button>}
    {message?.exports && <div className="figure-controls">
      {message.exports.map((item) => <a key={item.path} download
        href={api.assetUrl(project.project_id, item.path)}>{item.format.toUpperCase()}</a>)}
    </div>}
  </MessagePrimitive.Root>;
}
const messageComponents = {
  UserMessage: () => <ChatBubble designer={false} />,
  AssistantMessage: () => <ChatBubble designer />,
};

function Chat({ project, messages, workflow, busy, onSend, onOpenCanvas, live, onLive, onRename, groups, onAssign, onError }: {
  project: TarsimProject;
  messages: ChatMessage[];
  workflow: WorkflowResult | null;
  busy: boolean;
  onSend: SendTurn;
  onOpenCanvas: (message: ChatMessage) => void;
  live: boolean;
  onLive: (live: boolean) => void;
  onRename: (title: string) => void;
  groups: ProjectGroup[];
  onAssign: (groupId: string | null) => void;
  onError: (message: string) => void;
}) {
  const [files, setFiles] = useState<File[]>([]);
  const runtime = useExternalStoreRuntime({
    messages,
    isRunning: busy,
    convertMessage: (message) => ({
      id: message.id,
      role: message.role === "author" ? "user" : "assistant",
      content: [{ type: "text", text: message.text }],
    }),
    onNew: async (message) => {
      const text = message.content.flatMap((part) => part.type === "text" ? [part.text] : []).join("\n").trim();
      if (text) {
        try {
          if (await onSend(text, files.length ? { files: await encodeFiles(files) } : undefined)) setFiles([]);
        } catch (error) {
          onError(error instanceof Error ? error.message : "Could not attach the selected files.");
        }
      }
    },
  });
  const pending = workflow?.interrupt?.kind;
  const quickReplies: Record<string, string[]> = {
    "confirm-intake": ["Confirm brief", "Confirm brief and skip concept"],
    "review-concept": ["Adopt concept", "Design figure"],
  };
  const brief = project.briefs.find((item) => item.revision === project.current_brief_revision);
  return <ChatContext.Provider value={{ project, messages, onOpenCanvas }}>
    <AssistantRuntimeProvider runtime={runtime}>
    <ThreadPrimitive.Root className="chat-thread">
      <header className="conversation-header">
        <h2>{project.title}</h2>
        {brief && <details><summary>Working brief</summary>
          <p>{brief.purpose}</p>
          <p>Placement: {brief.placement.replaceAll("-", " ")}</p>
          {project.intake?.attachments.map((file) => <div key={file.id}>{file.label} · {file.role.replaceAll("-", " ")}</div>)}
          <form className="rename-project" onSubmit={(event) => {
            event.preventDefault();
            const title = String(new FormData(event.currentTarget).get("title")).trim();
            if (title && title !== project.title) onRename(title);
          }}>
            <input key={project.title} name="title" aria-label="Project title" defaultValue={project.title} required maxLength={160} />
            <button disabled={busy}>Rename</button>
          </form>
        </details>}
        <label className="chat-assignment">Project <select value={project.group_id ?? ""} disabled={busy}
          onChange={(event) => onAssign(event.target.value || null)}>
          <option value="">No project</option>
          {groups.map((group) => <option value={group.id} key={group.id}>{group.title}</option>)}
        </select></label>
      </header>
      <ThreadPrimitive.Viewport className="chat-viewport">
        <ThreadPrimitive.Empty>
          <p className="chat-intro">Send a message to start reviewing your figure brief.</p>
        </ThreadPrimitive.Empty>
        <ThreadPrimitive.Messages components={messageComponents} />
        {busy && <p role="status">Designer is working…</p>}
      </ThreadPrimitive.Viewport>
      <div className="chat-footer">
        <div className="figure-controls">
          {!workflow && <label className="live-choice">
            <input type="checkbox" checked={live} disabled={busy} onChange={(event) => onLive(event.target.checked)} />
            Generate a concept image with OpenAI
          </label>}
          {(quickReplies[pending ?? ""] ?? []).map((reply) =>
            <button key={reply} disabled={busy} onClick={() => void onSend(reply)}>{reply}</button>)}
          {project.current_plan_revision && <button disabled={busy} onClick={() => void onSend("Show figure")}>Show current preview</button>}
        </div>
        <AttachmentList files={files} onRemove={(index) => setFiles(files.filter((_, i) => i !== index))} />
        <ComposerPrimitive.Root className="chat-composer">
          {brief?.status === "proposed" && <AttachmentPicker files={files} onChange={setFiles} disabled={busy} />}
          <ComposerPrimitive.Input aria-label="Message the Figure Designer" placeholder="Message the Figure Designer…" />
          <ComposerPrimitive.Send className="primary">Send</ComposerPrimitive.Send>
        </ComposerPrimitive.Root>
      </div>
    </ThreadPrimitive.Root>
    </AssistantRuntimeProvider>
  </ChatContext.Provider>;
}

export default function App() {
  const [projects, setProjects] = useState<TarsimProject[]>([]);
  const [groups, setGroups] = useState<ProjectGroup[]>([]);
  const [newGroup, setNewGroup] = useState(false);
  const [draftGroup, setDraftGroup] = useState<string>();
  const [draftFiles, setDraftFiles] = useState<File[]>([]);
  const [project, setProject] = useState<TarsimProject>();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [workflow, setWorkflow] = useState<WorkflowResult | null>(null);
  const [placement, setPlacement] = useState<Placement>(webPlacement);
  const [selection, setSelection] = useState<{ placement: Placement; id: string }>();
  const [canvas, setCanvas] = useState<ChatMessage>();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [expandedProjects, setExpandedProjects] = useState<Set<string>>(() => new Set());
  const [live, setLive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    void Promise.all([api.listProjects(), api.listGroups()]).then(([chats, folders]) => {
      setProjects(chats);
      setGroups(folders);
    }).catch((reason: Error) => setError(reason.message));
  }, []);

  function newChat(groupId?: string) {
    setDraftGroup(groupId);
    setDraftFiles([]);
    setSidebarOpen(false);
    setCreating(true);
  }

  function openCanvas(message: ChatMessage | undefined) {
    setCanvas(message);
    if (message?.figure) setPlacement(message.figure.variant.placement);
    setSelection(undefined);
  }

  async function run(action: () => Promise<void>) {
    if (busy) return false;
    setBusy(true);
    setError("");
    try {
      await action();
      return true;
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function open(id: string) {
    await run(async () => {
      if (!id) {
        setProject(undefined);
        openCanvas(undefined);
        return;
      }
      const [saved, history, status] = await Promise.all([api.getProject(id), api.chatHistory(id), api.getWorkflow(id)]);
      setSidebarOpen(false);
      setProject(saved);
      setCreating(false);
      setMessages(history);
      setWorkflow(status);
      setPlacement(webPlacement);
      openCanvas([...history].reverse().find(hasPreview));
    });
  }

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    await run(async () => {
      const prompt = String(data.get("prompt")).trim();
      if (!prompt) throw new Error("Describe the figure you want to make.");
      const title = prompt.replace(/\s+/g, " ").slice(0, 72);
      const target = /\bnewsletter\b/i.test(prompt) && !/\bweb article\b/i.test(prompt)
        ? newsletterPlacement : webPlacement;
      const files = await encodeFiles(draftFiles);
      const saved = await api.createProject({
        title, prompt,
        files, group_id: draftGroup,
        placement: target,
      });
      setSidebarOpen(false);
      setProjects((items) => [saved, ...items]);
      setProject(saved);
      setCreating(false);
      setMessages([]);
      setWorkflow(null);
      setPlacement(target);
      openCanvas(undefined);
      const first = await api.chat(saved.project_id, { text: prompt, placement: target, live });
      setMessages(first.messages);
      setProject(first.project);
      setWorkflow(first.workflow);
    });
  }

  const send: SendTurn = async (text, extras) => {
    if (!project) return false;
    return run(async () => {
      const result = await api.chat(project.project_id, {
        placement, live, selected_id: selection?.placement === placement ? selection.id : undefined,
        ...extras, text,
      });
      setMessages(result.messages);
      setProject(result.project);
      setWorkflow(result.workflow);
      const reply = result.messages.at(-1);
      if (reply && hasPreview(reply)) openCanvas(reply);
    });
  };

  function showPlacement(target: Placement) {
    const current = project?.variants[target];
    const saved = current && [...messages].reverse().find((message) =>
      message.figure?.variant.preview_png_path === current.preview_png_path);
    if (saved) openCanvas(saved);
    else void send("Show figure", { placement: target });
  }

  const canReview = workflow?.interrupt?.kind === "author-review" || workflow?.phase === "exported";
  const activePlacement = canvas?.figure?.variant.placement;
  const recentChats = [...projects].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at));
  const chatGroups = [...groups, { id: "", title: "Chats" }];
  return <div className="app-shell">
    <header className="mobile-header">
      <div className="brand"><TarsimMark /><span>Tarsim</span></div>
      <button aria-expanded={sidebarOpen} aria-controls="project-sidebar"
        onClick={() => setSidebarOpen((shown) => !shown)}>{sidebarOpen ? "Close projects" : "Projects"}</button>
    </header>
    <aside id="project-sidebar" className={`project-sidebar${sidebarOpen ? " is-open" : ""}`} aria-label="Projects">
      <div className="brand"><TarsimMark /><h1>Tarsim</h1></div>
      <div className="sidebar-menu" aria-label="Project menu">
        <button disabled title="Menu coming soon"><span aria-hidden="true">•••</span> Menu</button>
      </div>
      <div className="sidebar-actions">
        <button disabled={busy} onClick={() => newChat()}>New chat</button>
        <button disabled={busy} onClick={() => setNewGroup((value) => !value)}>New project</button>
      </div>
      {newGroup && <form className="new-project-form" onSubmit={(event) => {
        event.preventDefault();
        const title = String(new FormData(event.currentTarget).get("name"));
        void run(async () => {
          const group = await api.createGroup(title);
          setGroups((items) => [...items, group]);
          setNewGroup(false);
          newChat(group.id);
        });
      }}>
        <input name="name" aria-label="Project name" required maxLength={160} />
        <button disabled={busy}>Create project</button>
      </form>}
      <nav className="project-list" aria-label="Saved projects">
        <h2>Projects</h2>
        {chatGroups.map(({ id, title }, index) => {
          const conversations = recentChats.filter((item) => (item.group_id ?? "") === id);
          const expanded = expandedProjects.has(id);
          const listId = `project-chats-${index}`;
          const recent = conversations.slice(0, collapsedChatCount);
          const selected = conversations.find((item) => item.project_id === project?.project_id);
          const visible = expanded ? conversations : selected && !recent.includes(selected)
            ? [...recent.slice(0, -1), selected] : recent;
          return <details key={id} className="project-group" open>
            <summary>{title}</summary>
            {id && <button className="project-list-toggle" disabled={busy} onClick={() => newChat(id)}>
              New chat in {title}
            </button>}
            <ul id={listId} className={expanded ? "chat-list expanded" : "chat-list"}>
              {visible.map((item) => <li key={item.project_id}>
                <button disabled={busy} className="project-link"
                  data-project-id={item.project_id}
                  aria-current={project?.project_id === item.project_id ? "page" : undefined}
                  onClick={() => void open(item.project_id)}>
                  <span>{item.title}</span>
                  <small>{projectDate.format(new Date(item.created_at))}</small>
                </button>
              </li>)}
            </ul>
            {conversations.length > collapsedChatCount && <button className="project-list-toggle"
              aria-controls={listId} aria-expanded={expanded} onClick={() => setExpandedProjects((groups) => {
                const updated = new Set(groups);
                if (updated.has(id)) updated.delete(id);
                else updated.add(id);
                return updated;
              })}>{expanded ? "Show less" : "Show more"}</button>}
          </details>;
        })}
      </nav>
    </aside>
    <div className="app-content">
    {error && <div className="error-banner" role="alert">{error}</div>}
    {creating || !project ? <main className="welcome">
      <h2>What would you like to illustrate?</h2>
      {draftGroup && <p>Project: {groups.find((group) => group.id === draftGroup)?.title}</p>}
      <form className="start-conversation" onSubmit={create}>
        <AttachmentList files={draftFiles} onRemove={(index) => setDraftFiles(draftFiles.filter((_, i) => i !== index))} />
        <div className="chat-composer">
          <AttachmentPicker files={draftFiles} onChange={setDraftFiles} disabled={busy} />
          <textarea name="prompt" aria-label="Message the Figure Designer" placeholder="Describe the figure you want to make…" required maxLength={8000} rows={3} />
          <button className="primary" disabled={busy}>Send</button>
        </div>
        {project && <button type="button" disabled={busy} onClick={() => setCreating(false)}>Cancel</button>}
      </form>
    </main> : <main className={`chat-workspace${canvas ? " with-canvas" : ""}`}>
      <Chat key={project.project_id} project={project} messages={messages} workflow={workflow} busy={busy}
        onError={setError}
        groups={groups} onAssign={(groupId) => void run(async () => {
          const assigned = await api.assignGroup(project.project_id, groupId);
          setProject(assigned);
          setProjects((items) => items.map((item) => item.project_id === assigned.project_id ? assigned : item));
        })}
        onSend={send} onOpenCanvas={openCanvas} live={live} onLive={setLive} onRename={(title) => void run(async () => {
          const renamed = await api.renameProject(project.project_id, title);
          setProject(renamed);
          setProjects((items) => items.map((item) => item.project_id === renamed.project_id ? renamed : item));
        })}
      />
      {canvas && <aside className="canvas-dock" aria-label="Figure canvas">
        <header className="canvas-header">
          <div>
            <h2>{canvas.figure ? "Figure preview" : "Visual concept"}</h2>
            {canvas.figure && <div className="figure-controls" aria-label="Publication placements">
              <button disabled={busy} aria-pressed={activePlacement === webPlacement} onClick={() => showPlacement(webPlacement)}>Web article</button>
              <button disabled={busy} aria-pressed={activePlacement === newsletterPlacement} onClick={() => showPlacement(newsletterPlacement)}>Newsletter</button>
            </div>}
          </div>
          <button className="close-canvas" aria-label="Close canvas" onClick={() => openCanvas(undefined)}>×</button>
        </header>
        <div className="canvas-body">
          {canvas.concept_path && <img className="review-image concept-image" width={480}
            src={api.assetUrl(project.project_id, canvas.concept_path)} alt="Proposed visual concept" />}
          {canvas.figure && <FigurePanel key={canvas.figure.variant.preview_png_path}
            figure={canvas.figure} project={project} pending={canReview} busy={busy}
            onSelect={(target, id) => {
              setPlacement(target);
              setSelection({ placement: target, id });
            }}
            onCompare={(figure) => void send("Compare this preview with the current version.", {
              placement: figure.variant.placement, reference_preview: figure.variant.preview_png_path,
            })}
            onApprove={(figure) => void send(`Approve the ${figure.variant.placement.replaceAll("-", " ")} preview`, {
              placement: figure.variant.placement, approve_preview: figure.variant.preview_png_path,
            })}
            onEditFormula={(figure, id, latex) => void send(`Apply checked LaTeX to ${id}.`, {
              placement: figure.variant.placement,
              formula_edit: { element_id: id, latex, expected_preview: figure.variant.preview_png_path },
            })}
          />}
        </div>
      </aside>}
    </main>}
    </div>
  </div>;
}
