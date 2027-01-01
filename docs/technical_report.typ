// Potato Harness Technical Report (Paper Style)
// Compile from repository root: typst compile --root . docs/technical_report.typ docs/technical_report.pdf

#let ink = rgb("#111827")
#let muted = rgb("#4b5563")
#let accent = rgb("#1e3a5f")
#let rule-color = rgb("#374151")

#set document(
  title: "Potato Harness: A Deterministic Multi-Model Agent Harness for Document, Web, and Desktop Automation",
  author: ("Lê Minh Tân", "Nguyễn Đăng Quốc Thịnh"),
  date: none,
)

#set page(
  paper: "a4",
  margin: (x: 24mm, top: 22mm, bottom: 23mm),
  header: context {
    if counter(page).get().first() > 1 {
      set text(size: 8.8pt, fill: muted, style: "italic")
      [Potato Harness: Technical Report]
      h(1fr)
      [VNPT AI Hackathon 2026 · Track 2]
      v(-0.45em)
      line(length: 100%, stroke: 0.4pt + luma(195))
    }
  },
  footer: context {
    set text(size: 9pt, fill: muted)
    align(center)[#counter(page).display("1")]
  },
)

#set text(font: ("New Computer Modern", "Libertinus Serif"), size: 11pt, fill: ink, lang: "en")
#set par(justify: true, leading: 0.68em, spacing: 0.95em)

#set heading(numbering: "1.1")
#show heading: set text(fill: ink, weight: "bold")
#show heading.where(level: 1): it => {
  set text(size: 13.5pt)
  block(above: 1.55em, below: 0.7em, sticky: true, it)
}
#show heading.where(level: 2): it => {
  set text(size: 11.4pt, fill: accent)
  block(above: 1.25em, below: 0.55em, sticky: true, it)
}

#show raw: set text(font: ("New Computer Modern Mono", "DejaVu Sans Mono"), size: 1.32em)
#show link: set text(fill: accent)
#set list(spacing: 0.55em, indent: 0.6em, body-indent: 0.55em)
#set enum(spacing: 0.55em, indent: 0.6em, body-indent: 0.55em)

// Booktabs-style academic tables
#let booktable(columns: auto, align: left + horizon, ..cells) = {
  set text(size: 9.8pt)
  set par(justify: false, leading: 0.52em)
  table(
    columns: columns,
    align: align,
    inset: (x: 6pt, y: 5pt),
    stroke: (_, y) => (
      top: if y == 0 { 1pt + rule-color } else { none },
      bottom: if y == 0 { 0.65pt + rule-color } else { none },
    ),
    ..cells,
    table.hline(stroke: 1pt + rule-color),
  )
}

#show table.cell.where(y: 0): set text(weight: "bold", fill: ink)
#set figure(gap: 0.75em)
#show figure.where(kind: table): set figure.caption(position: top)
#show figure.caption: it => {
  set text(size: 9.6pt, fill: muted)
  set par(justify: true, leading: 0.55em)
  it
}

// ---------- Title Block ----------
#line(length: 100%, stroke: 1.4pt + ink)
#v(0.55em)
#align(center)[
  #text(17.5pt, weight: "bold", fill: ink)[
    Potato Harness: A Multi-Model Agent Harness for\
    Document, Web, and Desktop Automation
  ]
  #v(0.7em)
  #text(11.2pt, weight: "semibold")[
    Lê Minh Tân#super[1] #h(1.8em) Nguyễn Đăng Quốc Thịnh#super[1]
  ]
  #v(0.25em)
  #text(9.8pt, fill: muted)[
    #super[1]Team Potato · #link("https://github.com/onecot/potato-harness")[`github.com/onecot/potato-harness`]
  ]
  #v(0.15em)
  #text(9.6pt, fill: muted, style: "italic")[
    Built for #link("https://vnptai.io/sovereign-intelligence-now")[VNPT AI Hackathon 2026: Sovereign Intelligence, NOW!] — Track 2 "The Builder" · December 2026
  ]
]
#v(0.5em)
#line(length: 100%, stroke: 0.6pt + luma(150))
#v(0.9em)

// ---------- Abstract ----------
#pad(x: 9mm)[
  #align(center)[#text(10.5pt, weight: "bold")[Abstract]]
  #v(0.35em)
  #set text(size: 10pt)
  #set par(leading: 0.62em)
  Autonomous office workflows require LLM agents to reconcile heterogeneous documents, operate internal web portals, and manipulate graphical desktop software under tight latency and API rate-limit budgets. We present *Potato Harness* (V4.7, commit `fa13fa1`), a Python agent harness built on Harbor 0.27.0 that orchestrates three rate-limited models (`V Pro`, `V Flash`, and `V Swift`) inside isolated Docker containers. Rather than relying on unconstrained model loops, Potato delegates deterministic work—multi-format parsing, scan upscaling, coordinate-free OpenCV control detection, schema and source-ID validation, clean-room cross-checking, and quota-aware request scheduling—to Python code while reserving model tokens for reasoning, coding, and decisions. Evaluated on the 100-task Public Test suite of VNPT AI Hackathon 2026 (Track 2), Potato V4.7 achieves *99.4 / 100*, completing all 100 tasks within the 600-second deadline (slowest task: 543 s; mean: 213k tokens/task). To validate generalization without local public graders, we further contribute 13 procedurally generated synthetic Harbor tasks with independent graders alongside 712 offline unit and simulator tests.
]
#v(0.8em)

// ---------- 1. Introduction ----------
= Introduction

Evaluating agentic systems on realistic enterprise workflows exposes failure modes that rarely appear in single-turn benchmarks. In Track 2 ("The Builder") of the VNPT AI Hackathon 2026, all competing teams share the exact same three underlying language models (`V Pro`, `V Flash`, and `V Swift`) behind a rate-limited gateway. Performance is therefore determined strictly by *harness engineering*: how the runtime prepares task context, structures tool execution, verifies intermediate and final outputs, and recovers from partial failures within a 600-second container budget.

Analysis of the 100-task Public Test suite reveals four distinct operational modalities: HTTP web portals (39 tasks), local document and spreadsheet reconciliation (38 tasks), X11 Linux desktop applications (12 tasks), and browser-only GUI environments without shell access (11 tasks). Across these modalities, naive ReAct loops fail primarily due to four recurring bottlenecks: (i) excessive token consumption spent exploring inputs, (ii) Vietnamese diacritic errors on low-resolution scanned documents, (iii) brittle coordinate guessing and irreversible premature clicks in web and desktop UIs, and (iv) silent logic errors in generated code alongside gateway throttling (`HTTP 429`) and stalled streams.

Potato addresses these failure modes through a single architectural principle: *keep deterministic work in code and spend model intelligence only where judgment is required*. The harness spans 32 Python modules (approx. 18,400 lines of code in `kit/potato/`), exposing a zero-flag scored configuration (`potato.final:FinalPotato`).

// ---------- 2. System Architecture ----------
= System Architecture

Potato inherits Harbor's `BaseAgent` interface and interacts with isolated task containers exclusively through Harbor's `exec` and `upload_file` primitives. Figure 1 summarizes the four-phase execution pipeline and multi-model orchestration.

#figure(
  image("../assets/architecture.svg", width: 100%),
  caption: [Overview of the Potato V4.7 harness pipeline across its four execution phases (`Prepare`, `Agent Loop`, `Verify & Guard`, and `Output`), showing model assignments, the `V Flash` pre-action audit gate, and the verification retry loop.],
)

== Four-Phase Execution Pipeline

+ *Prepare.* Before turn 1, Potato classifies each instruction into `file`, `web`, `desktop` (X11), or `browser` GUI based on URL and path cues, activating only the relevant tool surface. It prefetches local files, tables, web listings, or the initial screenshot so the planner starts with structured context. Image-only pages and scans are transcribed via `V Flash` (paired with `V Swift` on small sets ≤ 10 pages). When policy or procedure documents are present, `V Pro` synthesizes a persistent working rule brief citing exact clauses, formulas, and exceptions, with source documents always taking precedence on any conflict.
+ *Agent Loop.* Running for up to 60 turns (bounded by a 550-second soft stop), `V Pro` selects one tool call per turn across shell, persistent Python, scoped HTTP web tools, or OpenCV-numbered GUI actions. For file-only tasks, an independent clean-room `V Pro` solver executes concurrently in the background and writes to an isolated directory to catch silent calculation errors. For web and GUI tasks, a `V Flash` *pre-action audit gate* reviews planned decisions prior to the first irreversible write or approval.
+ *Verify & Guard.* When the planner signals `finish`, deterministic Python checks verify required filenames, readability, target schema, source-grounded IDs, and verbatim fields, returning structured diagnostics up to twice on failure. File tasks are then diffed cell-by-cell against the independent second solver (or reviewed by `V Flash` when no second solver is available). Prior to any revision triggered by a review, Potato snapshots the last complete output directory so a late timeout still restores verified artifacts.
+ *Output.* Verified files and application state persist inside the task container, while `trajectory.json` is flushed incrementally after every step for full auditability.

#figure(
  caption: [Pipeline stages activated per task modality in `FinalPotato`.],
  booktable(
    columns: (28mm, 1fr, 1fr, 1fr, 1fr),
    [Stage], [File], [Web (HTTP)], [Desktop (X11)], [Browser GUI],
    [Prefetch], [Files & scans], [Files + portal pages], [Files + screenshot], [Screenshot only],
    [Rule brief], [Upfront], [Parallel w/ early turns], [Upfront], [None],
    [2nd solver], [Yes], [No], [No], [No],
    [Code checks], [Files, schema, IDs], [Files, IDs + confirmations], [Files, schema, IDs], [Saved JSON report],
    [Audit / diff], [2nd solver or V Flash], [Pre-action V Flash], [Pre-action V Flash], [Pre-action V Flash],
  ),
)

== Multi-Model Routing

Models are resolved dynamically by name from `VNPTAI_MODELS` rather than list position, ensuring `V Pro` remains the primary planner regardless of environment ordering (Table 2).

#figure(
  caption: [Model responsibilities and fallback triggers across the three VNPT models.],
  booktable(
    columns: (20mm, 1fr, 1fr),
    [Model], [Primary Responsibilities], [Activation & Fallback Conditions],
    [*V Pro*], [Main decision loop, direct vision on screens and documents, upfront rule brief, clean-room 2nd code solver], [Primary planner on every turn; policy synthesis; background file solver],
    [*V Flash*], [Scan and image OCR, pre-action & final audit (up to 8 findings), stand-in planner], [Image/scan docs; web/GUI pre-action gate; takes over when `V Pro` stalls > 45 s (60 s on 429) or hits minute limits with < 180 s left],
    [*V Swift*], [Second OCR pass for discrepancy detection; OCR fallback], [Runs alongside `V Flash` on scan sets ≤ 10 pages; fallback if `V Flash` fails],
  ),
)

// ---------- 3. Core Harness Mechanisms ----------
= Core Harness Mechanisms

== Stateful Execution & Context Compaction

Harbor's `exec` launches a fresh shell process per invocation, causing naive agents to repeatedly re-import libraries and re-parse workbooks. Potato solves this via `python_session.py`, which starts a lazy persistent Python interpreter inside the container connected over a local Unix socket; parsed tables, variables, and helper functions survive across turns. To control token growth on long trajectories, `context.py` compacts older tool outputs while preserving recent call/result pairs and full trajectory logs, inspired by observation-masking findings in Lindenbauer et al. (2025). In addition, whenever `V Pro` exceeds 5,000 reasoning tokens in a single turn, the harness interrupts the stream and re-prompts with the partial thought trace for an immediate action, eliminating length-cap truncation failures.

== Document Parsing & Deterministic OCR

Local PDF, DOCX, XLSX, PPTX, EML, archive, SQLite, and CSV inputs are extracted deterministically in code (`documents.py`). For scanned documents and images (`pictures.py`), empirical testing revealed that small Vietnamese text (around 13 px glyph height) suffers high diacritic error rates. Upscaling small scans up to 2× prior to transcription reduced `V Flash` name-and-address error rates on synthetic 13 px Vietnamese documents from *24.7% to 4.0%*. Fixing OCR sampling at `temperature = 0` increased two-run exact-match consistency across 32 test images from *13/32* (default temperature) to *32/32*. On compact scan sets (≤ 10 pages), dual-reading with `V Flash` and `V Swift` surfaces disagreements inline so `V Pro` inspects zoomed crops directly.

== Coordinate-Free Visual Grounding & Scoped Web Tools

For both browser GUI (`gui.local:8000`) and X11 desktop (`import` + `xdotool`) tasks, raw coordinate prediction is brittle across layouts and scroll offsets. Instead, `targets.py` uses classical OpenCV image processing (no external ML models) to locate buttons, inputs, links, dropdowns, menus, checkboxes, and table cells from raw pixels and overlays numbered marks. The planner issues mark-indexed actions (e.g., `click mark 9`), batches up to 20 actions in a single `act` turn, and reads stitched scroll captures (`desktop.py`, `screens.py`). Any unexpected page transition, locked input, or stale mark halts the remaining batch safely.

For HTTP web tasks (`web.py`, `web_reader.py`), Potato prefetches multi-page listings into structured tables, strictly restricts requests to hosts named in the task instruction, strips session cookies from tool outputs, extracts form field prefixes, and guards against duplicate `POST` submissions unless explicitly confirmed.

== Verification, Cross-Checking & Snapshotting

Code execution succeeding with exit code 0 does not guarantee numerical or semantic correctness. Potato layers three defenses: (i) deterministic validators (`verify.py`, `shape.py`, `codes.py`, `quotes.py`) verifying output existence, schema conformity, source-grounded IDs, and verbatim strings; (ii) an independent clean-room `V Pro` solver (`second.py`) for file tasks whose cell values are diffed against the primary output (including LibreOffice formula evaluation); and (iii) safe output snapshotting (`kept.py`), which copies the last complete artifact directory before any review-driven edits so a late timeout never destroys a valid result.

== Rate-Limit Pacing & Fault Tolerance

Table 3 summarizes the runtime guardrails implemented in `model_calls.py` and `safety.py`. Non-critical helper modules are isolated so an auxiliary exception never aborts the main trial, and once verified outputs exist, unrecoverable gateway errors exit cleanly to preserve scoreable state.

#figure(
  caption: [Runtime guardrails and failure-recovery policies in Potato V4.7.],
  booktable(
    columns: (44mm, 1fr),
    [Constraint / Failure Mode], [Harness Mitigation],
    [600 s task deadline], [Soft-stops at 550 s so saved files and state remain gradeable],
    [Max 5 concurrent requests], [Caps in-flight calls at 4 to leave headroom for cancelled requests],
    [Per-model RPM / TPM caps], [Paces HTTP 429 retries; rotates to `V Flash` on prolonged `V Pro` throttling or < 180~s remaining],
    [Stalled / silent gateway], [Hedges requests after 10–50 s of silence (up to 3 copies, first valid response wins)],
    [Offline read-only container], [Pre-installs all dependencies and Excel wheels; writes only to log directory],
  ),
)

// ---------- 4. Synthetic Evaluation & Offline Simulation ----------
= Synthetic Evaluation & Offline Simulation

Because the official Public-100 dataset shipped without local graders and daily API quotas constrained rapid iteration, we constructed three complementary layers of synthetic evaluation:

- *13-Task Synthetic Harbor Benchmark (`benchmarks/synthetic/`):* Procedurally generated end-to-end tasks (`make.py`) spanning 5 File, 5 Web (HTTP), and 3 GUI/Desktop workflows. Each task bundles its own container environment, Vietnamese policy documents, reference oracle solution, independent grader (`grade.py`/`gold.json`), and anti-leakage checks to evaluate generalization beyond Public-100.
- *In-Memory Browser & Desktop Simulators (`tests/`):* `fake_browser.py` and `fake_window.py` simulate multi-page web portals and OpenCV-rendered Tkinter windows in RAM, powering *712 offline unit and integration tests* (CI runtime about 2 minutes on Linux) that verify duplicate-approval blocking, stale-mark rejection, multi-tab state, and recovery paths with zero API cost.
- *OCR Ablation & Round 2 Sandbox Simulator (`round2/simulate.py`):* Synthetic 13 px Vietnamese scans quantified OCR upscaling and temperature settings, while `round2/simulate.py` reproduced the offline, read-only, uid-65534, concurrency-capped Round 2 container constraints locally.

// ---------- 5. Experimental Results ----------
= Experimental Results

Table 4 tracks official Public-100 progression across major harness iterations, and Table 5 breaks down token consumption across the four task categories on the best scored run (V4.7, `fa13fa1`).

#figure(
  caption: [Official Public-100 score progression (one run per task per submitted batch).],
  booktable(
    columns: (18mm, 20mm, 18mm, 18mm, 1fr),
    align: (left, left, center, right, left),
    [Version], [Commit], [Workers], [Score], [Key Architectural Change],
    [V4.3], [`b50c0cc`], [`-n 4`], [90.7], [First full scored Public-100 batch],
    [V4.5], [`b425cac`], [`-n 3`], [98.3], [Independent 2nd solver, cross-checks, error recovery],
    [V4.6], [`e7629ec`], [`-n 1`], [96.8], [Expanded file parsers & GUI audit under stricter per-model rate limits],
    [V4.7], [`3ae3951`], [`-n 3`], [96.8], [Contended for `V Pro` minute quota (12,018 s wait; 112 `V Flash` fallbacks)],
    [*V4.7*], [*`fa13fa1`*], [*`-n 1`*], [*99.4*], [*GUI audit fixes, output snapshots & per-model 429 recovery (3,014 s wait; 19 fallbacks)*],
  ),
)

On the 99.4 batch, all 100 tasks finished within the 600-second deadline (slowest task: *543 s*), consuming *21.3M total tokens* (mean *213k*, median *163k* per task). Comparing #box(`-n 3`) vs. #box(`-n 1`) under per-model throttling confirmed that sequential execution cut quota wait time by 4× (from 12,018 s to 3,014 s) and reduced `V Flash` fallback turns from 112 to 19.

#figure(
  caption: [Public-100 task distribution (team-analyzed) and mean token consumption on the 99.4 V4.7 run.],
  booktable(
    columns: (38mm, 20mm, 34mm, 1fr),
    align: (left, right, right, left),
    [Task Category], [Tasks], [Mean Tokens / Task], [Dominant Cost & Verification Profile],
    [Web (HTTP)], [39], [289k], [Multi-page portal prefetch, attachments & pre-action audit],
    [File], [38], [181k], [Scan OCR, stateful Python & clean-room 2nd solver diff],
    [Desktop (X11)], [12], [103k], [OpenCV Tk marks, batched `act` & local file export],
    [Browser GUI], [11], [177k], [Stitched scroll screenshots, OpenCV marks & JSON report],
    [*All tasks*], [*100*], [*213k (median 163k)*], [*100/100 completed within 600~s (max 543~s)*],
  ),
)

In 15 Round 2 simulator trials (V4.5 under identical container packaging), peak concurrency remained capped at 4 requests, peak gateway throughput reached 14 RPM / 125k TPM, and peak RSS memory across 9 measured runs was *323 MB* (well within the 4 GB ceiling).

*Evaluation scope.* Each scored Public-100 batch executed once per task; three-run variance was not measured. A subsequent revision (`b5b9cdd`) scored 98.6 on a single Public-100 batch; because each revision ran once, the 0.8-point difference lies within run-to-run variance, and `main` pins the 99.4 harness (`fa13fa1`).

// ---------- 6. Implementation, Dependencies & Integrity ----------
= Implementation, Dependencies & Integrity

Potato reuses only Harbor's `BaseAgent` interface and gateway-connection boilerplate from `Terminus-2`. All 32 modules (approx. 18.4k LOC) in `kit/potato/` were developed by the team. Table 6 lists direct open-source dependencies; `round2/constraints.txt` pins all 116 transitive packages for reproducible `linux/amd64` Docker builds with zero GPL packages. Container-provided system utilities invoked directly include Poppler (`pdftotext`/`pdftoppm`), ImageMagick (`import`), `xdotool`, and LibreOffice.

#figure(
  caption: [Direct open-source dependencies bundled in the Potato V4.7 container image.],
  booktable(
    columns: (36mm, 18mm, 38mm, 1fr),
    [Package], [Version], [License], [Role in Harness],
    [Harbor], [0.27.0], [Apache-2.0], [Base agent interface, container exec/upload, trajectory logs],
    [openai (Python)], [3.76.1], [Apache-2.0], [OpenAI-compatible client targeting VNPT AI gateway],
    [httpx], [0.29.0], [BSD-3-Clause], [Timeout and streaming transport error handling],
    [pydantic], [2.14.4], [MIT], [Harness configuration validation],
    [numpy], [2.5.5], [BSD-3-Clause / MIT / Zlib], [Image array operations for screen processing],
    [opencv-python-headless], [4.14.0.94], [Apache-2.0 (FFmpeg LGPL-2.1)], [Visual control detection, scroll stitching, 2× upscaling],
    [openpyxl, et_xmlfile], [3.1.5, 2.0.0], [MIT], [Offline Excel wheels uploaded into task containers],
    [Python], [3.12], [PSF-2.0], [Base runtime (`python:3.12-slim-bookworm`)],
  ),
)

*Compliance & integrity.* All model invocations target exclusively `V Pro`, `V Flash`, and `V Swift` through the organizer gateway using runtime-injected credentials (zero hardcoded keys), recording model names and response IDs in `trajectory.json`. Visual control detection uses pure OpenCV image processing with no external ML models. The codebase contains zero task IDs, hardcoded answers, or task-specific branches; network access is strictly scoped to the gateway and task-specified hosts (`LITELLM_LOCAL_MODEL_COST_MAP=True` disables Harbor's transitive `litellm` remote price-table fetch).

// ---------- References ----------
#heading(numbering: none)[References]
#set text(size: 9.8pt)
#set par(hanging-indent: 1.5em, leading: 0.58em, spacing: 0.55em)

Yao, S., Zhao, J., Yu, D., Du, N., Shafran, I., Narasimhan, K., & Cao, Y. (2023). ReAct: Synergizing Reasoning and Acting in Language Models. _ICLR 2023_, arXiv:2210.03629.

Wang, X., Chen, Y., Yuan, L., Zhang, Y., Li, Y., Peng, H., & Ji, H. (2024). Executable Code Actions Elicit Better LLM Agents (CodeAct). _ICML 2024_, arXiv:2402.01030.

Lindenbauer, T., et al. (2025). The Complexity Trap: Simple Observation Masking Is as Effective as LLM Summarization for Agent Context Management. arXiv:2508.21433.

Harbor Framework Contributors (2026). Harbor: Containerized Evaluation and Execution Framework for AI Agents (v0.27.0). #link("https://github.com/harbor-framework/harbor")[`github.com/harbor-framework/harbor`].
