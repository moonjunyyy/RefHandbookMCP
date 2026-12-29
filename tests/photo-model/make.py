"""The stand-in for the photos app's model in the tests: the same entry and exit, and a vector that is the picture's own
colours, 8 by 16 fields of each. Two pictures alike have vectors alike, which is all the tests ask of it.

    uv run --with onnx python tests/photo-model/make.py"""
import hashlib
import json
from pathlib import Path

from onnx import TensorProto, checker, helper, save

here = Path(__file__).parent
graph = helper.make_graph(
    [helper.make_node("AveragePool", ["pixel_values"], ["fields"], kernel_shape=[28, 14], strides=[28, 14]),
     helper.make_node("Reshape", ["fields", "shape"], ["last_hidden_state"])],
    "colours", [helper.make_tensor_value_info("pixel_values", TensorProto.FLOAT, ["n", 3, 224, 224])],
    [helper.make_tensor_value_info("last_hidden_state", TensorProto.FLOAT, ["n", 1, 384])],
    [helper.make_tensor("shape", TensorProto.INT64, [3], [-1, 1, 384])])
model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)], ir_version=8)
checker.check_model(model)
save(model, str(here / "colours.onnx"))
(here / "model.json").write_text(json.dumps({"file": "colours.onnx", "sha256": hashlib.sha256((here / "colours.onnx").read_bytes()).hexdigest(),
                                              "side": 224, "numbers": 384, "mean": [0.485, 0.456, 0.406], "std": [0.229, 0.224, 0.225]}, indent=1) + "\n")
