# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["faster-whisper==1.2.1", "av==16.0.1"]
# ///
"""Compare multilingual Large V3 with the saved episode 1 GPU pilot result."""
import argparse
from contextlib import ExitStack
import hashlib
import json
import os
import sys
from pathlib import Path
import re
import tempfile
import time
import unicodedata

# Reference phrases are used only after inference. Intervals refer to this RSS audio.
AUDIO_HASH = "47a67071e1cd0076be15b2a971cc391749fe5ef37578ce30cedc24fcf5c63ffd"
CASES = [
    (48.42, 55.42, "bebedor de chá", 2),
    (184.42, 186.42, "a diferença entre eficiência e eficácia", 1),
    (285.42, 287.42, "público leigo", 1),
    (304.42, 306.42, "no controle de diabetes", 1),
    (368.42, 370.42, "neuroparalisante", 1),
]


def normalize(text):
    letters = unicodedata.normalize("NFD", text.casefold())
    return " ".join(re.findall(r"\w+", "".join(c for c in letters if not unicodedata.combining(c))))


def compare(small, large):
    report = ["Episode #1 — matched reference phrases in nearby passages"]
    totals = [0, 0]
    for start, end, phrase, count in CASES:
        report.append(f"\n{start:.2f}–{end:.2f}s | {phrase} | expected {count}")
        for index, (name, segments) in enumerate([("Small", small), ("Large V3", large)]):
            excerpt = " ".join(s["text"].strip() for s in segments
                               if s["start"] < end + 2 and s["end"] > start - 2)
            words = normalize(excerpt)
            # Accept both the written reference supplied by the listener and the s spelling.
            if phrase == "neuroparalisante":
                words = words.replace("neuroparalizante", "neuroparalisante")
            hits = min(count, len(re.findall(r"\b" + normalize(phrase) + r"\b", words)))
            totals[index] += hits
            report.append(f"{name} [{hits}/{count}] {excerpt}")
    report.append(f"\nTargeted phrase matches: Small {totals[0]}/6; Large V3 {totals[1]}/6.")
    report.append("Check the excerpts against the audio. Segment boundaries can shift; "
                  "these counts do not measure errors elsewhere in the episode.")
    return "\n".join(report)


def main(dll_handles):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, default=Path("naruhodo-pilot/1.json"))
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    args = parser.parse_args()
    if args.device == "cuda" and os.name == "nt":
        bins = [folder for base in sys.path if Path(base).name == "site-packages"
                for folder in sorted((Path(base) / "nvidia").glob("*/bin")) if folder.is_dir()]
        for folder in bins:
            dll_handles.enter_context(os.add_dll_directory(str(folder)))
        if bins:
            os.environ["PATH"] = os.pathsep.join([*map(str, bins), os.environ.get("PATH", "")])
    elif args.device == "cuda":
        paths = [str(lib) for base in sys.path if Path(base).name in ("site-packages", "dist-packages")
                 for lib in sorted((Path(base) / "nvidia").glob("*/lib")) if lib.is_dir()]
        current = os.environ.get("LD_LIBRARY_PATH", "").split(os.pathsep)
        missing = [path for path in paths if path not in current]
        if missing:
            os.environ["LD_LIBRARY_PATH"] = os.pathsep.join(missing + list(filter(None, current)))
            os.execv(sys.executable, [sys.executable, *sys.argv])
    if not args.baseline.is_file():
        parser.error(f"Missing Small transcript: {args.baseline}")
    baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
    if baseline.get("number") != 1 or not baseline.get("segments") or baseline.get("sha256") != AUDIO_HASH:
        parser.error("Expected the original #1 pilot transcript and recording fingerprint")
    audio = args.baseline.parent / baseline["recording"]
    if not audio.is_file():
        parser.error(f"Missing recording: {audio}")
    with audio.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != AUDIO_HASH:
            parser.error("MP3 fingerprint differs from the reviewed recording")
    from faster_whisper import WhisperModel
    precision = "int8_float16" if args.device == "cuda" else "int8"
    print(f"Loading Large V3 on {args.device} ({precision})", flush=True)
    model = WhisperModel("large-v3", device=args.device, compute_type=precision)
    began = time.monotonic()
    stream, info = model.transcribe(str(audio), language="pt", beam_size=5, vad_filter=True)
    segments = []
    update_at = began
    for segment in stream:
        segments.append(dict(start=segment.start, end=segment.end, text=segment.text.strip()))
        if time.monotonic() >= update_at:
            print(f"{segment.end:.0f}/{info.duration:.0f} audio seconds", flush=True)
            update_at = time.monotonic() + 15
    if not segments:
        raise RuntimeError("Large V3 returned no speech")
    elapsed = time.monotonic() - began
    output = Path(tempfile.mkdtemp(prefix="compare-1-", dir=args.baseline.parent))
    result = dict(number=1, sha256=AUDIO_HASH, recording=str(audio.resolve()), duration=info.duration,
                  provenance="ASR: faster-whisper/large-v3", device=args.device, compute_type=precision,
                  elapsed_seconds=elapsed, segments=segments)
    (output / "large-v3.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    report = compare(baseline["segments"], segments)
    (output / "comparison.txt").write_text(report + "\n", encoding="utf-8")
    print(f"{report}\n\n{args.device} transcription: {elapsed:.1f}s. Results: {output.resolve()}")


if __name__ == "__main__":
    with ExitStack() as dll_handles:
        main(dll_handles)
