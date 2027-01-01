# Potato V4.7 Architecture

Potato is a Python agent harness (~18.4k LOC across 32 modules in [`kit/potato/`](../kit/potato)) built on [Harbor](https://github.com/harbor-framework/harbor) 0.27.0 for **[VNPT AI Hackathon 2026: Sovereign Intelligence, NOW! — Track 2 "The Builder"](https://vnptai.io/sovereign-intelligence-now)**.

Every task runs inside an isolated Docker container with a 600-second deadline and access to three rate-limited VNPT models (`V Pro`, `V Flash`, `V Swift`). Potato keeps deterministic work (file I/O, OCR prep, control detection, schema checks, budget pacing) in Python code so model tokens go exclusively to reasoning, coding, and decisions.

![Potato V4.7 multi-model execution pipeline](../assets/architecture.png)

## 1. Execution Pipeline by Task Type

Potato classifies each instruction into one of four modes (`file`, `web`, `desktop` X11, or `browser` GUI) from URLs and file paths in the prompt, then runs up to seven stages:

| Stage | File | Web (HTTP) | Desktop (X11) | Browser GUI |
|---|---|---|---|---|
| 1. Classify | Prompt path/URL cues | Prompt URL cues | Prompt X11 cues | `gui.local:8000` cues |
| 2. Prefetch ([`prefetch.py`](../kit/potato/prefetch.py), [`documents.py`](../kit/potato/documents.py)) | Files, tables, scans | Files + web pages/forms | Files + initial screenshot | Initial screenshot |
| 3. Rule brief ([`brief.py`](../kit/potato/brief.py)) | Upfront `V Pro` brief | Parallel with early turns | Upfront `V Pro` brief | — |
| 4. Main loop ([`agent.py`](../kit/potato/agent.py)) | Shell, stateful Python, file tools | + Scoped HTTP web tools | + OpenCV GUI tools | GUI tools + calculator + report |
| 4b. Background solver ([`second.py`](../kit/potato/second.py)) | Independent `V Pro` solver | — | — | — |
| 5. Deterministic checks ([`verify.py`](../kit/potato/verify.py), [`shape.py`](../kit/potato/shape.py), [`codes.py`](../kit/potato/codes.py), [`quotes.py`](../kit/potato/quotes.py)) | Files, schema, IDs, quotes | + Missing confirmations | Files, schema, IDs, quotes | Saved report check |
| 6. Cross-check / audit ([`audit.py`](../kit/potato/audit.py), [`kept.py`](../kit/potato/kept.py)) | Diff vs. 2nd solver (or `V Flash`) | Pre-action `V Flash` audit | Pre-action `V Flash` audit | Pre-action `V Flash` audit |

## 2. Multi-Model Roles

Models are resolved by name from `VNPTAI_MODELS` rather than list order:

| Model | Role | Trigger |
|---|---|---|
| **V Pro** | Main decision loop, direct vision on screens/docs, rule brief, independent 2nd code solver | Primary model for every turn and background file solver |
| **V Flash** | Scan/image OCR, pre-action & final audit (up to 8 findings), stand-in fallback | Scans; web/GUI pre-action gate; takes over if `V Pro` stalls > 45 s (60 s on 429) or hits rate limits with < 180 s left |
| **V Swift** | Dual-read OCR cross-check; OCR fallback | Reads small scan sets (≤ 10 pages) alongside `V Flash` so discrepancies are surfaced for `V Pro` zoom-in |

## 3. Core Engineering Mechanisms

- **Stateful Python over Unix socket ([`python_session.py`](../kit/potato/python_session.py)):** Harbor starts a fresh shell per `exec` call. Potato maintains a lazy, persistent Python interpreter inside the container over a local Unix socket so parsed tables, helpers, and imports survive across turns.
- **Deterministic OCR & document parsing ([`documents.py`](../kit/potato/documents.py), [`pictures.py`](../kit/potato/pictures.py)):** Parses PDF, DOCX, XLSX, PPTX, EML, archives, SQLite, and CSV in code. Upscaling small scans up to 2x reduced `V Flash` transcription errors on 13-pixel synthetic Vietnamese names/addresses from **24.7% to 4.0%**. Running OCR at `temperature=0` produced **32/32 identical repeat reads** (vs. 13/32 at default temperature).
- **Coordinate-free visual grounding ([`targets.py`](../kit/potato/targets.py), [`desktop.py`](../kit/potato/desktop.py), [`screens.py`](../kit/potato/screens.py)):** OpenCV detects buttons, inputs, links, dropdowns, menus, and table cells directly from pixels and draws numbered pink marks. The model references marks (`{"action": "click", "mark": 9}`) instead of raw coordinates, chains up to 20 actions in one `act` turn, stitches scrolled pages, and stops a batch early whenever a screen transition or locked control is detected.
- **Scoped web automation ([`web.py`](../kit/potato/web.py), [`web_reader.py`](../kit/potato/web_reader.py)):** Restricts HTTP calls to hosts named in the task, strips auth cookies from tool outputs, extracts tables/forms/attachments, and guards against duplicate submissions and missing form field prefixes.
- **Context & reasoning budgets ([`context.py`](../kit/potato/context.py), [`model_calls.py`](../kit/potato/model_calls.py)):** Compacts older tool outputs while keeping recent pairs and full trajectory logs intact. Interrupts `V Pro` thinking past ~5,000 tokens and prompts an immediate action to prevent length-cap truncation.
- **Verification, snapshots & fault isolation ([`verify.py`](../kit/potato/verify.py), [`second.py`](../kit/potato/second.py), [`kept.py`](../kit/potato/kept.py), [`safety.py`](../kit/potato/safety.py)):** Before `finish`, code checks required files, output schema, source-grounded IDs, and verbatim fields; file tasks diff against an independent clean-room solver. Whenever a review triggers revision, Potato snapshots the last complete output so a late timeout still restores verified work. Helper failures degrade gracefully instead of crashing the trial.
- **Gateway resilience ([`model_calls.py`](../kit/potato/model_calls.py)):** Soft-stops at 550 s (of 600 s), caps concurrency at 4 in-flight requests, hedges silent requests after 10–50 s (up to 3 copies, first response wins), separates stream refusals from outages, and rotates to `V Flash` on prolonged `V Pro` throttling.

## 4. Public-100 Evaluation & Progression

### Best Public-100 Scores

| Version | Commit | Parallelism | Score | Notes |
|---|---|---|---|---|
| V4.3 | `b50c0cc` | `-n 4` | 90.7 | First full Public-100 submission |
| V4.5 | `b425cac` | `-n 3` | 98.3 | Independent 2nd solver, cross-checks, error recovery |
| V4.6 | `e7629ec` | `-n 1` | 96.8 | Expanded file formats & GUI audit after stricter per-model rate limits |
| V4.7 | `3ae3951` | `-n 3` | 96.8 | Contended for `V Pro` per-minute quota (12,018 s wait; 112 `V Flash` fallbacks) |
| **V4.7** | **`fa13fa1`** | **`-n 1`** | **99.4** | **100/100 finished within deadline; 3,014 s quota wait; 19 `V Flash` fallbacks** |

### Token Usage Breakdown (`fa13fa1`, 99.4 Public Test Run)

Total: **21.3M tokens** across 100 tasks (mean **213k**, median **163k**; slowest task **543 / 600 s**).

| Task Type | Tasks | Mean Tokens / Task |
|---|---|---|
| Web (HTTP) | 39 | 289k |
| File | 38 | 181k |
| Desktop (X11) | 12 | 103k |
| Browser GUI | 11 | 177k |

### Milestone Timeline (Dec 23–30, 2026)

| Milestone | Key Addition |
|---|---|
| **V0–V1** | Harbor baseline (`Terminus-2` 41.4k tokens on D2) → minimal Potato loop (16.9k tokens, 1.0 score) |
| **V2a** | Image observations, turn/history compaction, paginated PDF reader, Unix-socket stateful Python, output/plan tracking |
| **V2b** | X11 & HTTP desktop tools, OpenCV visual grounding & screenshot diff feedback |
| **V3** | Length-truncation recovery, pre-finish output verification, structured `web_get` reader |
| **V4.0–V4.3** | Budget checkpoints, post-write verification, delivery planning, PDF page rendering & bounded file copy |
| **V4.4–V4.5** | Second-solution cross-check, code/ID & quote validators, dual-model OCR, `FinalPotato`, Docker Round 2 packaging & simulator |
| **V4.6–V4.7** | 2x scan upscaling, temp-0 OCR, GUI audit gate, multi-tab/X11 fixes, output snapshotting, per-model 429 fallback & quota recovery (**99.4/100**) |

## 5. Synthetic Evaluation & Offline Simulation

Because the 100-task Public Test shipped without local graders and API quotas were tightly capped, we built three layers of synthetic evaluation:

- **13 synthetic Harbor benchmark tasks ([`benchmarks/synthetic/`](../benchmarks/synthetic/README.md)):** Procedurally generated tasks (`make.py`) with oracle solutions, independent graders (`grade.py`/`gold.json`), and anti-leakage checks across 5 File, 5 Web, and 3 GUI/Desktop scenarios.
- **In-memory UI & web simulators ([`tests/fake_browser.py`](../tests/fake_browser.py), [`tests/fake_window.py`](../tests/fake_window.py)):** Drive 712 fast offline unit/integration tests covering duplicate-approval blocking, stale mark rejection, multi-tab navigation, and Tkinter widgets with zero API cost.
- **Synthetic 13 px OCR ablation & Round 2 simulator ([`kit/potato/pictures.py`](../kit/potato/pictures.py), [`round2/simulate.py`](../round2/simulate.py)):** Quantified 2× scan upscaling (24.7% → 4.0% error rate), `temp=0` repeatability (32/32), and offline container/rate-limit headroom before submission.
