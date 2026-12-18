#!/usr/bin/env python3
"""Second parallel Colab shard working from shortest-to-longest (disjoint from longest-first L4).

Tries GPUs in preference order (default: G4 -> A100 -> L4 -> T4), scales workers to actual VRAM,
syncs every completed {file_id}.json directly into data/transcripts/whisperx-large-v3/, and stops
automatically when it meets the primary shard (zero remaining uncompleted episodes).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

# Reuse ColabShard from run_colab_full_archive
sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_colab_full_archive import ColabShard, WorkPool  # noqa: E402


class ReverseWorkPool(WorkPool):
    """Claims uncompleted episodes from shortest-first or middle-out and re-checks disk every wave."""

    def __init__(
        self,
        catalog_rows: list[dict],
        output_dir: Path,
        order: str = "ascending",
        progress_name: str = "boost_progress.json",
        max_episode_retries: int = 3,
    ) -> None:
        self._progress_name = progress_name
        super().__init__(catalog_rows, output_dir, max_episode_retries=max_episode_retries)
        asc = [
            str(r["file_id"])
            for r in sorted(catalog_rows, key=lambda r: int(r.get("duration_sec") or 0))
        ]
        if order == "middle":
            mid = len(asc) // 2
            ordered: list[str] = []
            for offset in range(len(asc)):
                if mid + offset < len(asc):
                    ordered.append(asc[mid + offset])
                if offset > 0 and mid - offset >= 0:
                    ordered.append(asc[mid - offset])
            self.all_ids = ordered
        else:
            self.all_ids = asc

    def _refresh_done_from_disk(self) -> None:
        for fid in self.all_ids:
            if fid not in self.done and self._is_valid_local(fid):
                self.done.add(fid)
                self.in_flight.discard(fid)

    def claim_wave(self, wave_size: int) -> list[str]:
        with self.lock:
            self._refresh_done_from_disk()
            wave: list[str] = []
            for fid in self.all_ids:
                if fid in self.done or fid in self.in_flight or fid in self.failed_permanent:
                    continue
                wave.append(fid)
                self.in_flight.add(fid)
                if len(wave) >= wave_size:
                    break
            return wave

    def remaining_count(self) -> int:
        with self.lock:
            self._refresh_done_from_disk()
            return len(self.all_ids) - len(self.done) - len(self.failed_permanent)

    def _write_progress(self) -> None:
        tmp = self.output_dir / f"{self._progress_name}.tmp"
        payload = {
            "done_on_disk": len(self.done),
            "total": len(self.all_ids),
            "failed_permanent": self.failed_permanent,
        }
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.output_dir / self._progress_name)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=Path("data/catalog_full.json"))
    parser.add_argument("--script", type=Path, default=Path("pilot/transcribe_whisperx.py"))
    parser.add_argument("--output", type=Path, default=Path("data/transcripts/whisperx-large-v3"))
    parser.add_argument("--hf-token-file", type=Path, default=Path.home() / ".config/naruhodo/hf_token")
    parser.add_argument("--gpus", nargs="+", default=["G4", "A100", "L4", "T4"])
    parser.add_argument("--session", default="naruhodo-boost")
    parser.add_argument("--config", type=Path, default=Path("/tmp/colab-naruhodo-boost.json"))
    parser.add_argument("--order", choices=["ascending", "middle"], default="ascending")
    parser.add_argument("--progress-name", default="boost_progress.json")
    parser.add_argument("--wave-size", type=int, default=25)
    parser.add_argument("--poll-seconds", type=int, default=45)
    args = parser.parse_args()

    rows = json.loads(args.catalog.read_text(encoding="utf-8"))
    pool = ReverseWorkPool(rows, args.output, order=args.order, progress_name=args.progress_name)
    print(f"[{args.session}] Initialized ({args.order}) pool: {len(pool.done)}/{len(pool.all_ids)} done on disk.", flush=True)

    stop_event = threading.Event()
    active_shard: list[ColabShard] = []

    def handle_sig(signum, _frame):
        stop_event.set()
        for sh in active_shard:
            sh.stop_vm()

    signal.signal(signal.SIGINT, handle_sig)
    signal.signal(signal.SIGTERM, handle_sig)

    for gpu in args.gpus:
        if stop_event.is_set() or pool.remaining_count() <= 20:
            break
        wave_sz = 48 if gpu == "G4" else (32 if gpu == "A100" else args.wave_size)
        sh = ColabShard(
            shard_name=args.session,
            gpu=gpu,
            config_path=args.config,
            catalog_path=args.catalog,
            script_path=args.script,
            hf_token_path=args.hf_token_file,
            output_dir=args.output,
            pool=pool,
            stop_event=stop_event,
            wave_size=wave_sz,
            poll_seconds=args.poll_seconds,
        )
        active_shard[:] = [sh]
        try:
            ok = sh.provision_and_setup(timeout_sec=60)
        except Exception as exc:
            print(f"[boost] {gpu} setup failed: {exc}", flush=True)
            sh.stop_vm()
            ok = False
        if ok:
            print(f"[boost] Allocated {gpu} ({sh.gpu_model}, workers={sh.workers})! Running shortest-first waves.", flush=True)
            sh.run_forever_until_done(initial_allocated=True)
            break

    print(f"[boost] Finished. Disk done: {len(pool.done)}/{len(pool.all_ids)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
