# autocraft

Automated page-layout toolkit powered by [DesignCraft](https://github.com/storytold/designcraft) (`/Applications/DesignCraft.app`).

Designed for laying out recurring print publications (such as a German *Gemeindebrief*) from previous reference PDFs and new content (either an un-layouted draft PDF or a folder of `.docx`/`.md`/`.txt` + images), outputting both an **editable `.designcraft` file** and a **print-ready PDF**.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

## Quickstart

```bash
# 0. Select finished document settings (e.g. A5 multiple-of-4 booklet)
autocraft presets
autocraft init --preset a5-booklet --out project/document_settings.json

# 1. Extract visual style + reference PNGs from previous layout PDFs
autocraft analyze-style refs/*.pdf --settings project/document_settings.json --out-dir project/style

# 2. Ingest new issue content (un-layouted PDF or folder of docs + images)
autocraft ingest draft.pdf --out-dir project/content

# 3. Author/validate layout_plan.json (with Antigravity agent — see docs/agent_workflow.md)
autocraft validate-plan --settings project/document_settings.json --style project/style/style_profile.json --content project/content/content_bundle.json --plan project/layout_plan.json

# 4. Build .designcraft + print-ready .pdf
autocraft build --settings project/document_settings.json --style project/style/style_profile.json --content project/content/content_bundle.json --plan project/layout_plan.json --out-dir project/build

# 5. Preflight, overset check, PDF/X validation, and full-page PNG renders
autocraft verify project/build/issue.designcraft --pdf project/build/issue.pdf --out-dir project/qa
```

See [docs/agent_workflow.md](docs/agent_workflow.md) for the full Antigravity + DesignCraft MCP workflow.

## Tests

```bash
pytest -v
```
