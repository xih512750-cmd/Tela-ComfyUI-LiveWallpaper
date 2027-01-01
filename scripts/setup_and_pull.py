#!/usr/bin/env python3
"""Tela x ComfyUI Universal 3s Loop Wallpaper Pack — One-Click Inspector, Setup & Model Puller.

Zero pre-bundled binaries or weights (100% BSL-1.1 / MIT / upstream-license compliant).
Features:
  - One-click full health inspection (--check / --check-interactive):
      1) Hardware & Disk check (GPU/VRAM/CUDA driver -> auto cu128/cu134, RAM -> auto 32G/16G)
      2) ComfyUI core built-in node check + ComfyUI Python package dependency check
      3) 7 required custom nodes presence + key-file check + ComfyUI 0.30.1 compat patch check
      4) Headless Tela runtime (tela.exe + tela.dll + version) & FFmpeg/FFprobe check
      5) All 12 models exact byte-size + magic header check (OK / UNMOUNTED / CORRUPTED / MISSING)
      6) Workflow installation & SHA-256 freshness check + live ComfyUI /object_info 91-node audit
  - One-click auto-fix (--fix / --install-plugins / --install-workflows / --patch-mie-compat)
  - Multi-source parallel Range download with resume (ModelScope / hf-mirror direct -> HuggingFace)
  - Official Tela v0.6.1 runtime installer with strict SHA-256 verification
  - Live URL probe (--verify-urls) and isolated pull verification (--pull-test)
"""

from __future__ import annotations

import argparse
import concurrent.futures
import ctypes
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

try:
    import requests  # type: ignore
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

PACK_ROOT = Path(__file__).resolve().parent.parent
MODELS_MANIFEST = PACK_ROOT / "manifest" / "models_manifest.json"
PLUGINS_MANIFEST = PACK_ROOT / "manifest" / "plugins_manifest.json"
WORKFLOWS_SRC = PACK_ROOT / "workflows"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def fmt_size(num_bytes: int) -> str:
    if num_bytes >= 1024**3:
        return f"{num_bytes / (1024**3):.2f} GiB"
    if num_bytes >= 1024**2:
        return f"{num_bytes / (1024**2):.1f} MiB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KiB"
    return f"{num_bytes} B"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_safetensors_header(header_bytes: bytes) -> tuple[bool, str]:
    if len(header_bytes) < 16:
        return False, "header too short"
    hlen = struct.unpack("<Q", header_bytes[:8])[0]
    if not (2 <= hlen <= 200 * 1024 * 1024):
        return False, f"invalid safetensors header length {hlen}"
    snippet = header_bytes[8 : min(len(header_bytes), 8 + min(hlen, 256))]
    if not snippet.lstrip().startswith(b"{"):
        return False, "safetensors metadata does not start with JSON '{'"
    return True, f"safetensors JSON header ({hlen:,} bytes)"


def verify_pt_magic(header_bytes: bytes) -> tuple[bool, str]:
    if header_bytes[:2] == b"PK":
        return True, "PyTorch ZIP archive (PK)"
    if header_bytes[:2] == b"\x80\x02":
        return True, "PyTorch pickle v2"
    return False, f"unexpected magic {header_bytes[:8]!r}"


def verify_local_model_header(path: Path) -> tuple[bool, str]:
    try:
        with path.open("rb") as f:
            hdr = f.read(256)
    except OSError as err:
        return False, f"unreadable ({err})"
    if path.suffix.lower() == ".safetensors":
        return verify_safetensors_header(hdr)
    return verify_pt_magic(hdr)


def http_probe(url: str, use_proxy: bool = False, timeout: int = 20) -> tuple[int, int, bool, bytes]:
    """Return (status_code, total_bytes, supports_range, first_64_bytes)."""
    headers = {"User-Agent": "Mozilla/5.0", "Range": "bytes=0-63", "Accept-Encoding": "identity"}
    if HAS_REQUESTS:
        sess = requests.Session()
        sess.trust_env = use_proxy
        r = sess.get(url, headers=headers, stream=True, allow_redirects=True, timeout=timeout)
        try:
            st = r.status_code
            cr = r.headers.get("Content-Range", "")
            supports_range = st == 206
            if "/" in cr:
                total = int(cr.split("/")[-1])
            else:
                total = int(r.headers.get("Content-Length") or 0)
            sample = b""
            if st in (200, 206):
                for blk in r.iter_content(chunk_size=64):
                    sample += blk
                    if len(sample) >= 64:
                        break
            return st, total, supports_range, sample[:64]
        finally:
            r.close()
    else:
        opener = (
            urllib.request.build_opener()
            if use_proxy
            else urllib.request.build_opener(urllib.request.ProxyHandler({}))
        )
        req = urllib.request.Request(url, headers=headers)
        with opener.open(req, timeout=timeout) as resp:
            st = resp.status
            cr = resp.headers.get("Content-Range", "")
            supports_range = st == 206
            if "/" in cr:
                total = int(cr.split("/")[-1])
            else:
                total = int(resp.headers.get("Content-Length") or 0)
            sample = resp.read(64)
            return st, total, supports_range, sample


def http_range_fetch(url: str, start: int, end: int, use_proxy: bool = False, timeout: int = 45) -> bytes:
    headers = {"User-Agent": "Mozilla/5.0", "Range": f"bytes={start}-{end}", "Accept-Encoding": "identity"}
    if HAS_REQUESTS:
        sess = requests.Session()
        sess.trust_env = use_proxy
        with sess.get(url, headers=headers, stream=True, allow_redirects=True, timeout=(20, timeout)) as resp:
            if resp.status_code not in (200, 206):
                raise RuntimeError(f"HTTP {resp.status_code}")
            buf = bytearray()
            for blk in resp.iter_content(chunk_size=512 * 1024):
                if blk:
                    buf.extend(blk)
            return bytes(buf)
    else:
        opener = (
            urllib.request.build_opener()
            if use_proxy
            else urllib.request.build_opener(urllib.request.ProxyHandler({}))
        )
        req = urllib.request.Request(url, headers=headers)
        with opener.open(req, timeout=timeout) as resp:
            if resp.status not in (200, 206):
                raise RuntimeError(f"HTTP {resp.status}")
            return resp.read()


def parallel_download(
    label: str,
    url: str,
    dest: Path,
    expected_bytes: int = 0,
    use_proxy: bool = False,
    workers: int = 12,
    chunk_mb: int = 16,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part_path = Path(str(dest) + ".part")
    meta_path = Path(str(dest) + ".donechunks")

    st, total, supports_range, _ = http_probe(url, use_proxy=use_proxy, timeout=30)
    if st not in (200, 206):
        raise RuntimeError(f"HTTP {st} probing {url}")
    if expected_bytes and total and total != expected_bytes:
        raise RuntimeError(f"Size mismatch on remote: got {total:,}, expected {expected_bytes:,}")
    if not total and expected_bytes:
        total = expected_bytes

    if dest.is_file() and total > 0 and dest.stat().st_size == total:
        hdr_ok, _ = verify_local_model_header(dest) if dest.suffix.lower() in (".safetensors", ".pt") else (True, "")
        if hdr_ok:
            print(f"  [已就绪跳过] {label} ({fmt_size(total)})")
            return dest

    if not supports_range or total < 16 * 1024 * 1024:
        print(f"  [单流下载] {label} ({fmt_size(total) if total else '未知大小'}) ...", flush=True)
        t0 = time.time()
        if HAS_REQUESTS:
            sess = requests.Session()
            sess.trust_env = use_proxy
            with sess.get(url, headers={"User-Agent": "Mozilla/5.0"}, stream=True, allow_redirects=True, timeout=60) as resp:
                resp.raise_for_status()
                with part_path.open("wb") as f:
                    for blk in resp.iter_content(chunk_size=512 * 1024):
                        if blk:
                            f.write(blk)
        else:
            opener = (
                urllib.request.build_opener()
                if use_proxy
                else urllib.request.build_opener(urllib.request.ProxyHandler({}))
            )
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with opener.open(req, timeout=60) as resp, part_path.open("wb") as f:
                shutil.copyfileobj(resp, f, length=512 * 1024)
        got = part_path.stat().st_size
        if expected_bytes and got != expected_bytes:
            raise RuntimeError(f"Downloaded {got:,} != expected {expected_bytes:,}")
        os.replace(part_path, dest)
        dt = max(time.time() - t0, 0.1)
        print(f"  [完成] {label} ({fmt_size(got)}, {dt:.1f}s, {(got/1048576)/dt:.1f} MB/s)", flush=True)
        return dest

    chunk_bytes = chunk_mb * 1024 * 1024
    nchunks = int(math.ceil(total / float(chunk_bytes)))

    done: set[int] = set()
    if part_path.is_file() and part_path.stat().st_size == total and meta_path.is_file():
        try:
            lines = meta_path.read_text(encoding="utf-8").splitlines()
            if lines and lines[0].strip() == f"{total}:{chunk_bytes}":
                done = {int(x.strip()) for x in lines[1:] if x.strip().isdigit()}
        except OSError:
            done = set()
    else:
        with part_path.open("wb") as f:
            f.seek(total - 1)
            f.write(b"\0")
        meta_path.write_text(f"{total}:{chunk_bytes}\n", encoding="utf-8")

    todo = [i for i in range(nchunks) if i not in done]
    actual_workers = min(workers, max(1, len(todo)))
    print(
        f"  [并行下载] {label} ({fmt_size(total)}, {nchunks} 块, 续传 {len(done)} 块, {actual_workers} 线程)",
        flush=True,
    )

    lock = threading.Lock()
    bytes_done = sum(min((i + 1) * chunk_bytes, total) - i * chunk_bytes for i in done)
    t0 = time.time()
    last_log = t0

    def fetch_one(idx: int) -> None:
        nonlocal bytes_done, last_log
        st_b = idx * chunk_bytes
        ed_b = min(total, (idx + 1) * chunk_bytes) - 1
        need = ed_b - st_b + 1
        for attempt in range(1, 7):
            try:
                data = http_range_fetch(url, st_b, ed_b, use_proxy=use_proxy, timeout=45)
                if len(data) != need:
                    raise RuntimeError(f"short read {len(data)}/{need}")
                with part_path.open("r+b") as wf:
                    wf.seek(st_b)
                    wf.write(data)
                with lock:
                    bytes_done += need
                    with meta_path.open("a", encoding="utf-8") as mf:
                        mf.write(f"{idx}\n")
                    now = time.time()
                    if now - last_log >= 5.0 or bytes_done >= total:
                        pct = bytes_done * 100.0 / total
                        spd = (bytes_done / 1048576.0) / max(now - t0, 0.1)
                        print(f"    -> {pct:5.1f}% ({fmt_size(bytes_done)}/{fmt_size(total)}) {spd:.1f} MB/s", flush=True)
                        last_log = now
                return
            except Exception as err:
                if attempt == 6:
                    raise RuntimeError(f"chunk {idx} failed: {err}") from err
                time.sleep(min(10, attempt * 2))

    with concurrent.futures.ThreadPoolExecutor(max_workers=actual_workers) as ex:
        futs = [ex.submit(fetch_one, i) for i in todo]
        for fut in concurrent.futures.as_completed(futs):
            fut.result()

    if expected_bytes and part_path.stat().st_size != expected_bytes:
        raise RuntimeError(f"Final file size {part_path.stat().st_size:,} != expected {expected_bytes:,}")
    os.replace(part_path, dest)
    meta_path.unlink(missing_ok=True)
    dt = max(time.time() - t0, 0.1)
    print(f"  [完成] {label} -> {dest} ({fmt_size(total)}, {dt:.1f}s, {(total/1048576)/dt:.1f} MB/s)", flush=True)
    return dest


def detect_comfy_dir(hint: str | None = None) -> Path | None:
    candidates = []
    if hint:
        hp = Path(hint)
        candidates.extend([hp, hp / "ComfyUI"])
    cwd = Path.cwd()
    for p in [cwd, cwd.parent, PACK_ROOT.parent, PACK_ROOT.parent.parent]:
        candidates.append(p)
        candidates.append(p / "ComfyUI")
    candidates.extend([
        Path(r"C:\ComfyUI"),
        Path(r"D:\ComfyUI"),
        Path(r"E:\ComfyUI"),
    ])
    for c in candidates:
        if (c / "main.py").is_file() and (c / "custom_nodes").is_dir():
            return c.resolve()
    return None


def find_comfy_python(comfy_dir: Path | None) -> Path:
    if comfy_dir:
        for cand in [
            comfy_dir.parent / "python_embeded" / "python.exe",
            comfy_dir / "python_embeded" / "python.exe",
            comfy_dir.parent / "python" / "python.exe",
            comfy_dir / "python" / "python.exe",
            comfy_dir.parent / "venv" / "Scripts" / "python.exe",
            comfy_dir / "venv" / "Scripts" / "python.exe",
            comfy_dir.parent / ".venv" / "Scripts" / "python.exe",
        ]:
            if cand.is_file():
                return cand.resolve()
    return Path(sys.executable).resolve()


def discover_extra_model_roots(comfy_dir: Path | None) -> list[Path]:
    roots: list[Path] = []
    if not comfy_dir:
        return roots
    roots.append(comfy_dir / "models")
    yaml_path = comfy_dir / "extra_model_paths.yaml"
    if yaml_path.is_file():
        text = yaml_path.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"^\s*base_path\s*:\s*(.+?)\s*$", text, re.MULTILINE):
            raw = m.group(1).strip().strip('"').strip("'")
            p = Path(raw)
            if p.is_dir():
                roots.append(p)
                if (p / "models").is_dir():
                    roots.append(p / "models")
        for m in re.finditer(
            r"^\s*(?:diffusion_models|text_encoders|vae|loras|ultralytics|frame_interpolation)\s*:\s*(.+?)\s*$",
            text,
            re.MULTILINE,
        ):
            raw = m.group(1).strip().strip('"').strip("'")
            p = Path(raw)
            if p.is_absolute() and p.parent.is_dir():
                roots.append(p.parent)
    env_models = os.environ.get("TELA_MODELS")
    if env_models and Path(env_models).is_dir():
        roots.append(Path(env_models))
    seen: list[Path] = []
    for r in roots:
        rr = r.resolve()
        if rr not in seen:
            seen.append(rr)
    return seen


def discover_unmounted_candidate_roots(mounted_roots: list[Path]) -> list[Path]:
    cands = [Path(r"D:\Tela\models"), Path(r"C:\Tela\models"), Path(r"D:\TelaModels"), Path(r"E:\Tela\models")]
    mounted_set = {r.resolve() for r in mounted_roots}
    out = []
    for c in cands:
        if c.is_dir() and c.resolve() not in mounted_set:
            out.append(c.resolve())
    return out


def inspect_model_status(
    rel_path: str,
    expected_bytes: int,
    mounted_roots: list[Path],
    unmounted_roots: list[Path],
) -> tuple[str, Path | None, str]:
    """Return (status, path, detail) where status in {'ok', 'unmounted', 'corrupted', 'missing'}."""
    corrupted_hit: tuple[Path, str] | None = None

    for root in mounted_roots:
        p = root / rel_path
        if p.is_file():
            sz = p.stat().st_size
            if sz == expected_bytes:
                hdr_ok, hdr_msg = verify_local_model_header(p)
                if hdr_ok:
                    return "ok", p, hdr_msg
                corrupted_hit = (p, f"字节一致但文件头损坏: {hdr_msg}")
            else:
                diff = sz - expected_bytes
                corrupted_hit = (p, f"大小不符 (实际 {sz:,} B / 期望 {expected_bytes:,} B, 差 {diff:+,} B)")
        part = Path(str(p) + ".part")
        if part.is_file() and corrupted_hit is None:
            corrupted_hit = (part, f"发现未下完的断点残留文件 ({fmt_size(part.stat().st_size)})")

    for root in unmounted_roots:
        p = root / rel_path
        if p.is_file() and p.stat().st_size == expected_bytes:
            hdr_ok, hdr_msg = verify_local_model_header(p)
            if hdr_ok:
                return "unmounted", p, f"已下载完好但未挂载到 extra_model_paths.yaml ({root})"

    if corrupted_hit is not None:
        return "corrupted", corrupted_hit[0], corrupted_hit[1]
    return "missing", None, f"未找到 ({fmt_size(expected_bytes)})"


def find_existing_model(rel_path: str, expected_bytes: int, search_roots: list[Path]) -> Path | None:
    st, p, _ = inspect_model_status(rel_path, expected_bytes, search_roots, [])
    return p if st == "ok" else None


def ensure_extra_model_paths(comfy_dir: Path, external_models_dir: Path) -> None:
    if external_models_dir.resolve() == (comfy_dir / "models").resolve():
        return
    yaml_path = comfy_dir / "extra_model_paths.yaml"
    marker = "# [TelaWallpaperPack]"
    existing = yaml_path.read_text(encoding="utf-8") if yaml_path.is_file() else ""
    base = str(external_models_dir.resolve()).replace("\\", "/")
    if base in existing.replace("\\", "/"):
        print(f"[配置] extra_model_paths.yaml 已包含 {external_models_dir}")
        return
    block = (
        f"\n{marker}\n"
        f"tela_wallpaper_pack:\n"
        f"    base_path: {external_models_dir.resolve()}\n"
        f"    diffusion_models: diffusion_models\n"
        f"    unet: diffusion_models\n"
        f"    text_encoders: text_encoders\n"
        f"    clip: text_encoders\n"
        f"    vae: vae\n"
        f"    loras: loras\n"
        f"    frame_interpolation: frame_interpolation\n"
        f"    ultralytics: ultralytics\n"
    )
    yaml_path.write_text(existing.rstrip() + "\n" + block, encoding="utf-8")
    print(f"[配置] 已自动写入外置模型目录至 {yaml_path}")


# ---------------------------------------------------------------------------
# Comprehensive Health / Integrity Inspection Engine (--check)
# ---------------------------------------------------------------------------

def get_system_ram_gib() -> tuple[float, float]:
    """Return (total_gib, free_gib) without external deps."""
    if os.name == "nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        st = MEMORYSTATUSEX()
        st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return st.ullTotalPhys / (1024**3), st.ullAvailPhys / (1024**3)
    return 0.0, 0.0


def inspect_hardware(comfy_dir: Path | None) -> dict:
    info = {
        "gpu_name": None,
        "vram_gib": 0.0,
        "driver": None,
        "recommended_tela_build": "cu128",
        "ram_total_gib": 0.0,
        "ram_free_gib": 0.0,
        "recommended_workflow": "16G 同画质通用版",
        "warnings": [],
    }
    print("\n=== [1/6] 硬件、显存、内存与磁盘质检 ===")
    # GPU via nvidia-smi
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=8,
        ).strip()
        if out:
            parts = [x.strip() for x in out.splitlines()[0].split(",")]
            if len(parts) >= 3:
                info["gpu_name"] = parts[0]
                info["vram_gib"] = float(parts[1]) / 1024.0
                info["driver"] = parts[2]
                drv_major = int(parts[2].split(".")[0]) if parts[2].split(".")[0].isdigit() else 0
                if "50" in parts[0] or drv_major >= 580:
                    info["recommended_tela_build"] = "cu134"
                print(
                    f"  [OK]   GPU: {parts[0]} ({info['vram_gib']:.1f} GiB VRAM) | 驱动 {parts[2]} -> 推荐 Tela {info['recommended_tela_build']}"
                )
                if info["vram_gib"] < 7.5:
                    msg = f"显存 {info['vram_gib']:.1f} GiB < 8 GiB，可能无法顺畅跑通 MiniMax-H3"
                    print(f"  [警告] {msg}")
                    info["warnings"].append(msg)
    except Exception:
        msg = "未检测到 nvidia-smi（请确认已安装 NVIDIA 显卡与官方驱动）"
        print(f"  [警告] {msg}")
        info["warnings"].append(msg)

    # RAM
    tot_ram, free_ram = get_system_ram_gib()
    info["ram_total_gib"] = tot_ram
    info["ram_free_gib"] = free_ram
    if tot_ram > 0:
        if tot_ram >= 24.0:
            info["recommended_workflow"] = "32G 满速稳态版"
            print(f"  [OK]   系统内存: {tot_ram:.1f} GiB (当前空闲 {free_ram:.1f} GiB) -> 推荐「32G 满速稳态版」工作流")
        elif tot_ram >= 14.0:
            info["recommended_workflow"] = "16G 同画质通用版"
            print(f"  [OK]   系统内存: {tot_ram:.1f} GiB (当前空闲 {free_ram:.1f} GiB) -> 推荐「16G 同画质通用版」工作流（模型务必放 NVMe SSD）")
        else:
            msg = f"系统内存仅 {tot_ram:.1f} GiB (< 16 GiB)，跑 MiniMax-H3 风险较高"
            print(f"  [警告] {msg}")
            info["warnings"].append(msg)

    # Disk space on ComfyUI drive
    if comfy_dir:
        usage = shutil.disk_usage(comfy_dir)
        free_g = usage.free / (1024**3)
        drive_label = comfy_dir.drive or str(comfy_dir)
        tag = "[OK]  " if free_g >= 50 else "[提示]"
        print(f"  {tag} 所在磁盘 ({drive_label}) 剩余空间: {free_g:.1f} GiB（全量 12 模型约需 42.5 GiB，建议放 NVMe 固态）")
    return info


def inspect_core_and_python(comfy_dir: Path) -> tuple[list[dict], list[dict]]:
    manifest = load_json(PLUGINS_MANIFEST)
    missing_core: list[dict] = []
    missing_pkgs: list[dict] = []
    print("\n=== [2/6] ComfyUI 内核节点 & Python 依赖质检 ===")

    for item in manifest.get("required_core_files", []):
        p = comfy_dir / item["rel_path"]
        if p.is_file():
            print(f"  [OK]   内核模块 {item['rel_path']}")
        else:
            print(f"  [缺失] 内核模块 {item['rel_path']} — {item['role']}（ComfyUI 版本过旧，请升级至 >= 0.30.1）")
            missing_core.append(item)

    py_exe = find_comfy_python(comfy_dir)
    print(f"  [信息] 检测目标 Python: {py_exe}")
    pkgs = manifest.get("required_python_packages", [])
    check_expr = (
        "import importlib, json; "
        f"mods = {[p['import_name'] for p in pkgs]!r}; "
        "res = {}; "
        "exec('''for m in mods:\n"
        "  try:\n"
        "    mod = importlib.import_module(m)\n"
        "    res[m] = getattr(mod, '__version__', 'installed')\n"
        "  except Exception as e:\n"
        "    res[m] = None\n'''); "
        "print(json.dumps(res))"
    )
    try:
        out = subprocess.check_output([str(py_exe), "-c", check_expr], stderr=subprocess.DEVNULL, text=True, timeout=25)
        res = json.loads(out.strip().splitlines()[-1])
        for p in pkgs:
            ver = res.get(p["import_name"])
            if ver:
                print(f"  [OK]   Python 包 {p['import_name']:14s} ({ver}) - {p['role']}")
            else:
                print(f"  [缺失] Python 包 {p['import_name']:14s} (pip install {p['pip_name']}) - {p['role']}")
                missing_pkgs.append(p)
    except Exception as err:
        print(f"  [警告] 无法调用 {py_exe} 检测 Python 依赖: {err}")
    return missing_core, missing_pkgs


def check_plugins(comfy_dir: Path) -> tuple[list[dict], bool]:
    """Return (missing_or_broken_plugins, needs_mie_compat_patch)."""
    manifest = load_json(PLUGINS_MANIFEST)
    cn_dir = comfy_dir / "custom_nodes"
    missing: list[dict] = []
    needs_patch = False
    print("\n=== [3/6] 7 个必需 ComfyUI 自定义插件质检 ===")
    for p in manifest["required_custom_nodes"]:
        folder = cn_dir / p["folder"]
        key_files = p.get("key_files", ["__init__.py"])
        if not folder.is_dir():
            print(f"  [缺失] {p['folder']:26s} ({p['license']}) - {p['role']}")
            missing.append(p)
            continue
        missing_kf = [kf for kf in key_files if not (folder / kf).is_file()]
        if missing_kf:
            print(f"  [残缺] {p['folder']:26s} 缺少关键文件 {missing_kf}（建议重装）")
            missing.append(p)
        else:
            print(f"  [OK]   {p['folder']:26s} ({p['license']}) - {p['role']}")

    sampler_v2 = cn_dir / "ComfyUI-Mie-Tela" / "sampler_v2.py"
    if sampler_v2.is_file():
        txt = sampler_v2.read_text(encoding="utf-8", errors="ignore")
        if "def validate_inputs(cls, residency_policy=AUTOMATIC, vram_budget=None" in txt:
            print("  [OK]   ComfyUI-Mie-Tela 已打 ComfyUI 0.30.1 动态下拉校验兼容补丁")
        else:
            print("  [需补] ComfyUI-Mie-Tela 缺少 ComfyUI 0.30.1 兼容补丁（运行 --patch-mie-compat 可秒修）")
            needs_patch = True
    return missing, needs_patch


def inspect_tela_and_ffmpeg(comfy_dir: Path) -> dict:
    res = {"tela_exe": None, "tela_version": None, "tela_ok": False, "ffmpeg": None, "ffprobe": None}
    print("\n=== [4/6] 无端 Tela 运行时 & FFmpeg 质检 ===")

    # (path, is_active_for_comfyui, label)
    cands: list[tuple[Path, bool, str]] = []
    env_exe = os.environ.get("TELA_EXECUTABLE")
    if env_exe:
        cands.append((Path(env_exe), True, "TELA_EXECUTABLE"))
    rt_root = comfy_dir / "custom_nodes" / "ComfyUI-Mie-Tela" / ".runtime"
    if rt_root.is_dir():
        for exe in sorted(rt_root.rglob("tela.exe")):
            cands.append((exe, True, "ComfyUI-Mie-Tela 托管"))
    shared_rt = comfy_dir / "tela-runtime"
    if shared_rt.is_dir():
        for exe in sorted(shared_rt.rglob("tela.exe")):
            cands.append((exe, True, "共享 tela-runtime"))
    which_tela = shutil.which("tela")
    if which_tela:
        cands.append((Path(which_tela), True, "PATH"))
    for common in [Path(r"D:\Tela\bin\tela.exe"), Path(r"C:\Tela\bin\tela.exe"), Path(r"E:\Tela\bin\tela.exe")]:
        cands.append((common, False, "未绑定环境变量的本地目录"))

    seen: set[Path] = set()
    for c, is_active, src_label in cands:
        if not c.is_file():
            continue
        cr = c.resolve()
        if cr in seen:
            continue
        seen.add(cr)
        dll_ok = (cr.parent / "tela.dll").is_file()
        try:
            ver_out = subprocess.check_output([str(cr), "--version"], stderr=subprocess.STDOUT, text=True, timeout=10).strip()
            first_line = ver_out.splitlines()[0] if ver_out else "unknown"
            res["tela_exe"] = cr
            res["tela_version"] = first_line
            res["tela_ok"] = dll_ok and is_active
            if dll_ok and is_active:
                print(f"  [OK]   Tela 引擎 ({src_label}): {cr} | {first_line} | tela.dll=OK")
            elif dll_ok and not is_active:
                print(f"  [未绑] 发现 {cr} ({first_line})，但未设置 TELA_EXECUTABLE 也未放入 .runtime/，ComfyUI 暂未识别")
            else:
                print(f"  [残缺] Tela 引擎: {cr} | {first_line} | 缺少同目录 tela.dll")
            break
        except Exception as err:
            print(f"  [警告] 发现 {cr} 但执行 --version 失败: {err}")

    if not res["tela_ok"]:
        print("  [缺失] 未检测到可用的无端 Tela v0.6.1 运行时（启动 ComfyUI 点 Tela Check Runtime -> Update Tela，或运行本脚本 --install-tela）")

    # FFmpeg / FFprobe
    for tool in ("ffmpeg", "ffprobe"):
        found = shutil.which(tool)
        if not found:
            for extra in [
                comfy_dir.parent / "ffmpeg-8.0.1-full_build" / "bin" / f"{tool}.exe",
                Path(os.environ.get("LOCALAPPDATA", "")) / "ffmpeg" / "bin" / f"{tool}.exe",
            ]:
                if extra.is_file():
                    found = str(extra)
                    break
        res[tool] = found
        if found:
            print(f"  [OK]   {tool:8s}: {found}")
        else:
            print(f"  [提示] 未在 PATH 找到 {tool}（如 ComfyUI-Mie-Tela 未内置下载，视频导出可能报错）")
    return res


def inspect_models(comfy_dir: Path) -> dict:
    manifest = load_json(MODELS_MANIFEST)
    mounted_roots = discover_extra_model_roots(comfy_dir)
    unmounted_roots = discover_unmounted_candidate_roots(mounted_roots)

    summary = {"ok": [], "unmounted": [], "corrupted": [], "missing_core": [], "missing_zone_b": [], "unmounted_dirs": set()}
    print("\n=== [5/6] 12 个模型文件全量质检（精确字节 + 文件头校验） ===")
    print(f"  [搜索] 已挂载模型根目录: {', '.join(str(r) for r in mounted_roots)}")

    for m in manifest["models"]:
        st, p, detail = inspect_model_status(m["rel_path"], m["expected_bytes"], mounted_roots, unmounted_roots)
        grp_tag = "核心" if m["group"] == "core" else "B区可选"
        if st == "ok":
            print(f"  [OK]     ({grp_tag}) {m['rel_path']:58s} ({fmt_size(m['expected_bytes'])})")
            summary["ok"].append(m)
        elif st == "unmounted":
            print(f"  [未挂载] ({grp_tag}) {m['rel_path']:58s} -> {p} ({detail})")
            summary["unmounted"].append((m, p))
            if p:
                # extract root by stripping rel_path parts
                rel_parts = len(Path(m["rel_path"]).parts)
                root_dir = p.parents[rel_parts - 1]
                summary["unmounted_dirs"].add(root_dir)
        elif st == "corrupted":
            print(f"  [已损坏] ({grp_tag}) {m['rel_path']:58s} -> {p} | {detail}")
            summary["corrupted"].append((m, p, detail))
        else:
            print(f"  [缺失]   ({grp_tag}) {m['rel_path']:58s} ({fmt_size(m['expected_bytes'])})")
            if m["group"] == "core":
                summary["missing_core"].append(m)
            else:
                summary["missing_zone_b"].append(m)
    return summary


def inspect_workflows_and_live_nodes(comfy_dir: Path, comfy_url: str = "http://127.0.0.1:8188") -> dict:
    dst_dir = comfy_dir / "user" / "default" / "workflows"
    res = {"missing": [], "outdated": [], "ok": [], "live_checked": False, "live_missing_nodes": []}
    print("\n=== [6/6] 工作流同步状态 & ComfyUI 节点注册质检 ===")

    pack_wfs = sorted(WORKFLOWS_SRC.glob("*.json"))
    all_node_types: set[str] = set()
    for src in pack_wfs:
        wf_data = json.loads(src.read_text(encoding="utf-8"))
        for n in wf_data.get("nodes", []):
            if n.get("type") and n["type"] != "MarkdownNote":
                all_node_types.add(n["type"])
        dst = dst_dir / src.name
        if not dst.is_file():
            print(f"  [缺失] {src.name}（尚未安装到 ComfyUI 工作流目录）")
            res["missing"].append(src)
        elif sha256_file(src) != sha256_file(dst):
            print(f"  [旧版] {src.name}（ComfyUI 里版本与整合包不一致，建议运行 --install-workflows 更新）")
            res["outdated"].append(src)
        else:
            print(f"  [OK]   {src.name}（已安装且与最新版逐字节一致）")
            res["ok"].append(src)

    # Optional live check against running ComfyUI /object_info
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"{comfy_url}/object_info", timeout=3) as resp:
            obj_info = json.loads(resp.read().decode("utf-8"))
        res["live_checked"] = True
        missing_types = sorted(t for t in all_node_types if t not in obj_info)
        res["live_missing_nodes"] = missing_types
        if not missing_types:
            print(f"  [OK]   在线节点注册表复核 ({comfy_url}): 工作流全部 {len(all_node_types)} 种节点均已成功注册，0 爆红！")
        else:
            print(f"  [爆红] 在线节点注册表复核发现 {len(missing_types)} 个未注册节点: {missing_types}")
    except Exception:
        print(f"  [跳过] ComfyUI 当前未运行 ({comfy_url})，启动后再跑一次质检可实时校验全部 {len(all_node_types)} 种节点是否爆红")
    return res


def run_full_check(comfy_dir: Path, comfy_url: str = "http://127.0.0.1:8188") -> dict:
    print("=" * 74)
    print("  Tela × ComfyUI 动态壁纸扩展包 — 一键全量质检报告")
    print(f"  ComfyUI 目录：{comfy_dir}")
    print("=" * 74)
    hw = inspect_hardware(comfy_dir)
    missing_core, missing_pkgs = inspect_core_and_python(comfy_dir)
    missing_plugins, needs_patch = check_plugins(comfy_dir)
    rt = inspect_tela_and_ffmpeg(comfy_dir)
    models = inspect_models(comfy_dir)
    wfs = inspect_workflows_and_live_nodes(comfy_dir, comfy_url=comfy_url)

    critical_issues = (
        len(missing_core)
        + len(missing_pkgs)
        + len(missing_plugins)
        + (0 if rt["tela_ok"] else 1)
        + len(models["corrupted"])
        + len(models["missing_core"])
        + len(models["unmounted"])
        + len(wfs["live_missing_nodes"])
    )
    minor_issues = (1 if needs_patch else 0) + len(models["missing_zone_b"]) + len(wfs["missing"]) + len(wfs["outdated"])

    print("\n" + "=" * 74)
    print("  质检汇总结论")
    print("=" * 74)
    miss_pkg_names = [p["pip_name"] for p in missing_pkgs]
    miss_plg_names = [p["folder"] for p in missing_plugins]
    print(f"  1. ComfyUI 内核节点 : {'通过' if not missing_core else f'缺失 {len(missing_core)} 个 (需升级 ComfyUI)'}")
    print(f"  2. Python 必需依赖  : {'通过' if not missing_pkgs else f'缺失 {len(missing_pkgs)} 个 ({miss_pkg_names})'}")
    print(f"  3. 7 个自定义插件   : {'7/7 完整' if not missing_plugins else f'缺失/残缺 {len(missing_plugins)} 个 ({miss_plg_names})'}")
    print(f"  4. 0.30.1 兼容补丁  : {'已就绪' if not needs_patch else '待打补丁 (--patch-mie-compat)'}")
    print(f"  5. 无端 Tela 引擎   : {'就绪 (' + str(rt['tela_version']) + ')' if rt['tela_ok'] else '未安装 (可用 Update Tela 或 --install-tela)'}")
    print(
        f"  6. 12 个模型完整性  : 完好 {len(models['ok'])}/12 | 未挂载 {len(models['unmounted'])} | "
        f"已损坏 {len(models['corrupted'])} | 核心缺失 {len(models['missing_core'])} | B区可选缺失 {len(models['missing_zone_b'])}"
    )
    print(
        f"  7. 3s 零虚化工作流  : 最新 {len(wfs['ok'])} | 未装 {len(wfs['missing'])} | 旧版 {len(wfs['outdated'])}"
        + (f" | 在线节点爆红 {len(wfs['live_missing_nodes'])}" if wfs["live_checked"] else "")
    )
    if critical_issues == 0 and minor_issues == 0:
        print("\n  [总评: PASS] 全部质检项目 100% 通过，可直接打开 ComfyUI 运行！")
    elif critical_issues == 0:
        print(f"\n  [总评: 基本就绪] 核心项全部通过，仅有 {minor_issues} 项可选/更新提示。")
    else:
        print(f"\n  [总评: 发现 {critical_issues} 项阻断缺失] 请运行一键修复（--fix 或交互菜单）补齐后再跑。")
    print("=" * 74)

    return {
        "hw": hw,
        "missing_core": missing_core,
        "missing_pkgs": missing_pkgs,
        "missing_plugins": missing_plugins,
        "needs_patch": needs_patch,
        "rt": rt,
        "models": models,
        "wfs": wfs,
        "critical_issues": critical_issues,
        "minor_issues": minor_issues,
    }


def install_missing_plugins(comfy_dir: Path, plugins: list[dict] | None = None) -> int:
    if plugins is None:
        plugins, _ = check_plugins(comfy_dir)
    if not plugins:
        print("[OK] 全部 7 个必需插件均已安装，无需补装。")
        return 0

    cn_dir = comfy_dir / "custom_nodes"
    py_exe = find_comfy_python(comfy_dir)
    print(f"\n=== 一键补装 {len(plugins)} 个缺失插件（免 Git，ZIP 直装） ===")
    failed = 0
    for p in plugins:
        folder = cn_dir / p["folder"]
        url = p["zip_url"]
        print(f"\n[插件] {p['folder']} <- {url}")
        installed = False
        for use_proxy in (True, False):
            tmp_zip = Path(tempfile.gettempdir()) / f"_plugin_{p['folder']}.zip"
            try:
                parallel_download(p["folder"], url, tmp_zip, expected_bytes=0, use_proxy=use_proxy, workers=4, chunk_mb=8)
                with zipfile.ZipFile(tmp_zip, "r") as zf:
                    top_dirs = {name.split("/")[0] for name in zf.namelist() if "/" in name}
                    extract_tmp = Path(tempfile.mkdtemp(prefix="comfy_plugin_"))
                    zf.extractall(extract_tmp)
                tmp_zip.unlink(missing_ok=True)
                src_dir = extract_tmp / next(iter(top_dirs)) if len(top_dirs) == 1 else extract_tmp
                if folder.exists():
                    shutil.rmtree(folder)
                shutil.move(str(src_dir), str(folder))
                shutil.rmtree(extract_tmp, ignore_errors=True)
                print(f"  [OK] 已解压到 {folder}")

                req = folder / "requirements.txt"
                if req.is_file() and req.read_text(encoding="utf-8", errors="ignore").strip():
                    print(f"  [依赖] 正在用 {py_exe.name} 安装 {p['folder']}/requirements.txt ...")
                    subprocess.run([str(py_exe), "-m", "pip", "install", "-r", str(req)], check=False)
                installed = True
                break
            except Exception as err:
                tmp_zip.unlink(missing_ok=True)
                print(f"  [尝试失败 proxy={use_proxy}] {err}")
        if not installed:
            print(f"  [失败] 插件 {p['folder']} 自动下载失败，请手动从 {p['repo']} 下载放入 custom_nodes/")
            failed += 1
    patch_mie_compat(comfy_dir)
    return failed


def patch_mie_compat(comfy_dir: Path) -> bool:
    sampler_v2 = comfy_dir / "custom_nodes" / "ComfyUI-Mie-Tela" / "sampler_v2.py"
    if not sampler_v2.is_file():
        print("[跳过] 未找到 ComfyUI-Mie-Tela/sampler_v2.py")
        return False
    txt = sampler_v2.read_text(encoding="utf-8")
    if "def validate_inputs(cls, residency_policy=AUTOMATIC, vram_budget=None" in txt:
        print("[OK] ComfyUI-Mie-Tela 兼容补丁已存在")
        return True
    changed = False
    if "from .residency import normalize_residency" in txt and "AUTOMATIC" not in txt.split("\n", 20)[13]:
        txt = txt.replace(
            "from .residency import normalize_residency",
            "from .residency import AUTOMATIC, normalize_residency",
            1,
        )
        changed = True
    anchor = (
        "    @classmethod\n"
        "    def execute(cls, options=None, **settings):\n"
        "        merged = dict(options or {})\n"
        '        if "vram_budget" in settings:\n'
    )
    patch = (
        "    @classmethod\n"
        "    def validate_inputs(cls, residency_policy=AUTOMATIC, vram_budget=None, ram_budget=None, gpu_limit=None):\n"
        "        return super().validate_inputs(residency_policy=residency_policy)\n\n"
        + anchor
    )
    if anchor in txt:
        txt = txt.replace(anchor, patch, 1)
        changed = True
    if changed:
        sampler_v2.write_text(txt, encoding="utf-8")
        print("[OK] 已应用 ComfyUI 0.30.1 TelaRuntimeSettingsV2 校验兼容补丁")
        return True
    return False


def install_workflows(comfy_dir: Path) -> None:
    dst_dir = comfy_dir / "user" / "default" / "workflows"
    dst_dir.mkdir(parents=True, exist_ok=True)
    print("\n=== 安装/更新工作流到 ComfyUI ===")
    for wf in sorted(WORKFLOWS_SRC.glob("*.json")):
        dst = dst_dir / wf.name
        shutil.copy2(wf, dst)
        print(f"  [OK] {wf.name} -> {dst}")


def install_tela_runtime(target_dir: Path, build: str = "cu128") -> Path:
    manifest = load_json(MODELS_MANIFEST)["tela_runtime"]
    key = f"windows_{build}"
    if key not in manifest:
        raise ValueError(f"Unsupported Tela build {build!r}, choose cu128 or cu134")
    pkg = manifest[key]
    tmp_zip = target_dir / f"_dl_{pkg['name']}"
    print(f"\n=== 下载官方 Tela {manifest['recommended_version']} ({build}, BSL-1.1) ===")
    parallel_download(
        f"Tela {manifest['recommended_version']} {build}",
        pkg["url"],
        tmp_zip,
        expected_bytes=0,
        use_proxy=True,
        workers=8,
        chunk_mb=16,
    )
    got_sha = sha256_file(tmp_zip)
    if got_sha.lower() != pkg["sha256"].lower():
        tmp_zip.unlink(missing_ok=True)
        raise RuntimeError(f"SHA-256 mismatch! got={got_sha}, expected={pkg['sha256']}")
    print(f"  [SHA-256 校验通过] {got_sha[:16]}...")
    target_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(tmp_zip, "r") as zf:
        zf.extractall(target_dir)
    tmp_zip.unlink(missing_ok=True)
    for required_notice in ("LICENSE", "LICENSE.LGPL-2.1", "THIRD_PARTY_NOTICES.txt"):
        if not (target_dir / required_notice).is_file():
            print(f"  [警告] 未在解压目录看到 {required_notice}")
    exe = target_dir / "bin" / "tela.exe"
    print(f"  [OK] Tela 官方运行时已解压就绪：{exe}")
    return exe


def cmd_verify_urls() -> int:
    manifest = load_json(MODELS_MANIFEST)
    print("=== 在线校验全部 12 个模型 + 官方 Tela v0.6.1 链接可用性 ===")
    all_ok = True
    for idx, m in enumerate(manifest["models"], 1):
        exp = m["expected_bytes"]
        passed = False
        details = []
        for src in m["sources"]:
            try:
                st, total, rng, sample = http_probe(src["url"], use_proxy=src["use_proxy"], timeout=18)
                ok_sz = total == exp
                if m["rel_path"].endswith(".safetensors"):
                    ok_hdr, hdr_msg = verify_safetensors_header(sample)
                else:
                    ok_hdr, hdr_msg = verify_pt_magic(sample)
                if st in (200, 206) and ok_sz and ok_hdr:
                    passed = True
                    details.append(f"OK[{src['name']}: {fmt_size(total)}, {hdr_msg}]")
                    break
                details.append(f"WARN[{src['name']}: HTTP {st}, sz={total}/{exp}, {hdr_msg}]")
            except Exception as err:
                details.append(f"ERR[{src['name']}: {type(err).__name__}]")
        mark = "[PASS]" if passed else "[FAIL]"
        print(f"  {mark} ({idx:2d}/12) {m['rel_path']:58s} -> {' | '.join(details)}")
        if not passed:
            all_ok = False

    tela = manifest["tela_runtime"]
    for b in ("windows_cu128", "windows_cu134"):
        pkg = tela[b]
        try:
            st, total, rng, sample = http_probe(pkg["url"], use_proxy=True, timeout=18)
            ok = st in (200, 206) and sample[:2] == b"PK" and total > 100 * 1024 * 1024
            print(
                f"  {'[PASS]' if ok else '[FAIL]'} (Tela ) {pkg['name']:58s} -> HTTP {st}, {fmt_size(total)}, ZIP={'PK' if sample[:2]==b'PK' else 'BAD'}"
            )
            if not ok:
                all_ok = False
        except Exception as err:
            print(f"  [FAIL] (Tela ) {pkg['name']:58s} -> ERR: {err}")
            all_ok = False
    return 0 if all_ok else 1


def pull_models(
    models_dir: Path,
    group: str = "all",
    extra_search_roots: list[Path] | None = None,
    prefer_official: bool = False,
    workers: int = 12,
) -> tuple[int, int]:
    manifest = load_json(MODELS_MANIFEST)
    targets = [m for m in manifest["models"] if group == "all" or m["group"] == group]
    search_roots = [models_dir] + (extra_search_roots or [])
    total_bytes = sum(m["expected_bytes"] for m in targets)
    print(f"\n=== 开始拉取模型（档位={group}，共 {len(targets)} 个，总计 {fmt_size(total_bytes)}）===")
    print(f"    目标目录：{models_dir}")
    ok_count = 0
    for idx, m in enumerate(targets, 1):
        rel = m["rel_path"]
        exp = m["expected_bytes"]
        dest = models_dir / rel
        existing = find_existing_model(rel, exp, search_roots)
        if existing is not None:
            print(f"[{idx:2d}/{len(targets)}] [已存在校验通过] {m['name']} -> {existing}")
            ok_count += 1
            continue
        # Remove corrupted file at dest if present
        if dest.is_file() and dest.stat().st_size != exp:
            print(f"  [清理损坏文件] {dest} (大小不符，将重新拉取)")
            dest.unlink(missing_ok=True)
        print(f"\n[{idx:2d}/{len(targets)}] {m['name']} ({fmt_size(exp)})")
        sources = list(m["sources"])
        if prefer_official:
            sources.reverse()
        last_err = None
        for src in sources:
            try:
                print(f"  尝试源：{src['name']} -> {src['url']}")
                parallel_download(
                    m["id"],
                    src["url"],
                    dest,
                    expected_bytes=exp,
                    use_proxy=src["use_proxy"],
                    workers=workers,
                    chunk_mb=16,
                )
                ok_count += 1
                last_err = None
                break
            except Exception as err:
                last_err = err
                print(f"  [源失败，自动切换下一个源] {err}")
        if last_err is not None:
            print(f"  [失败] {m['name']}: {last_err}")
    return ok_count, len(targets)


def run_auto_fix(comfy_dir: Path, report: dict, models_dir: Path | None = None, group: str = "all") -> int:
    print("\n=== 开始一键自动修复缺项 ===")
    # 1. Mount any already-downloaded unmounted model roots first!
    for udir in sorted(report["models"]["unmounted_dirs"]):
        ensure_extra_model_paths(comfy_dir, udir)
    # 2. Install missing plugins
    if report["missing_plugins"]:
        install_missing_plugins(comfy_dir, report["missing_plugins"])
    # 3. Install missing Python packages
    if report["missing_pkgs"]:
        py_exe = find_comfy_python(comfy_dir)
        pip_names = [p["pip_name"] for p in report["missing_pkgs"]]
        print(f"\n=== 补装缺失 Python 依赖: {pip_names} ===")
        subprocess.run([str(py_exe), "-m", "pip", "install", *pip_names], check=False)
    # 4. Patch Mie-Tela 0.30.1 compat
    if report["needs_patch"] or report["missing_plugins"]:
        patch_mie_compat(comfy_dir)
    # 5. Install / refresh workflows
    if report["wfs"]["missing"] or report["wfs"]["outdated"]:
        install_workflows(comfy_dir)
    # 6. Install Tela runtime if missing
    if not report["rt"]["tela_ok"]:
        build = report["hw"]["recommended_tela_build"]
        sub = "tela-v0.6.1" if build == "cu128" else f"tela-v0.6.1-{build}"
        tdir = comfy_dir / "custom_nodes" / "ComfyUI-Mie-Tela" / ".runtime" / sub
        try:
            install_tela_runtime(tdir, build=build)
        except Exception as err:
            print(f"  [提示] 自动下载官方 Tela 失败 ({err})，启动 ComfyUI 后点 Tela Check Runtime -> Update Tela 即可。")
    # 7. Pull missing / corrupted models
    need_models = report["models"]["corrupted"] or report["models"]["missing_core"] or (
        group == "all" and report["models"]["missing_zone_b"]
    )
    if need_models:
        target_mdir = models_dir or (comfy_dir / "models")
        ensure_extra_model_paths(comfy_dir, target_mdir)
        roots = discover_extra_model_roots(comfy_dir)
        pull_models(target_mdir, group=group, extra_search_roots=roots)

    print("\n=== 修复完成，正在自动复检 ===")
    final = run_full_check(comfy_dir)
    return 0 if final["critical_issues"] == 0 else 1


def cmd_pull_test(test_dir: Path, max_full_mb: int = 150) -> int:
    manifest = load_json(MODELS_MANIFEST)
    test_dir.mkdir(parents=True, exist_ok=True)
    print(f"=== 独立隔离实测拉取管线：{test_dir} (<= {max_full_mb} MiB 全量实下，大文件真实首尾分块实测) ===")
    passed = 0
    for idx, m in enumerate(manifest["models"], 1):
        exp = m["expected_bytes"]
        rel = m["rel_path"]
        dest = test_dir / rel
        if exp <= max_full_mb * 1024 * 1024:
            print(f"\n[{idx:2d}/12 FULL PULL] {m['name']} ({fmt_size(exp)})")
            ok = False
            for src in m["sources"]:
                try:
                    parallel_download(m["id"], src["url"], dest, expected_bytes=exp, use_proxy=src["use_proxy"], workers=8, chunk_mb=8)
                    hdr_ok, msg = verify_local_model_header(dest)
                    if dest.stat().st_size == exp and hdr_ok:
                        print(f"  [FULL PASS] size={dest.stat().st_size:,} EXACT, {msg}")
                        ok = True
                        passed += 1
                        break
                except Exception as err:
                    print(f"  [源回退] {src['name']}: {err}")
            if not ok:
                print(f"  [FULL FAIL] {rel}")
        else:
            print(f"\n[{idx:2d}/12 RANGE PULL] {m['name']} ({fmt_size(exp)})")
            ok = False
            for src in m["sources"]:
                try:
                    t0 = time.time()
                    st, total, rng, _ = http_probe(src["url"], use_proxy=src["use_proxy"], timeout=20)
                    if st != 206 or total != exp:
                        raise RuntimeError(f"HTTP {st}, total={total} != {exp}")
                    first_1m = http_range_fetch(src["url"], 0, 1024 * 1024 - 1, use_proxy=src["use_proxy"])
                    last_64k = http_range_fetch(src["url"], exp - 65536, exp - 1, use_proxy=src["use_proxy"])
                    dt = max(time.time() - t0, 0.05)
                    hdr_ok, msg = verify_safetensors_header(first_1m[:256])
                    if len(first_1m) == 1024 * 1024 and len(last_64k) == 65536 and hdr_ok:
                        spd = ((len(first_1m) + len(last_64k)) / 1048576.0) / dt
                        print(f"  [RANGE PASS] {src['name']} | exact={total:,}B | first 1MiB + tail 64KiB OK ({spd:.1f} MB/s) | {msg}")
                        ok = True
                        passed += 1
                        break
                except Exception as err:
                    print(f"  [源回退] {src['name']}: {err}")
            if not ok:
                print(f"  [RANGE FAIL] {rel}")
    print(f"\n=== 隔离实测结果：{passed}/12 通过 ===")
    return 0 if passed == 12 else 1


def prompt_comfy_dir(comfy_hint: str | None) -> Path | None:
    if comfy_hint:
        comfy_hint = comfy_hint.strip().strip('"').rstrip("\\/")
    comfy_dir = detect_comfy_dir(comfy_hint)
    if comfy_hint and comfy_dir:
        print(f"已确认 ComfyUI 目录：{comfy_dir}")
        return comfy_dir
    if comfy_dir:
        print(f"自动检测到 ComfyUI 目录：{comfy_dir}")
        custom = input("直接回车确认，或把你的 ComfyUI 文件夹拖进来后回车：").strip().strip('"')
        if custom:
            comfy_dir = detect_comfy_dir(custom) or Path(custom).resolve()
    else:
        custom = input("请把你的 ComfyUI 根目录（含 main.py）拖进来后回车：").strip().strip('"')
        comfy_dir = (detect_comfy_dir(custom) or Path(custom).resolve()) if custom else None

    if not comfy_dir or not (comfy_dir / "main.py").is_file():
        print("[错误] 找不到有效的 ComfyUI 目录（缺少 main.py）。")
        return None
    return comfy_dir


def interactive_check_and_fix(comfy_hint: str | None) -> int:
    comfy_dir = prompt_comfy_dir(comfy_hint)
    if not comfy_dir:
        return 1
    report = run_full_check(comfy_dir)
    if report["critical_issues"] == 0 and report["minor_issues"] == 0:
        return 0
    ans = input("\n检测到缺失或可更新项，是否立刻执行【一键自动修复】（补插件/打补丁/更工作流/拉缺模型）？[y/N]: ").strip().lower()
    if ans in ("y", "yes"):
        default_models = comfy_dir / "models"
        mdir_raw = input(f"缺失模型下载存放目录 [默认回车 {default_models}，可填 D:\\TelaModels]：").strip().strip('"')
        mdir = Path(mdir_raw).resolve() if mdir_raw else default_models
        return run_auto_fix(comfy_dir, report, models_dir=mdir, group="all")
    return 0 if report["critical_issues"] == 0 else 1


def interactive_menu(comfy_hint: str | None) -> int:
    print("=" * 72)
    print("  Tela × ComfyUI 通用 3s 零虚化真循环壁纸整合包 — 轻量化一键配置工具")
    print("  (零闭源二进制 / 零预塞模型 / 一键全量质检 / 国内直连多线程续传)")
    print("=" * 72)
    comfy_dir = prompt_comfy_dir(comfy_hint)
    if not comfy_dir:
        return 1

    while True:
        print("\n请选择操作：")
        print("  [1] 一键完整配置（补齐缺失插件 + 打补丁 + 装工作流 + 拉取全部 12 模型 [含 B区 SeedVR2]）")
        print("  [2] 仅拉取核心 10 模型（A区 3s 日常闭环必需，不含 B区 SeedVR2 3B，省 3.7 GiB）")
        print("  [3] 一键全面质检（查硬件/内核/Python依赖/7插件/Tela引擎/12模型损坏与缺失/工作流）")
        print("  [4] 仅一键补齐缺失插件 + 打 ComfyUI 0.30.1 兼容补丁 + 更新工作流")
        print("  [5] 下载官方 Tela v0.6.1 运行时（自动识别驱动选 cu128/cu134，含 SHA-256 校验）")
        print("  [6] 在线验证全部 12 个模型源与官方 Tela 链接可用性")
        print("  [0] 退出")
        choice = input("输入编号并回车 [1]: ").strip() or "1"

        if choice == "0":
            return 0
        elif choice in ("1", "2"):
            group = "all" if choice == "1" else "core"
            default_models = comfy_dir / "models"
            mdir_raw = input(f"模型存放目录 [默认回车 {default_models}，可填 D:\\TelaModels]：").strip().strip('"')
            models_dir = Path(mdir_raw).resolve() if mdir_raw else default_models
            report = run_full_check(comfy_dir)
            run_auto_fix(comfy_dir, report, models_dir=models_dir, group=group)
        elif choice == "3":
            report = run_full_check(comfy_dir)
            if report["critical_issues"] > 0 or report["minor_issues"] > 0:
                ans = input("是否立刻一键修复以上缺项？[y/N]: ").strip().lower()
                if ans in ("y", "yes"):
                    default_models = comfy_dir / "models"
                    mdir_raw = input(f"缺失模型下载目录 [默认回车 {default_models}]：").strip().strip('"')
                    mdir = Path(mdir_raw).resolve() if mdir_raw else default_models
                    run_auto_fix(comfy_dir, report, models_dir=mdir, group="all")
        elif choice == "4":
            missing, _ = check_plugins(comfy_dir)
            install_missing_plugins(comfy_dir, missing)
            patch_mie_compat(comfy_dir)
            install_workflows(comfy_dir)
        elif choice == "5":
            hw = inspect_hardware(comfy_dir)
            rec = hw["recommended_tela_build"]
            build = input(f"选择 CUDA 版本 [推荐回车 {rec}，可选 cu128 / cu134]: ").strip() or rec
            sub = "tela-v0.6.1" if build == "cu128" else f"tela-v0.6.1-{build}"
            default_tela = comfy_dir / "custom_nodes" / "ComfyUI-Mie-Tela" / ".runtime" / sub
            tdir_raw = input(f"解压目录 [默认 {default_tela}]：").strip().strip('"')
            install_tela_runtime(Path(tdir_raw).resolve() if tdir_raw else default_tela, build=build)
        elif choice == "6":
            cmd_verify_urls()


def main() -> int:
    parser = argparse.ArgumentParser(description="TelaWallpaperPack One-Click Inspector, Setup & Model Puller")
    parser.add_argument("--comfy-dir", help="Path to ComfyUI root directory (contains main.py)")
    parser.add_argument("--models-dir", help="Destination models root directory")
    parser.add_argument("--group", choices=["core", "zone_b", "all"], default="all")
    parser.add_argument("--check", action="store_true", help="Run full 6-part health & integrity inspection")
    parser.add_argument("--check-interactive", action="store_true", help="Interactive one-click inspection + optional auto-fix")
    parser.add_argument("--fix", action="store_true", help="Run full inspection and automatically fix all missing items")
    parser.add_argument("--install-plugins", action="store_true", help="Auto-install missing custom nodes via GitHub ZIP")
    parser.add_argument("--verify-urls", action="store_true", help="Probe all 12 model URLs + Tela official release")
    parser.add_argument("--pull-test", metavar="DIR", help="Run isolated live pull test into DIR")
    parser.add_argument("--max-full-mb", type=int, default=150, help="Max MB for full pull in --pull-test")
    parser.add_argument("--install-workflows", action="store_true", help="Copy workflows into ComfyUI")
    parser.add_argument("--patch-mie-compat", action="store_true", help="Apply ComfyUI 0.30.1 compat patch on Mie-Tela")
    parser.add_argument("--install-tela", choices=["auto", "cu128", "cu134"], help="Download & SHA-256 verify official Tela v0.6.1")
    parser.add_argument("--tela-dir", help="Target directory for --install-tela")
    parser.add_argument("--comfy-url", default="http://127.0.0.1:8188", help="Live ComfyUI URL for /object_info node check")
    parser.add_argument("--prefer-official", action="store_true", help="Prefer HuggingFace over ModelScope/hf-mirror")
    parser.add_argument("--workers", type=int, default=12)
    args = parser.parse_args()

    if args.verify_urls:
        return cmd_verify_urls()
    if args.pull_test:
        return cmd_pull_test(Path(args.pull_test).resolve(), max_full_mb=args.max_full_mb)
    if args.check_interactive:
        return interactive_check_and_fix(args.comfy_dir)

    no_action = not any([
        args.check,
        args.fix,
        args.install_plugins,
        args.models_dir,
        args.install_workflows,
        args.patch_mie_compat,
        args.install_tela,
    ])
    if no_action:
        return interactive_menu(args.comfy_dir)

    comfy_dir = detect_comfy_dir(args.comfy_dir)
    if args.check or args.fix:
        if not comfy_dir:
            print("[错误] 未检测到 ComfyUI 目录，请通过 --comfy-dir 指定。")
            return 1
        report = run_full_check(comfy_dir, comfy_url=args.comfy_url)
        if args.fix:
            mdir = Path(args.models_dir).resolve() if args.models_dir else None
            return run_auto_fix(comfy_dir, report, models_dir=mdir, group=args.group)
        return 0 if report["critical_issues"] == 0 else 1

    if args.install_plugins and comfy_dir:
        missing, _ = check_plugins(comfy_dir)
        install_missing_plugins(comfy_dir, missing)
    if args.patch_mie_compat and comfy_dir:
        patch_mie_compat(comfy_dir)
    if args.install_workflows and comfy_dir:
        install_workflows(comfy_dir)
    if args.install_tela:
        build = args.install_tela
        if build == "auto":
            build = inspect_hardware(comfy_dir)["recommended_tela_build"]
        tdir = Path(args.tela_dir).resolve() if args.tela_dir else (PACK_ROOT / "_tela_runtime")
        install_tela_runtime(tdir, build=build)
    if args.models_dir:
        mdir = Path(args.models_dir).resolve()
        if comfy_dir:
            ensure_extra_model_paths(comfy_dir, mdir)
        roots = discover_extra_model_roots(comfy_dir) if comfy_dir else []
        ok, tot = pull_models(mdir, group=args.group, extra_search_roots=roots, prefer_official=args.prefer_official, workers=args.workers)
        return 0 if ok == tot else 1
    return 0


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\n[已取消] 用户手动中断操作。")
        raise SystemExit(130)
    except Exception:
        import traceback
        print("\n[错误] 脚本运行出现未捕获异常：")
        traceback.print_exc()
        raise SystemExit(1)
