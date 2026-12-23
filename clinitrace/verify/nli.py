"""Entailment model for verifier check 3 (DeBERTa-v3 NLI, ONNX, CPU).

A different model from the composer, so the composer never grades itself.
Model: Xenova/nli-deberta-v3-xsmall (ONNX export of cross-encoder/nli-deberta-v3-xsmall, Apache-2.0).
"""

from __future__ import annotations

import threading
from functools import lru_cache
from typing import Optional

import numpy as np

from clinitrace.config import NLI_MODEL_DIR

_lock = threading.Lock()


class NLI:
    def __init__(self, model_dir=NLI_MODEL_DIR):
        import json

        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tok = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tok.enable_truncation(max_length=384)
        cfg = json.loads((model_dir / "config.json").read_text())
        self.labels = [cfg["id2label"][str(i)].lower() for i in range(len(cfg["id2label"]))]
        so = ort.SessionOptions()
        so.intra_op_num_threads = 4
        self.sess = ort.InferenceSession(str(model_dir / "model.onnx"), so, providers=["CPUExecutionProvider"])
        self.input_names = [i.name for i in self.sess.get_inputs()]

    def scores(self, pairs: list[tuple[str, str]]) -> list[dict[str, float]]:
        if not pairs:
            return []
        encs = [self.tok.encode(p, h) for p, h in pairs]
        n = max(len(e.ids) for e in encs)
        ids = np.zeros((len(encs), n), dtype=np.int64)
        mask = np.zeros((len(encs), n), dtype=np.int64)
        types = np.zeros((len(encs), n), dtype=np.int64)
        for i, e in enumerate(encs):
            ids[i, :len(e.ids)] = e.ids
            mask[i, :len(e.ids)] = e.attention_mask
            types[i, :len(e.ids)] = e.type_ids
        feed = {"input_ids": ids, "attention_mask": mask, "token_type_ids": types}
        feed = {k: v for k, v in feed.items() if k in self.input_names}
        with _lock:
            logits = self.sess.run(None, feed)[0]
        ex = np.exp(logits - logits.max(axis=1, keepdims=True))
        probs = ex / ex.sum(axis=1, keepdims=True)
        return [{lab: float(p[j]) for j, lab in enumerate(self.labels)} for p in probs]


@lru_cache(maxsize=1)
def get_nli() -> Optional[NLI]:
    try:
        if not (NLI_MODEL_DIR / "model.onnx").exists():
            return None
        return NLI()
    except Exception:  # noqa: BLE001 - verifier degrades to checks 1, 2, 4, 5
        return None
