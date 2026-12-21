#!/usr/bin/env python3
"""Multi-shard, wave-based, auto-resuming Colab orchestrator for the full Naruhodo archive.

Strategy (Option A):
1. Probes G4 (96GB, 4 parallel WhisperX workers) first.
   - If G4 allocates: runs waves of 48 episodes on G4, reusing the warm VM across waves.
   - If G4 is unavailable: launches up to --l4-shards (default 3) parallel L4 sessions,
     each isolated via its own `--config /tmp/colab-shard-<i>.json`, claiming dynamic
     waves of 20 episodes (~45-55 min/wave) from the shared uncompleted pool.
2. Polls /content/out every 45s via HTTP, validates and atomically saves every completed
   {file_id}.json straight to `data/transcripts/whisperx-large-v3/`, then deletes the
   synced JSON from /content/out to keep remote listings tiny.
3. Sends a lightweight Jupyter kernel keepalive every 4 min so Colab's ~20m idle timeout
   never recycles an active VM.
4. Auto-recovers if any VM disconnects (unclaiming unfinished episodes and spinning up a
   fresh VM) and ALWAYS calls `colab stop` in `finally:` on completion, error, or SIGTERM.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time


class WorkPool:
    """Thread-safe dynamic wave allocator backed by the local transcripts directory."""

    def __init__(self, catalog_rows: list[dict], output_dir: Path, max_episode_retries: int = 3) -> None:
        self.output_dir = output_dir
        self.by_id = {str(r["file_id"]): r for r in catalog_rows}
        # Order longest episodes first (LPT) so shards finish tightly together
        self.all_ids = [
            str(r["file_id"])
            for r in sorted(catalog_rows, key=lambda r: -int(r.get("duration_sec") or 0))
        ]
        self.lock = threading.Lock()
        self.done: set[str] = set()
        self.in_flight: set[str] = set()
        self.attempts: dict[str, int] = {}
        self.failed_permanent: dict[str, str] = {}
        self.max_episode_retries = max_episode_retries
        self.started_at = time.monotonic()
        self.initial_done = 0

        for fid in self.all_ids:
            if self._is_valid_local(fid):
                self.done.add(fid)
        self.initial_done = len(self.done)
        self._write_progress()

    def _is_valid_local(self, fid: str) -> bool:
        p = self.output_dir / f"{fid}.json"
        if not p.is_file():
            return False
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            return (
                d.get("guid") == self.by_id[fid]["guid"]
                and bool(d.get("sha256"))
                and bool(d.get("segments"))
                and d.get("pipeline") == "whisperx"
            )
        except Exception:
            return False

    def claim_wave(self, wave_size: int) -> list[str]:
        with self.lock:
            wave: list[str] = []
            for fid in self.all_ids:
                if fid in self.done or fid in self.in_flight or fid in self.failed_permanent:
                    continue
                wave.append(fid)
                self.in_flight.add(fid)
                if len(wave) >= wave_size:
                    break
            return wave

    def mark_done(self, fid: str) -> tuple[int, int]:
        with self.lock:
            self.in_flight.discard(fid)
            self.done.add(fid)
            self._write_progress()
            return len(self.done), len(self.all_ids)

    def release_unfinished(self, fids: list[str], failed_errors: dict[str, str] | None = None) -> None:
        failed_errors = failed_errors or {}
        with self.lock:
            for fid in fids:
                if fid in self.done:
                    self.in_flight.discard(fid)
                    continue
                self.in_flight.discard(fid)
                if fid in failed_errors:
                    self.attempts[fid] = self.attempts.get(fid, 0) + 1
                    if self.attempts[fid] >= self.max_episode_retries:
                        self.failed_permanent[fid] = failed_errors[fid]
            self._write_progress()

    def remaining_count(self) -> int:
        with self.lock:
            return len(self.all_ids) - len(self.done) - len(self.failed_permanent)

    def _write_progress(self) -> None:
        elapsed_m = round((time.monotonic() - self.started_at) / 60.0, 1)
        newly_done = len(self.done) - self.initial_done
        rate_per_hr = round(newly_done / (elapsed_m / 60.0), 1) if elapsed_m > 1.0 else 0.0
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "total": len(self.all_ids),
            "done": len(self.done),
            "in_flight": len(self.in_flight),
            "remaining": len(self.all_ids) - len(self.done) - len(self.failed_permanent),
            "failed_permanent_count": len(self.failed_permanent),
            "failed_permanent": self.failed_permanent,
            "newly_done_this_run": newly_done,
            "elapsed_minutes": elapsed_m,
            "episodes_per_hour": rate_per_hr,
        }
        tmp = self.output_dir / "progress.json.tmp"
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.output_dir / "progress.json")


class ColabShard:
    def __init__(
        self,
        shard_name: str,
        gpu: str,
        config_path: Path,
        catalog_path: Path,
        script_path: Path,
        hf_token_path: Path,
        output_dir: Path,
        pool: WorkPool,
        stop_event: threading.Event,
        wave_size: int,
        allow_interviews: bool = False,
        poll_seconds: int = 45,
        max_vm_restarts: int = 12,
        provision_timeout: int = 90,
    ) -> None:
        self.name = shard_name
        self.gpu = gpu
        self.config_path = config_path
        self.catalog_path = catalog_path
        self.script_path = script_path
        self.hf_token_path = hf_token_path
        self.output_dir = output_dir
        self.pool = pool
        self.stop_event = stop_event
        self.wave_size = wave_size
        self.allow_interviews = allow_interviews
        self.poll_seconds = poll_seconds
        self.max_vm_restarts = max_vm_restarts
        self.provision_timeout = provision_timeout
        self.session_active = False
        self.workers = 1
        self.batch_size = 24
        self.gpu_model = gpu

    def _base(self) -> list[str]:
        return ["colab", "--config", str(self.config_path)]

    def _run(self, args: list[str], *, input_text: str | None = None, timeout: int = 120) -> subprocess.CompletedProcess:
        return subprocess.run(
            [*self._base(), *args],
            input=input_text,
            text=True,
            capture_output=True,
            check=False,
            timeout=timeout,
        )

    def _exec(self, code: str, *, retries: int = 4, timeout: int = 35) -> str:
        last_err = ""
        for attempt in range(1, retries + 1):
            try:
                res = self._run(["exec", "-s", self.name, "--timeout", str(timeout)], input_text=code, timeout=timeout + 20)
                if res.returncode == 0:
                    return res.stdout
                last_err = (res.stdout + " " + res.stderr).strip()
            except subprocess.TimeoutExpired:
                last_err = f"Timed out after {timeout + 20}s"
            if attempt < retries and not self.stop_event.is_set():
                time.sleep(5)
        raise RuntimeError(f"[{self.name}] colab exec failed: {last_err[:200]}")

    def _ls(self, remote_path: str) -> list[str]:
        try:
            res = self._run(["ls", "-s", self.name, remote_path], timeout=60)
            if res.returncode != 0:
                return []
            return [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        except subprocess.TimeoutExpired:
            return []

    def _download_file(self, remote_path: str, local_path: Path) -> bool:
        tmp = local_path.with_suffix(local_path.suffix + f".{self.name}.part")
        try:
            res = self._run(["download", "-s", self.name, remote_path, str(tmp)], timeout=120)
            if res.returncode == 0 and tmp.is_file():
                tmp.replace(local_path)
                return True
        except subprocess.TimeoutExpired:
            pass
        tmp.unlink(missing_ok=True)
        return False

    def _download_and_validate_json(self, fid: str, remote_path: str) -> dict | None:
        local_path = self.output_dir / f"{fid}.json"
        tmp = local_path.with_suffix(f".{self.name}.part")
        try:
            res = self._run(["download", "-s", self.name, remote_path, str(tmp)], timeout=120)
            if res.returncode != 0 or not tmp.is_file():
                tmp.unlink(missing_ok=True)
                return None
            data = json.loads(tmp.read_text(encoding="utf-8"))
            expected_guid = self.pool.by_id[fid]["guid"]
            if data.get("guid") != expected_guid or not data.get("sha256") or not data.get("segments"):
                tmp.unlink(missing_ok=True)
                return None
            tmp.replace(local_path)
            return data
        except Exception:
            tmp.unlink(missing_ok=True)
            return None

    def stop_vm(self) -> None:
        if not self.session_active:
            return
        for attempt in range(1, 4):
            try:
                res = self._run(["stop", "-s", self.name], timeout=60)
                out = (res.stdout + res.stderr).strip()
                print(f"[{self.name}] stop ({attempt}/3): {out[:140]}", flush=True)
                if res.returncode == 0 or "not found" in out.casefold() or "no active" in out.casefold():
                    break
            except Exception as exc:
                print(f"[{self.name}] stop error: {exc}", flush=True)
            time.sleep(3)
        self.session_active = False

    def provision_and_setup(self, timeout_sec: int | None = None) -> bool:
        t_sec = timeout_sec if timeout_sec is not None else self.provision_timeout
        # Best-effort stale state cleanup in isolated config
        try:
            self._run(["sessions"], timeout=45)
        except Exception:
            pass
        candidates = [g.strip() for g in self.gpu.split(",") if g.strip()]
        allocated_gpu: str | None = None
        for cand in candidates:
            if self.stop_event.is_set():
                return False
            print(f"[{self.name}] Provisioning --gpu {cand} (timeout {t_sec}s)...", flush=True)
            try:
                res = self._run(["new", "-s", self.name, "--gpu", cand], timeout=t_sec)
            except subprocess.TimeoutExpired:
                print(f"[{self.name}] --gpu {cand} timed out after {t_sec}s; cleaning up & trying next...", flush=True)
                try:
                    self._run(["stop", "-s", self.name], timeout=45)
                except Exception:
                    pass
                continue
            if res.returncode == 0:
                allocated_gpu = cand
                break
            msg = (res.stdout + " " + res.stderr).strip()
            print(f"[{self.name}] --gpu {cand} unavailable: {msg[:180]}", flush=True)
        if not allocated_gpu:
            return False

        self.session_active = True
        print(f"[{self.name}] Allocated {allocated_gpu}! Uploading scripts & catalog...", flush=True)

        for local_f, remote_f in [
            (self.catalog_path, "/content/catalog.json"),
            (self.script_path, "/content/transcribe_whisperx.py"),
            (self.hf_token_path, "/content/.hf_token"),
        ]:
            r = self._run(["upload", "-s", self.name, str(local_f), remote_f], timeout=120)
            if r.returncode != 0:
                raise RuntimeError(f"[{self.name}] Upload failed for {local_f}: {r.stderr}")

        probe_out = self._exec(
            "import json, torch\n"
            "p = torch.cuda.get_device_properties(0)\n"
            "print(json.dumps({'gpu': p.name, 'vram_gb': round(p.total_memory / 1e9, 1)}))\n"
        )
        info = json.loads(probe_out.strip().splitlines()[-1])
        vram = float(info["vram_gb"])
        self.gpu_model = str(info["gpu"])
        self.workers = 4 if vram >= 75 else (2 if vram >= 35 else 1)
        self.batch_size = 16 if vram < 18 else 24
        print(f"[{self.name}] VM ready: {self.gpu_model} ({vram} GB) -> workers={self.workers}, batch_size={self.batch_size}", flush=True)

        print(f"[{self.name}] Installing whisperx via pip...", flush=True)
        pip_out = self._exec(
            "import subprocess, sys\n"
            "r = subprocess.run([sys.executable, '-m', 'pip', 'install', '-q', 'whisperx'], "
            "capture_output=True, text=True)\n"
            "if r.returncode != 0:\n"
            "    raise RuntimeError((r.stderr or r.stdout)[-600:])\n"
            "print('WHISPERX_PIP_OK')\n",
            retries=2,
            timeout=240,
        )
        if "WHISPERX_PIP_OK" not in pip_out:
            raise RuntimeError(f"[{self.name}] whisperx pip install failed: {pip_out[:240]}")
        print(f"[{self.name}] whisperx installed!", flush=True)
        return True

    def run_wave(self, wave_ids: list[str], wave_num: int) -> dict[str, str]:
        """Run one wave on the already-warm VM. Returns {fid: error} for any failed items."""
        id_args = ", ".join(f'"{fid}"' for fid in wave_ids)
        log_remote = f"/content/wave_{wave_num}.log"
        allow_interviews_arg = '\n    "--allow-interviews",' if self.allow_interviews else ""
        launch_code = f"""
import os, subprocess, sys
os.makedirs("/content/out", exist_ok=True)
os.chmod("/content/.hf_token", 0o600)
env = os.environ.copy()
env["HF_TOKEN"] = open("/content/.hf_token").read().strip()
log = open("{log_remote}", "wb")
cmd = [
    sys.executable, "-u", "/content/transcribe_whisperx.py",
    "--catalog", "/content/catalog.json",
    "--output", "/content/out",
    "--file-ids", {id_args},
    "--workers", "{self.workers}",
    "--batch-size", "{self.batch_size}",
    "--prefetch", "{max(6, self.workers * 2)}",
    "--delete-media-after",
    "--diarize",{allow_interviews_arg}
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
print(f"WAVE_{wave_num}_PID={{p.pid}} count={len(wave_ids)}")
"""
        out = self._exec(launch_code, retries=4, timeout=40)
        print(f"[{self.name}] Wave {wave_num} started ({len(wave_ids)} eps): {out.strip()}", flush=True)

        wave_set = set(wave_ids)
        wave_done: set[str] = set()
        failed_errors: dict[str, str] = {}
        t_wave = time.monotonic()
        last_keepalive = t_wave
        stale_log_reads = 0
        local_log = self.output_dir / f".log_{self.name}.txt"

        while len(wave_done) < len(wave_set) and not self.stop_event.is_set():
            time.sleep(self.poll_seconds)
            now = time.monotonic()
            elapsed_m = (now - t_wave) / 60.0

            # Keep Jupyter kernel active every 4 minutes
            if now - last_keepalive >= 240:
                try:
                    self._exec("print('ok')", retries=1, timeout=20)
                    last_keepalive = time.monotonic()
                except Exception:
                    pass

            remote_files = self._ls("/content/out")
            for fname in remote_files:
                if not fname.endswith(".json") or fname == "manifest.json":
                    continue
                fid = fname[:-5]
                if fid not in wave_set or fid in wave_done:
                    continue
                data = self._download_and_validate_json(fid, f"/content/out/{fname}")
                if data is not None:
                    wave_done.add(fid)
                    done_tot, all_tot = self.pool.mark_done(fid)
                    dur_m = float(data.get("duration", 0)) / 60.0
                    el = float(data.get("elapsed_seconds", 0))
                    rtfx = data.get("rtfx", "?")
                    print(
                        f"[{self.name}] Synced {fid} ({dur_m:.1f}m in {el:.1f}s = {rtfx}x) "
                        f"| TOTAL {done_tot}/{all_tot} ({100.0*done_tot/all_tot:.1f}%)",
                        flush=True,
                    )
                    # Clean remote synced JSON to keep /content/out listing tiny
                    self._run(["rm", "-s", self.name, f"/content/out/{fname}"], timeout=30)

            if len(wave_done) >= len(wave_set):
                break

            if self._download_file(log_remote, local_log):
                stale_log_reads = 0
                lines = local_log.read_text(encoding="utf-8", errors="replace").splitlines()
                if any("Batch finished in " in ln for ln in lines[-12:]):
                    # One final sync sweep for any last JSONs + read manifest failures
                    for fname in self._ls("/content/out"):
                        if fname.endswith(".json") and fname != "manifest.json":
                            fid = fname[:-5]
                            if fid in wave_set and fid not in wave_done:
                                if self._download_and_validate_json(fid, f"/content/out/{fname}"):
                                    wave_done.add(fid)
                                    self.pool.mark_done(fid)
                                    self._run(["rm", "-s", self.name, f"/content/out/{fname}"], timeout=30)
                    mf_local = self.output_dir / f".manifest_{self.name}.json"
                    if self._download_file("/content/out/manifest.json", mf_local):
                        try:
                            mf = json.loads(mf_local.read_text(encoding="utf-8"))
                            for fitem in mf.get("failures", []):
                                ffid = str(fitem.get("file_id", ""))
                                if ffid in wave_set:
                                    failed_errors[ffid] = str(fitem.get("error", "unknown"))
                        except Exception:
                            pass
                    break
            else:
                stale_log_reads += 1
                print(f"[{self.name}] Warning: failed reading {log_remote} ({stale_log_reads}/5) at {elapsed_m:.1f}m", flush=True)
                if stale_log_reads >= 5:
                    raise RuntimeError(f"[{self.name}] Lost contact with VM after 5 failed log reads")

        return failed_errors

    def run_forever_until_done(self, initial_allocated: bool = False) -> None:
        vm_restarts = 0
        wave_num = 0
        try:
            while not self.stop_event.is_set() and self.pool.remaining_count() > 0:
                if not self.session_active:
                    if vm_restarts >= self.max_vm_restarts:
                        print(f"[{self.name}] Reached max VM restarts ({self.max_vm_restarts}); exiting shard.", flush=True)
                        return
                    vm_restarts += 1
                    try:
                        ok = self.provision_and_setup()
                    except Exception as exc:
                        print(f"[{self.name}] Provision/setup error: {exc}", flush=True)
                        self.stop_vm()
                        ok = False
                    if not ok:
                        if vm_restarts == 1 and not initial_allocated:
                            # Account concurrency limit or GPU unavailable — exit shard gracefully
                            print(f"[{self.name}] Could not allocate {self.gpu}; retiring this shard.", flush=True)
                            return
                        time.sleep(30)
                        continue

                wave_ids = self.pool.claim_wave(self.wave_size)
                if not wave_ids:
                    break
                wave_num += 1
                try:
                    failed_errors = self.run_wave(wave_ids, wave_num)
                    self.pool.release_unfinished(wave_ids, failed_errors)
                except Exception as exc:
                    print(f"[{self.name}] Wave {wave_num} interrupted: {exc}", flush=True)
                    self.pool.release_unfinished(wave_ids)
                    self.stop_vm()
                    time.sleep(10)
        finally:
            self.stop_vm()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=Path("data/catalog_full.json"))
    parser.add_argument("--script", type=Path, default=Path("pilot/transcribe_whisperx.py"))
    parser.add_argument("--output", type=Path, default=Path("data/transcripts/whisperx-large-v3"))
    parser.add_argument("--hf-token-file", type=Path, default=Path.home() / ".config/naruhodo/hf_token")
    parser.add_argument("--l4-shards", type=int, default=3, help="Parallel L4 sessions if G4 is unavailable")
    parser.add_argument("--g4-wave-size", type=int, default=48)
    parser.add_argument("--l4-wave-size", type=int, default=20)
    parser.add_argument("--skip-g4", action="store_true")
    parser.add_argument("--fallback-gpus", default="L4", help="Comma-separated GPU preference list for Step 2 shards (e.g. L4,T4,A100)")
    parser.add_argument("--provision-timeout", type=int, default=90, help="Seconds to wait per GPU allocation attempt")
    parser.add_argument(
        "--allow-interviews",
        action="store_true",
        help="Allow interview catalog rows (e.g. data/catalog_interviews.json) instead of rejecting them",
    )
    parser.add_argument("--poll-seconds", type=int, default=45)
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)
    rows = json.loads(args.catalog.read_text(encoding="utf-8"))
    pool = WorkPool(rows, args.output)
    print(
        f"Full-archive pool initialized: {len(pool.done)}/{len(pool.all_ids)} already done, "
        f"{pool.remaining_count()} remaining.",
        flush=True,
    )
    if pool.remaining_count() == 0:
        print("All episodes already transcribed!", flush=True)
        return 0

    stop_event = threading.Event()
    shards: list[ColabShard] = []

    def handle_sig(signum, _frame):
        print(f"\n[signal {signum}] Stopping all shards and tearing down Colab VMs...", flush=True)
        stop_event.set()
        for sh in shards:
            sh.stop_vm()

    signal.signal(signal.SIGINT, handle_sig)
    signal.signal(signal.SIGTERM, handle_sig)

    # Step 1: Try G4 (96 GB, 4 workers) first
    g4_ok = False
    if not args.skip_g4:
        g4_shard = ColabShard(
            shard_name="naruhodo-g4",
            gpu="G4",
            config_path=Path("/tmp/colab-naruhodo-g4.json"),
            catalog_path=args.catalog,
            script_path=args.script,
            hf_token_path=args.hf_token_file,
            output_dir=args.output,
            pool=pool,
            stop_event=stop_event,
            wave_size=args.g4_wave_size,
            allow_interviews=args.allow_interviews,
            poll_seconds=30,
        )
        shards.append(g4_shard)
        try:
            g4_ok = g4_shard.provision_and_setup(timeout_sec=50)
        except Exception as exc:
            print(f"[naruhodo-g4] Setup error: {exc}", flush=True)
            g4_shard.stop_vm()
            g4_ok = False

        if g4_ok:
            print("[orchestrator] G4 (96GB) active! Running full archive in 48-episode waves on G4.", flush=True)
            g4_shard.run_forever_until_done(initial_allocated=True)

    # Step 2: If G4 was unavailable (or stopped with remaining items), launch parallel L4 shards
    if not stop_event.is_set() and pool.remaining_count() > 0:
        n_shards = max(1, min(args.l4_shards, (pool.remaining_count() + args.l4_wave_size - 1) // args.l4_wave_size))
        print(f"[orchestrator] Launching {n_shards} parallel L4 shard(s) for {pool.remaining_count()} remaining episodes...", flush=True)
        threads: list[threading.Thread] = []
        for idx in range(1, n_shards + 1):
            sh = ColabShard(
                shard_name=f"naruhodo-l4-{idx}",
                gpu=args.fallback_gpus,
                config_path=Path(f"/tmp/colab-naruhodo-l4-{idx}.json"),
                catalog_path=args.catalog,
                script_path=args.script,
                hf_token_path=args.hf_token_file,
                output_dir=args.output,
                pool=pool,
                stop_event=stop_event,
                wave_size=args.l4_wave_size,
                allow_interviews=args.allow_interviews,
                poll_seconds=args.poll_seconds,
                provision_timeout=args.provision_timeout,
            )
            shards.append(sh)
            t = threading.Thread(target=sh.run_forever_until_done, name=sh.name)
            t.start()
            threads.append(t)
            time.sleep(8)  # Stagger provisioning slightly to avoid Colab API bursts

        for t in threads:
            t.join()

    # Final safety sweep: report balance and active sessions
    print(f"\n[orchestrator] Finished! Done: {len(pool.done)}/{len(pool.all_ids)} | Failed permanent: {len(pool.failed_permanent)}", flush=True)
    if pool.failed_permanent:
        print("Permanent failures:", json.dumps(pool.failed_permanent, indent=2, ensure_ascii=False), flush=True)
    usage = subprocess.run(["colab", "usage"], text=True, capture_output=True)
    print(f"[usage]\n{usage.stdout.strip()}", flush=True)
    return 0 if len(pool.done) == len(pool.all_ids) else 1


if __name__ == "__main__":
    raise SystemExit(main())
