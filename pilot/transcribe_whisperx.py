#!/usr/bin/env python3
"""Parallel WhisperX batch transcriber for Naruhodo episodes on Colab GPUs (G4 96GB / A100 / L4).

Features:
- Streaming bounded MP3 prefetch (GPU starts within seconds; never fills disk with all MP3s upfront).
- Optional --delete-media-after removes each MP3 right after atomic JSON save (preserving SHA-256).
- Multi-process CUDA workers (4 on 96GB G4, 1 on 24GB L4) running WhisperX large-v3 FP16,
  Portuguese wav2vec2 word-level forced alignment, and optional pyannote speaker diarization.
- Supports both numbered episodes (`file_id="363"`) and unnumbered extras (`file_id="extra-01"`).
- Strict model/settings provenance and atomic per-episode JSON checkpointing.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import functools
import hashlib
import inspect
import json
import multiprocessing as mp
import os
from pathlib import Path
import queue
import shutil
import sys
import threading
import time
import traceback
from urllib.request import Request, urlopen

DEFAULT_INITIAL_PROMPT = (
    "Podcast Naruhodo com Ken Fujioka e Altay de Souza. "
    "Ciência, psicologia, estatística, metodologia científica, "
    "público leigo, referências bibliográficas."
)
DEFAULT_DIARIZE_MODEL = "pyannote/speaker-diarization-3.1"
PRIORITY_IDS = ("363", "160", "159", "1")
SENTINEL = None


def row_file_id(row: dict) -> str:
    if row.get("file_id"):
        return str(row["file_id"])
    return str(row["number"])


def sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def atomic_write_json(target: Path, payload: dict) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    pending = target.with_suffix(target.suffix + ".tmp")
    pending.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    pending.replace(target)


def atomic_copy(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    pending = dst.with_suffix(dst.suffix + ".tmp")
    shutil.copy2(src, pending)
    pending.replace(dst)


def find_existing_media(file_id: str, media_dir: Path, reuse_dir: Path | None) -> Path | None:
    canonical = media_dir / f"{file_id}.mp3"
    if canonical.is_file() and canonical.stat().st_size > 0:
        return canonical
    if reuse_dir and reuse_dir.is_dir():
        for candidate in [reuse_dir / f"{file_id}.mp3", *sorted(reuse_dir.glob(f"{file_id}-*.mp3"))]:
            if candidate.is_file() and candidate.stat().st_size > 0:
                shutil.copy2(candidate, canonical)
                return canonical
    return None


def download_one(
    row: dict,
    media_dir: Path,
    reuse_dir: Path | None,
    retries: int = 4,
    timeout: int = 120,
) -> tuple[str, Path, str, int]:
    fid = row_file_id(row)
    existing = find_existing_media(fid, media_dir, reuse_dir)
    if existing is not None:
        return fid, existing, sha256_file(existing), existing.stat().st_size

    audio = media_dir / f"{fid}.mp3"
    pending = audio.with_suffix(".part")
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            req = Request(
                row["enclosure"],
                headers={"User-Agent": "naruhodo-whisperx/1.1"},
            )
            with urlopen(req, timeout=timeout) as source, pending.open("wb") as dest:
                shutil.copyfileobj(source, dest, length=1024 * 1024)
                expected = source.headers.get("Content-Length")
                written = dest.tell()
                if not written or (expected and int(expected) != written):
                    raise OSError(f"Incomplete download for {fid}: got {written}, expected {expected}")
            pending.replace(audio)
            return fid, audio, sha256_file(audio), audio.stat().st_size
        except Exception as exc:
            last_err = exc
            if pending.exists():
                pending.unlink(missing_ok=True)
            if attempt < retries:
                time.sleep(2**attempt)
    raise RuntimeError(f"Failed downloading {fid} after {retries} attempts: {last_err}") from last_err


def settings_fingerprint(cfg: dict) -> dict:
    return {
        "pipeline": "whisperx",
        "model": cfg["model"],
        "compute_type": cfg["compute_type"],
        "language": cfg["language"],
        "aligned": cfg["align"],
        "diarized": cfg["diarize"],
        "diarize_model": cfg["diarize_model"] if cfg["diarize"] else None,
        "include_words": cfg["include_words"],
    }


def is_completed_without_media(target: Path, row: dict, cfg: dict) -> str:
    """Fast pre-download resume check using guid + settings (when media was deleted after saving)."""
    if not target.is_file():
        return "run"
    try:
        previous = json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        return "conflict"

    expected = settings_fingerprint(cfg)
    matches = (
        previous.get("guid") == row["guid"]
        and bool(previous.get("sha256"))
        and bool(previous.get("segments"))
        and all(previous.get(k) == v for k, v in expected.items())
    )
    return "skip" if matches else "conflict"


def patch_torch_load_for_pyannote() -> None:
    os.environ.setdefault("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", "1")
    import torch

    if getattr(torch.load, "_naruhodo_patched", False):
        return
    original_load = torch.load

    @functools.wraps(original_load)
    def safe_load(*args, **kwargs):
        kwargs.setdefault("weights_only", False)
        return original_load(*args, **kwargs)

    safe_load._naruhodo_patched = True  # type: ignore[attr-defined]
    torch.load = safe_load


def load_diarization_pipeline(hf_token: str, model_name: str, device: str):
    try:
        from whisperx.diarize import DiarizationPipeline
    except ImportError:
        import whisperx

        DiarizationPipeline = whisperx.DiarizationPipeline  # type: ignore[attr-defined]

    params = inspect.signature(DiarizationPipeline.__init__).parameters
    kwargs: dict = {"device": device}
    if "model_name" in params:
        kwargs["model_name"] = model_name
    if "token" in params:
        kwargs["token"] = hf_token
    else:
        kwargs["use_auth_token"] = hf_token
    return DiarizationPipeline(**kwargs)


def sanitize_segments(segments: list[dict], include_words: bool) -> list[dict]:
    cleaned: list[dict] = []
    for seg in segments:
        entry: dict = {
            "start": round(float(seg["start"]), 3),
            "end": round(float(seg["end"]), 3),
            "text": str(seg.get("text", "")).strip(),
        }
        if "speaker" in seg and seg["speaker"]:
            entry["speaker"] = str(seg["speaker"])
        if include_words and seg.get("words"):
            words = []
            for w in seg["words"]:
                item: dict = {"word": str(w.get("word", ""))}
                if "start" in w and w["start"] is not None:
                    item["start"] = round(float(w["start"]), 3)
                if "end" in w and w["end"] is not None:
                    item["end"] = round(float(w["end"]), 3)
                if "score" in w and w["score"] is not None:
                    item["score"] = round(float(w["score"]), 4)
                if "speaker" in w and w["speaker"]:
                    item["speaker"] = str(w["speaker"])
                words.append(item)
            entry["words"] = words
        cleaned.append(entry)
    return cleaned


def worker_main(
    worker_id: int,
    task_queue: mp.Queue,
    result_queue: mp.Queue,
    init_lock: mp.synchronize.Lock,
    cfg: dict,
) -> None:
    try:
        patch_torch_load_for_pyannote()
        import gc
        import torch
        import whisperx

        device = cfg["device"]
        if device == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("CUDA requested but torch.cuda.is_available() is False")
        gpu_name = torch.cuda.get_device_name(0) if device == "cuda" else "cpu"

        with init_lock:
            print(f"[worker {worker_id}] Loading WhisperX {cfg['model']} ({cfg['compute_type']}) on {gpu_name}", flush=True)
            asr_options: dict = {"beam_size": cfg["beam_size"]}
            if cfg["initial_prompt"]:
                asr_options["initial_prompt"] = cfg["initial_prompt"]
            model = whisperx.load_model(
                cfg["model"],
                device=device,
                compute_type=cfg["compute_type"],
                language=cfg["language"],
                asr_options=asr_options,
            )

            align_model = None
            align_meta = None
            align_model_name = None
            if cfg["align"]:
                print(f"[worker {worker_id}] Loading alignment model for '{cfg['language']}'", flush=True)
                align_model, align_meta = whisperx.load_align_model(
                    language_code=cfg["language"],
                    device=device,
                    model_name=cfg["align_model"],
                )
                align_model_name = cfg["align_model"] or getattr(align_model, "name_or_path", None) or (
                    align_meta.get("type") if isinstance(align_meta, dict) else "whisperx-default"
                )

            diarize_model = None
            if cfg["diarize"]:
                print(f"[worker {worker_id}] Loading diarization pipeline ({cfg['diarize_model']})", flush=True)
                diarize_model = load_diarization_pipeline(
                    hf_token=cfg["hf_token"],
                    model_name=cfg["diarize_model"],
                    device=device,
                )

        output_dir = Path(cfg["output"])
        sync_dir = Path(cfg["sync_dir"]) if cfg["sync_dir"] else None

        while True:
            job = task_queue.get()
            if job is SENTINEL:
                break

            row = job["row"]
            fid = row_file_id(row)
            audio_path = Path(job["audio_path"])
            checksum = job["sha256"]
            target = output_dir / f"{fid}.json"

            t0 = time.monotonic()
            try:
                print(f"[worker {worker_id}] Starting {fid}: {row['title']}", flush=True)
                audio = whisperx.load_audio(str(audio_path))
                duration = round(len(audio) / 16000.0, 3)

                res = model.transcribe(
                    audio,
                    batch_size=cfg["batch_size"],
                    language=cfg["language"],
                )

                if align_model is not None and res.get("segments"):
                    res = whisperx.align(
                        res["segments"],
                        align_model,
                        align_meta,
                        audio,
                        device,
                        return_char_alignments=False,
                    )

                if diarize_model is not None and res.get("segments"):
                    diarize_kwargs: dict = {}
                    if cfg["min_speakers"] is not None:
                        diarize_kwargs["min_speakers"] = cfg["min_speakers"]
                    if cfg["max_speakers"] is not None:
                        diarize_kwargs["max_speakers"] = cfg["max_speakers"]
                    diarize_segments = diarize_model(audio, **diarize_kwargs)
                    res = whisperx.assign_word_speakers(diarize_segments, res)

                segments = sanitize_segments(res.get("segments", []), include_words=cfg["include_words"])
                if not segments:
                    raise RuntimeError(f"No speech segments recognized for {fid}")

                elapsed = round(time.monotonic() - t0, 2)
                rtfx = round(duration / elapsed, 1) if elapsed > 0 else 0.0
                payload = {
                    "file_id": fid,
                    "number": row.get("number"),
                    "kind": row.get("kind", "regular"),
                    "title": row["title"],
                    "guid": row["guid"],
                    "source": row["enclosure"],
                    "recording": str(audio_path.relative_to(output_dir)),
                    "sha256": checksum,
                    "duration": duration,
                    "provenance": f"ASR: whisperx/{cfg['model']}",
                    "device": device,
                    "gpu_name": gpu_name,
                    "batch_size": cfg["batch_size"],
                    "beam_size": cfg["beam_size"],
                    "initial_prompt": cfg["initial_prompt"],
                    "align_model": align_model_name if cfg["align"] else None,
                    "min_speakers": cfg["min_speakers"] if cfg["diarize"] else None,
                    "max_speakers": cfg["max_speakers"] if cfg["diarize"] else None,
                    "elapsed_seconds": elapsed,
                    "rtfx": rtfx,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    **settings_fingerprint(cfg),
                    "segments": segments,
                }
                atomic_write_json(target, payload)
                if sync_dir is not None:
                    atomic_copy(target, sync_dir / f"{fid}.json")

                if cfg["delete_media_after"] and audio_path.exists():
                    audio_path.unlink(missing_ok=True)

                del audio, res
                gc.collect()
                if device == "cuda":
                    torch.cuda.empty_cache()

                print(
                    f"[worker {worker_id}] Done {fid} ({duration/60:.1f}m audio in {elapsed:.1f}s = {rtfx:.1f}x)",
                    flush=True,
                )
                result_queue.put({
                    "file_id": fid,
                    "number": row.get("number"),
                    "status": "ok",
                    "duration": duration,
                    "elapsed": elapsed,
                    "rtfx": rtfx,
                    "segments": len(segments),
                    "sha256": checksum,
                    "file": str(target),
                })
            except Exception as exc:
                if cfg["delete_media_after"] and audio_path.exists():
                    audio_path.unlink(missing_ok=True)
                tb = traceback.format_exc()
                print(f"[worker {worker_id}] ERROR on {fid}: {exc}\n{tb}", file=sys.stderr, flush=True)
                result_queue.put({"file_id": fid, "number": row.get("number"), "status": "error", "error": str(exc)})
    except Exception as exc:
        tb = traceback.format_exc()
        print(f"[worker {worker_id}] FATAL INIT ERROR: {exc}\n{tb}", file=sys.stderr, flush=True)
        result_queue.put({"file_id": f"worker-{worker_id}", "status": "worker_fatal", "error": str(exc)})


def load_catalog(
    path: Path,
    episodes_filter: list[int] | None,
    file_ids_filter: list[str] | None,
    allow_interviews: bool,
) -> list[dict]:
    rows = json.loads(path.read_text(encoding="utf-8"))
    fids = [row_file_id(r) for r in rows]
    if len(set(fids)) != len(fids):
        raise ValueError(f"Duplicate file_ids in {path}")
    if not allow_interviews:
        bad = [r["title"] for r in rows if "entrevista" in r["title"].casefold()]
        if bad:
            raise ValueError(f"Interview episode found in catalog (excluded by policy): {bad[:3]}")

    wanted_ids: set[str] | None = None
    if episodes_filter or file_ids_filter:
        wanted_ids = set()
        if episodes_filter:
            wanted_ids.update(str(n) for n in episodes_filter)
        if file_ids_filter:
            wanted_ids.update(str(s) for s in file_ids_filter)
        rows = [r for r in rows if row_file_id(r) in wanted_ids]
        missing = sorted(wanted_ids - {row_file_id(r) for r in rows})
        if missing:
            raise ValueError(f"Requested items not in catalog: {missing}")
    return rows


def sort_rows_lpt(rows: list[dict]) -> list[dict]:
    priority_rank = {fid: idx for idx, fid in enumerate(PRIORITY_IDS)}
    return sorted(
        rows,
        key=lambda r: (
            priority_rank.get(row_file_id(r), len(PRIORITY_IDS)),
            -int(r.get("duration_sec") or 0),
        ),
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=Path(__file__).with_name("catalog.json"))
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--sync-dir", type=Path, default=None)
    parser.add_argument("--reuse-media-dir", type=Path, default=None)
    parser.add_argument("--episodes", type=int, nargs="+", default=None)
    parser.add_argument("--file-ids", nargs="+", default=None, help="Filter by string file_id (e.g. 363 extra-01)")
    parser.add_argument("--model", default="large-v3")
    parser.add_argument("--compute-type", default="float16", choices=["float16", "bfloat16", "int8_float16", "int8", "float32"])
    parser.add_argument("--device", default="cuda", choices=["cuda", "cpu"])
    parser.add_argument("--language", default="pt")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--prefetch", type=int, default=6, help="Max MP3s prefetched ahead of GPU workers")
    parser.add_argument("--batch-size", type=int, default=24)
    parser.add_argument("--beam-size", type=int, default=5)
    parser.add_argument("--initial-prompt", default=DEFAULT_INITIAL_PROMPT)
    parser.add_argument("--no-align", action="store_true")
    parser.add_argument("--align-model", default=None)
    parser.add_argument("--diarize", action="store_true")
    parser.add_argument("--hf-token", default=None)
    parser.add_argument("--diarize-model", default=DEFAULT_DIARIZE_MODEL)
    parser.add_argument("--min-speakers", type=int, default=2)
    parser.add_argument("--max-speakers", type=int, default=4)
    parser.add_argument("--no-words", action="store_true")
    parser.add_argument("--delete-media-after", action="store_true", help="Delete MP3 after JSON is atomically written")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--allow-interviews", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_dir: Path = args.output or Path(f"naruhodo-whisperx-{args.model}")
    media_dir = output_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)

    hf_token = args.hf_token or os.environ.get("HF_TOKEN") or os.environ.get("HUGGING_FACE_HUB_TOKEN")
    if args.diarize and not hf_token:
        print("ERROR: --diarize requires --hf-token or HF_TOKEN environment variable.", file=sys.stderr)
        return 2

    rows = load_catalog(args.catalog, args.episodes, args.file_ids, allow_interviews=args.allow_interviews)
    print(f"Loaded {len(rows)} recording(s) from {args.catalog} -> output: {output_dir.resolve()}", flush=True)

    cfg = {
        "output": str(output_dir),
        "sync_dir": str(args.sync_dir) if args.sync_dir else None,
        "model": args.model,
        "compute_type": args.compute_type,
        "device": args.device,
        "language": args.language,
        "batch_size": args.batch_size,
        "beam_size": args.beam_size,
        "initial_prompt": args.initial_prompt,
        "align": not args.no_align,
        "align_model": args.align_model,
        "diarize": args.diarize,
        "diarize_model": args.diarize_model,
        "hf_token": hf_token,
        "min_speakers": args.min_speakers,
        "max_speakers": args.max_speakers,
        "include_words": not args.no_words,
        "delete_media_after": args.delete_media_after,
    }

    # Check already completed outputs before downloading anything
    pending_rows: list[dict] = []
    skipped: list[str] = []
    conflicts: list[str] = []
    for row in rows:
        fid = row_file_id(row)
        target = output_dir / f"{fid}.json"
        status = is_completed_without_media(target, row, cfg)
        if status == "skip":
            skipped.append(fid)
            if args.sync_dir and not (args.sync_dir / f"{fid}.json").exists():
                atomic_copy(target, args.sync_dir / f"{fid}.json")
        elif status == "conflict" and not args.overwrite:
            conflicts.append(fid)
        else:
            pending_rows.append(row)

    if conflicts:
        print(f"ERROR: Conflicting outputs exist for {sorted(conflicts)}. Use fresh --output or --overwrite.", file=sys.stderr)
        return 2

    pending_rows = sort_rows_lpt(pending_rows)
    print(f"Plan: {len(pending_rows)} to transcribe, {len(skipped)} already complete.", flush=True)
    if args.dry_run or not pending_rows:
        return 0

    n_workers = max(1, min(args.workers, len(pending_rows)))
    print(
        f"Launching {n_workers} worker(s) | model={args.model} ({args.compute_type}) "
        f"| align={cfg['align']} | diarize={cfg['diarize']} | batch_size={args.batch_size} "
        f"| delete_media_after={args.delete_media_after}",
        flush=True,
    )

    ctx = mp.get_context("spawn")
    task_queue = ctx.Queue(maxsize=max(args.prefetch, n_workers * 2))
    result_queue = ctx.Queue()
    init_lock = ctx.Lock()

    t_run = time.monotonic()
    procs = [
        ctx.Process(target=worker_main, args=(i, task_queue, result_queue, init_lock, cfg))
        for i in range(n_workers)
    ]
    for p in procs:
        p.start()

    # Streaming prefetcher thread: downloads MP3s just ahead of GPU workers so GPU never waits or fills disk
    download_failures: list[dict] = []
    stop_prefetch = threading.Event()

    def prefetch_loop() -> None:
        for row in pending_rows:
            if stop_prefetch.is_set():
                break
            fid = row_file_id(row)
            try:
                _, audio_path, checksum, size = download_one(row, media_dir, args.reuse_media_dir)
                task_queue.put({"row": row, "audio_path": str(audio_path), "sha256": checksum, "size_bytes": size})
            except Exception as exc:
                print(f"[prefetch] ERROR downloading {fid}: {exc}", file=sys.stderr, flush=True)
                err_item = {"file_id": fid, "number": row.get("number"), "status": "download_error", "error": str(exc)}
                download_failures.append(err_item)
                result_queue.put(err_item)
        for _ in range(n_workers):
            task_queue.put(SENTINEL)

    feeder = threading.Thread(target=prefetch_loop, daemon=True)
    feeder.start()

    results: list[dict] = []
    failures: list[dict] = []
    expected_results = len(pending_rows)
    while len(results) < expected_results:
        try:
            item = result_queue.get(timeout=5.0)
        except queue.Empty:
            if not any(p.is_alive() for p in procs):
                break
            continue
        if item["status"] == "worker_fatal":
            failures.append(item)
            stop_prefetch.set()
            break
        results.append(item)
        if item["status"] != "ok":
            failures.append(item)

    feeder.join(timeout=10)
    for p in procs:
        p.join(timeout=30)
        if p.is_alive():
            p.terminate()

    wall = round(time.monotonic() - t_run, 2)
    ok_items = [r for r in results if r["status"] == "ok"]
    total_audio_s = sum(r["duration"] for r in ok_items)
    agg_rtfx = round(total_audio_s / wall, 1) if wall > 0 else 0.0

    manifest = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "catalog": str(args.catalog),
        "settings": settings_fingerprint(cfg),
        "workers": n_workers,
        "wall_seconds": wall,
        "transcribed_count": len(ok_items),
        "skipped_count": len(skipped),
        "failed_count": len(failures),
        "total_audio_seconds": round(total_audio_s, 2),
        "aggregate_rtfx": agg_rtfx,
        "results": sorted(results, key=lambda r: str(r.get("file_id", ""))),
        "failures": failures,
    }
    atomic_write_json(output_dir / "manifest.json", manifest)
    if args.sync_dir:
        atomic_copy(output_dir / "manifest.json", args.sync_dir / "manifest.json")

    print(
        f"\nBatch finished in {wall:.1f}s | {len(ok_items)} ok, {len(skipped)} skipped, {len(failures)} failed "
        f"| {total_audio_s/3600:.2f}h audio ({agg_rtfx:.1f}x aggregate speed)",
        flush=True,
    )
    return 1 if failures or len(ok_items) != expected_results else 0


if __name__ == "__main__":
    raise SystemExit(main())
