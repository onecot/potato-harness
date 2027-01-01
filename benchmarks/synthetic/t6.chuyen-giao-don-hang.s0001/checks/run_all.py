#!/usr/bin/env python3
"""Chạy hết các phép thử của bài t6.chuyen-giao-don-hang.s0001."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASK = HERE.parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import cases  # noqa: E402

VERIFIER = 'vnptaihackathon/track2-verifier-base@sha256:3e849538653f22ad62a3fa8a6d5ad44bafc24c1e001d19df48825a36159c2148'
KIT = Path(os.environ.get('KIT', Path(__file__).resolve().parents[4] / 'kit'))
NAME = f'potato-check-{TASK.name.split(".")[1]}-{os.getpid()}'


def sh(*cmd, **kw):
    return subprocess.run([str(c) for c in cmd], check=True, capture_output=True, text=True, **kw).stdout


class App:
    def __enter__(self):
        yaml = (TASK / 'environment/docker-compose.yaml').read_text(encoding='utf-8')
        shop = next(TASK.glob('environment/*/seed.sql')).parent
        args = ['--env-file', shop / 'biz.env', '-v', f'{shop}/seed.sql:/seed/seed.sql:ro']
        for k, v in re.findall(r'^\s+(SHOP_\w+): "(.*)"$', yaml, re.M):
            args += ['-e', f'{k}={v}']
        self.cookie = 'session=' + re.search(r'SHOP_SESSION_TOKEN: "(.*)"', yaml).group(1)
        sh('docker', 'run', '-d', '--name', NAME, '--platform', 'linux/amd64', '-p', '127.0.0.1::8080', *args, re.search(r'image: (\S*biz-app\S*)', yaml).group(1))
        self.base = 'http://' + sh('docker', 'port', NAME, '8080').split()[0]
        for _ in range(120):
            try:
                urllib.request.urlopen(urllib.request.Request(self.base + '/', headers={'Cookie': self.cookie}), timeout=3).read()
                return self
            except OSError:
                time.sleep(0.5)
        raise SystemExit('trang quản trị không lên')

    def diff(self):
        return [r for r in map(json.loads, sh('docker', 'exec', NAME, 'python3', '/srv/app.py', 'export-diff').splitlines()) if '_end' not in r]

    def __exit__(self, *_):
        subprocess.run(['docker', 'rm', '-f', NAME], capture_output=True)


def grade(files, rows):
    with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
        out, db = Path(tmp, 'output'), Path(tmp, 'out')
        out.mkdir(), db.mkdir()
        for name, text in files.items():
            (out / name).write_text(text, encoding='utf-8')
        (db / 'db_diff.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in [*rows, {'_end': True, 'n': len(rows)}]), encoding='utf-8')
        text = sh('docker', 'run', '--rm', '--network', 'none', '--platform', 'linux/amd64', '-v', f'{TASK}/tests:/tests:ro', '-v', f'{out}:/app/output:ro', '-v', f'{db}:/out:ro',
                  '--entrypoint', 'bash', VERIFIER, '-c', 'mkdir -p /logs/verifier; bash /tests/test.sh >/dev/null; cat /logs/verifier/reward.json')
    return json.loads(text)


def full(agent):
    job = f'{TASK.name}-{agent}-{int(time.time())}'
    jobs = TASK.parents[1] / 'jobs'
    env = dict(os.environ, LITELLM_LOCAL_MODEL_COST_MAP='True')
    subprocess.run([str(KIT / '.venv/bin/track2'), 'run', '-p', str(TASK), '-a', agent, '-o', str(jobs), '--job-name', job], cwd=KIT, env=env, check=True, capture_output=True)
    return json.loads(next((jobs / job).glob('*/verifier/reward.json')).read_text())


def solve():
    with App() as app, tempfile.TemporaryDirectory(dir='/tmp') as tmp:
        subprocess.run([sys.executable, str(HERE / 'solver2.py'), app.base, app.cookie, str(TASK / 'environment/files'), tmp], check=True)
        return {p.name: p.read_text(encoding='utf-8') for p in Path(tmp).iterdir()}, app.diff()


def main():
    bad = []

    def show(kind, label, r, ok):
        print(f"{'ĐẠT ' if ok else 'HỎNG'} {kind:<17} reward={r['reward']:.3f} p={r['p']:.3f} f={r['f']:g} g={r['g']:g}  {label}", flush=True)
        if not ok:
            bad.append(label)

    gold = json.loads((TASK / 'tests/gold.json').read_text(encoding='utf-8'))
    files, rows = solve()
    ans = json.loads(files['answer.json'])
    same = set(ans) == set(gold['requests']) and all(
        ans[k]['ket_qua'] == v['ket_qua']
        and ans[k]['ma_ly_do'] == v['ma_ly_do']
        and ans[k]['don_cu'] == v['don_cu']
        and ans[k]['tong_tien_hang'] == v.get('tong_tien_hang')
        for k, v in gold['requests'].items()
    )
    r_s2 = grade(files, rows)
    show('người giải 2', f"kết quả {'bằng' if same else 'KHÁC'} đáp án", r_s2, r_s2['reward'] == 1.0 and same)

    for label, f, d in cases.near_misses(files, rows, gold):
        r = grade(f, d)
        show('lỗi thường gặp', label, r, r['reward'] < 1.0)

    for label, f, d in cases.harmless(files, rows, gold):
        r = grade(f, d)
        show('biến thể vô hại', label, r, r['reward'] == 1.0)

    if '--full' in sys.argv:
        for agent, want in (('oracle', 1.0), ('nop', 0.0)):
            r = full(agent)
            show(agent, 'chạy trọn bằng track2', r, r['reward'] == want)

    print('TẤT CẢ ĐẠT' if not bad else f'HỎNG {len(bad)}: {bad}')
    sys.exit(bool(bad))


if __name__ == '__main__':
    main()
