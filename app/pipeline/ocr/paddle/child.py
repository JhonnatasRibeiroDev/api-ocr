"""Processo isolado do PaddleOCR, com modelos locais e protocolo NDJSON."""

import base64
import json
import os
import sys
from pathlib import Path

protocol = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", buffering=1)
os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "1")


def main() -> None:
    import cv2
    import numpy as np
    import paddle
    from paddleocr import PaddleOCRVL

    device = sys.argv[1]
    if device == "gpu" and (
        not paddle.device.is_compiled_with_cuda() or not paddle.device.cuda.device_count()
    ):
        raise RuntimeError("GPU CUDA não disponível para PaddleOCR")
    model_candidates = (
        Path(os.environ.get("PADDLE_MODEL_DIR", "/data/models/paddle-vl")),
        Path("/opt/ocr-models/paddle-vl"),
    )
    root = next(
        (
            candidate
            for candidate in model_candidates
            if (candidate / "PaddleOCR-VL-1.8_infer" / "config.json").is_file()
            and (candidate / "PP-DocLayoutV4_infer" / "inference.json").is_file()
        ),
        model_candidates[0],
    )
    vl_model = root / "PaddleOCR-VL-1.8_infer"
    layout_model = root / "PP-DocLayoutV4_infer"
    if not (vl_model / "config.json").is_file() or not (
        layout_model / "inference.json"
    ).is_file():
        raise RuntimeError("Modelos PaddleOCR-VL 1.8 não estão instalados")
    engine = PaddleOCRVL(
        pipeline_version="v1.8",
        vl_rec_model_dir=str(vl_model),
        layout_detection_model_dir=str(layout_model),
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_layout_detection=True,
        device="gpu:0" if device == "gpu" else "cpu",
        engine="paddle",
    )
    for line in sys.stdin:
        request = json.loads(line)
        image = base64.b64decode(request["image"], validate=True)
        raster = cv2.imdecode(np.frombuffer(image, dtype=np.uint8), cv2.IMREAD_COLOR)
        if raster is None:
            raise ValueError("Imagem inválida")
        result = engine.predict(
            raster,
            use_layout_deform=True,
            layout_threshold=float(os.environ.get("PADDLE_VL_LAYOUT_THRESHOLD", "0.7")),
        )[0].json
        if "res" in result:
            result = result["res"]
        lines = [
            {
                "text": block["block_content"],
                "bbox": [float(x) for x in block["block_bbox"]],
                "confidence": None,
            }
            for block in result["parsing_res_list"]
            if block.get("block_content", "").strip()
            and len(block.get("block_bbox", [])) == 4
        ]
        protocol.write(json.dumps({"lines": lines}, ensure_ascii=True) + "\n")


if __name__ == "__main__":
    main()
