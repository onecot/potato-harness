<div align="center">
  <img src="assets/potato-logo.svg" alt="Potato logo" width="110" />
  <h1>Potato Harness</h1>
  <p>
    A Python AI agent harness for automating document, web, and desktop tasks inside Docker.<br />
    Built for <a href="https://vnptai.io/sovereign-intelligence-now">VNPT AI Hackathon 2026: Sovereign Intelligence, NOW!</a> (Track 2 "The Builder") — <strong>99.4 / 100</strong> Public Test.
  </p>
  <p>
    <a href="docs/architecture.md">Architecture</a> ·
    <a href="docs/technical_report.pdf">Technical Report (PDF)</a> ·
    <a href="docs/usage.md">Usage</a> ·
    <a href="docs/contributions.md">Contributions</a>
  </p>
  <a href="https://github.com/onecot/potato-harness/actions/workflows/tests.yml"><img src="https://github.com/onecot/potato-harness/actions/workflows/tests.yml/badge.svg" alt="Tests" /></a>
</div>

## How it works

![Potato V4.7 harness architecture](assets/architecture.png)

- **Prepare:** classifies the task (`file`, `web`, `X11`, `GUI`), prefetches files, web pages, and screenshots, runs dual-model OCR (`V Flash` + `V Swift`), and extracts rules from policy docs (`V Pro`).
- **Agent loop:** `V Pro` runs a multi-turn tool-use loop—shell, persistent Python, scoped HTTP web, and OpenCV visual grounding—with `V Flash` as a pre-action audit gate on irreversible writes and fallback on rate limits.
- **Verify & guard:** runs code checks on output files, schemas, and source IDs, cross-checks file tasks against a second solver, and snapshots outputs before revisions. See [docs/architecture.md](docs/architecture.md).

## Benchmark

Evaluated on the 100-task Public Test (10-minute Docker tasks over Vietnamese documents, web apps, and desktop software).

### Public-100 task breakdown (team-analyzed)

| Category | Tasks | Mean Tokens | Typical Task & Harness Safeguards |
|---|---:|---:|---|
| **Web (HTTP)** | 39 | 289k | Inspect portal records & attachments, apply policy rules, submit actions · *site prefetch, scoped HTTP, `V Flash` pre-action audit, duplicate guard* |
| **File** | 38 | 181k | Reconcile spreadsheets, docs, and scans against rules; export CSV/XLSX/JSON · *2× `temp=0` dual OCR, stateful Python, 2nd-solver diff* |
| **Desktop (X11)** | 12 | 103k | Operate Linux/Tkinter desktop apps alongside local files · *`import`/`xdotool`, OpenCV numbered marks, multi-step `act`, pre-action audit* |
| **Browser GUI** | 11 | 177k | Browser-only app (`gui.local:8000`, no shell/Python) + JSON report · *scroll stitching, OpenCV marks, sandboxed calculator, audit gate* |

### Score progression

| Version | Public-100 | Key Change |
|---|---:|---|
| V4.3 | 90.7 | First scored batch |
| V4.5 | 98.3 | Independent second solver, cross-checks, error recovery |
| V4.6 | 96.8 | Broader file formats & GUI audit under stricter per-model rate limits |
| **V4.7** | **99.4** | GUI reliability, output snapshots & per-model 429 fallback |

100/100 completed within 600 s (max 543 s) · 213k avg tokens/task · single run per version · harness matches [`fa13fa1`](https://github.com/onecot/potato-harness/commit/fa13fa110b536a61baf0959fac4068694dab2251). [Full breakdown →](docs/architecture.md#4-public-100-evaluation--progression)

## Synthetic demos

Self-created synthetic examples covering all four task categories (no competition data included):

| File · OCR & 2nd-solver diff | Web (HTTP) · Prefetch & pre-action audit |
|---|---|
| ![Synthetic file OCR and second-solver diff](assets/demo-file-ocr.png) | ![Synthetic web prefetch and pre-action audit](assets/demo-web-audit.png) |
| **Desktop (X11) · OpenCV Tk marks (`13` detected)** | **Browser GUI · OpenCV marks (`15` detected, runnable)** |
| ![Synthetic X11 Tk window with 13 numbered controls](assets/demo-desktop.png) | ![Synthetic browser payment page with 15 numbered controls](assets/numbered-controls.png) |

Run the offline OpenCV control detector ([`scripts/number_controls.py`](scripts/number_controls.py)) locally on [`assets/payment-requests.png`](assets/payment-requests.png) — no LLM key, Docker, or starter kit needed:

```bash
PYTHONPATH=kit uv run --python 3.12 --with-requirements requirements-gui.txt scripts/number_controls.py
```

## Testing

Run all **712 offline tests** (~2 min on Linux; install `poppler-utils` for PDF rendering; macOS skips 3 Linux memory-limit tests):

```bash
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -r round2/requirements.txt -c round2/constraints.txt kit/potato/wheels/*.whl
PYTHONPATH=kit python -m unittest discover -s tests
```

Running full agent tasks requires the competition starter kit and a VNPT AI API key — see [docs/usage.md](docs/usage.md). For self-authored end-to-end tasks with local graders, see [`benchmarks/synthetic/`](benchmarks/synthetic/README.md).

## Repository

| Path | Content |
|---|---|
| [`kit/potato/`](kit/potato) | Agent harness (~18.4k LOC) — start with [`agent.py`](kit/potato/agent.py) and [`final.py`](kit/potato/final.py) |
| [`benchmarks/synthetic/`](benchmarks/synthetic/README.md) | 13 self-authored synthetic Harbor tasks (5 File, 5 Web, 3 GUI) with generators & graders |
| [`tests/`](tests) | 712 offline tests with fake browser & desktop simulators |
| [`round2/`](round2) | Docker image, packaging & contest rate-limit simulator |
| [`docs/`](docs) | [Architecture](docs/architecture.md), [technical report](docs/technical_report.pdf), [usage](docs/usage.md), [contributions](docs/contributions.md) |

---

Built by [@onecot](https://github.com/onecot) and [@vngthin](https://github.com/vngthin) (Dec 2026) on [Harbor](https://github.com/harbor-framework/harbor) · [Contributions](docs/contributions.md). Bundles `openpyxl` and `et_xmlfile` (MIT).
