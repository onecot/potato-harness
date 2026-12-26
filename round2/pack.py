"""Build and check the hand-in of round 2: code.zip and image.tar.gz.

    python round2/pack.py --report bao_cao_ky_thuat.pdf

Both come from the last commit, so every file has the same bytes in the ZIP and in the image.
The checks are those of the organiser's guide, sections 2, 5 and 7. Needs Git, Docker and Python 3.10.
"""

import argparse
import gzip
import hashlib
import io
import json
import re
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OWN = ("submission.json", "Dockerfile", "requirements.txt", "constraints.txt", "README.md")
REPORT = "bao_cao_ky_thuat.pdf"
MODELS = [f"vnptai-hackathon-2026/{name}" for name in ("v-flash", "v-swift", "v-pro")]
LIMITS = """--rm --network none --read-only --user 65534:65534 --tmpfs /tmp:size=1g --tmpfs /work:size=1g
-e HOME=/work --cap-drop ALL --security-opt no-new-privileges --memory 4g --cpus 2
-e LITELLM_LOCAL_MODEL_COST_MAP=True --entrypoint python""".split()

# The first part is the organiser's own check. The rest shows what the class does without options.
CHECK = """
import importlib, importlib.metadata, os, platform, sys, time
from pathlib import Path
start = time.monotonic()
from harbor.agents.base import BaseAgent
m, c = sys.argv[1].split(':')
cls = getattr(importlib.import_module(m), c)
assert issubclass(cls, BaseAgent), 'lớp agent phải là lớp con BaseAgent'
print('OK', platform.python_version(), 'harbor', importlib.metadata.version('harbor'))
print(round(time.monotonic() - start, 1))
names = os.environ['VNPTAI_MODELS'].split(',')
agent = cls(logs_dir=Path('/tmp/logs'), model_name='openai/' + names[0], base_url='http://gateway/v1',
            model_api_key_name='VNPTAI_API_KEY', extra_env={'VNPTAI_API_KEY': 'x'})
first = agent.model_connection.model_id
print(agent.version(), agent.options.select_model(first), agent.options.select_model(first, desktop=True))
"""
FILES = """
import hashlib, json, sys
from pathlib import Path
print(json.dumps({p.as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in Path(sys.argv[1]).rglob('*') if p.is_file()}))
"""


def stop(message: str) -> None:
    sys.exit(f"DỪNG: {message}")


def run(*command, **more) -> bytes:
    done = subprocess.run([str(part) for part in command], capture_output=True, **more)
    if done.returncode:
        stop(f"{' '.join(map(str, command[:3]))}\n{(done.stderr or done.stdout).decode(errors='replace')[-1500:]}")
    return done.stdout


def git(*command) -> bytes:
    return run("git", "-c", "core.autocrlf=false", "-C", ROOT, *command)


def export() -> dict[str, bytes]:
    """The files of the ZIP from the last commit, by their path in the ZIP."""
    if changed := git("status", "--porcelain", "--", "kit/potato", *[f"round2/{name}" for name in OWN]).decode().strip():
        stop(f"còn thay đổi chưa commit:\n{changed}")
    files = {}
    with tarfile.open(fileobj=io.BytesIO(git("archive", "--format=tar", "HEAD", "kit/potato", "round2"))) as tar:
        for item in tar:
            if not item.isfile():
                continue
            name = item.name.removeprefix("kit/").removeprefix("round2/")
            if item.name.startswith("kit/") or name in OWN:
                files[name] = tar.extractfile(item).read()
    if missing := set(OWN) - set(files):
        stop(f"thiếu {', '.join(sorted(missing))} trong round2/")
    return files


def secrets() -> set[bytes]:
    """The keys of this team, to be sure that no file holds one. They are never printed."""
    found = set()
    main = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir").decode().strip()).parent
    for folder in {ROOT, main}:
        for path in (folder / "api-keys.json", folder / "kit" / ".env.team"):
            if path.is_file():
                found.update(re.findall(rb"[\w\-.]{20,}", path.read_bytes()))
    return {value for value in found if not value.startswith(b"vnptai-hackathon")}


def check_files(files: dict[str, bytes]) -> None:
    keys = secrets()
    for name, data in files.items():
        if "/.env" in f"/{name}" or "api-key" in name:
            stop(f"{name} không được có trong bài nộp")
        if any(key in data for key in keys):
            stop(f"{name} chứa key của đội")
    print(f"  {len(files)} tệp, không tệp nào chứa key (đã đối chiếu {len(keys)} giá trị)")


def check_image(tag: str, files: dict[str, bytes]) -> None:
    import_path = json.loads(files["submission.json"])["agent_import_path"]
    lines = run("docker", "run", *LIMITS, "-e", f"VNPTAI_MODELS={','.join(MODELS)}", tag, "-c", CHECK, import_path)
    ok, seconds, own = lines.decode().strip().splitlines()[-3:]
    if not re.fullmatch(r"OK 3\.12\.\d+ harbor 0\.27\.0", ok):
        stop(f"tự kiểm image: {ok}")
    print(f"  {ok}; nạp lớp agent {seconds} giây; phiên bản và model: {own}")
    if own.split()[1:] != [MODELS[2]] * 2:
        stop("harness không chọn V Pro theo thứ tự model của vòng 2")

    facts = json.loads(run("docker", "image", "inspect", tag))[0]
    config = facts["Config"]
    if facts["Architecture"] != "amd64" or facts["Os"] != "linux" or not config.get("WorkingDir") or config.get("Volumes"):
        stop("image sai kiến trúc, thiếu WORKDIR hoặc có VOLUME")
    package = import_path.split(":")[0].split(".")[0]
    inside = json.loads(run("docker", "run", *LIMITS, tag, "-c", FILES, package))
    ours = {name: hashlib.sha256(data).hexdigest() for name, data in files.items() if name.startswith(f"{package}/")}
    if inside != ours:
        stop(f"khác nhau giữa image và ZIP: {sorted(set(inside.items()) ^ set(ours.items()))[:6]}")
    print(f"  {facts['Architecture']} {config['WorkingDir']}; {len(ours)} tệp trong {package}/ giống hệt code.zip")


def save_image(tag: str, target: Path) -> None:
    with subprocess.Popen(["docker", "save", tag], stdout=subprocess.PIPE) as saving:
        with gzip.GzipFile(target, "wb", compresslevel=6, mtime=0) as packed:
            while part := saving.stdout.read(1 << 20):
                packed.write(part)
    if saving.returncode:
        stop("docker save không thành công")
    with tarfile.open(target, "r|gz") as tar:
        [images] = [json.load(tar.extractfile(item)) for item in tar if item.name == "manifest.json"]
    if len(images) != 1 or images[0]["RepoTags"] != [tag]:
        stop(f"image.tar.gz phải có đúng 1 image, đang có {len(images)}")


def write_zip(files: dict[str, bytes], target: Path) -> None:
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as packed:
        for name in sorted(files):
            packed.writestr(zipfile.ZipInfo(name, (2026, 12, 31, 0, 0, 0)), files[name], zipfile.ZIP_DEFLATED)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    options = argparse.ArgumentParser(description="Đóng gói bài nộp vòng 2")
    options.add_argument("--report", type=Path, help=f"tệp PDF báo cáo kỹ thuật, vào ZIP với tên {REPORT}")
    options.add_argument("--out", type=Path, default=ROOT / "kit" / "round2", help="nơi ghi hai tệp nộp (Git bỏ qua)")
    options.add_argument("--tag", default="potato-round2:v1", help="tên image")
    options.add_argument("--no-image", action="store_true", help="chỉ kiểm image, không xuất image.tar.gz")
    wanted = options.parse_args()
    out = wanted.out.resolve()
    build = out / "build"

    print("1. Lấy mã từ commit cuối")
    files = export()
    check_files(files)
    for name in [path for path in build.rglob("*") if path.is_file()]:
        name.unlink()
    for name, data in files.items():
        (build / name).parent.mkdir(parents=True, exist_ok=True)
        (build / name).write_bytes(data)

    print("2. Dựng image")
    run("docker", "build", "--platform", "linux/amd64", "--provenance=false", "--sbom=false", "-t", wanted.tag, build)
    print("3. Tự kiểm image với giới hạn của vòng 2")
    check_image(wanted.tag, files)

    made = [out / "code.zip"]
    if wanted.report:
        files[REPORT] = wanted.report.read_bytes()
        if not files[REPORT].startswith(b"%PDF"):
            stop(f"{wanted.report} không phải PDF")
    write_zip(files, made[0])
    if not wanted.no_image:
        print("4. Xuất image")
        made.append(out / "image.tar.gz")
        save_image(wanted.tag, made[1])
    sums = []
    for path, limit in zip(made, (1 << 30, 2 << 30)):
        size = path.stat().st_size
        if size > limit:
            stop(f"{path.name} quá lớn: {size} byte")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while part := stream.read(1 << 20):
                digest.update(part)
        sums.append(f"{digest.hexdigest()}  {path.name}")
        print(f"  {path}  {size / 1e6:.1f} MB")
    (out / "SHA256SUMS.txt").write_text("\n".join(sums) + "\n", encoding="utf-8")
    print("\n".join(sums))
    if not wanted.report:
        print(f"CHƯA NỘP ĐƯỢC: code.zip còn thiếu {REPORT}. Chạy lại với --report.")


if __name__ == "__main__":
    main()
