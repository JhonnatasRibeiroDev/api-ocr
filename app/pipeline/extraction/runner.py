"""Executa o extrator isolado e entrega uma página de cada vez, sobrevivendo às quedas dele.

O subprocesso (`native_extractor.py`) pode estourar tempo, memória ou até morrer por sinal, porque
o PDFium é código nativo lendo arquivo de terceiros. Aqui a falha de uma página vira um
`PageFailure` e a extração recomeça na página seguinte: um arquivo ruim nunca derruba o job nem o
worker, e as páginas boas continuam saindo.
"""

import json
import os
import select
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable, Generator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import Settings
from app.core.logging import get_logger
from app.domain.results import EngineRef

logger = get_logger(__name__)

EXTRACTOR_SCRIPT = Path(__file__).with_name("native_extractor.py")
_CHILD_ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"}
# Uma linha de saída (uma página) acima disto é tratada como saída descontrolada.
MAX_LINE_BYTES = 32 * 1024 * 1024
_POLL_SECONDS = 1.0

FAILURE_MESSAGES = {
    "extraction_timeout": "A extração desta página excedeu o tempo limite.",
    "extraction_crashed": "O extrator terminou de forma inesperada nesta página.",
    "output_too_large": "A página produziu texto demais para ser processada.",
    "extraction_protocol_error": "O extrator devolveu uma resposta inválida para esta página.",
    "page_failed": "Não foi possível extrair esta página.",
    "page_out_of_range": "A página não existe no arquivo.",
}
_FATAL_MESSAGES = {
    "invalid_file": "O arquivo está corrompido ou não é válido.",
    "encrypted_pdf": "PDF protegido por senha não pode ser processado.",
    "extraction_failed": "Não foi possível abrir o arquivo para extração.",
}


@dataclass(frozen=True)
class Opened:
    kind: str
    pages: int
    engine: EngineRef


@dataclass(frozen=True)
class RawPage:
    number: int
    data: dict[str, Any]


@dataclass(frozen=True)
class PageFailure:
    number: int
    code: str
    message: str


class ExtractionFatal(Exception):
    """O arquivo não pôde ser aberto: não há página a salvar."""

    def __init__(self, code: str) -> None:
        super().__init__(_FATAL_MESSAGES.get(code, _FATAL_MESSAGES["extraction_failed"]))
        self.code = code


class PipelineTimeout(Exception):
    """O prazo total do job acabou."""


class _Stopped(Exception):
    pass


class _OutputTooLarge(Exception):
    pass


class _LineReader:
    """Lê linhas de um pipe com prazo, sem bloquear para sempre e sem crescer sem limite."""

    def __init__(self, fd: int) -> None:
        self._fd = fd
        self._buffer = bytearray()

    def read_line(self, timeout: float, on_idle: Callable[[], None]) -> bytes | None:
        """Uma linha, ou None se o processo fechou a saída. `TimeoutError` se o prazo estourou."""
        deadline = time.monotonic() + timeout
        while True:
            newline = self._buffer.find(b"\n")
            if newline >= 0:
                line = bytes(self._buffer[:newline])
                del self._buffer[: newline + 1]
                return line
            if len(self._buffer) > MAX_LINE_BYTES:
                raise _OutputTooLarge
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            ready, _, _ = select.select([self._fd], [], [], min(remaining, _POLL_SECONDS))
            if ready:
                chunk = os.read(self._fd, 1024 * 1024)
                if not chunk:
                    return None
                self._buffer += chunk
            else:
                on_idle()


def _spawn(
    script: Path, kind: str, path: Path, pages: Sequence[int], settings: Settings
) -> subprocess.Popen[bytes]:
    # O CPU limit cobre o conjunto de páginas deste processo; o prazo por página é imposto aqui.
    cpu_seconds = min(
        settings.pipeline_timeout_seconds,
        settings.extractor_page_timeout_seconds * len(pages) + 30,
    )
    command = [
        # O filho roda com cwd="/": um caminho relativo apontaria para outro lugar.
        sys.executable, "-I", "-B", str(script), kind, str(path.resolve()),
        str(settings.extractor_memory_limit_mb), str(cpu_seconds),
        str(settings.extractor_max_page_chars), ",".join(str(p) for p in pages),
    ]  # fmt: skip
    return subprocess.Popen(  # noqa: S603  # comando e argumentos são nossos, sem shell
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        env=_CHILD_ENV,
        cwd="/",
        close_fds=True,
    )


def _terminate(process: subprocess.Popen[bytes]) -> int | None:
    if process.poll() is None:
        process.kill()
    try:
        return process.wait(timeout=10)
    except subprocess.TimeoutExpired:  # nem o SIGKILL resolveu: segue sem travar o job
        return None
    finally:
        if process.stdout is not None:
            process.stdout.close()


def extract(
    path: Path,
    kind: str,
    pages: Sequence[int],
    settings: Settings,
    *,
    deadline: float,
    should_stop: Callable[[], bool] = lambda: False,
    script: Path = EXTRACTOR_SCRIPT,
) -> Generator[Opened | RawPage | PageFailure, None, None]:
    """Gera `Opened` uma vez, depois uma `RawPage` ou `PageFailure` por página pedida, em ordem.

    Termina cedo, sem erro, se `should_stop()` ficar verdadeiro (ex.: job cancelado).
    `deadline` é um instante de `time.monotonic()`.
    """
    remaining = deque(pages)
    announced = False
    page_timeout = float(settings.extractor_page_timeout_seconds)

    def on_idle() -> None:
        if time.monotonic() > deadline:
            raise PipelineTimeout
        if should_stop():
            raise _Stopped

    while remaining:
        process = _spawn(script, kind, path, list(remaining), settings)
        assert process.stdout is not None  # noqa: S101  (PIPE foi pedido acima)
        reader = _LineReader(process.stdout.fileno())
        opened_in_this_run = False
        failure_code: str | None = None
        finished = False
        try:
            while not finished:
                on_idle()
                timeout = page_timeout if opened_in_this_run else page_timeout * 2
                try:
                    line = reader.read_line(timeout, on_idle)
                except TimeoutError:
                    failure_code = "extraction_timeout"
                    break
                except _OutputTooLarge:
                    failure_code = "output_too_large"
                    break
                if line is None:
                    failure_code = "extraction_crashed"
                    break
                try:
                    event = json.loads(line)
                    name = event["event"]
                except (ValueError, KeyError, TypeError):
                    failure_code = "extraction_protocol_error"
                    break

                if name == "opened":
                    try:
                        announcement = Opened(
                            str(event["kind"]), int(event["pages"]), EngineRef(**event["engine"])
                        )
                    except (ValueError, KeyError, TypeError):  # ValidationError é ValueError
                        failure_code = "extraction_protocol_error"
                        break
                    opened_in_this_run = True
                    if not announced:
                        announced = True
                        yield announcement
                elif name == "fatal":
                    raise ExtractionFatal(str(event.get("code", "extraction_failed")))
                elif name in ("page", "page_error") and remaining:
                    number = remaining.popleft()
                    if event.get("page") != number:
                        failure_code = "extraction_protocol_error"
                        remaining.appendleft(number)
                        break
                    if name == "page":
                        yield RawPage(number, event)
                    else:
                        code = str(event.get("code", "page_failed"))
                        message = FAILURE_MESSAGES.get(code, FAILURE_MESSAGES["page_failed"])
                        yield PageFailure(number, code, message)
                    # Tudo entregue: não esperamos pelo "done" (nem confiamos no que vier depois).
                    finished = not remaining
                elif name == "done":
                    finished = True
                    if remaining:  # prometeu terminar mas faltaram páginas
                        failure_code = "extraction_protocol_error"
                else:
                    failure_code = "extraction_protocol_error"
                    break
        except _Stopped:
            return
        finally:
            returncode = _terminate(process)

        if failure_code is None or not remaining:
            return
        if not opened_in_this_run:
            # Nem abrir o arquivo funcionou: não há página a culpar, o job inteiro não prossegue.
            logger.warning("extractor_failed_to_open", reason=failure_code, returncode=returncode)
            raise ExtractionFatal("extraction_failed")
        culprit = remaining.popleft()
        logger.warning(
            "extractor_page_failed", page=culprit, reason=failure_code, returncode=returncode
        )
        yield PageFailure(culprit, failure_code, FAILURE_MESSAGES[failure_code])
