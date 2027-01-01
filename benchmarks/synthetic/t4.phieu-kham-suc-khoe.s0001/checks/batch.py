"""Shared part of the checks: grade many result folders in few containers, scan for leaks, full oracle and nop runs."""

import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TASK = Path(__file__).resolve().parents[1]
VERIFIER_BASE = "vnptaihackathon/track2-verifier-base@sha256:3e849538653f22ad62a3fa8a6d5ad44bafc24c1e001d19df48825a36159c2148"
KIT = Path(os.environ.get("TRACK2_KIT", Path(__file__).resolve().parents[4] / "kit"))
LOOP = """mkdir -p /logs/verifier /app
for v in "$@"; do rm -rf /app/output /logs/verifier/*; cp -r "/v/$v" /app/output
rm -rf /app/files
if [ -d /app/output/_files ]; then
  mv /app/output/_files /app/files
elif [ "$v" != "mat_thu_muc_nguon" ]; then
  ln -s /original /app/files
fi
bash /tests/test.sh > "/log/$v.txt" 2>&1; cp /logs/verifier/reward.json "/log/$v.json"; done"""


def grade(folder: Path, containers: int = 1) -> dict[str, dict]:
    """Every sub folder stands for one /app/output, its _files folder for /app/files. Return reward, p, f, g and the text."""
    folder = folder.resolve()
    log = folder.parent / (folder.name + "_log")
    shutil.rmtree(log, ignore_errors=True)
    log.mkdir()
    names = sorted(p.name for p in folder.iterdir() if p.is_dir())

    def run(part: list[str]) -> None:
        mounts = ["-v", f"{TASK}/environment/files:/original:ro", "-v", f"{TASK}/tests:/tests:ro", "-v", f"{folder}:/v:ro", "-v", f"{log}:/log"]
        cmd = ["docker", "run", "--rm", "--network", "none", "--platform", "linux/amd64", *mounts, "--entrypoint", "bash", VERIFIER_BASE, "-c", LOOP, "loop", *part]
        done = subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=600)
        if done.returncode:
            print(done.stdout, done.stderr, file=sys.stderr)

    parts = [p for p in (names[n::containers] for n in range(containers)) if p]
    with ThreadPoolExecutor(len(parts)) as pool:
        list(pool.map(run, parts))
    out = {}
    for name in names:
        reward = log / f"{name}.json"
        text = (log / f"{name}.txt").read_text(encoding="utf-8") if (log / f"{name}.txt").exists() else ""
        out[name] = {**(json.loads(reward.read_text()) if reward.exists() else {"reward": None}), "text": text}
    return out


def table(results: dict[str, dict], harmless: set[str]) -> bool:
    """Print one line per variant; near misses must stay below 1, harmless ones must reach 1."""
    good = True
    for name, r in sorted(results.items(), key=lambda x: (x[0] in harmless, x[0])):
        want = r["reward"] == 1 if name in harmless else r["reward"] is not None and r["reward"] < 1
        if name == "mat_thu_muc_nguon":
            want = r.get("g") == 0 and r["reward"] == 0
        good &= want
        wrong = [line.split()[1] for line in r["text"].splitlines() if re.match(r"check \S+\s+0\.|gate\s+\S+\s+(?!ok\b)\S", line)]
        print(f"{'vô hại  ' if name in harmless else 'gần đúng'} {'ĐẠT ' if want else 'HỎNG'} {r['reward']!s:7.7} p={r.get('p')!s:6.6} f={r.get('f')} g={r.get('g')}  {name:34} {', '.join(wrong[:4])}")
    return good


def leaks(allowed_files: set[str], secrets: list[str]) -> bool:
    """Only the expected files are in environment/, and none holds an answer, a hint or a trace of the generator."""
    env = TASK / "environment"
    found = {str(p.relative_to(env)) for p in env.rglob("*") if p.is_file()}
    words = ["gold", "solution", "solver", "make.py", "synthetic", "potato", "openpyxl", "python-docx", "đáp án", "lời giải", "bẫy", "near miss", *secrets]
    hits = []
    for name in sorted(found):
        path = env / name
        blobs = [path.read_bytes()]
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                blobs += [z.read(n) for n in z.namelist()]
        for w in words:
            if any(w.casefold() in b.decode("utf-8", "ignore").casefold() for b in blobs):
                hits.append(f"{name}: {w}")
    extra = sorted(found ^ allowed_files)
    print("rò rỉ: tệp thừa hoặc thiếu", extra or "không", "· dấu vết", hits or "không")
    return not extra and not hits


def full(agents=("oracle", "nop")) -> bool:
    """Full runs with the organizer's command; no model is called, runs sequentially."""
    jobs = TASK.parents[1] / "jobs"
    env = {**os.environ, "LITELLM_LOCAL_MODEL_COST_MAP": "True"}
    got = {}
    for agent in agents:
        name = f"{TASK.name}-{agent}-{uuid4().hex[:8]}"
        cmd = [str(KIT / ".venv/bin/track2"), "run", "-p", str(TASK), "-a", agent, "-o", str(jobs), "--job-name", name]
        done = subprocess.run(cmd, check=False, cwd=KIT, env=env, capture_output=True, text=True, timeout=900)
        found = list((jobs / name).glob("*/verifier/reward.json"))
        got[agent] = json.loads(found[0].read_text()) if found else {"reward": None}
        if not found:
            print(f"({agent} stderr tail):", done.stderr[-500:], file=sys.stderr)
    print("chạy đủ:", got)
    return got["oracle"]["reward"] == 1 and got["nop"]["reward"] == 0
