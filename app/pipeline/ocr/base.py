"""Contrato dos motores de OCR. Coordenadas são pixels relativos à imagem fornecida."""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.domain.results import BBox, EngineRef


@dataclass(frozen=True)
class OCRLine:
    text: str
    bbox: BBox
    confidence: float | None


class OCREngine(ABC):
    def validate_language(self, language: str) -> None:
        """Valida o idioma antes de rasterizar a página."""
        return None

    @abstractmethod
    def recognize(
        self, image: bytes, language: str, timeout: float, *, sensitive: bool = False
    ) -> list[OCRLine]:
        """Reconhece uma imagem PNG sem armazenar seu conteúdo no disco."""

    @abstractmethod
    def info(self) -> EngineRef:
        """Identificação e versão do motor."""
