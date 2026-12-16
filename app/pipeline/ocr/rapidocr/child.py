"""Processo persistente e descartável do RapidOCR; fala NDJSON apenas pelo stdout original."""

import base64
import json
import os
import sys
from pathlib import Path

# Bibliotecas nativas podem imprimir em stdout; o protocolo usa um descritor separado.
protocol = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", buffering=1)
os.dup2(sys.stderr.fileno(), sys.stdout.fileno())


def main() -> None:
    import onnxruntime as ort
    import rapidocr
    from rapidocr import RapidOCR
    from rapidocr.utils.output import RapidOCROutput

    device = sys.argv[1]
    if device == "gpu":
        ort.preload_dlls()
        if "CUDAExecutionProvider" not in ort.get_available_providers():
            raise RuntimeError("CUDAExecutionProvider indisponível")
    default_models = Path(rapidocr.__file__).parent / "models"
    models = Path(os.environ.get("RAPIDOCR_MODEL_DIR", str(default_models)))
    detector = models / "PP-OCRv6_det_small.onnx"
    recognizer = models / "PP-OCRv6_rec_small.onnx"
    if not detector.is_file() or not recognizer.is_file():
        raise RuntimeError("Modelos RapidOCR não estão instalados")
    engine = RapidOCR(
        params={
            "Global.use_cls": False,
            "Det.model_path": str(detector),
            "Rec.model_path": str(recognizer),
            "EngineConfig.onnxruntime.use_cuda": device == "gpu",
            "EngineConfig.onnxruntime.intra_op_num_threads": 2,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        }
    )
    for line in sys.stdin:
        request = json.loads(line)
        image = base64.b64decode(request["image"], validate=True)
        result = engine(image)
        if not isinstance(result, RapidOCROutput):
            raise RuntimeError("Resposta OCR inesperada")
        if device == "gpu":
            for model in (engine.text_det, engine.text_rec):
                if (
                    model is not None
                    and "CUDAExecutionProvider" not in model.session.session.get_providers()
                ):
                    raise RuntimeError("Sessão OCR não está usando GPU")
        lines = []
        if result.boxes is not None and result.txts is not None and result.scores is not None:
            for points, text, confidence in zip(
                result.boxes, result.txts, result.scores, strict=True
            ):
                xs = [float(p[0]) for p in points]
                ys = [float(p[1]) for p in points]
                lines.append(
                    {
                        "text": text,
                        "bbox": [min(xs), min(ys), max(xs), max(ys)],
                        "confidence": float(confidence),
                    }
                )
        protocol.write(json.dumps({"lines": lines}, ensure_ascii=True) + "\n")


if __name__ == "__main__":
    main()
