"""Baixa modelos oficiais fixados para inclusão na imagem do worker."""

import hashlib
import tarfile
import tempfile
import urllib.request
from pathlib import Path

BASE = "https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0"
MODELS = {
    "PaddleOCR-VL-1.8_infer": "4e62469079a494feef6912fd482c0d1e",
    "PP-DocLayoutV4_infer": "d5587eaaecce5085f76f60494c1eadc8",
}


def main() -> None:
    destination = Path("/opt/ocr-models/paddle-vl")
    destination.mkdir(parents=True, exist_ok=True)
    for name, expected_md5 in MODELS.items():
        digest = hashlib.md5(usedforsecurity=False)
        with tempfile.NamedTemporaryFile() as archive:
            with urllib.request.urlopen(f"{BASE}/{name}.tar", timeout=120) as response:  # noqa: S310
                while chunk := response.read(8 * 1024 * 1024):
                    digest.update(chunk)
                    archive.write(chunk)
            archive.flush()
            if digest.hexdigest() != expected_md5:
                raise ValueError(f"Checksum inválido do modelo {name}")
            with tarfile.open(archive.name) as tar:
                tar.extractall(destination, filter="data")


if __name__ == "__main__":
    main()
