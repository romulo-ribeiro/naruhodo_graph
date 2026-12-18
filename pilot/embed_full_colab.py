#!/usr/bin/env python3
"""One-shot Colab GPU batch embedder (intfloat/multilingual-e5-large) for all 487 Naruhodo episodes.

Uploads compact gzipped search_text manifest, encodes all passages + show-note references in FP16
on a Colab L4/T4 GPU (~1-3 min, <0.2 CU), downloads L2-normalized float16 embeddings, and ALWAYS
terminates the Colab runtime in a finally block.
"""

from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import numpy as np


COLAB_BIN = "/home/romulo/.local/bin/colab"

REMOTE_EMBED_SCRIPT = r'''
import gzip, json, time, sys
import numpy as np
import torch
from sentence_transformers import SentenceTransformer

t0 = time.monotonic()
with gzip.open("/content/embed_texts.json.gz", "rt", encoding="utf-8") as f:
    texts = json.load(f)
print(f"[remote] Loaded {len(texts)} texts | CUDA={torch.cuda.is_available()} | GPU={torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'CPU'}", flush=True)

model_name = "intfloat/multilingual-e5-large"
device = "cuda" if torch.cuda.is_available() else "cpu"
model = SentenceTransformer(model_name, device=device, model_kwargs={"torch_dtype": torch.float16} if device == "cuda" else {})
model.max_seq_length = 512

# Sort by char length for minimal padding (~2.5x faster!), then unsort to exact original order
order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
sorted_texts = [texts[i] for i in order]

chunk_size = 2048
parts = []
for start in range(0, len(sorted_texts), chunk_size):
    batch = sorted_texts[start : start + chunk_size]
    emb = model.encode(
        batch,
        batch_size=128 if device == "cuda" else 16,
        normalize_embeddings=True,
        show_progress_bar=False,
        convert_to_numpy=True,
    )
    parts.append(emb.astype(np.float16))
    done = min(len(sorted_texts), start + chunk_size)
    rate = done / max(0.1, time.monotonic() - t0)
    print(f"[remote] Encoded {done}/{len(sorted_texts)} ({100*done/len(sorted_texts):.1f}%) | {rate:.1f} texts/s", flush=True)

mat_sorted = np.vstack(parts)
mat = np.empty_like(mat_sorted)
for pos, orig_idx in enumerate(order):
    mat[orig_idx] = mat_sorted[pos]
assert mat.shape == (len(texts), 1024), f"Unexpected shape: {mat.shape}"
assert np.isfinite(mat).all(), "Found non-finite values in embeddings!"
np.save("/content/embeddings_f16.npy", mat)
print(f"[remote] Saved /content/embeddings_f16.npy shape={mat.shape} dtype={mat.dtype} in {time.monotonic()-t0:.1f}s", flush=True)
'''


def run_colab(
    args: list[str],
    config_path: str,
    timeout: int = 120,
    input_text: str | None = None,
) -> subprocess.CompletedProcess:
    cmd = [COLAB_BIN, "--config", config_path, *args]
    return subprocess.run(cmd, input=input_text, text=True, capture_output=True, timeout=timeout)


def find_session_endpoint(config_path: str | None, session_name: str) -> str | None:
    try:
        cmd = [COLAB_BIN, "sessions"] if config_path is None else [COLAB_BIN, "--config", config_path, "sessions"]
        res = subprocess.run(cmd, text=True, capture_output=True, timeout=45)
        for line in (res.stdout + "\n" + res.stderr).splitlines():
            if session_name in line or "gpu-" in line:
                for tok in line.split():
                    if tok.startswith("gpu-"):
                        return tok
    except Exception as exc:
        print(f"[embed] sessions lookup skipped: {exc}", flush=True)
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("data/track_d_texts.jsonl"))
    parser.add_argument("--out", type=Path, default=Path("data/track_d_embeddings_f16.npy"))
    parser.add_argument("--gpus", nargs="+", default=["L4", "T4"])
    parser.add_argument("--session-name", default="naruhodo-embed-d")
    args = parser.parse_args()

    # 1. Load ordered texts with exact E5 "passage: " prefix (matches FastEmbedMultilingual!)
    texts: list[str] = []
    with args.manifest.open(encoding="utf-8") as fh:
        for line in fh:
            row = json.loads(line)
            texts.append(f"passage: {row['search_text']}")
    print(f"[embed] Prepared {len(texts)} texts from {args.manifest}", flush=True)

    tmp_dir = Path(tempfile.mkdtemp(prefix="naruhodo_embed_"))
    gz_path = tmp_dir / "embed_texts.json.gz"
    script_path = tmp_dir / "remote_embed_e5.py"
    config_path = str(tmp_dir / "colab-embed.json")

    with gzip.open(gz_path, "wt", encoding="utf-8") as gz:
        json.dump(texts, gz, ensure_ascii=False)
    script_path.write_text(REMOTE_EMBED_SCRIPT, encoding="utf-8")
    print(f"[embed] Compressed payload: {gz_path.stat().st_size / (1024*1024):.2f} MB", flush=True)

    allocated_gpu = None
    endpoint = None
    try:
        # 2. Provision GPU
        for gpu in args.gpus:
            print(f"[embed] Provisioning Colab {gpu}...", flush=True)
            try:
                res = run_colab(["new", "-s", args.session_name, "--gpu", gpu], config_path, timeout=90)
                if res.returncode == 0:
                    allocated_gpu = gpu
                    print(f"[embed] Allocated {gpu}!\n{res.stdout.strip()}", flush=True)
                    break
                print(f"[embed] {gpu} unavailable: {(res.stderr or res.stdout).strip()[:200]}", flush=True)
            except subprocess.TimeoutExpired:
                print(f"[embed] {gpu} timed out after 90s", flush=True)

        if not allocated_gpu:
            print("[embed] ERROR: Could not allocate any Colab GPU.", file=sys.stderr)
            return 1

        endpoint = find_session_endpoint(config_path, args.session_name)
        print(f"[embed] Active endpoint: {endpoint}", flush=True)

        # 3. Upload payload & script (with retry on cold-start websocket drop)
        for local_p, remote_p in [(gz_path, "/content/embed_texts.json.gz"), (script_path, "/content/remote_embed_e5.py")]:
            for attempt in range(1, 4):
                r = run_colab(["upload", "-s", args.session_name, str(local_p), remote_p], config_path, timeout=120)
                if r.returncode == 0:
                    print(f"[embed] Uploaded {remote_p}", flush=True)
                    break
                print(f"[embed] Upload retry {attempt} for {remote_p}: {(r.stderr or r.stdout)[:160]}", flush=True)
                time.sleep(5)
            else:
                raise RuntimeError(f"Failed uploading {remote_p}")

        # 4. Ensure sentence-transformers installed & launch remote GPU script via Python stdin
        def exec_retry(code: str, label: str, exec_to: int = 60, attempts: int = 4) -> str:
            for att in range(1, attempts + 1):
                try:
                    r = run_colab(
                        ["exec", "-s", args.session_name, "--timeout", str(exec_to)],
                        config_path,
                        timeout=exec_to + 25,
                        input_text=code,
                    )
                    if r.returncode == 0:
                        return (r.stdout or "").strip()
                    print(f"[embed] {label} retry {att}/{attempts}: {(r.stderr or r.stdout)[:160]}", flush=True)
                except subprocess.TimeoutExpired:
                    print(f"[embed] {label} timeout retry {att}/{attempts}", flush=True)
                time.sleep(5)
            raise RuntimeError(f"Failed {label} after {attempts} attempts")

        setup_py = (
            "import subprocess, sys\n"
            "try:\n"
            "    import sentence_transformers\n"
            "    print('ST_OK')\n"
            "except ImportError:\n"
            "    subprocess.check_call([sys.executable, '-m', 'pip', 'install', '-q', '--no-cache-dir', 'sentence-transformers'])\n"
            "    print('ST_INSTALLED')\n"
        )
        st_out = exec_retry(setup_py, "setup", exec_to=180, attempts=4)
        print(f"[embed] sentence-transformers ready: {st_out}", flush=True)

        launch_py = (
            "import os, subprocess\n"
            "log = open('/content/embed.log', 'w')\n"
            "p = subprocess.Popen(\n"
            "    ['python3', '-u', '/content/remote_embed_e5.py'],\n"
            "    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,\n"
            "    start_new_session=True, close_fds=True\n"
            ")\n"
            "print(f'EMBED_PID={p.pid}')\n"
        )
        l_out = exec_retry(launch_py, "launch", exec_to=45, attempts=4)
        print(f"[embed] Launched remote job: {l_out}", flush=True)

        poll_py = (
            "import os\n"
            "if os.path.exists('/content/embed.log'):\n"
            "    lines = open('/content/embed.log').read().splitlines()\n"
            "    print('\\n'.join(lines[-4:]))\n"
            "if os.path.exists('/content/embeddings_f16.npy'):\n"
            "    print('READY_NPY')\n"
        )
        t_poll = time.monotonic()
        last_line = ""
        poll_timeouts = 0
        while time.monotonic() - t_poll < 1200:
            time.sleep(25)
            try:
                r = run_colab(["exec", "-s", args.session_name, "--timeout", "35"], config_path, timeout=55, input_text=poll_py)
                poll_timeouts = 0
            except subprocess.TimeoutExpired:
                poll_timeouts += 1
                print(f"[embed] Transient poll timeout ({poll_timeouts}/8), retrying...", flush=True)
                if poll_timeouts >= 8:
                    raise RuntimeError("8 consecutive poll timeouts")
                continue
            out = (r.stdout or "").strip()
            for line in out.splitlines():
                if line and line != last_line and line != "READY_NPY":
                    print(line, flush=True)
                    last_line = line
            if "READY_NPY" in out:
                break
        else:
            raise RuntimeError("Timed out waiting for /content/embeddings_f16.npy")

        # 5. Download embeddings_f16.npy
        args.out.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(1, 4):
            r = run_colab(["download", "-s", args.session_name, "/content/embeddings_f16.npy", str(args.out)], config_path, timeout=240)
            if r.returncode == 0 and args.out.is_file():
                break
            print(f"[embed] Download retry {attempt}: {(r.stderr or r.stdout)[:180]}", flush=True)
            time.sleep(5)
        else:
            raise RuntimeError("Failed downloading embeddings_f16.npy")

        mat = np.load(args.out)
        assert mat.shape == (len(texts), 1024), f"Shape mismatch: {mat.shape} vs ({len(texts)}, 1024)"
        assert np.isfinite(mat).all(), "Non-finite values found after download!"
        print(f"[embed] SUCCESS! Verified {args.out} shape={mat.shape} dtype={mat.dtype} ({args.out.stat().st_size/(1024*1024):.2f} MB)", flush=True)
        return 0
    finally:
        # ALWAYS terminate Colab runtime!
        print("[embed] Stopping Colab session cleanly...", flush=True)
        try:
            run_colab(["stop", "-s", args.session_name], config_path, timeout=45)
        except Exception:
            pass
        if not endpoint:
            endpoint = find_session_endpoint(None, args.session_name)
        if endpoint:
            try:
                subprocess.run([COLAB_BIN, "stop", "-s", endpoint], text=True, capture_output=True, timeout=45)
            except Exception:
                pass
        # Cleanup temp files
        for p in (gz_path, script_path, Path(config_path)):
            try:
                p.unlink(missing_ok=True)
            except Exception:
                pass
        try:
            tmp_dir.rmdir()
        except Exception:
            pass
        u = subprocess.run([COLAB_BIN, "usage"], text=True, capture_output=True, timeout=30)
        print(f"[embed] Post-stop Colab usage:\n{(u.stdout or u.stderr).strip()}", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
