"""Processo isolado do PaddleOCR, com modelos locais e protocolo NDJSON."""

import base64
import json
import os
import shutil
import sys
from pathlib import Path

protocol = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", buffering=1)
os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "1")


def main() -> None:
    import cv2
    import numpy as np
    import paddle
    from paddleocr import PaddleOCR

    device = sys.argv[1]
    if device == "gpu" and (
        not paddle.device.is_compiled_with_cuda() or not paddle.device.cuda.device_count()
    ):
        raise RuntimeError("GPU CUDA não disponível para PaddleOCR")
    root = Path(os.environ.get("PADDLE_MODEL_DIR", "/data/models/paddle"))
    bundled = Path("/opt/ocr-models/paddle")
    if bundled.is_dir():
        root.parent.mkdir(parents=True, exist_ok=True)
        for name in ("PP-OCRv5_mobile_det_infer", "latin_PP-OCRv5_mobile_rec_infer"):
            target = root / name
            if not all(
                (target / file).is_file()
                for file in ("inference.json", "inference.pdiparams", "inference.yml")
            ):
                shutil.copytree(bundled / name, target, dirs_exist_ok=True)
    det = root / "PP-OCRv5_mobile_det_infer"
    rec = root / "latin_PP-OCRv5_mobile_rec_infer"
    if not all((folder / "inference.json").is_file() for folder in (det, rec)):
        raise RuntimeError("Modelos PaddleOCR não estão instalados")
    engine = PaddleOCR(
        text_detection_model_name="PP-OCRv5_mobile_det",
        text_detection_model_dir=str(det),
        text_recognition_model_name="latin_PP-OCRv5_mobile_rec",
        text_recognition_model_dir=str(rec),
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        enable_mkldnn=False,
        device="gpu:0" if device == "gpu" else "cpu",
    )
    for line in sys.stdin:
        request = json.loads(line)
        image = base64.b64decode(request["image"], validate=True)
        raster = cv2.imdecode(np.frombuffer(image, dtype=np.uint8), cv2.IMREAD_COLOR)
        if raster is None:
            raise ValueError("Imagem inválida")
        sensitive = request.get("sensitive", False)
        result = engine.predict(
            raster,
            text_det_thresh=0.2 if sensitive else None,
            text_det_box_thresh=0.4 if sensitive else None,
        )[0].json["res"]
        lines = [
            {"text": text, "bbox": [float(x) for x in box], "confidence": float(score)}
            for text, box, score in zip(
                result["rec_texts"], result["rec_boxes"], result["rec_scores"], strict=True
            )
        ]
        protocol.write(json.dumps({"lines": lines}, ensure_ascii=True) + "\n")


if __name__ == "__main__":
    main()
