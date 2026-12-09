# Tarsim repository guidance

## Scope

Use this file for work on Tarsim's source code, project structure, data contracts, developer tooling, and verification. Product behavior and implementation decisions come from the current design set under `.docs/`.

Tarsim's user-facing skills are product features. Create or change them only when the task explicitly includes the skill workflow described by the design documents. Do not treat repository-development guidance as a user-facing Tarsim skill.

## Design authority

Keep private design specifications, execution and verification plans, and internal milestone notes under the ignored `.docs/` directory. Use `docs/` for public app documentation and shareable demo inputs. New application code and verification fixtures should run without `.docs/`.

Start with `.docs/README.md`, which routes each kind of decision to its authoritative document:

- `.docs/product-spec.md` defines the author workflow and first-release scope.
- `.docs/architecture.md` defines the application stack, component responsibilities, state, rendering, agent workflow, and skill lifecycle.
- `.docs/execution-plan.md` defines implementation order and milestone evidence.
- `.docs/verification-plan.md` defines review responsibilities, acceptance checks, and release trials.
- `.docs/publication-presets.md` defines placement defaults, output rules, and preset precedence.
- `.docs/prototype-examples.md` defines the P01 and P12 prototype inputs and pass conditions.

Read the documents relevant to the task before changing behavior or a data contract. When code, fixtures, and design documents disagree, identify the mismatch and follow the user's direction; do not silently choose a source of truth. Update affected acceptance checks and milestones when a design decision changes.

The original prototype source archive is `.docs/tarsim-prototype-source-files.zip`. It is internal acceptance material. Keep shareable test passages, reference images, and scripted Designers in the test suite. The application accepts the test inputs through the same intake as an author project.

## Architecture boundaries

- Preserve the local, single-author browser application defined by the current architecture: React and TypeScript for the editor, Python with FastAPI and Pydantic for the local API and contracts, one Deep Agent as the Figure Designer, and LangGraph with SQLite checkpoints for resumable workflow state.
- Keep the working brief, evidence, semantic figure plan, resolved scene geometry, rendered outputs, review findings, and author approvals distinct and inspectable.
- The Figure Designer may propose interpretation, composition, and targeted revisions. Application code owns precedence, validation, revision targeting, deterministic checks, repair limits, and approval enforcement.
- Layout and render adapters compute geometry and output; they must not silently change facts, relationships, qualifiers, values, or evidence.
- Bind approval to the exact content revision, placement, resolved layout, renderer, and font environment that the author reviewed.
- Preserve stable element and relationship identifiers across presentation variants and revisions when their meaning has not changed.

## Evidence and review

- Keep every factual claim, meaningful relationship, computed value, assumption, and required qualifier traceable to its source, recorded calculation, author confirmation, or explicit illustrative status.
- Do not use a visual reference as factual evidence. Record whether each input supplies evidence, visual direction, or publication requirements.
- Unsupported agent-added facts block final export until supported, removed, or visibly qualified as illustrative or hypothetical.
- Show a content diff before applying changes to meaning or omitting content. Content changes invalidate affected review; presentation-only changes invalidate the affected placement when they alter the reviewed render.
- Preserve required attribution and qualifiers in standalone exports and their captions.
- Keep raw source text and data out of operational analytics, and keep executable scripts and remote resource references out of exported SVG files.

## Development practices

- Inspect the repository state and preserve unrelated user changes.
- Implement the smallest coherent slice that follows `.docs/execution-plan.md`; establish the P01 workflow before broadening scope, then use P12 to verify exact mathematics and notation.
- Use Pydantic contracts as the implementation source of truth for API and agent structured data. Keep generated or shared schemas and TypeScript types synchronized with those contracts.
- Preserve the separation between editable semantic content and resolved geometry. Browser SVG, vector export, and raster output must consume the same resolved scene.
- Keep adapter capability profiles explicit. If a requested effect is unsupported, surface a renderable alternative rather than silently degrading it.
- Preserve manual edits, pinned choices, effective placement settings, and superseded revisions according to the architecture.
- Avoid dependencies, frameworks, generated artifacts, or directory structures that are not required by the approved architecture or current implementation slice.
- Do not commit, push, create tags, or save a product-facing skill unless the user explicitly requests that repository mutation.

## Verification

- Use `.docs/verification-plan.md` for applicable checks and expected outcomes. Add or run tests when the user requests implementation with verification or when the approved task explicitly includes an acceptance gate.
- Verify contracts with valid and malformed examples, source locator resolution, revision and approval invalidation, persistence and resume behavior, and export safety.
- Inspect actual rendered previews at the intended publication display size. Do not treat schema validity alone as visual verification.
- For P01 and P12, apply the exact pass conditions in `.docs/prototype-examples.md` and record the model, renderer, fonts, and placement settings used.
- Report verification that was run, failures or omissions, and any unresolved design decisions in the final response.

## Completion

- Summarize changed files and observable behavior.
- Identify any design-document, contract, fixture, or acceptance-check updates that remain necessary.
- Do not claim completion when a required author decision, reviewed render, prototype input, or acceptance check is still outstanding.
