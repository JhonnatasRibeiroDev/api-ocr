"""HTTP client and parsers for the ALEPI Diário Oficial portal."""

from __future__ import annotations

import json
import math
import random
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any, Callable, Protocol
from urllib.parse import urlsplit

import httpx

BASE_URL = "https://transparencia.al.pi.leg.br"
GRID_PATH = "/grid_transp_publico_diario/"
DOWNLOAD_PATH = "/blank_abrir_pdf_pastafile/"
DEFAULT_PAGE_SIZE = 140
MAX_PAGE_SIZE = 500
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024
DEFAULT_BLOCK_SECONDS = 900
# Largest finite block the shared state can hold exactly (100 years). Longer or
# non-finite Retry-After values are persistent blocks that need explicit release.
MAX_FINITE_BLOCK_SECONDS = 100 * 365 * 24 * 3600
_CONTACT_RE = re.compile(
    r"\(\+(?:https?://[^\s)]+|mailto:[^\s)]+|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,})\)", re.I
)


@dataclass(frozen=True)
class PortalFile:
    name: str
    portal_hash: str


@dataclass(frozen=True)
class Edition:
    number: str
    publication_date: date
    files: tuple[PortalFile, ...] = ()

    @property
    def year(self) -> int:
        return self.publication_date.year


class PortalError(RuntimeError):
    """Base exception for a portal request or response failure."""


class PortalHTTPError(PortalError):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class PortalRateLimited(PortalHTTPError):
    def __init__(
        self,
        status_code: int,
        retry_after: float | None,
        *,
        requested_retry_after: float | None = None,
        persistent: bool = False,
    ):
        super().__init__(status_code, f"Portal bloqueou a coleta (HTTP {status_code})")
        # Finite value, at most MAX_FINITE_BLOCK_SECONDS. When `persistent` is True it is
        # only a placeholder: the block has no end and needs explicit administrative release.
        self.retry_after = retry_after
        # Duration the portal asked for (may be inf); the in-process block honors it.
        self.requested_retry_after = (
            requested_retry_after if requested_retry_after is not None else retry_after
        )
        self.persistent = persistent


class PortalCircuitOpen(PortalError):
    """Raised while requests to the portal are paused after a block/failures."""


class PortalParseError(PortalError):
    """Raised when portal HTML/AJAX responses no longer match the known format."""


class PortalDownloadError(PortalError):
    """Raised when a download response is not a valid, bounded PDF."""


class PortalRequestCoordinator(Protocol):
    """Shared rate limit and circuit state used across worker processes."""

    def acquire(self) -> None: ...

    def release(self, delay_seconds: float) -> None: ...

    def record_success(self) -> None: ...

    def record_failure(self) -> None: ...

    def open_circuit(self, duration_seconds: float) -> None: ...


def parse_grid_html(html: str) -> list[Edition]:
    """Parse editions and their files in DOM order from one grid HTML fragment."""
    parser = _GridParser()
    parser.feed(html)
    parser.close()
    parser._flush_edition()
    return parser.editions


def extract_grid_body(response_text: str) -> str:
    """Extract Scriptcase's HTML payload from its JSON-in-text/html response."""
    try:
        payload = json.loads(response_text)
    except json.JSONDecodeError as exc:
        # Some Scriptcase responses are the initial HTML document itself.
        if "id_sc_field_seq_" in response_text:
            return response_text
        raise PortalParseError("Resposta AJAX do portal não contém JSON válido") from exc
    for entry in payload.get("setValue", []):
        if entry.get("field") == "sc_grid_body" and isinstance(entry.get("value"), str):
            return entry["value"]
    raise PortalParseError("Resposta AJAX não contém setValue[sc_grid_body]")


def _extract_grid_total(initial_html: str) -> int:
    """Read Scriptcase's real archive count from the initial page toolbar."""
    parser = _GridTotalParser()
    parser.feed(initial_html)
    parser.close()
    if len(parser.values) != 1:
        raise PortalParseError(
            "HTML inicial deve conter exatamente um span.sm_counter_total"
        )
    raw_total = parser.values[0].strip()
    if not re.fullmatch(r"[0-9]+", raw_total):
        raise PortalParseError("HTML inicial contém total de edições inválido")
    return int(raw_total)


class _GridTotalParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.values: list[str] = []
        self._capturing = False
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "span":
            classes = (dict(attrs).get("class") or "").split()
            if "sm_counter_total" in classes:
                if self._capturing:
                    raise PortalParseError("HTML inicial contém contador total aninhado")
                self._capturing = True
                self._parts = []

    def handle_data(self, data: str) -> None:
        if self._capturing:
            self._parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "span" and self._capturing:
            self.values.append("".join(self._parts))
            self._parts = []
            self._capturing = False


class _GridParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.editions: list[Edition] = []
        self._number: str | None = None
        self._date: date | None = None
        self._capture: str | None = None
        self._captured: list[str] = []
        self._anchor_capture = False
        self._anchor_text: list[str] = []
        self._pending_name: str | None = None
        self._files: list[PortalFile] = []
        self._current: int | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attrs_map = dict(attrs)
        if tag == "span":
            field_id = attrs_map.get("id", "") or ""
            if field_id.startswith("id_sc_field_seq_"):
                self._flush_edition()
                self._capture = "number"
                self._captured = []
            elif field_id.startswith("id_sc_field_ar_referencia_"):
                self._capture = "date"
                self._captured = []
        if tag == "a":
            action = attrs_map.get("onclick", "") or attrs_map.get("href", "") or ""
            if "nm_mostra_doc(" in action:
                self._anchor_capture = True
                self._anchor_text = []
            elif "nm_gp_submit5(" in action:
                match = re.search(r"grid_transp_arquivos@SC_par@([0-9a-fA-F]{32})", action)
                if match:
                    if self._number is None or self._date is None:
                        raise PortalParseError("Arquivo encontrado antes da edição correspondente")
                    name = self._pending_name or ""
                    self._files.append(
                        PortalFile(name=name.strip(), portal_hash=match.group(1).lower())
                    )
                    self._pending_name = None

    def handle_data(self, data: str) -> None:
        if self._capture:
            self._captured.append(data)
        if self._anchor_capture:
            self._anchor_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "span" and self._capture:
            value = "".join(self._captured).strip()
            capture, self._capture = self._capture, None
            if capture == "number":
                self._number = value
            else:
                try:
                    self._date = datetime.strptime(value, "%d/%m/%Y").date()
                except ValueError as exc:
                    raise PortalParseError(
                        "Resposta do portal contém data de edição inválida"
                    ) from exc
                if not self._number:
                    raise PortalParseError("Data de edição sem número mestre")
                self._current = len(self.editions)
        elif tag == "a" and self._anchor_capture:
            self._pending_name = "".join(self._anchor_text).strip()
            self._anchor_capture = False

    def _finish_edition(self) -> None:
        assert self._date is not None and self._number is not None
        self.editions.append(Edition(self._number, self._date, tuple(self._files)))
        self._current = len(self.editions) - 1
        self._number = None
        self._date = None
        self._files = []

    def _flush_edition(self) -> None:
        if self._number is not None and self._date is not None:
            self._finish_edition()


def _retry_after(value: str | None, now: datetime | None = None) -> float | None:
    """Parse a Retry-After header into seconds.

    Returns None when the header is absent, malformed, NaN, negative or an HTTP-date
    already in the past; callers then apply DEFAULT_BLOCK_SECONDS. Excessive values
    (including +inf) are returned as-is so the in-process block keeps the requested
    interval. The shared circuit receives them as-is; the coordinator decides
    whether they are representable or persistent.
    """
    if not value:
        return None
    raw = value.strip()
    try:
        seconds = float(raw)
    except ValueError:
        try:
            parsed = parsedate_to_datetime(raw)
            current = now or datetime.now(timezone.utc)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            delta = (parsed - current).total_seconds()
        except (TypeError, ValueError, OverflowError, IndexError):
            return None
        return delta if math.isfinite(delta) and delta > 0 else None
    if math.isnan(seconds) or seconds < 0:
        return None
    return seconds


def is_representable_block(seconds: float) -> bool:
    """True when a block duration is finite and fits the shared state exactly."""
    return math.isfinite(seconds) and seconds <= MAX_FINITE_BLOCK_SECONDS


def _bounded_seconds(seconds: float) -> float:
    """Finite value for the exception: the duration itself, or the ceiling when persistent."""
    return seconds if is_representable_block(seconds) else float(MAX_FINITE_BLOCK_SECONDS)


class PortalClient:
    """Synchronous, single-session client. Keep one instance per collection run."""

    def __init__(
        self,
        *,
        user_agent: str = "ArgosBot/0.1",
        timeout: httpx.Timeout | float = httpx.Timeout(connect=10, read=45, write=45, pool=10),
        base_url: str = BASE_URL,
        client: httpx.Client | None = None,
        min_delay: float = 2.0,
        jitter: Callable[[], float] = random.random,
        sleeper: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        max_attempts: int = 5,
        request_coordinator: PortalRequestCoordinator | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        host = urlsplit(self.base_url).hostname
        client_host = client.base_url.host if client is not None else None
        real_use = client is None or "transparencia.al.pi.leg.br" in {host, client_host}
        if real_use and not _CONTACT_RE.search(user_agent):
            raise ValueError(
                "User-Agent para uso real deve conter contato explícito entre '(+...)'"
            )
        if client is None:
            self._http = httpx.Client(
                base_url=self.base_url,
                timeout=timeout,
                headers={
                    "User-Agent": user_agent,
                    "Accept": "text/html,application/pdf",
                    "Accept-Encoding": "gzip",
                    "Accept-Language": "pt-BR,pt;q=0.9",
                },
                follow_redirects=True,
            )
        else:
            self._http = client
            self._http.headers["User-Agent"] = user_agent
            self._http.headers.setdefault("Accept", "text/html,application/pdf")
            self._http.headers.setdefault("Accept-Encoding", "gzip")
            self._http.headers.setdefault("Accept-Language", "pt-BR,pt;q=0.9")
        self._owns_client = client is None
        self._delay = max(2.0, min_delay)
        self._jitter = jitter
        self._sleep = sleeper
        self._clock = clock
        self._max_attempts = max(1, max_attempts)
        self._request_coordinator = request_coordinator
        self._coordinator_slot_held = False
        self._last_request: float | None = None
        self._blocked_until = 0.0
        self._consecutive_failures = 0
        self._closed = False
        self.script_case_init: str | None = None
        self.total_editions: int | None = None

    def __enter__(self) -> PortalClient:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        if not self._closed and self._owns_client:
            self._http.close()
        self._closed = True

    @property
    def cookies(self) -> httpx.Cookies:
        return self._http.cookies

    def open_session(self) -> list[Edition]:
        # Do not leave an old count attached if this session refresh fails.
        self.script_case_init = None
        self.total_editions = None
        response = self._request("GET", GRID_PATH)
        match = re.search(r'name=["\']script_case_init["\']\s+value=["\'](\d+)', response.text)
        if not match:
            raise PortalParseError("HTML inicial não contém script_case_init")
        if "PHPSESSID" not in self._http.cookies:
            raise PortalParseError("Portal não emitiu cookie PHPSESSID")
        editions = parse_grid_html(response.text)
        total = _extract_grid_total(response.text)
        if len(editions) > total:
            raise PortalParseError(
                "HTML inicial contém mais edições que o total declarado no contador"
            )
        self.script_case_init = match.group(1)
        self.total_editions = total
        return editions

    def list_block(self, start: int = 1, *, page_size: int = DEFAULT_PAGE_SIZE) -> list[Edition]:
        if start < 1:
            raise ValueError("start deve ser >= 1")
        if not 1 <= page_size <= MAX_PAGE_SIZE:
            raise ValueError(f"page_size deve estar entre 1 e {MAX_PAGE_SIZE}")
        if not self.script_case_init:
            raise PortalError("Abra uma sessão antes de listar edições")
        if page_size != DEFAULT_PAGE_SIZE:
            self._ajax("muda_qt_linhas", str(page_size))
        if start == 1 and page_size == DEFAULT_PAGE_SIZE:
            return self.open_session()
        response = self._ajax("rec", str(start))
        return parse_grid_html(extract_grid_body(response.text))

    def list_all(
        self, *, page_size: int = MAX_PAGE_SIZE, total: int | None = None
    ) -> list[Edition]:
        """Fetch the page-count total captured from the current initial session page."""
        if not 1 <= page_size <= MAX_PAGE_SIZE:
            raise ValueError(f"page_size deve estar entre 1 e {MAX_PAGE_SIZE}")
        if not self.script_case_init:
            self.open_session()
        session_total = self.total_editions
        if session_total is None:
            raise PortalParseError("Sessão do portal não tem total de edições validado")
        if total is not None:
            if isinstance(total, bool) or not isinstance(total, int) or total < 0:
                raise ValueError("total deve ser um inteiro não negativo")
            if total != session_total:
                raise PortalParseError(
                    "Total informado diverge do contador da sessão; paginação abortada"
                )
        if session_total == 0:
            return []
        first = self._ajax("muda_qt_linhas", str(page_size))
        html = extract_grid_body(first.text)
        editions = parse_grid_html(html)
        if len(editions) > page_size or len(editions) > session_total:
            raise PortalParseError("Bloco da listagem excede a quantidade declarada")
        for start in range(page_size + 1, session_total + 1, page_size):
            block = parse_grid_html(extract_grid_body(self._ajax("rec", str(start)).text))
            if len(block) > page_size:
                raise PortalParseError("Bloco da listagem excede o tamanho solicitado")
            editions.extend(block)
            if len(editions) > session_total:
                raise PortalParseError("Listagem contém mais edições que o contador da sessão")
        if len(editions) != session_total:
            raise PortalParseError(
                "Quantidade paginada diverge do contador da sessão; listagem incompleta"
            )
        return editions

    def download(
        self,
        portal_hash: str,
        *,
        max_bytes: int = MAX_DOWNLOAD_BYTES,
        _renewed: bool = False,
    ) -> bytes:
        if not self.script_case_init:
            raise PortalError("Abra uma sessão antes de baixar arquivos")
        if not re.fullmatch(r"[0-9a-fA-F]{32}", portal_hash):
            raise ValueError("portal_hash deve conter 32 dígitos hexadecimais")
        if max_bytes < 1:
            raise ValueError("max_bytes deve ser positivo")
        params = f"@SC_par@{self.script_case_init}@SC_par@grid_transp_arquivos@SC_par@{portal_hash.lower()}"
        headers, content = self._stream_download(params, max_bytes)
        content_type = headers.get("content-type", "").split(";", 1)[0].lower()
        if content_type != "application/pdf" or not content.startswith(b"%PDF-"):
            if (
                "dados inválidos" in content.decode("utf-8", errors="replace").lower()
                and not _renewed
            ):
                listed = self.open_session()
                if any(
                    file.portal_hash == portal_hash.lower()
                    for issue in listed
                    for file in issue.files
                ):
                    return self.download(portal_hash, max_bytes=max_bytes, _renewed=True)
                raise PortalDownloadError(
                    "Sessão renovada, mas o hash não aparece na listagem inicial; download abortado"
                )
            raise PortalDownloadError("Resposta de download não é PDF válido")
        return content

    def _ajax(self, option: str, parameter: str) -> httpx.Response:
        response = self._request(
            "POST",
            f"{GRID_PATH}index.php",
            data={
                "nmgp_opcao": "ajax_navigate",
                "script_case_init": self.script_case_init,
                "opc": option,
                "parm": parameter,
            },
            headers={"X-Requested-With": "XMLHttpRequest"},
        )
        # Validate payload now to report portal format changes at the request boundary.
        extract_grid_body(response.text)
        return response

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        for attempt in range(self._max_attempts):
            self._wait_for_slot()
            try:
                response = self._http.request(method, path, **kwargs)
            except httpx.TimeoutException:
                self._record_shared_failure()
                self._finish_request_slot()
                self._failed(attempt)
                if attempt + 1 == self._max_attempts:
                    raise PortalError("Timeout ao consultar o portal") from None
                continue
            except httpx.RequestError as exc:
                self._record_shared_failure()
                self._finish_request_slot()
                self._failed(attempt)
                if attempt + 1 == self._max_attempts:
                    raise PortalError(
                        f"Falha de rede ao consultar o portal: {type(exc).__name__}"
                    ) from None
                continue
            if response.status_code in (403, 429):
                error = self._block_by_portal(response)
                self._finish_request_slot()
                raise error
            if response.status_code >= 500:
                self._record_shared_failure()
                self._finish_request_slot()
                self._failed(attempt)
                if attempt + 1 < self._max_attempts:
                    continue
                raise PortalHTTPError(
                    response.status_code, f"Erro temporário do portal (HTTP {response.status_code})"
                )
            if response.is_error:
                self._finish_request_slot()
                raise PortalHTTPError(
                    response.status_code, f"Erro HTTP do portal (HTTP {response.status_code})"
                )
            self._consecutive_failures = 0
            self._record_shared_success()
            self._finish_request_slot()
            return response
        raise PortalError("Tentativas de consulta ao portal esgotadas")

    def _stream_download(self, params: str, max_bytes: int) -> tuple[httpx.Headers, bytes]:
        """Stream a PDF and stop as soon as the configured byte ceiling is crossed."""
        for attempt in range(self._max_attempts):
            self._wait_for_slot()
            try:
                with self._http.stream(
                    "POST", DOWNLOAD_PATH, data={"nmgp_parms": params}
                ) as response:
                    if response.status_code in (403, 429):
                        raise self._block_by_portal(response)
                    if response.status_code >= 500:
                        self._record_shared_failure()
                        self._finish_request_slot()
                        self._failed(attempt)
                        if attempt + 1 < self._max_attempts:
                            continue
                        raise PortalHTTPError(
                            response.status_code,
                            f"Erro temporário do portal (HTTP {response.status_code})",
                        )
                    if response.is_error:
                        raise PortalHTTPError(
                            response.status_code,
                            f"Erro HTTP do portal (HTTP {response.status_code})",
                        )

                    content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
                    if content_type != "application/pdf":
                        prefix = next(response.iter_bytes(chunk_size=200), b"")[:200]
                        self._consecutive_failures = 0
                        self._record_shared_success()
                        return response.headers, prefix

                    length = response.headers.get("content-length")
                    if length:
                        try:
                            if int(length) > max_bytes:
                                raise PortalDownloadError(
                                    f"PDF excede limite configurado de {max_bytes} bytes"
                                )
                        except ValueError:
                            pass

                    content = bytearray()
                    for chunk in response.iter_bytes(chunk_size=min(64 * 1024, max_bytes + 1)):
                        if len(content) + len(chunk) > max_bytes:
                            raise PortalDownloadError(
                                f"PDF excede limite configurado de {max_bytes} bytes"
                            )
                        content.extend(chunk)
                    self._consecutive_failures = 0
                    self._record_shared_success()
                    return response.headers, bytes(content)
            except (PortalRateLimited, PortalHTTPError, PortalDownloadError):
                raise
            except httpx.TimeoutException:
                self._record_shared_failure()
                self._finish_request_slot()
                self._failed(attempt)
                if attempt + 1 == self._max_attempts:
                    raise PortalError("Timeout ao baixar do portal") from None
            except httpx.RequestError as exc:
                self._record_shared_failure()
                self._finish_request_slot()
                self._failed(attempt)
                if attempt + 1 == self._max_attempts:
                    raise PortalError(
                        f"Falha de rede ao baixar do portal: {type(exc).__name__}"
                    ) from None
            finally:
                # The interval is measured from completion, including streamed body reads.
                self._last_request = self._clock()
                self._release_shared_slot()
        raise PortalError("Tentativas de download do portal esgotadas")

    def _wait_for_slot(self) -> None:
        if self._request_coordinator is not None:
            self._request_coordinator.acquire()
            self._coordinator_slot_held = True
            return
        now = self._clock()
        if now < self._blocked_until:
            raise PortalCircuitOpen(
                f"Circuito do portal aberto por mais {self._blocked_until - now:.1f}s"
            )
        target = self._delay * (1.0 + 0.3 * max(0.0, min(1.0, self._jitter())))
        while self._last_request is not None:
            remaining = target - (self._clock() - self._last_request)
            if remaining <= 0:
                break
            # A small cushion avoids retrying forever with clocks that round the
            # requested sleep down by a few floating-point ulps.
            self._sleep(remaining + 0.001)

    def _finish_request_slot(self) -> None:
        self._last_request = self._clock()
        self._release_shared_slot()

    def _release_shared_slot(self) -> None:
        if self._request_coordinator is not None and self._coordinator_slot_held:
            target = self._delay * (1.0 + 0.3 * max(0.0, min(1.0, self._jitter())))
            self._coordinator_slot_held = False
            self._request_coordinator.release(target)

    def _record_shared_success(self) -> None:
        if self._request_coordinator is not None:
            self._request_coordinator.record_success()

    def _record_shared_failure(self) -> None:
        if self._request_coordinator is not None:
            self._request_coordinator.record_failure()

    def _block_by_portal(self, response: httpx.Response) -> PortalRateLimited:
        """Open the local and shared circuit for a 403/429 and build the error to raise.

        Missing, malformed, negative or NaN Retry-After uses DEFAULT_BLOCK_SECONDS.
        Excessive values keep the requested block in memory (never retried earlier);
        the shared circuit receives the requested duration and marks non-representable
        ones as persistent; the exception carries a finite placeholder plus `persistent`.
        """
        requested = _retry_after(response.headers.get("Retry-After"))
        cooldown = requested if requested is not None else DEFAULT_BLOCK_SECONDS
        self._blocked_until = self._clock() + cooldown
        self._consecutive_failures += 1
        # The shared circuit receives the full requested duration; the coordinator
        # turns non-representable durations into a persistent block.
        self._open_shared_circuit(cooldown)
        return PortalRateLimited(
            response.status_code,
            _bounded_seconds(cooldown),
            requested_retry_after=cooldown,
            persistent=not is_representable_block(cooldown),
        )

    def _open_shared_circuit(self, duration_seconds: float) -> None:
        if self._request_coordinator is not None:
            self._request_coordinator.open_circuit(duration_seconds)

    def _failed(self, attempt: int) -> None:
        self._consecutive_failures += 1
        if self._consecutive_failures >= 5:
            self._blocked_until = self._clock() + 900
        if attempt + 1 < self._max_attempts:
            base = min(30 * (2**attempt), 30 * 60)
            self._sleep(base * (1.0 + 0.3 * max(0.0, min(1.0, self._jitter()))))
