<div align="center">
  <img src="assets/potato-logo.svg" alt="Potato logo" width="110" />
  <h1>Potato Harness</h1>
  <p>
    A Python AI agent harness for automating document, web, and desktop tasks inside Docker.<br />
    Built for <a href="https://vnptai.io/sovereign-intelligence-now">VNPT AI Hackathon 2026: Sovereign Intelligence, NOW!</a> (Track 2 "The Builder").
  </p>
  <p>
    <a href="docs/architecture.md">Architecture</a> ·
    <a href="docs/technical_report.pdf">Technical Report (PDF)</a> ·
    <a href="docs/usage.md">Usage</a> ·
    <a href="docs/contributions.md">Contributions</a>
  </p>
  <p>
    <a href="https://github.com/onecot/potato-harness/actions/workflows/tests.yml"><img src="https://github.com/onecot/potato-harness/actions/workflows/tests.yml/badge.svg" alt="Tests" /></a>
    <a href="#result"><img src="https://img.shields.io/badge/Public--100-99.4%20%2F%20100-1d4ed8?style=flat" alt="Public-100: 99.4 / 100" /></a>
    <img src="https://img.shields.io/badge/Python-3.12-3776ab?style=flat" alt="Python 3.12" />
    <a href="#testing--repository"><img src="https://img.shields.io/badge/Offline%20Tests-712-047857?style=flat" alt="712 Offline Tests" /></a>
    <a href="benchmarks/synthetic/README.md"><img src="https://img.shields.io/badge/Synthetic%20Suite-13%20tasks-111827?style=flat" alt="13 Synthetic Tasks" /></a>
  </p>
</div>

## Problem & constraints

Given a Vietnamese office instruction inside an isolated Docker container, the agent must complete multi-step work across files, web portals, or desktop apps—graded strictly on final files and application state. All teams share the same fixed models; only the harness is evaluated.

| Constraint | Specification |
|---|---|
| **Models (fixed, no external AI)** | `V Pro` (64K ctx) · `V Flash` (128K ctx) · `V Swift` (64K ctx) — text, vision & tool calling; max 8,192 output tokens/turn (incl. reasoning) |
| **Runtime & hardware** | 600 s/task · 2 vCPU, 4 GB RAM, no GPU · offline read-only harness container |
| **Gateway rate limits** | Max 5 concurrent requests · per-model TPM caps (6:5:4 across Flash / Swift / Pro, non-transferable) |
| **Public-100 task mix** *(team-analyzed)* | 39 Web (HTTP) · 38 File · 12 Desktop (X11) · 11 Browser GUI *(no shell/Python)* |

## Architecture

![Potato V4.7 harness architecture](assets/architecture.png)

- **Prepare:** classifies the task, prefetches files/web/screens, runs 2× `temp=0` dual-model OCR (`V Flash` + `V Swift`), and extracts policy rules (`V Pro`).
- **Agent loop:** `V Pro` executes shell, persistent Python, scoped HTTP web, and OpenCV visual grounding; `V Flash` audits before irreversible writes and takes over on stalls or rate limits.
- **Verify & guard:** runs deterministic file/schema/ID checks, cross-checks file tasks against a second solver, and snapshots outputs before revisions.

Full design details and trade-offs: [docs/architecture.md](docs/architecture.md) · [docs/technical_report.pdf](docs/technical_report.pdf).

## Result

| Metric | Potato V4.7 ([`fa13fa1`](https://github.com/onecot/potato-harness/commit/fa13fa110b536a61baf0959fac4068694dab2251)) |
|---|---|
| **Public-100 score** | **99.4 / 100** *(single run)* |
| **Completion** | **100 / 100** within 600 s *(slowest: 543 s)* |
| **Token usage** | **213k** mean / **163k** median per task *(21.3M total)* |

Version progression (`90.7 → 98.3 → 99.4`) and per-category token breakdown are documented in [docs/architecture.md](docs/architecture.md#4-public-100-evaluation--progression).

## Synthetic demos

Self-created synthetic examples covering all four modalities (no competition data included):

| File · OCR & 2nd-solver diff | Web (HTTP) · Prefetch & pre-action audit |
|---|---|
| ![Synthetic file OCR and second-solver diff](assets/demo-file-ocr.png) | ![Synthetic web prefetch and pre-action audit](assets/demo-web-audit.png) |
| **Desktop (X11) · OpenCV Tk marks (`13` detected)** | **Browser GUI · OpenCV marks (`15` detected, runnable)** |
| ![Synthetic X11 Tk window with 13 numbered controls](assets/demo-desktop.png) | ![Synthetic browser payment page with 15 numbered controls](assets/numbered-controls.png) |

Run the offline OpenCV control detector ([`scripts/number_controls.py`](scripts/number_controls.py)) locally — no API key, Docker, or starter kit needed:

```bash
PYTHONPATH=kit uv run --python 3.12 --with-requirements requirements-gui.txt scripts/number_controls.py
```

## Testing & repository

Run all **712 offline tests** (~2 min on Linux; install `poppler-utils` for PDF rendering; macOS skips 3 Linux memory-limit tests):

```bash
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -r round2/requirements.txt -c round2/constraints.txt kit/potato/wheels/*.whl
PYTHONPATH=kit python -m unittest discover -s tests
```

Running full tasks requires the competition starter kit and a VNPT AI key ([docs/usage.md](docs/usage.md)). For self-authored end-to-end tasks with local graders, see [`benchmarks/synthetic/`](benchmarks/synthetic/README.md).

| Path | Content |
|---|---|
| [`kit/potato/`](kit/potato) | Agent harness (~18.4k LOC) — start with [`agent.py`](kit/potato/agent.py) and [`final.py`](kit/potato/final.py) |
| [`benchmarks/synthetic/`](benchmarks/synthetic/README.md) | 13 synthetic Harbor tasks (5 File, 5 Web, 3 GUI) with generators & graders |
| [`tests/`](tests) | 712 offline tests with fake browser & desktop simulators |
| [`round2/`](round2) | Docker image, packaging & contest rate-limit simulator |
| [`docs/`](docs) | [Architecture](docs/architecture.md), [technical report](docs/technical_report.pdf), [usage](docs/usage.md), [contributions](docs/contributions.md) |

---

Built by [@onecot](https://github.com/onecot) and [@vngthin](https://github.com/vngthin) (Dec 2026) on [Harbor](https://github.com/harbor-framework/harbor) · [Contributions](docs/contributions.md). Bundles `openpyxl` and `et_xmlfile` (MIT).
