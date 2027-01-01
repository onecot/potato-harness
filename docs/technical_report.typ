// Technical Report — Potato V4.7 (VNPT AI Hackathon 2026: Sovereign Intelligence, NOW! · Track 2 "The Builder")
// Compile from repository root: typst compile docs/technical_report.typ
// Uses only built-in Typst primitives and assets/architecture.svg (tested on Typst 0.15.1).

#let team = [Potato]
#let members = [Lê Minh Tân, Nguyễn Đăng Quốc Thịnh]
#let public-score = [99.4]
#let version = "4.7"
#let logged-version = "4.6"
#let code-size = [32 Python modules, ~18,400 LOC]

#let measured = (
  total: "21.3M",
  mean: 213,
  median: 163,
  longest: 543,
  kinds: (
    ([Web (HTTP)], 39, 289),
    ([File], 38, 181),
    ([Desktop (X11)], 12, 103),
    ([Browser GUI], 11, 177),
  ),
)

#let components = (
  ([Harbor], [0.27.0], [Apache-2.0], [Base agent interface, task container exec/upload, trajectory logs]),
  ([openai (Python)], [3.76.1], [Apache-2.0], [OpenAI-compatible client pointed at VNPT AI gateway]),
  ([httpx], [0.29.0], [BSD-3-Clause], [Timeout & streaming error handling under `openai`]),
  ([pydantic], [2.14.4], [MIT], [Harness configuration validation]),
  ([numpy], [2.5.5], [BSD-3-Clause; small parts 0BSD/MIT/Zlib/CC0-1.0], [Image array operations for screen processing]),
  ([opencv-python-headless], [4.14.0.94], [Apache-2.0; bundles FFmpeg (LGPL-2.1)], [Visual control detection, scroll stitching, 2x scan upscaling]),
  ([openpyxl, et_xmlfile], [3.1.5, 2.0.0], [MIT], [Offline Excel read/write wheels uploaded into task containers]),
  ([Python], [3.12], [PSF-2.0], [Base image #box(`python:3.12-slim-bookworm`)]),
)

#let accent = rgb("#1f4e79")
#set document(title: "Technical Report: Potato V4.7 Agent Harness", date: none)
#set page(
  paper: "a4",
  margin: (x: 18mm, top: 14mm, bottom: 15mm),
  footer: context text(8.5pt, fill: luma(90))[
    Technical Report · Potato #version Agent Harness #h(1fr) Page #counter(page).display("1/1", both: true)
  ],
)
#set text(font: ("Inter", "Helvetica Neue", "Arial"), size: 9.4pt, lang: "en")
#set par(justify: true, leading: 0.52em, spacing: 0.64em)
#set heading(numbering: "1.1")
#show heading: set text(fill: accent)
#show heading.where(level: 1): set text(size: 12pt)
#show heading.where(level: 1): set block(above: 1.05em, below: 0.55em)
#show heading.where(level: 2): set text(size: 10.2pt)
#show heading.where(level: 2): set block(above: 0.85em, below: 0.45em)
#show raw: set text(font: "DejaVu Sans Mono", size: 0.88em)
#set enum(spacing: 0.4em, indent: 0pt, body-indent: 0.5em)
#set list(spacing: 0.38em, indent: 0pt, body-indent: 0.5em)
#set table(
  stroke: (_, y) => (bottom: if y == 0 { 0.8pt + accent } else { 0.4pt + luma(200) }),
  inset: (x: 4pt, y: 2.8pt),
  align: left + horizon,
)
#show table: set text(size: 8.7pt)
#show table: set par(justify: false, leading: 0.44em)
#show table.cell.where(y: 0): set text(weight: "bold", fill: accent)
#set figure(gap: 0.5em)
#show figure.where(kind: table): set figure.caption(position: top)
#show figure.caption: set text(size: 9pt, fill: luma(60))

#align(center)[
  #text(17pt, weight: "bold", fill: accent)[Technical Report: Potato Agent Harness]
  #v(-0.4em)
  #text(10.2pt, fill: luma(60))[#link("https://vnptai.io/sovereign-intelligence-now")[VNPT AI Hackathon 2026: Sovereign Intelligence, NOW!] · Track 2 "The Builder"]
]

= Team & Configuration

#{
  show table.cell.where(y: 0): set text(weight: "regular", fill: black)
  table(
    columns: (42mm, 1fr),
    stroke: (bottom: 0.4pt + luma(200)),
    inset: (x: 4pt, top: 4.5pt, bottom: 3.5pt),
    [Team], team,
    [Members], members,
    [Harness], [Potato #version (logged version #raw(logged-version)), entrypoint `potato.final:FinalPotato`, commit `fa13fa1`],
  )
}

= System Architecture

== Design Principle

Potato is a custom Python harness built on Harbor 0.27.0. It connects the organizer's multi-model gateway to isolated Docker task containers via Harbor's `exec` and `upload_file` primitives.

Models focus strictly on reading, reasoning, coding, and decisions. Deterministic work—parsing documents, preparing scans, locating UI controls, verifying output files, enforcing budgets, and recovering from network failures—runs in Python code to save tokens and eliminate avoidable errors.

== Seven-Stage Task Pipeline

Figure 1 illustrates the unified control and data flow across Python code and all three VNPT models. Table 1 summarizes which stages activate for each task category.

#figure(
  image("../assets/architecture.svg", width: 96%),
  caption: [Potato V4.7 execution pipeline across Harness (Python), V Pro, V Flash, and V Swift.],
)

+ *Classify.* Inspects URLs and paths in the prompt to classify the task into `file`, `web` (HTTP), `desktop` (X11), or `browser` GUI, which determines the active toolset.
+ *Prefetch.* Reads local files, spreadsheets, web pages, or the initial screen ahead of turn 1 so the main model starts with structured data rather than spending turns exploring.
+ *Rule brief.* When policy or procedure documents are present, `V Pro` extracts calculation formulas, conditions, exceptions, and clause references into a persistent brief (source documents take precedence on any conflict).
+ *Main loop.* Runs up to 60 turns where `V Pro` chooses one action per turn. For file tasks, an independent clean-room `V Pro` solver runs in the background and writes to a separate directory to catch silent logic bugs.
+ *Deterministic code checks.* On `finish`, code verifies required files, readability, target schema, source-grounded IDs, and verbatim fields—blocking up to twice with concrete diagnostics.
+ *Cross-check & audit.* File tasks diff values against the independent solver (falling back to a `V Flash` review if unavailable). Web and GUI tasks trigger a `V Flash` audit gate *before* the first irreversible write/approval. Before any revision, Potato snapshots the last complete output so a late timeout still restores verified artifacts.
+ *Finish.* Final artifacts remain in the task container; `trajectory.json` is flushed after every step.

#figure(
  caption: [Active stages by task type],
  table(
    columns: (28mm, 1fr, 1fr, 1fr, 1fr),
    [Stage], [File], [Web (HTTP)], [Desktop (X11)], [Browser GUI],
    [2. Prefetch], [Files & scans], [Files + task web pages], [Files + screenshot], [Screenshot only],
    [3. Rule brief], [Upfront], [Parallel with early turns], [Upfront], [None],
    [4b. 2nd solver], [Yes], [No], [No], [No],
    [5. Code checks], [Yes], [Yes + missing confirmations], [Yes], [Saved report only],
    [6. Audit / diff], [2nd solver diff or V Flash], [Pre-action V Flash], [Pre-action V Flash], [Pre-action V Flash],
  ),
)

== Multi-Model Routing

Models are matched by name inside `VNPTAI_MODELS` rather than position, keeping `V Pro` as the primary planner regardless of ordering.

#figure(
  caption: [Responsibilities of the three VNPT models],
  table(
    columns: (20mm, 1fr, 1fr),
    [Model], [Responsibility], [When Active],
    [*V Pro*], [Main action loop, direct vision on screens/docs; rule brief; independent 2nd code solver], [Every main turn; policy docs; background file solver],
    [*V Flash*], [OCR for scans/images; pre-action & final audit (up to 8 findings); stand-in fallback], [Image/scan docs; web/GUI pre-action gate; takes over when V Pro stalls > 45 s (60 s on 429) or hits rate limits with < 180 s left],
    [*V Swift*], [Second OCR read to flag discrepancies; OCR fallback on failed pages], [Scan sets ≤ 10 pages alongside V Flash; fallback if V Flash fails],
  ),
)

Dual-model OCR catches complementary transcription errors on handwritten or low-contrast scans: discrepancies are annotated inline so `V Pro` zooms in on the exact region. Context compaction trims old tool outputs while keeping recent pairs and full logs intact. When `V Pro` exceeds 5,000 thinking tokens, the harness interrupts the stream and re-prompts for an immediate action, preventing length-cap truncation.

== Tool Surfaces & Environment Integration

- *Shell & stateful Python:* `run_python` connects to a lazy persistent interpreter inside the task container over a local Unix socket so parsed tables and imports persist across turns.
- *Documents & OCR:* Parses PDF, DOCX, XLSX, PPTX, EML, archives, SQLite, and CSV in code. Upscaling small scans up to 2x reduced `V Flash` error rates on 13 px synthetic Vietnamese names and addresses from *24.7% to 4.0%*. Running OCR at `temperature=0` achieved *32/32* identical repeat reads (vs. 13/32 at default temperature).
- *Scoped HTTP web:* Prefetches site listings into structured tables, restricts requests to hosts named in the task, strips auth cookies from tool outputs, and blocks duplicate submissions unless explicitly confirmed.
- *Coordinate-free GUI (Browser & X11):* OpenCV locates buttons, inputs, links, menus, dropdowns, and table cells directly from pixels and renders numbered pink marks. The model clicks by mark or label, batches up to 20 steps per `act` call, and inspects stitched scroll captures. Browser GUI tasks route through `gui.local:8000` (without exposing auth tokens or shell access) plus a sandboxed calculator and `save_report`.

== Budgets, Rate Limits & Fault Tolerance

#figure(
  caption: [Runtime guardrails and failure recovery],
  table(
    columns: (44mm, 1fr),
    [Constraint / Failure], [Harness Behavior],
    [600 s task deadline], [Soft-stops at 550 s so saved artifacts remain gradeable],
    [5 concurrent requests max], [Caps in-flight calls at 4 to leave headroom for cancelled requests],
    [Per-model RPM / TPM limits], [Paces HTTP 429 retries; rotates to V Flash on prolonged V Pro throttling or < 180 s left],
    [Silent / stalled gateway], [Hedges requests after 10–50 s of silence (up to 3 copies, first response wins)],
    [Offline read-only container], [All dependencies pre-installed; harness writes logs only to the log directory],
  ),
)

Non-critical helpers (such as audit or background checks) are isolated so a helper exception never aborts the task. Once meaningful work has been saved, unrecoverable errors still exit cleanly so completed outputs are preserved. In 15 Round 2 simulator runs (V4.5, same container specification), peak concurrency stayed at 4 requests, peak throughput at 14 RPM / 125k TPM, and peak RSS memory across 9 measured runs at 323 MB (of 4 GB).

= Components & Dependencies

Potato inherits Harbor's `BaseAgent` and reuses only the gateway-connection boilerplate from `Terminus-2`. All 32 modules (approx. 18.4k LOC) in `kit/potato/`—loop, prompts, tools, document/web/GUI pipelines, verification, audit, and fault tolerance—were developed by the team, drawing on ideas from ReAct (`arXiv:2210.03629`), CodeAct (`arXiv:2402.01030`), and The Complexity Trap (`arXiv:2508.21433`).

#figure(
  caption: [Direct open-source dependencies (116 total packages pinned in `round2/constraints.txt`, no GPL packages)],
  table(
    columns: (36mm, 18mm, 38mm, 1fr),
    [Package], [Version], [License], [Role in Harness],
    ..components.flatten(),
  ),
)

Container-provided system tools invoked directly (not bundled): Poppler (`pdftotext`/`pdftoppm`), ImageMagick (`import`), `xdotool`, and LibreOffice (formula recalculation during diffing).

= Public-100 Evaluation Results

On the official 100-task Public Test suite, Potato V4.7 (`fa13fa1`, sequential `-n 1`) scored *#public-score / 100* (up from 90.7 in V4.3 and 98.3 in V4.5). All 100 tasks finished cleanly within the 600 s limit (slowest: *#measured.longest s*).

#figure(
  caption: [Token consumption on the 99.4 Public Test batch (total #measured.total tokens)],
  table(
    columns: (42mm, 24mm, 1fr),
    [Task Type], [Tasks], [Mean Tokens / Task],
    ..measured.kinds.map(((k, n, t)) => (k, [#n], [#(t)k])).flatten(),
    [*All tasks*], [*100*], [*#(measured.mean)k (median #(measured.median)k)*],
  ),
)

*Evaluation scope:* Each scored batch executed once per task on the 100-task Public Test suite; multi-run variance across three repeated trials was not measured.

= Compliance & Integrity

- *Authorized models only:* Every call targets `V Pro`, `V Flash`, or `V Swift` through the organizer gateway using runtime-injected credentials (zero hardcoded keys). Every response logs model name and response ID in `trajectory.json`.
- *No external AI services:* Control detection is pure OpenCV image processing with no external ML models.
- *No task hardcoding:* The codebase contains zero task IDs, hardcoded answers, or task-specific branches; general prompt guidance is conditioned only on generic cues present in a task's documents.
- *Network scope:* The harness container communicates only with the gateway; web tools communicate only with hosts named in the task instruction. (`LITELLM_LOCAL_MODEL_COST_MAP=True` disables Harbor's transitive `litellm` remote price-table fetch.)
