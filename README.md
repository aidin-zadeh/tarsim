# <img src="web/public/tarsim-mark.svg" width="32" height="32" alt=""> Tarsim

Tarsim is a local, chat-first workspace for making publication figures from technical source material. Describe what you want to show, refine the figure in conversation, and inspect the result in a canvas beside the chat.

## What you can do

- Trace figure cards and connections to their source passages.
- Review web article and newsletter layouts separately.
- Reopen a saved conversation and continue where you left off.
- Approve an exact preview and export it as PNG or SVG, depending on the placement.

## Quick start

Start the local API with `uv`:

```bash
uv sync --group dev
uv run tarsim
```

In another terminal, start the editor:

```bash
cd web
npm install
npm run dev
```

Open [Tarsim](http://127.0.0.1:5173). The API runs on port `8765`.

## Use the editor

Select **New chat** and describe the figure in your first message. Use **+** to attach TXT, Markdown, or CSV evidence and PNG or JPEG visual references before confirming the brief. **New project** creates a group for related chats. You can start a chat inside a project or move an existing chat with its **Project** selector. Set `OPENAI_API_KEY` in the API process environment to generate figures with the Designer. Concepts and previews open in the canvas. Select **Evidence** to inspect a card or connection. Approve the preview to get the export links.

The test suite includes a scripted Designer and example inputs for deterministic verification. The application uses the configured model to design figures from the author's inputs.

## Development

Tarsim uses React and SVG for the editor, FastAPI for the local API, and LangGraph with SQLite to save conversations and workflow checkpoints.

- Run `uv run pytest` for the Python tests and `npm run build` from `web/` for the frontend build.
- Install DejaVu Sans regular and bold for figure rendering. Run `uv run playwright install chromium` to enable the raster fallback and browser checks.
- With both servers running, run `uv run python scripts/verify_browser.py` to exercise the editor through export.

## TODO

- [ ] Verify the live authoring workflow end to end with a source-backed diagram. Check citation accuracy, placement-specific revisions, and whether exported files match the approved previews.
- [ ] Add a worked mathematical example to the acceptance suite. Verify that formulas, exact values, and labels survive layout changes and export.
- [ ] Extend source intake to PDF and DOCX. Preserve page or paragraph references so authors can trace figure claims back to the source.
- [ ] Make typography and spacing explicit publication defaults shared by the Designer and renderer. Record the effective settings with each reviewed preview.
- [ ] Improve recovery from provider and rendering failures. Resume from the last saved step with the brief, source files, and prior previews available.
- [ ] Develop a modular suite of agent skills for source analysis, figure design, evidence review, revision, and export. Package and validate the suite separately for Copilot, Cursor, Codex, and ChatGPT, using each platform’s supported invocation and artifact formats. The workflows should run independently of the Tarsim web application.

## License

Tarsim is licensed under the [Apache License 2.0](LICENSE).
