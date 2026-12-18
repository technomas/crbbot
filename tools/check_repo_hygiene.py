"""فحوص سلامة المستودع: ترميز، أسرار، .gitignore، workflows خطرة."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOKEN_RE = re.compile(r"\d{6,}:[A-Za-z0-9_-]{30,}")
DANGEROUS = ("unzip.yml", "delete-files.yml")
failures: list[str] = []


def check_encoding() -> None:
    for path in sorted(ROOT.rglob("*.py")):
        if any(p in {".venv", "venv", "__pycache__"} for p in path.parts):
            continue
        raw = path.read_bytes()
        if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
            failures.append(f"{path.relative_to(ROOT)}: ترميز UTF-16 - حوّله إلى UTF-8")
            continue
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            failures.append(f"{path.relative_to(ROOT)}: ليس UTF-8 صالحًا")


def check_secrets() -> None:
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or path.name == ".env":
            continue
        if any(p in {".git", ".venv", "venv", "__pycache__", "data"} for p in path.parts):
            continue
        if path.suffix not in {".py", ".json", ".yml", ".yaml", ".md", ".txt", ".cfg", ".toml"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if TOKEN_RE.search(text):
            failures.append(f"{path.relative_to(ROOT)}: نمط توكن Telegram مكتوب داخل الملف")


def check_gitignore() -> None:
    path = ROOT / ".gitignore"
    if not path.exists():
        failures.append(".gitignore غير موجود")
        return
    lines = [line.strip() for line in path.read_text(encoding="utf-8").splitlines()]
    if ".env" not in lines:
        failures.append(".gitignore لا يحتوي السطر '.env' بنقطة")
    if "!.env.example" not in lines:
        failures.append(".gitignore لا يستثني '.env.example'")


def check_tracked_env() -> None:
    try:
        result = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True,
                                text=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        print("[SKIP] git غير متاح - تخطي فحص التتبّع")
        return
    if result.returncode != 0:
        print("[SKIP] ليس مستودع git - تخطي فحص التتبّع")
        return
    tracked = result.stdout.splitlines()
    for name in tracked:
        base = name.rsplit("/", 1)[-1]
        if base == ".env" or (base.startswith(".env.") and base != ".env.example"):
            failures.append(f"{name}: ملف أسرار متتبّع في git - نفّذ git rm --cached")


def check_workflows() -> None:
    folder = ROOT / ".github" / "workflows"
    if not folder.exists():
        return
    for path in folder.glob("*.yml"):
        if path.name in DANGEROUS:
            failures.append(f"{path.name}: workflow خطر يجب حذفه")
        text = path.read_text(encoding="utf-8")
        if "contents: write" in text:
            failures.append(f"{path.name}: صلاحية كتابة على المستودع")


def main() -> int:
    check_encoding()
    check_secrets()
    check_gitignore()
    check_tracked_env()
    check_workflows()
    if failures:
        print("فشل فحص السلامة:")
        for item in failures:
            print(f"  - {item}")
        return 1
    print("فحص السلامة: نجح")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
