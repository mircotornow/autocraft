# Antigravity Agent Workflow for `autocraft`

This guide describes how to run `autocraft` with an AI agent (Antigravity or Claude Code) to lay out a new *Gemeindebrief* (or any publication) using DesignCraft.

## Prerequisites

- `/Applications/DesignCraft.app` installed (provides `/Applications/DesignCraft.app/Contents/MacOS/designcraft-cli`).
- Local virtualenv activated: `source .venv/bin/activate` (or invoke `.venv/bin/autocraft`).

## End-to-End Pipeline

### Step 0: Configure Finished Document Settings
Choose a preset (for a standard German *Gemeindebrief*, `a5-booklet` sets 148×210 mm, facing pages, multiple-of-4 page count, 3 mm bleed, PDF/X-4):

```bash
autocraft presets
autocraft init --preset a5-booklet --out project/document_settings.json
```

### Step 1: Extract Style from Previous Reference PDFs
```bash
autocraft analyze-style refs/issue_2025_q3.pdf refs/issue_2025_q4.pdf \
  --settings project/document_settings.json \
  --out-dir project/style
```
This writes:
- `project/style/style_profile.json` (margins, column grid, swatches, typography hierarchy, font mappings)
- `project/style/style_refs/*.png` (rendered reference pages for the agent to inspect visually)

### Step 2: Ingest New Issue Content
From an un-layouted draft PDF **or** a folder of `.docx`/`.md`/`.txt` + images:
```bash
autocraft ingest draft_issue.pdf --out-dir project/content
# or:
autocraft ingest new_issue_folder/ --out-dir project/content
```
This writes:
- `project/content/content_bundle.json` (sections, paragraphs, tables, image metadata)
- `project/content/assets/*` (extracted high-resolution images)

### Step 3: Author `project/layout_plan.json` (Agent)
The agent reads:
1. `project/document_settings.json`
2. `project/style/style_profile.json` + visually inspects `project/style/style_refs/*.png`
3. `project/content/content_bundle.json`

Then the agent writes `project/layout_plan.json` mapping sections and images onto pages (respecting `page_count_multiple`, margins, columns, image aspect ratios, and cover/back-cover conventions) and validates it:

```bash
autocraft validate-plan \
  --settings project/document_settings.json \
  --style project/style/style_profile.json \
  --content project/content/content_bundle.json \
  --plan project/layout_plan.json
```

### Step 4: Build Editable `.designcraft` + Print-Ready `.pdf`
```bash
autocraft build \
  --settings project/document_settings.json \
  --style project/style/style_profile.json \
  --content project/content/content_bundle.json \
  --plan project/layout_plan.json \
  --out-dir project/build
```
Outputs:
- `project/build/issue.designcraft` (editable in `/Applications/DesignCraft.app`)
- `project/build/issue.pdf` (print-ready PDF/X-4 with bleed)
- `project/build/designcraft_script.json` (reproducible DesignCraft command script)

### Step 5: Preflight & Visual QA Loop
```bash
autocraft verify project/build/issue.designcraft \
  --pdf project/build/issue.pdf \
  --out-dir project/qa
```
The agent inspects `project/qa/verification_report.json` (overset stories, preflight issues, font status, PDF/X validation) and visually reviews `project/qa/renders/*.png`. If any text overflows or visual spacing needs polish, the agent patches `project/layout_plan.json` and re-runs `build` + `verify`.

---

## Optional: Live Polish via DesignCraft MCP Server

For interactive fine-tuning inside a running `DesignCraft.app` window (after enabling *Preferences › AI Agents › Let AI agents use this window*), you can register DesignCraft's built-in MCP server:

```json
{
  "mcpServers": {
    "designcraft": {
      "command": "/Applications/DesignCraft.app/Contents/MacOS/designcraft-cli",
      "args": [
        "mcp",
        "--automation-read-root", "/Users/mirco/GIT/autocraft",
        "--automation-write-root", "/Users/mirco/GIT/autocraft"
      ]
    }
  }
}
```
