<div align="center">
  <img src="assets/potato-logo.svg" alt="Potato logo" width="120" />
  <h1>Potato</h1>
  <p>A Python harness for LLM agents that work with Vietnamese documents, web apps and desktop software.</p>
  <p><strong>99.4 / 100</strong> on the official Public Test of VNPT AI Hackathon 2026, Track 2 "The Builder".</p>
  <p>
    <a href="docs/bao_cao/bao_cao_ky_thuat.pdf">Technical report (PDF, Vietnamese)</a> ·
    <a href="docs/guide.md">Design notes (VI)</a> ·
    <a href="docs/history/ROADMAP.md">Development log (VI)</a> ·
    <a href="README.vi.md">Tiếng Việt</a>
  </p>
  <a href="https://github.com/onecot/potato-agent/actions/workflows/tests.yml"><img src="https://github.com/onecot/potato-agent/actions/workflows/tests.yml/badge.svg" alt="Tests" /></a>
</div>

## The task

The agent gets a Vietnamese instruction and ten minutes in a Docker container. It might need to reconcile a spreadsheet against scanned receipts, then update a web app. The grader checks the files and application state the agent leaves behind.

The team had access to three VNPT models through a rate-limited gateway. Potato decides what each model sees, checks its work and recovers from interrupted requests.

## Try the screen detector

To open the receipt for **DN-103**, the model can request `{"action": "click", "mark": 9}`. Mark 8 opens the payment request itself. [Potato finds the controls](kit/potato/targets.py) from the pixels of a [sample screenshot](assets/payment-requests.png) and gives each one a number.

![A synthetic payment page with 15 numbered controls. Mark 9 is the receipt for DN-103.](assets/numbered-controls.png)

From the repository root, run the [demo](scripts/number_controls.py) with [uv](https://docs.astral.sh/uv/). It writes `numbered.png` and prints the type and center of each control. It runs locally without a model, Docker or the competition kit.

```bash
PYTHONPATH=kit uv run --python 3.12 --with-requirements requirements-gui.txt scripts/number_controls.py
```

## How it works

```mermaid
flowchart TD
    A[Task] --> B["Read ahead: files, scans, web pages, first screen"]
    B --> C["Working rules from the task's own documents"]
    C --> D["Main loop: V Pro picks one action per turn"]
    D <--> E["Shell, stateful Python, web forms, screen actions"]
    D --> F["Review before the first change that cannot be undone"]
    F --> D
    D --> G["Checks by code: files, format, IDs, exact quotes"]
    D -.-> H["File tasks: a second, independent solution"]
    H --> G
    G -- "something is off" --> D
    G --> I[Done]
```

V Pro makes the decisions. V Flash reads scans, reviews the work and takes over when V Pro is unavailable. V Swift gives a second reading of small sets of scans.

### Where checks matter

| Failure mode | How Potato handles it |
|---|---|
| A program runs successfully but produces incorrect values | For file tasks, [a second solver](kit/potato/second.py) works independently. The agent compares the outputs and investigates discrepancies. |
| A form submission or desktop action is hard to undo | When time allows, [a separate reviewer](kit/potato/audit.py) checks the planned decisions before the first irreversible change. |
| Small Vietnamese text is hard to read | [Enlarging scans](kit/potato/pictures.py) reduced the share of names and addresses with transcription errors from 24.7% to 4.0% in a V Flash test on synthetic documents with 13-pixel text. |
| Transcriptions vary between runs | At temperature 0, V Flash returned identical text on two reads of all 32 images, up from 13 at the default temperature. This measures consistency only. |
| The gateway stops responding or rejects a request | [The request handler](kit/potato/model_calls.py) retries within the remaining time budget and can switch models. |
| Time runs out during a correction | [A saved copy](kit/potato/kept.py) lets the agent restore the last complete output. |

## Results

Each submission covered the same 100 public tasks, with one run per task. The table shows the best submission for each version.

| Version | Best score | Main change |
|---|---|---|
| V4.3 | 90.7 | First official score |
| V4.5 | 98.3 | Independent solutions, cross-checks and recovery after errors |
| V4.6 | 96.8 | More file types, GUI review. Run after the gateway's limits became stricter |
| **V4.7** | **99.4** | Fixes for the errors found in the V4.6 logs |

All 100 tasks finished within the deadline on [the 99.4 run](docs/history/ROADMAP.md#điểm-chính-thức-của-các-lô-public-100). The agent averaged 213,000 tokens per task. The slowest task took 543 of the 600 seconds. The harness here matches [commit `fa13fa1`](https://github.com/onecot/potato-agent/commit/fa13fa110b536a61baf0959fac4068694dab2251).

**Limits of the results.** We missed the submission window on 31 December 2026, so there is no Private Test score. We did not measure three-run reliability. A later revision scored 98.6 on the Public Test. With one batch per revision in that comparison, the 0.8-point gap could reflect run-to-run variation.

## Run the tests

The suite contains 712 offline tests and takes about two minutes on Linux. Install Poppler (`poppler-utils` on Ubuntu) to include the PDF rendering test. macOS skips three calculator tests that require Linux memory limits.

```bash
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -r round2/requirements.txt -c round2/constraints.txt kit/potato/wheels/*.whl
PYTHONPATH=kit python -m unittest discover -s tests
```

Running the agent on real tasks needs the organiser's starter kit and a VNPT AI key. Neither is included. See [docs/usage.md](docs/usage.md) (Vietnamese).

## Repository

| Path | Content |
|---|---|
| [`kit/potato/`](kit/potato) | The harness. Start with [`agent.py`](kit/potato/agent.py) for the loop and [`final.py`](kit/potato/final.py) for the scored configuration |
| [`tests/`](tests) | Offline tests, with a fake browser and a fake desktop program |
| [`round2/`](round2) | Docker image, packaging and a simulator of the contest's limits |
| [`docs/`](docs) | Technical report, design notes and the development log (Vietnamese) |

## Team

Built between 23 and 30 December 2026 by Potato, a team of three. Code by [@onecot](https://github.com/onecot) and [@vngthin](https://github.com/vngthin).

Potato runs on [Harbor](https://github.com/harbor-framework/harbor). It bundles `openpyxl` and `et_xmlfile` (MIT).
