"""Download the NLI verifier model (Xenova/nli-deberta-v3-xsmall, Apache-2.0) if it is missing."""
import sys
import urllib.request
from pathlib import Path

BASE = "https://huggingface.co/Xenova/nli-deberta-v3-xsmall/resolve/main"
FILES = {"config.json": "config.json", "tokenizer.json": "tokenizer.json", "model.onnx": "onnx/model.onnx"}

out = Path(sys.argv[1] if len(sys.argv) > 1 else "models/nli-deberta-v3-xsmall")
out.mkdir(parents=True, exist_ok=True)
for name, remote in FILES.items():
    dst = out / name
    if dst.exists() and dst.stat().st_size > 0:
        print(f"have {dst}")
        continue
    print(f"downloading {remote}")
    urllib.request.urlretrieve(f"{BASE}/{remote}", dst)
print("NLI model ready in", out)
