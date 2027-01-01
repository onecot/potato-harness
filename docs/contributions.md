# Team & Individual Contributions

This document separates team-level results from individual engineering ownership, grounded in the `main` git history (commit `fa13fa1` for the scored harness, `24662dd` for tests/CI/demo). It is structured for technical reviews and accurate resume/CV attribution.

## Team Overview

**Project:** Potato Harness — Python AI Agent Harness ([VNPT AI Hackathon 2026: Sovereign Intelligence, NOW! — Track 2 "The Builder"](https://vnptai.io/sovereign-intelligence-now), Dec 23–30, 2026).

| Member | GitHub | Role | Commits on `main` | Primary Ownership |
|---|---|---|---|---|
| **Lê Minh Tân** | [`@onecot`](https://github.com/onecot) | Co-author · Core Harness, Tooling, GUI Grounding, Synthetic Eval & Resilience | 44+ | Agent loop foundation (V1–V3), stateful Python, initial web/desktop & OpenCV grounding, GUI audit & reliability fixes, gateway 429 fallback, 13 synthetic Harbor benchmark tasks, quota tracking, offline demo, CI & technical report |
| **Nguyễn Đăng Quốc Thịnh** | [`@vngthin`](https://github.com/vngthin) | Co-author · Multi-Model Pipeline, OCR/Docs, Verification & Packaging | 105 | Prefetch/OCR pipeline, dual-model reading, rule brief, independent 2nd solver, deterministic validators, deep GUI/Tk/web expansion, request hedging, `FinalPotato` & Round 2 Docker packaging/simulator |

---

## Individual Ownership Breakdown

### Lê Minh Tân (`@onecot`)

- **Core agent loop & persistent execution ([`agent.py`](../kit/potato/agent.py), [`context.py`](../kit/potato/context.py), [`python_session.py`](../kit/potato/python_session.py), [`tools.py`](../kit/potato/tools.py), [`outputs.py`](../kit/potato/outputs.py)):**
  - Built the initial Harbor-based agent loop from V1.1 through V3.3 (`c51c6df` → `e0da3f8`), cutting token usage on the D2 Excel benchmark from 41.4k (`Terminus-2`) to 16.9k tokens.
  - Implemented lazy, persistent Python execution inside the task container over a local Unix socket (`4f81cc9`), allowing the agent to reuse parsed tables and imports across turns.
  - Designed turn-budget management, history compaction (`a0ce7dd`), length-truncation recovery (`1be29d9`), paginated PDF reading (`79b5ab1`), image observations (`f54f367`), and missing-output / task-plan tracking (`a4e2d90`, `6cf6e8a`, `4a4fae6`).
- **Structured web, desktop & OpenCV visual grounding ([`web.py`](../kit/potato/web.py), [`web_reader.py`](../kit/potato/web_reader.py), [`desktop.py`](../kit/potato/desktop.py), [`targets.py`](../kit/potato/targets.py)):**
  - Created the initial structured HTTP web reader (`e0da3f8`), X11 and HTTP desktop tools (`926e2b2`, `e465278`), and OpenCV visual target grounding + post-action visual feedback (`49ae8d2`).
  - Built the V4.6–V4.7 GUI reliability and audit upgrades: screen page transcription and pre-action GUI audit gate (`fca0b75`, `b5acb14`, `a6b6dcd`), multi-tab browser & hover stability (`c6458f3`), skipping redundant re-transcription of unchanged pages (`e7629ec`), and web form field prefix resolution (`6cb289a`).
- **Verification, vision extraction & gateway resilience ([`verify.py`](../kit/potato/verify.py), [`vision.py`](../kit/potato/vision.py), [`model_calls.py`](../kit/potato/model_calls.py), [`second.py`](../kit/potato/second.py)):**
  - Built pre-finish structural output verification (`dbe755a`) and opt-in `V Flash` document fact extraction (`d86cc4a`).
  - Hardened streaming and rate-limit recovery: separated stream refusals from transient outages (`a30c903`, `fa8cf45`, `1d10779`), enabled `V Flash` fallback while `V Pro` is minute-throttled (`b92c4b2`), and fixed daily-quota recovery once `V Pro` answers again (`fa13fa1` — the 99.4/100 commit).
  - Fixed second-solution diffing for renamed Excel sheets and nested record ordering (`36fdf6c`, `f4c3bc3`).
- **Synthetic evaluation, developer tooling, CI & documentation ([`benchmarks/synthetic/`](../benchmarks/synthetic/README.md), [`scripts/vnpt_quota.py`](../scripts/vnpt_quota.py), [`scripts/number_controls.py`](../scripts/number_controls.py), [`.github/workflows/tests.yml`](../.github/workflows/tests.yml), [`docs/`](.)):**
  - Designed and built the 13-task synthetic Harbor benchmark suite (5 File, 5 Web, 3 GUI/Desktop) with procedural generators (`make.py`), oracle solutions, independent graders, and anti-leakage checks to validate generalization beyond Public-100.
  - Built the local SQLite VNPT token usage tracker (`ee06621`, `f64b381`), standalone offline OpenCV control-detection demo (`c005cd1`), cross-platform test fixes & GitHub Actions CI (`13df589`, `8e2a4a3`, `24662dd`), and the technical report (`b08e12f`).

### Nguyễn Đăng Quốc Thịnh (`@vngthin`)

- **Prefetch, document parsing & OCR pipeline ([`prefetch.py`](../kit/potato/prefetch.py), [`documents.py`](../kit/potato/documents.py), [`pictures.py`](../kit/potato/pictures.py), [`brief.py`](../kit/potato/brief.py)):**
  - Built ahead-of-time prefetching for files, scans, and web sites (`afb24a4`, `22ed265`), broad multi-format parsing (`375632e`, `5522f9f`), upfront rule-brief synthesis (`c9f20bc`), 2x scan upscaling (`792f6c8`), temperature-0 deterministic OCR (`8c9c260`), and dual-model (`V Flash` + `V Swift`) double-reading.
- **Cross-verification, validators & safety nets ([`second.py`](../kit/potato/second.py), [`audit.py`](../kit/potato/audit.py), [`codes.py`](../kit/potato/codes.py), [`quotes.py`](../kit/potato/quotes.py), [`shape.py`](../kit/potato/shape.py), [`kept.py`](../kit/potato/kept.py), [`safety.py`](../kit/potato/safety.py)):**
  - Built the independent background second-solution solver (`0791e78`, `1a999ba`), independent reviewer (`ad83581`), source-ID / exact-quote / schema validators (`b3ba256`, `8778309`, `2cae8d3`), output snapshotting before risky revisions (`261c22e`), and per-helper fault isolation (`1c7c553`).
- **Deep GUI/web expansion & offline test simulators ([`desktop.py`](../kit/potato/desktop.py), [`screens.py`](../kit/potato/screens.py), [`targets.py`](../kit/potato/targets.py), [`web_reader.py`](../kit/potato/web_reader.py), [`dates.py`](../kit/potato/dates.py), [`calculator.py`](../kit/potato/calculator.py)):**
  - Expanded OpenCV control detection and Tkinter/browser support (menus, trees, dropdowns, date pickers, empty table cells, scroll stitching, multi-theme Tk widgets), duplicate-submission guards, and fake browser/desktop test suites.
- **Multi-model scheduler & Round 2 Docker packaging ([`model_calls.py`](../kit/potato/model_calls.py), [`final.py`](../kit/potato/final.py), [`round2/`](../round2)):**
  - Built the concurrent request scheduler, request hedging, thinking-token cutoff (`e1dd371`, `a7256d8`, `7400885`), `FinalPotato` scored configuration, offline Excel wheel bundling, and Round 2 `linux/amd64` packaging + rate-limit simulator (`67b4575`).

---

## Team-Level Results (Shared Across the Team)

Attribute the following metrics to the **two-person team** (`@onecot` and `@vngthin`), not solely to a single member:

- **99.4 / 100** official Public Test score (V4.7, `fa13fa1`), improving from **90.7** (V4.3) and **98.3** (V4.5).
- **100 / 100** tasks completed within the 600-second deadline (slowest: 543 s; 21.3M total tokens, 213k mean/task).
- **712 offline unit/integration tests** passing on Linux CI with fake browser and desktop simulators.
