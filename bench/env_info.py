#!/usr/bin/env python3
"""測った機械と環境を JSON にする（OS・CPU・メモリ・Python・git の版・uv.lock のハッシュ・Java・pdftotext・OCR の道具・torch）。"""
import datetime, hashlib, json, os, platform, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))

def sh(*cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return (r.stdout or r.stderr).strip().splitlines()[0] if (r.stdout or r.stderr).strip() else None
    except Exception:
        return None

def cpu():
    if sys.platform == "darwin":
        return sh("sysctl", "-n", "machdep.cpu.brand_string")
    if os.path.exists("/proc/cpuinfo"):
        return next((l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name")), None)
    return platform.processor()

def mem_gb():
    if sys.platform == "darwin":
        v = sh("sysctl", "-n", "hw.memsize")
        return round(int(v) / 2**30, 1) if v else None
    if os.path.exists("/proc/meminfo"):
        kb = int(next(l.split()[1] for l in open("/proc/meminfo") if l.startswith("MemTotal")))
        return round(kb / 2**20, 1)

info = {
    "date_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    "platform": platform.platform(), "machine": platform.machine(), "cpu": cpu(), "cpus": os.cpu_count(), "memory_gb": mem_gb(),
    "python": platform.python_version(),
    "git_commit": sh("git", "-C", HERE, "rev-parse", "HEAD"), "git_dirty": bool(sh("git", "-C", HERE, "status", "--porcelain", "--", "..", ":(exclude)results")),  # 道具のコードと計測コード。結果フォルダは除く
    "uv_lock_sha256": hashlib.sha256(open(os.path.join(HERE, "uv.lock"), "rb").read()).hexdigest(),
    "uv": sh("uv", "--version"), "java": sh("java", "-version") if shutil.which("java") else None,
    "pdftotext": sh("pdftotext", "-v") if shutil.which("pdftotext") else None,
    # OCR を使う道具（docling+OCR）が拾うもの。リポジトリでは固定していないので記録する
    "tesseract": sh("tesseract", "--version") if shutil.which("tesseract") else None,
}
try:
    from importlib import metadata
    info["rapidocr"] = metadata.version("rapidocr")
except Exception:
    info["rapidocr"] = None
try:  # docling が使う計算装置
    import torch
    info["torch"] = torch.__version__
    info["torch_device"] = "mps" if torch.backends.mps.is_available() else ("cuda" if torch.cuda.is_available() else "cpu")
except Exception:
    info["torch"] = info["torch_device"] = None
json.dump(info, open(sys.argv[1], "w"), ensure_ascii=False, indent=1)
print(json.dumps(info, ensure_ascii=False))
