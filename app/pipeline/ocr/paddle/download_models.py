"""Baixa modelos oficiais fixados para inclusão na imagem do worker."""

import hashlib
import io
import tarfile
import urllib.request
from pathlib import Path

BASE = "https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0"
MODELS = {
    "PP-OCRv5_mobile_det_infer": "50446e5d01ac2a73d5319c89513281f6578414c888c602f9af13f93feefffc58",
    "latin_PP-OCRv5_mobile_rec_infer": (
        "b23105a6a1ea38e32a97c5a0ddc7e8a9bbf541d8e47421e2c99e9ccabe29509c"
    ),
}


def main() -> None:
    destination = Path("/opt/ocr-models/paddle")
    destination.mkdir(parents=True, exist_ok=True)
    for name, expected in MODELS.items():
        with urllib.request.urlopen(f"{BASE}/{name}.tar", timeout=120) as response:  # noqa: S310
            archive = response.read()
        if hashlib.sha256(archive).hexdigest() != expected:
            raise ValueError(f"Checksum inválido do modelo {name}")
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(destination, filter="data")


if __name__ == "__main__":
    main()
