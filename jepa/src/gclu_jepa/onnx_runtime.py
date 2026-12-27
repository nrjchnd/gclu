from __future__ import annotations

from pathlib import Path
from typing import List, Optional


class OnnxJepaEncoder:
    """Optional ONNX Runtime inference wrapper for distilled INT8 JEPA encoders."""

    def __init__(self, model_path: Optional[Path] = None) -> None:
        self.model_path = model_path
        self.session = None
        if model_path and model_path.exists():
            try:
                import onnxruntime as ort  # type: ignore

                self.session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
            except ImportError:
                self.session = None

    @property
    def is_onnx_active(self) -> bool:
        return self.session is not None

    def encode_ids(self, input_ids: List[int]) -> List[float]:
        if self.session is None:
            raise RuntimeError("ONNX Runtime session is not loaded")
        outputs = self.session.run(None, {"input_ids": [input_ids]})
        return [float(x) for x in outputs[0][0]]
