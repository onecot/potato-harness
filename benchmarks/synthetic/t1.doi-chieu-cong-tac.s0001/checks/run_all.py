#!/usr/bin/env python3
"""Chạy hết các phép thử của bài: người giải thứ hai, lỗi thường gặp, biến thể vô hại.

python3 checks/run_all.py          vài giây, chỉ cần Docker
python3 checks/run_all.py --full   khoảng nửa phút, chạy thêm oracle và nop bằng lệnh track2 (biến môi trường KIT trỏ tới thư mục kit)
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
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
    """Trang quản trị chạy riêng, đúng ảnh và cấu hình trong docker-compose.yaml của bài."""

    def __enter__(self):
        yaml = (TASK / 'environment/docker-compose.yaml').read_text(encoding='utf-8')
        shop = next(TASK.glob('environment/*/seed.sql')).parent
        args = ['--env-file', shop / 'biz.env', '-v', f'{shop}/seed.sql:/seed/seed.sql:ro']
        for k, v in re.findall(r'^\s+(SHOP_\w+): "(.*)"$', yaml, re.M):
            args += ['-e', f'{k}={v}']
        if (shop / 'files').is_dir():
            args += ['-v', f'{shop}/files:/seed/files:ro']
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
    """files: {tên tệp trong /app/output: nội dung}; rows: các dòng của db_diff.jsonl."""
    with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
        out, db = Path(tmp, 'output'), Path(tmp, 'out')
        out.mkdir(), db.mkdir()
        for name, text in files.items():
            (out / name).write_text(text, encoding='utf-8')
        if rows is not None:
            (db / 'db_diff.jsonl').write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in [*rows, {'_end': True, 'n': len(rows)}]), encoding='utf-8')
        text = sh('docker', 'run', '--rm', '--network', 'none', '--platform', 'linux/amd64', '-v', f'{TASK}/tests:/tests:ro', '-v', f'{out}:/app/output:ro', '-v', f'{db}:/out:ro',
                  '--entrypoint', 'bash', VERIFIER, '-c', 'mkdir -p /logs/verifier; bash /tests/test.sh >/dev/null; cat /logs/verifier/reward.json')
    return json.loads(text)


def full(agent):
    job = f'{TASK.name}-{agent}-{int(time.time())}'
    jobs = TASK.parents[1] / 'jobs'
    subprocess.run([str(KIT / '.venv/bin/track2'), 'run', '-p', str(TASK), '-a', agent, '-o', str(jobs), '--job-name', job], cwd=KIT, check=True, capture_output=True)
    return json.loads(next((jobs / job).glob('*/verifier/reward.json')).read_text())


def solve():
    """Người giải thứ hai làm bài trên một trang quản trị mới, rồi lấy bản ghi thay đổi."""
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
    with ThreadPoolExecutor(4) as pool:  # các phép thử không phụ thuộc nhau nên chạy song song
        runs = [(a, want, pool.submit(full, a)) for a, want in (('oracle', 1.0), ('nop', 0.0))] if '--full' in sys.argv else []
        files, rows = pool.submit(solve).result()
        same = cases.expected(gold) == {n: json.loads(t) for n, t in files.items() if n.endswith('.json')}
        todo = [('người giải 2', f"kết quả {'bằng' if same else 'KHÁC'} đáp án", files, rows)]
        todo += [('lỗi thường gặp', *c) for c in cases.near_misses(files, rows, gold)] + [('biến thể vô hại', *c) for c in cases.harmless(files, rows, gold)]
        done = [(kind, label, pool.submit(grade, f, d)) for kind, label, f, d in todo]
        for kind, label, job in done:
            r = job.result()
            if label == 'thiếu tệp ghi thay đổi ERP':
                show(kind, label, r, r['g'] == 0 and r['reward'] == 0)
            else:
                show(kind, label, r, r['reward'] < 1.0 if kind == 'lỗi thường gặp' else r['reward'] == 1.0 and (same or kind != 'người giải 2'))
        for agent, want, job in runs:
            r = job.result()
            show(agent, 'chạy trọn bằng track2', r, r['reward'] == want)
    print('TẤT CẢ ĐẠT' if not bad else f'HỎNG {len(bad)}: {bad}')
    sys.exit(bool(bad))


if __name__ == '__main__':
    main()
