<div align="center">
  <img src="assets/potato-logo.svg" alt="Potato logo" width="120" />
  <h1>Potato</h1>
  <p>An LLM agent harness that completes Vietnamese office tasks in Docker: files, scans, web apps and desktop GUIs.</p>
  <p><strong>99.4 / 100</strong> on the official Public Test of VNPT AI Hackathon 2026, Track 2 "The Builder".</p>
  <p>
    <a href="docs/bao_cao/bao_cao_ky_thuat.pdf">Technical report (PDF, Vietnamese)</a> ·
    <a href="docs/guide.md">Design notes</a> ·
    <a href="docs/history/ROADMAP.md">Development log</a> ·
    <a href="README.vi.md">Tiếng Việt</a>
  </p>
  <a href="https://github.com/onecot/potato-agent/actions/workflows/tests.yml"><img src="https://github.com/onecot/potato-agent/actions/workflows/tests.yml/badge.svg" alt="Tests" /></a>
</div>

## The problem

Each task is a Vietnamese instruction plus a container with spreadsheets, scanned documents, a web app or a desktop program. The agent has 10 minutes. The grader ignores what the agent says and checks only the files and records it leaves behind.

Teams may use three VNPT models (V Pro, V Flash, V Swift) through a rate-limited gateway, and nothing else. The work is in the harness around them: what the model sees, which actions it can take, how its answers are checked, and what happens when a call fails.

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

## Problems we solved

| Problem | What Potato does |
|---|---|
| Code that runs without errors can still compute the wrong thing | A second program is written for the same task without seeing the first one. Every value is compared, and the model looks again where they differ. |
| A sent form or a pressed button cannot be taken back | An independent review runs before the first change on web and GUI tasks. |
| Models are poor at guessing screen coordinates | Image processing finds the controls and numbers them. The model names a number or a label, never a pixel. |
| Small Vietnamese text in images is misread | Images are enlarged before reading. On synthetic documents with 13-pixel text, V Flash's share of names and addresses with a wrong character fell from 24.7% to 4.0%. |
| The same scan gives different text on each run | Reading runs at temperature 0. On 32 real images, identical readings rose from 13 to 32. |
| The gateway hangs, rejects calls or runs out of quota | Silent requests are sent again, another model stands in, and a failing helper never ends the run. |
| A late correction can ruin a finished answer | The finished output is kept and restored if time runs out halfway through the rework. |

The harness draws these numbers on a screenshot before the model sees it. The page here is a made-up example:

![A payment approval page where every link, field and button carries a number](assets/numbered-controls.png)

## Results

Official scores on the 100 public tasks, each task run once:

| Version | Best score | Main change |
|---|---|---|
| V4.3 | 90.7 | First official score |
| V4.5 | 98.3 | Second solution, cross-checks, no lost work on errors |
| V4.6 | 96.8 | More file types, GUI review. Run after the gateway's limits became stricter |
| **V4.7** | **99.4** | Fixes for the errors found in the V4.6 logs |

In the 99.4 run, all 100 tasks ended normally. They used 213,000 tokens on average, and the slowest took 543 of the 600 seconds. [All official runs](docs/history/ROADMAP.md#điểm-chính-thức-của-các-lô-public-100) are in the log, including the weaker ones.

**What these numbers do not show**

- There is no score on the hidden Private Test. We missed the one-day submission window on 31 December 2026.
- Every version was scored on one run per task, so small gaps between versions are partly luck. A later revision, not merged here, scored 98.6.
- We did not measure how often the same task succeeds three times in a row.

## Run the tests

The 712 tests run offline, without Docker or an API key. They take about two minutes.

```bash
uv venv --python 3.12 && source .venv/bin/activate
uv pip install -r round2/requirements.txt -c round2/constraints.txt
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
