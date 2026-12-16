from typing import Literal

from pydantic import BaseModel, Field


class EngineStatus(BaseModel):
    name: Literal["paddle", "rapidocr", "tesseract"]
    available: bool = Field(description="Motor e modelos instalados; inferência não foi testada.")
    version: str | None


class WorkerEngineStatus(BaseModel):
    worker: str
    device: Literal["cpu", "gpu"]
    engines: list[EngineStatus]


class EnginesOut(BaseModel):
    workers: list[WorkerEngineStatus] = Field(
        description="Workers que responderam. Vazio significa disponibilidade desconhecida."
    )
