# Running Potato on Competition Tasks

This guide covers running Potato with the official starter kit and a VNPT AI API key (neither is included in this repository). To run the 712 offline tests or the visual control-detection demo without credentials or Docker, see the [README](../README.md#testing--repository).

## Setup

Requires **Docker**, **[uv](https://docs.astral.sh/uv/)**, and the starter kit extracted at the repo root (`kit/track2.json` and `kit/.env.team`). On Apple Silicon, run `unset DOCKER_DEFAULT_PLATFORM` before starting container tasks.

```bash
cd kit
uv venv --python 3.12 && source .venv/bin/activate
uv pip install .
uv pip install -r ../requirements-gui.txt
track2 doctor
```

## Single Tasks & Public-100 Batches

`potato.agent:Potato` exposes configurable flags; `potato.final:FinalPotato` enables the full scored V4.7 configuration with no `--ak` flags required.

```bash
# Single example task
track2 run -p tasks/examples/d2.tra-nhieu-ma.s0004 \
  --agent-import-path potato.agent:Potato

# Full Public-100 batch (sequential to avoid per-model quota contention)
track2 batch run --batch-id <batch-id> -n 1 --env-file .env.team \
  --agent-import-path potato.final:FinalPotato

# Resume an interrupted batch
track2 batch resume <batch-id> --env-file .env.team
```

### Per-Model Gateway Limits

| Limit | V Flash | V Swift | V Pro |
|---|---|---|---|
| Public — team tokens / min | 80,000 | 66,700 | 53,300 |
| Public — team tokens / day | 60M | 50M | 40M |
| Round 2 — per-task tokens / min | 120,000 | 100,000 | 80,000 |

A sequential `-n 1` Public-100 batch takes ~5.5 hours and consumes ~17–20M `V Pro` tokens.

## Round 2 Docker Packaging & Simulator

Build `code.zip`, the offline `linux/amd64` Docker image `image.tar.gz`, and SHA-256 checksums from the repo root:

```bash
python round2/pack.py --report docs/technical_report.pdf
```

To benchmark the packaged image under Round 2 constraints (no external network, read-only rootfs, uid 65534, max 5 concurrent requests), copy `round2/simulate.py` and `round2/simulate_inside.py` into `kit/` and run on Linux/WSL:

```bash
ROUND2_IMAGE=potato-round2:v1 track2 run -p tasks/examples \
  --agent-import-path simulate:ImageAgent
```

## Local Quota Tracker

Aggregate token usage from local `kit/jobs/` logs without consuming API quota:

```bash
python3 scripts/vnpt_quota.py
```

## Key Agent Options (`--ak`)

| Option | Default (`Potato`) | Description |
|---|---|---|
| `model_id` | First model in `.env.team` | Target model name or suffix (e.g., `v-pro`, `v-swift`) |
| `thinking` | `false` | Enable reasoning mode (`enable_thinking` / `reasoning_effort`) |
| `max_turns` | `30` | Max model turns (`1–80`, bounded by 550 s soft stop) |
| `web` / `web_batch` | `true` / `false` | Enable scoped `web_get` and batched multi-URL reads |
| `progress_checkpoints` | `true` | Budget-milestone progress and output checks |
| `post_write_verify` | `true` | Inspect output metadata/structure after every code execution |
| `delivery_planning` | `true` | Attach concise deliverable checklist on tool calls |
| `pdf_render` / `file_copy` | `true` / `true` | Render image-only PDF pages and enable bounded `copy_files` |

Options disabled by default on `Potato` and **enabled on `FinalPotato`**:
`desktop_model`, `extended`, `python_state`, `stream`, `prefetch`, `documents`, `double_read`, `stand_in`, `web_python`, `site_data`, `brief`, `parallel_brief`, `audit`, `second_solution`, `code_check`, `typed_hint`, `keep_work`.
