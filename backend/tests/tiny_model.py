"""Builds a real but tiny ONNX classifier and tokenizer. It adds up one score per known word."""

import json

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper
from tokenizers import Tokenizer, models, normalizers, pre_tokenizers

VOCAB = {"[UNK]": 0, "[PAD]": 1, "rise": 2, "fall": 3, "meeting": 4}


def build(folder, order=("positive", "negative", "neutral"), token_types=True):
    folder.mkdir(parents=True, exist_ok=True)
    scores = {"rise": "positive", "fall": "negative", "meeting": "neutral"}
    table = np.zeros((len(VOCAB), 3), np.float32)
    for word, label in scores.items():
        table[VOCAB[word], order.index(label)] = 4
    names = ["input_ids", "attention_mask"] + (["token_type_ids"] if token_types else [])
    inputs = [helper.make_tensor_value_info(n, TensorProto.INT64, ["b", "s"]) for n in names]
    nodes = [
        helper.make_node("Gather", ["table", "input_ids"], ["looked"]),
        helper.make_node("Cast", ["attention_mask"], ["m"], to=TensorProto.FLOAT),
        helper.make_node("Unsqueeze", ["m", "two"], ["mask"]),
        helper.make_node("Mul", ["looked", "mask"], ["kept"]),
        helper.make_node("ReduceSum", ["kept", "one"], ["logits"], keepdims=0),
    ]
    graph = helper.make_graph(
        nodes,
        "tiny",
        inputs,
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, ["b", 3])],
        [
            numpy_helper.from_array(table, "table"),
            numpy_helper.from_array(np.array([1]), "one"),
            numpy_helper.from_array(np.array([2]), "two"),
        ],
    )
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)], ir_version=9)
    onnx.save(model, str(folder / "model.onnx"))
    tok = Tokenizer(models.WordLevel(VOCAB, unk_token="[UNK]"))
    tok.normalizer = normalizers.Lowercase()
    tok.pre_tokenizer = pre_tokenizers.Whitespace()
    (folder / "tokenizer.json").write_text(tok.to_str())
    (folder / "config.json").write_text(
        json.dumps({"id2label": {str(i): x for i, x in enumerate(order)}, "pad_token_id": 1})
    )
    return folder
