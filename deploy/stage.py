"""Make a clean build folder for the public demo (Docker / Hugging Face Space).

    python deploy/stage.py [--out .deploy] [--with-model]

Copies an explicit allowlist only: the CliniTrace package, the built UI, the synthetic demo patients,
the synthetic sample uploads and the evaluation report. Nothing else in this repository (notes,
decks, uploads, local databases) can end up in the image.
--with-model also copies the local NLI model.onnx (~285 MB); without it the image downloads it at build time.
"""
from __future__ import annotations

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent

COPY = [
    ("clinitrace", "clinitrace"),
    ("frontend/out", "frontend/out"),
    ("data/patients", "data/patients"),
    ("data/sample_uploads", "data/sample_uploads"),
    ("out/eval/report.json", "out/eval/report.json"),
    ("out/eval/report.md", "out/eval/report.md"),
    ("RESULTS.md", "RESULTS.md"),
    ("scripts/download_models.py", "scripts/download_models.py"),
    ("scripts/warmup.py", "scripts/warmup.py"),
    ("models/nli-deberta-v3-xsmall/config.json", "models/nli-deberta-v3-xsmall/config.json"),
    ("models/nli-deberta-v3-xsmall/tokenizer.json", "models/nli-deberta-v3-xsmall/tokenizer.json"),
    ("deploy/Dockerfile", "Dockerfile"),
    ("deploy/JUDGES.md", "README.md"),
]
SKIP = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache")
NOT_FOR_IMAGE = {"pytest"}  # test-only packages


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / ".deploy"))
    ap.add_argument("--with-model", action="store_true")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    if out in (ROOT, *ROOT.parents) or (out.exists() and any(out.iterdir()) and not (out / "Dockerfile").exists()):
        raise SystemExit(f"refusing to clear {out}: not empty and not a previous staging folder")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    items = list(COPY)
    if a.with_model:
        items.append(("models/nli-deberta-v3-xsmall/model.onnx", "models/nli-deberta-v3-xsmall/model.onnx"))
    for src, dst in items:
        s, d = ROOT / src, out / dst
        if not s.exists():
            raise SystemExit(f"missing {src} (build the UI / run the eval first?)")
        d.parent.mkdir(parents=True, exist_ok=True)
        (shutil.copytree(s, d, ignore=SKIP) if s.is_dir() else shutil.copy2(s, d))

    reqs = [ln for ln in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
            if ln.split("==")[0].split("[")[0].strip().lower() not in NOT_FOR_IMAGE]
    (out / "requirements-deploy.txt").write_text("\n".join(reqs) + "\n", encoding="utf-8")
    (out / ".dockerignore").write_text("**/__pycache__\n**/*.pyc\n", encoding="utf-8")

    files = [p for p in out.rglob("*") if p.is_file()]
    size = sum(p.stat().st_size for p in files) / 1e6
    print(f"staged {len(files)} files, {size:.1f} MB, in {out}")


if __name__ == "__main__":
    main()
