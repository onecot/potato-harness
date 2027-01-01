<div align="center">
  <img src="assets/potato-logo.svg" alt="Potato logo" width="110" />
  <h1>Potato</h1>
  <p>AI agent harness engineering in Python — <strong>99.4 / 100</strong> Public Test, VNPT AI Hackathon 2026: Sovereign Intelligence, NOW! (Track 2 "The Builder").</p>
  <p>
    <a href="docs/technical_report.pdf">Technical Report (PDF)</a> ·
    <a href="docs/architecture.md">Architecture</a> ·
    <a href="docs/contributions.md">Contributions</a> ·
    <a href="docs/usage.md">Usage</a>
  </p>
  <a href="https://github.com/onecot/potato-agent/actions/workflows/tests.yml"><img src="https://github.com/onecot/potato-agent/actions/workflows/tests.yml/badge.svg" alt="Tests" /></a>
</div>

## Architecture

![Potato V4.7 harness architecture](assets/architecture.png)

- **Models:** `V Pro` plans & writes an independent 2nd solver; `V Flash` runs OCR, pre-action audits & rate-limit fallback; `V Swift` dual-reads scans.
- **Harness:** stateful Python over Unix socket, 2× `temp=0` OCR, OpenCV visual marks, deterministic file/schema/ID/quote checks & output snapshots.
- **Deep dive:** [docs/architecture.md](docs/architecture.md) · [docs/technical_report.pdf](docs/technical_report.pdf).

## Visual Grounding Demo

[OpenCV detects UI controls](kit/potato/targets.py) from raw pixels so the model clicks by mark (`mark: 9` = receipt for **DN-103**, `mark: 8` = payment request) instead of guessing coordinates.

![Synthetic payment page with 15 numbered controls](assets/numbered-controls.png)

Run the offline [demo](scripts/number_controls.py) locally (no model, Docker, or starter kit needed):

```bash
PYTHONPATH=kit uv run --python 3.12 --with-requirements requirements-gui.txt scripts/number_controls.py
```

## Results

| Version | Best Public-100 | Key Change |
|---|---|---|
| V4.3 | 90.7 | First scored batch |
| V4.5 | 98.3 | Independent 2nd solver, cross-checks, error recovery |
| V4.6 | 96.8 | Broader file formats & GUI audit under stricter per-model rate limits |
| **V4.7** | **99.4** | GUI reliability, output snapshots & per-model 429 fallback |

100/100 tasks finished within 600 s (slowest: 543 s) · 213k avg tokens/task · single batch per version · harness matches [`fa13fa1`](https://github.com/onecot/potato-agent/commit/fa13fa110b536a61baf0959fac4068694dab2251). See [full breakdown](docs/architecture.md#4-public-100-evaluation--progression).

## Tests & Repository

Run all **712 offline tests** (~2 min on Linux; install `poppler-utils` for PDF rendering; macOS skips 3 Linux memory-limit tests):

```bash
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -r round2/requirements.txt -c round2/constraints.txt kit/potato/wheels/*.whl
PYTHONPATH=kit python -m unittest discover -s tests
```

Running on real tasks requires the starter kit and a VNPT AI key — see [docs/usage.md](docs/usage.md).

| Path | Content |
|---|---|
| [`kit/potato/`](kit/potato) | Harness (~18.4k LOC) — start with [`agent.py`](kit/potato/agent.py) and [`final.py`](kit/potato/final.py) |
| [`tests/`](tests) | 712 offline tests with fake browser & desktop simulators |
| [`round2/`](round2) | Docker image, packaging & contest rate-limit simulator |
| [`docs/`](docs) | [Technical report](docs/technical_report.pdf), [architecture](docs/architecture.md), [contributions](docs/contributions.md), [usage](docs/usage.md) |

---

Built by [@onecot](https://github.com/onecot) and [@vngthin](https://github.com/vngthin) (Dec 2026) on [Harbor](https://github.com/harbor-framework/harbor) · [Individual contributions](docs/contributions.md). Bundles `openpyxl` and `et_xmlfile` (MIT).
