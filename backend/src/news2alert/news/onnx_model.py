"""Runs a compact FinBERT or Twitter-RoBERTa on the processor. No GPU and no PyTorch."""

import json
from pathlib import Path

import numpy as np
import onnxruntime
from tokenizers import Tokenizer

LONGEST = 128  # tokens; a headline is about 20
BATCH = 16
COLUMNS = ("positive", "negative", "neutral")


class OnnxClassifier:
    def __init__(self, folder: Path, threads: int = 2):
        try:
            config = json.loads((folder / "config.json").read_text("utf-8"))
            labels = {name.lower(): int(i) for i, name in config["id2label"].items()}
            self._order = [labels[name] for name in COLUMNS]
            self._tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = threads
            self._session = onnxruntime.InferenceSession(
                str(folder / "model.onnx"), options, providers=["CPUExecutionProvider"]
            )
        except Exception as error:  # the libraries raise many different types for a bad file
            raise ValueError(f"cannot load the model in {folder.name}: {error}") from error
        self._tokenizer.enable_truncation(LONGEST)
        self._tokenizer.enable_padding(pad_id=config.get("pad_token_id", 0))
        self._inputs = [i.name for i in self._session.get_inputs()]

    def predict(self, texts: list[str]) -> np.ndarray:
        """One row per text: bullish, bearish, neutral."""
        result = np.empty((len(texts), 3))
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))  # similar lengths together: less padding
        for start in range(0, len(order), BATCH):
            part = order[start : start + BATCH]
            encoded = self._tokenizer.encode_batch([texts[i] or "." for i in part])
            fields = {
                "input_ids": [e.ids for e in encoded],
                "attention_mask": [e.attention_mask for e in encoded],
                "token_type_ids": [e.type_ids for e in encoded],
            }
            feed = {name: np.array(fields[name], np.int64) for name in self._inputs}
            logits = self._session.run(None, feed)[0]
            shifted = np.exp(logits - logits.max(axis=1, keepdims=True))
            result[part] = (shifted / shifted.sum(axis=1, keepdims=True))[:, self._order]
        return result
