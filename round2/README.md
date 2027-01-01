# Potato V4.7 — Round 2 Docker Package

Python agent harness for Harbor 0.27.0. The entrypoint is declared in `submission.json` (`potato.final:FinalPotato`) and requires no extra CLI arguments.

## Build the Image

Run from the extracted package directory on Linux or WSL with internet access:

```bash
docker build --platform linux/amd64 -t potato-round2:v1 .
```

`requirements.txt` lists direct dependencies; `constraints.txt` pins all 116 transitive packages for reproducible builds.

## Contents

| Path | Description |
|---|---|
| `submission.json` | Agent entrypoint: `potato.final:FinalPotato` |
| `potato/` | Harness source (identical to `/harness/potato` inside the image) |
| `potato/final.py` | Scored V4.7 configuration with all verified features enabled |
| `potato/wheels/` | Bundled `openpyxl` 3.1.5 and `et_xmlfile` 2.0.0 (MIT) for offline Excel tasks |
| `Dockerfile`, `requirements.txt`, `constraints.txt` | Container build specification |
| `bao_cao_ky_thuat.pdf` | Bundled technical report (produced by `round2/pack.py --report ...`) |

The harness reads gateway credentials from Harbor's `model_connection` and resolves `V Pro`, `V Flash`, and `V Swift` by name from `VNPTAI_MODELS`, capping concurrency at 4 in-flight requests per task.
