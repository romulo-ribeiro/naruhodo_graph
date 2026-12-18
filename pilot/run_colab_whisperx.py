#!/usr/bin/env python3
"""Local orchestrator for Colab WhisperX batch runs with continuous per-episode sync & auto-stop.

Key safeguards:
- Tries GPUs in preference order (default: G4 -> A100 -> L4) and scales --workers to actual VRAM.
- Pre-uploads any already-completed local episode JSONs so retries skip finished work.
- Launches transcribe_whisperx.py detached on the Colab VM (immune to Jupyter WebSocket drops).
- Polls /content/out via HTTP every 45s and immediately downloads every completed {num}.json
  atomically to local disk (also keeping the Colab runtime active).
- Always tears down the Colab runtime in `finally:` on completion, error, or interrupt.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time


def run_cmd(cmd: list[str], *, input_text: str | None = None, check: bool = True, timeout: int = 180) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        input=input_text,
        text=True,
        capture_output=True,
        check=check,
        timeout=timeout,
    )


def colab_exec(session: str, code: str, *, retries: int = 4, timeout: int = 30) -> str:
    last_err = ""
    for attempt in range(1, retries + 1):
        try:
            res = run_cmd(
                ["colab", "exec", "-s", session, "--timeout", str(timeout)],
                input_text=code,
                check=False,
                timeout=timeout + 15,
            )
            if res.returncode == 0:
                return res.stdout
            last_err = (res.stdout + "\n" + res.stderr).strip()
        except subprocess.TimeoutExpired:
            last_err = f"Timed out after {timeout + 15}s"
        if attempt < retries:
            print(f"[warn] colab exec attempt {attempt}/{retries} failed ({last_err[:120]}); retrying in 5s...", flush=True)
            time.sleep(5)
    raise RuntimeError(f"colab exec failed after {retries} attempts:\n{last_err}")


def colab_ls(session: str, remote_path: str) -> list[str]:
    res = run_cmd(["colab", "ls", "-s", session, remote_path], check=False, timeout=60)
    if res.returncode != 0:
        return []
    return [line.strip() for line in res.stdout.splitlines() if line.strip()]


def colab_download_json(session: str, remote_path: str, local_path: Path) -> dict | None:
    tmp = local_path.with_suffix(local_path.suffix + ".part")
    res = run_cmd(["colab", "download", "-s", session, remote_path, str(tmp)], check=False, timeout=120)
    if res.returncode != 0 or not tmp.is_file():
        tmp.unlink(missing_ok=True)
        return None
    try:
        data = json.loads(tmp.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not data.get("segments"):
            tmp.unlink(missing_ok=True)
            return None
        tmp.replace(local_path)
        return data
    except Exception:
        tmp.unlink(missing_ok=True)
        return None


def colab_download_file(session: str, remote_path: str, local_path: Path) -> bool:
    tmp = local_path.with_suffix(local_path.suffix + ".part")
    res = run_cmd(["colab", "download", "-s", session, remote_path, str(tmp)], check=False, timeout=120)
    if res.returncode == 0 and tmp.is_file():
        tmp.replace(local_path)
        return True
    tmp.unlink(missing_ok=True)
    return False


def stop_session(session: str) -> None:
    for attempt in range(1, 4):
        res = run_cmd(["colab", "stop", "-s", session], check=False, timeout=60)
        out = (res.stdout + res.stderr).strip()
        print(f"[teardown] colab stop ({attempt}/3): {out}", flush=True)
        if res.returncode == 0 or "not found" in out.casefold():
            return
        time.sleep(3)


def provision_gpu(session: str, gpus: list[str]) -> str:
    for gpu in gpus:
        print(f"[provision] Trying --gpu {gpu} for session '{session}'...", flush=True)
        try:
            res = run_cmd(["colab", "new", "-s", session, "--gpu", gpu], check=False, timeout=60)
        except subprocess.TimeoutExpired:
            print(f"[provision] {gpu} timed out after 60s; moving to next GPU...", flush=True)
            continue
        if res.returncode == 0:
            print(f"[provision] Allocated {gpu}!", flush=True)
            return gpu
        msg = (res.stdout + " " + res.stderr).strip()
        print(f"[provision] {gpu} unavailable: {msg}", flush=True)
    raise RuntimeError(f"Could not allocate any requested GPU: {gpus}")


def detect_gpu_and_workers(session: str, requested_workers: int | None) -> tuple[str, float, int, int]:
    probe = colab_exec(
        session,
        (
            "import json, torch, sys\n"
            "props = torch.cuda.get_device_properties(0)\n"
            "print(json.dumps({"
            "'python': sys.version.split()[0], "
            "'torch': torch.__version__, "
            "'cuda': torch.version.cuda, "
            "'gpu': props.name, "
            "'vram_gb': round(props.total_memory / 1e9, 1)"
            "}))\n"
        ),
    )
    info = json.loads(probe.strip().splitlines()[-1])
    vram = float(info["vram_gb"])
    gpu_name = str(info["gpu"])
    print(f"[vm] Python {info['python']} | Torch {info['torch']} | CUDA {info['cuda']} | {gpu_name} ({vram} GB)", flush=True)

    if requested_workers is not None:
        workers = requested_workers
    elif vram >= 75:
        workers = 4
    elif vram >= 35:
        workers = 2
    else:
        workers = 1
    batch_size = 24
    return gpu_name, vram, workers, batch_size


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", default="naruhodo")
    parser.add_argument("--gpus", nargs="+", default=["G4", "A100", "L4"], help="GPU fallback order")
    parser.add_argument("--catalog", type=Path, default=Path("pilot/catalog.json"))
    parser.add_argument("--script", type=Path, default=Path("pilot/transcribe_whisperx.py"))
    parser.add_argument("--output", type=Path, default=Path("pilot/naruhodo-whisperx-large-v3"))
    parser.add_argument("--hf-token-file", type=Path, default=Path.home() / ".config/naruhodo/hf_token")
    parser.add_argument("--workers", type=int, default=None, help="Override auto VRAM-based worker count")
    parser.add_argument("--poll-seconds", type=int, default=45)
    parser.add_argument("--no-diarize", action="store_true")
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)
    rows = json.loads(args.catalog.read_text(encoding="utf-8"))
    expected_nums = sorted(int(r["number"]) for r in rows)

    if not args.no_diarize and not args.hf_token_file.is_file():
        print(f"ERROR: Missing HF token file: {args.hf_token_file}", file=sys.stderr)
        return 2

    # Check what we already have locally
    already_local: set[int] = set()
    for num in expected_nums:
        p = args.output / f"{num}.json"
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                if data.get("segments") and data.get("pipeline") == "whisperx":
                    already_local.add(num)
            except Exception:
                pass

    if len(already_local) == len(expected_nums):
        print(f"All {len(expected_nums)} episodes already present in {args.output}!", flush=True)
        return 0

    print(f"Target: {len(expected_nums)} episodes ({len(already_local)} already synced locally).", flush=True)

    session_created = False

    def handle_sig(signum, _frame):
        print(f"\n[signal {signum}] Cleaning up Colab session...", flush=True)
        if session_created:
            stop_session(args.session)
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGINT, handle_sig)
    signal.signal(signal.SIGTERM, handle_sig)

    try:
        provision_gpu(args.session, args.gpus)
        session_created = True

        # Upload inputs
        print("[setup] Uploading catalog, script, and HF token...", flush=True)
        run_cmd(["colab", "upload", "-s", args.session, str(args.catalog), "/content/catalog.json"])
        run_cmd(["colab", "upload", "-s", args.session, str(args.script), "/content/transcribe_whisperx.py"])
        if not args.no_diarize:
            run_cmd(["colab", "upload", "-s", args.session, str(args.hf_token_file), "/content/.hf_token"])

        gpu_name, _vram, workers, batch_size = detect_gpu_and_workers(args.session, args.workers)

        # Determine only the remaining episodes not yet saved locally
        remaining_nums = sorted(set(expected_nums) - already_local)
        remaining_args = ", ".join(f'"{n}"' for n in remaining_nums)

        # Install whisperx
        print("[setup] Installing whisperx via colab install...", flush=True)
        res_inst = run_cmd(["colab", "install", "-s", args.session, "whisperx"], timeout=300)
        print(res_inst.stdout.strip(), flush=True)

        # Launch detached worker on VM for remaining episodes only
        diarize_flag = "" if args.no_diarize else '"--diarize",'
        launch_code = f"""
import os, subprocess, sys
os.makedirs("/content/out", exist_ok=True)
env = os.environ.copy()
if os.path.exists("/content/.hf_token"):
    os.chmod("/content/.hf_token", 0o600)
    env["HF_TOKEN"] = open("/content/.hf_token").read().strip()
log = open("/content/batch.log", "wb")
cmd = [
    sys.executable, "-u", "/content/transcribe_whisperx.py",
    "--catalog", "/content/catalog.json",
    "--output", "/content/out",
    "--episodes", {remaining_args},
    "--workers", "{workers}",
    "--batch-size", "{batch_size}",
    {diarize_flag}
]
p = subprocess.Popen(
    cmd,
    stdin=subprocess.DEVNULL,
    stdout=log,
    stderr=subprocess.STDOUT,
    close_fds=True,
    start_new_session=True,
    env=env,
)
open("/content/batch.pid", "w").write(str(p.pid))
print(f"LAUNCHED_PID={{p.pid}} remaining={len(remaining_nums)} workers={workers} batch_size={batch_size}")
"""
        out = colab_exec(args.session, launch_code)
        print(f"[run] {out.strip()}", flush=True)

        # Continuous sync, kernel keepalive, & health loop
        synced: set[int] = set(already_local)
        t_start = time.monotonic()
        last_keepalive = t_start
        last_log_tail = ""
        stale_checks = 0

        while len(synced) < len(expected_nums):
            time.sleep(args.poll_seconds)
            now = time.monotonic()
            elapsed_m = (now - t_start) / 60.0

            # Keep the Jupyter kernel active every 4 minutes so Colab's ~20m idle timeout never fires
            if now - last_keepalive >= 240:
                try:
                    colab_exec(args.session, "print('keepalive')", retries=1, timeout=20)
                    last_keepalive = time.monotonic()
                except Exception as exc:
                    print(f"[{elapsed_m:5.1f}m] Warning: kernel keepalive failed ({str(exc)[:80]})", flush=True)

            remote_files = colab_ls(args.session, "/content/out")

            # Pull any newly finished episode JSONs immediately
            newly_synced = []
            for fname in remote_files:
                m = re.fullmatch(r"(\d+)\.json", fname)
                if not m:
                    continue
                num = int(m.group(1))
                if num in synced:
                    continue
                data = colab_download_json(args.session, f"/content/out/{fname}", args.output / fname)
                if data is not None:
                    synced.add(num)
                    newly_synced.append(num)
                    dur_m = float(data.get("duration", 0)) / 60.0
                    el = float(data.get("elapsed_seconds", 0))
                    rtfx = data.get("rtfx", "?")
                    print(
                        f"[{elapsed_m:5.1f}m] Synced #{num} ({dur_m:.1f}m audio in {el:.1f}s = {rtfx}x) "
                        f"-> {len(synced)}/{len(expected_nums)} saved locally",
                        flush=True,
                    )

            # Pull batch.log via HTTP to inspect progress or early failure
            log_path = args.output / "batch.log"
            if colab_download_file(args.session, "/content/batch.log", log_path):
                lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
                tail = lines[-1] if lines else ""
                if not newly_synced and tail != last_log_tail:
                    print(f"[{elapsed_m:5.1f}m] {len(synced)}/{len(expected_nums)} synced | log: {tail}", flush=True)
                    last_log_tail = tail
                # Check if batch explicitly finished (all ok or with failures)
                if any("Batch finished in " in ln for ln in lines[-10:]):
                    # One final pass to grab any remaining JSONs + manifest
                    for fname in colab_ls(args.session, "/content/out"):
                        m = re.fullmatch(r"(\d+)\.json", fname)
                        if m and int(m.group(1)) not in synced:
                            if colab_download_json(args.session, f"/content/out/{fname}", args.output / fname):
                                synced.add(int(m.group(1)))
                    break
            else:
                stale_checks += 1
                print(f"[{elapsed_m:5.1f}m] Warning: could not read remote batch.log ({stale_checks}/5)", flush=True)
                if stale_checks >= 5:
                    raise RuntimeError("Lost contact with Colab session (5 consecutive failed log reads)")

        # Download final manifest & log
        colab_download_file(args.session, "/content/out/manifest.json", args.output / "manifest.json")
        colab_download_file(args.session, "/content/batch.log", args.output / "batch.log")

        missing = sorted(set(expected_nums) - synced)
        print(
            f"\n[done] Synced {len(synced)}/{len(expected_nums)} episodes to {args.output} "
            f"(GPU: {gpu_name}, workers={workers}, missing={missing})",
            flush=True,
        )
        return 0 if not missing else 1
    finally:
        if session_created:
            stop_session(args.session)
            usage = run_cmd(["colab", "usage"], check=False, timeout=30)
            if usage.returncode == 0:
                print(f"[usage]\n{usage.stdout.strip()}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
