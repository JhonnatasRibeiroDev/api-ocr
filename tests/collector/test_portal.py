import json
from datetime import date
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest

from app.modules.collector.portal import (
    DEFAULT_BLOCK_SECONDS,
    MAX_FINITE_BLOCK_SECONDS,
    Edition,
    PortalCircuitOpen,
    PortalClient,
    PortalDownloadError,
    PortalError,
    PortalFile,
    PortalParseError,
    PortalRateLimited,
    _retry_after,
    extract_grid_body,
    parse_grid_html,
)

FIXTURE = Path(__file__).parent / "fixtures" / "grid.html"
RAW_GRID_HTML = FIXTURE.read_text(encoding="utf-8")
GRID_HTML = RAW_GRID_HTML + "<span class='sm_counter_total'>3</span>"
PDF = b"%PDF-1.4\nvalid mock pdf"


def initial_html(total: int, body: str = RAW_GRID_HTML) -> str:
    return f"{body}<span class='sm_counter_total'>{total}</span>"


def response(request: httpx.Request, body: bytes | str, *, status=200, headers=None):
    return httpx.Response(status, content=body, headers=headers, request=request)


def make_client(handler, *, sleeper=None, clock=None, **kwargs):
    virtual_time = [0.0]
    if sleeper is None:

        def advance(delay):
            virtual_time[0] += delay

        sleeper = advance
    if clock is None:

        def get_time():
            return virtual_time[0]

        clock = get_time
    transport = httpx.MockTransport(handler)
    http = httpx.Client(base_url="https://portal.test", transport=transport)
    return PortalClient(
        base_url="https://portal.test",
        client=http,
        min_delay=0,
        sleeper=sleeper,
        clock=clock,
        **kwargs,
    )


class CountingStream(httpx.SyncByteStream):
    def __init__(self, chunks):
        self.chunks = iter(chunks)
        self.yielded = 0
        self.closed = False

    def __iter__(self):
        for chunk in self.chunks:
            self.yielded += 1
            yield chunk

    def close(self):
        self.closed = True


def test_parser_tracks_files_by_dom_order_and_keeps_no_file_editions():
    editions = parse_grid_html(GRID_HTML)
    assert editions == [
        Edition(
            "229",
            date(2026, 12, 2),
            (PortalFile("D.O.229 - 02-12-2026.pdf", "356c802635a27feea964296e2ba855f8"),),
        ),
        Edition("228", date(2026, 12, 1)),
        Edition(
            "227",
            date(2026, 11, 30),
            (
                PortalFile("Edição extra - parte 1.pdf", "a" * 32),
                PortalFile("Edição extra - parte 2.pdf", "b" * 32),
            ),
        ),
    ]
    # Hashes may be in either order in real markup; a hash is paired with the
    # latest filename and remains attached to the current master row.
    assert editions[0].files[0].name == "D.O.229 - 02-12-2026.pdf"
    assert editions[0].files[0].portal_hash == "356c802635a27feea964296e2ba855f8"
    assert [file.name for file in editions[2].files] == [
        "Edição extra - parte 1.pdf",
        "Edição extra - parte 2.pdf",
    ]
    assert len(editions[2].files) == 2


def test_parser_reads_actual_scriptcase_href_actions():
    portal_hash = "c" * 32
    html = f"""
    <span id="id_sc_field_seq_1">236</span>
    <span id="id_sc_field_ar_referencia_1">14/12/2026</span>
    <a href="javascript:nm_mostra_doc('@SC_par@118@SC_par@grid_transp_arquivos@SC_par@{portal_hash}', '/grid_transp_arquivos/grid_transp_arquivos_doc.php')">D.O.236.pdf</a>
    <a href="javascript:nm_gp_submit5('/blank_abrir_pdf_pastafile/', '/grid_transp_publico_diario/', '@SC_par@118@SC_par@grid_transp_arquivos@SC_par@{portal_hash}', '_blank', '', '440', '630')"><img></a>
    """

    assert parse_grid_html(html) == [
        Edition("236", date(2026, 12, 14), (PortalFile("D.O.236.pdf", portal_hash),))
    ]


def test_ajax_body_extracts_scriptcase_html_and_rejects_unknown_shape():
    body = extract_grid_body(
        json.dumps({"setValue": [{"field": "sc_grid_body", "value": GRID_HTML}]})
    )
    assert len(parse_grid_html(body)) == 3
    with pytest.raises(PortalParseError):
        extract_grid_body('{"setValue": []}')


def test_open_session_keeps_cookie_and_init_for_download():
    calls = []

    def handler(request):
        calls.append(request)
        if request.method == "GET":
            return response(
                request,
                GRID_HTML,
                headers={"Set-Cookie": "PHPSESSID=session-1; Path=/", "Content-Type": "text/html"},
            )
        assert request.headers["cookie"].find("session-1") >= 0
        assert (
            "@SC_par@118@SC_par@grid_transp_arquivos@SC_par@"
            in parse_qs(request.content.decode())["nmgp_parms"][0]
        )
        return response(request, PDF, headers={"Content-Type": "application/pdf"})

    with make_client(handler) as portal:
        editions = portal.open_session()
        assert len(editions) == 3
        assert portal.total_editions == 3
        assert portal.download(editions[0].files[0].portal_hash) == PDF
    assert len(calls) == 2


def test_list_all_uses_bounded_blocks_and_no_further_than_discovered_total():
    calls = []

    def handler(request):
        calls.append(request)
        if request.url.path.endswith("/"):
            return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        if request.method == "POST":
            data = request.content.decode()
            if "muda_qt_linhas" in data:
                return response(
                    request,
                    json.dumps({"setValue": [{"field": "sc_grid_body", "value": GRID_HTML}]}),
                )
            raise AssertionError("fixture has three entries and must not require another block")
        raise AssertionError(request)

    with make_client(handler) as portal:
        editions = portal.list_all(page_size=3, total=3)
    assert len(editions) == 3
    assert len(calls) == 2
    assert "parm=3" in calls[1].content.decode()


def test_list_all_refuses_to_infer_end_when_total_is_missing():
    def handler(request):
        if request.method == "GET":
            return response(request, RAW_GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        raise AssertionError("missing total must fail before the AJAX listing request")

    with make_client(handler) as portal:
        with pytest.raises(PortalParseError, match="span.sm_counter_total"):
            portal.list_all(page_size=5)
        assert portal.total_editions is None


def test_list_all_uses_total_from_initial_html_not_ajax_grid_fragment():
    calls = []
    initial = initial_html(6)
    ajax_html = RAW_GRID_HTML + "<div id='sc_grid_toobar_bot'>[1 a 3 de 999]</div>"

    def handler(request):
        calls.append(request)
        if request.method == "GET":
            return response(request, initial, headers={"Set-Cookie": "PHPSESSID=s"})
        return response(
            request,
            json.dumps({"setValue": [{"field": "sc_grid_body", "value": ajax_html}]}),
        )

    with make_client(handler) as portal:
        editions = portal.list_all(page_size=3)
    assert len(editions) == 6
    assert ["parm=3" in request.content.decode() for request in calls[1:]] == [True, False]
    assert "parm=4" in calls[2].content.decode()


@pytest.mark.parametrize("total", [0, 1, 3_395, 8_742])
def test_open_session_parses_dynamic_archive_total(total):
    html = initial_html(total, body="<html><body><input name='script_case_init' value='118'></body></html>")

    def handler(request):
        return response(request, html, headers={"Set-Cookie": "PHPSESSID=s"})

    with make_client(handler) as portal:
        editions = portal.open_session()
        assert editions == []
        assert portal.total_editions == total


@pytest.mark.parametrize(
    ("counter_markup", "message"),
    [
        ("", "span.sm_counter_total"),
        ("<span class='sm_counter_total'>3 395</span>", "total de edições inválido"),
        ("<span class='sm_counter_total'>-1</span>", "total de edições inválido"),
        (
            "<span class='sm_counter_total'>3</span><span class='sm_counter_total'>3</span>",
            "exatamente um span.sm_counter_total",
        ),
    ],
)
def test_open_session_rejects_missing_ambiguous_or_malformed_total(counter_markup, message):
    html = f"<input name='script_case_init' value='118'>{counter_markup}"

    def handler(request):
        return response(request, html, headers={"Set-Cookie": "PHPSESSID=s"})

    with make_client(handler) as portal:
        with pytest.raises(PortalParseError, match=message):
            portal.open_session()
        assert portal.total_editions is None


def test_open_session_replaces_counter_when_session_is_reopened():
    totals = iter([3_395, 3_396])

    def handler(request):
        total = next(totals)
        html = initial_html(
            total,
            body="<html><body><input name='script_case_init' value='118'></body></html>",
        )
        return response(request, html, headers={"Set-Cookie": f"PHPSESSID={total}"})

    with make_client(handler) as portal:
        portal.open_session()
        assert portal.total_editions == 3_395
        portal.open_session()
        assert portal.total_editions == 3_396


def test_open_session_rejects_total_smaller_than_rows_on_initial_page():
    html = initial_html(2)

    def handler(request):
        return response(request, html, headers={"Set-Cookie": "PHPSESSID=s"})

    with make_client(handler) as portal:
        with pytest.raises(PortalParseError, match="mais edições que o total"):
            portal.open_session()
        assert portal.total_editions is None
        assert portal.script_case_init is None


def test_list_all_refuses_manual_total_that_disagrees_with_session_counter():
    def handler(request):
        return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})

    with make_client(handler) as portal:
        portal.open_session()
        with pytest.raises(PortalParseError, match="diverge do contador da sessão"):
            portal.list_all(page_size=3, total=4)


def test_reopening_with_missing_total_clears_old_session_total():
    responses = iter([GRID_HTML, RAW_GRID_HTML])

    def handler(request):
        return response(request, next(responses), headers={"Set-Cookie": "PHPSESSID=s"})

    with make_client(handler) as portal:
        portal.open_session()
        assert portal.total_editions == 3
        with pytest.raises(PortalParseError, match="span.sm_counter_total"):
            portal.open_session()
        assert portal.total_editions is None
        assert portal.script_case_init is None


def test_download_rejects_html_200_invalid_session_and_oversized_pdf():
    def html_handler(request):
        if request.method == "GET":
            return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        return response(
            request,
            "Resposta inválida CPF 12345678900",
            headers={"Content-Type": "text/html"},
        )

    with make_client(html_handler) as portal:
        portal.open_session()
        with pytest.raises(PortalDownloadError, match="não é PDF válido") as exc:
            portal.download("a" * 32)
        assert "12345678900" not in str(exc.value)

    def pdf_handler(request):
        if request.method == "GET":
            return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        return response(request, PDF, headers={"Content-Type": "application/pdf"})

    with make_client(pdf_handler) as portal:
        portal.open_session()
        with pytest.raises(PortalDownloadError, match="excede limite"):
            portal.download("a" * 32, max_bytes=5)


@pytest.mark.parametrize("content_length", [None, "1"])
def test_download_stops_streaming_at_limit_without_trusting_content_length(content_length):
    stream = CountingStream([b"%PDF-", b"12345", b"67890", b"personal data after limit"])

    def handler(request):
        if request.method == "GET":
            return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        headers = {"Content-Type": "application/pdf"}
        if content_length is not None:
            headers["Content-Length"] = content_length
        return httpx.Response(200, headers=headers, stream=stream, request=request)

    with make_client(handler) as portal:
        portal.open_session()
        with pytest.raises(PortalDownloadError, match="excede limite") as exc:
            portal.download("a" * 32, max_bytes=10)
    assert "personal data" not in str(exc.value)
    assert stream.closed
    assert stream.yielded < 4


def test_download_rejects_oversized_content_length_before_reading_stream():
    stream = CountingStream([b"%PDF-", b"not read"])

    def handler(request):
        if request.method == "GET":
            return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        return httpx.Response(
            200,
            headers={"Content-Type": "application/pdf", "Content-Length": "500"},
            stream=stream,
            request=request,
        )

    with make_client(handler) as portal:
        portal.open_session()
        with pytest.raises(PortalDownloadError, match="excede limite"):
            portal.download("a" * 32, max_bytes=10)
    assert stream.closed
    assert stream.yielded == 0


def test_invalid_session_renews_once_and_retries_only_if_hash_is_relisted():
    calls = {"get": 0, "post": 0}

    def handler(request):
        if request.method == "GET":
            calls["get"] += 1
            return response(
                request,
                GRID_HTML,
                headers={"Set-Cookie": f"PHPSESSID=s{calls['get']}"},
            )
        calls["post"] += 1
        if calls["post"] == 1:
            return response(request, "Dados inválidos", headers={"Content-Type": "text/html"})
        return response(request, PDF, headers={"Content-Type": "application/pdf"})

    with make_client(handler) as portal:
        first = portal.open_session()
        assert portal.download(first[0].files[0].portal_hash) == PDF
    assert calls == {"get": 2, "post": 2}


def test_429_honors_retry_after_and_opens_circuit():
    now = [10.0]

    def handler(request):
        if request.method == "GET":
            return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        return response(request, "slow down", status=429, headers={"Retry-After": "60"})

    portal = make_client(
        handler,
        clock=lambda: now[0],
        sleeper=lambda delay: now.__setitem__(0, now[0] + delay),
    )
    try:
        portal.open_session()
        with pytest.raises(PortalRateLimited) as exc:
            portal.list_block(141)
        assert exc.value.retry_after == 60
        with pytest.raises(PortalCircuitOpen):
            portal.list_block(281)
    finally:
        portal.close()


def test_user_agent_is_overwritten_on_injected_client_and_delay_never_drops_below_two():
    requests = []
    sleeps = []
    virtual_time = [0.0]

    def handler(request):
        requests.append(request)
        if request.method == "GET":
            virtual_time[0] += 7.0
            return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        return response(
            request,
            json.dumps({"setValue": [{"field": "sc_grid_body", "value": GRID_HTML}]}),
        )

    with make_client(
        handler,
        sleeper=lambda delay: (
            sleeps.append(delay),
            virtual_time.__setitem__(0, virtual_time[0] + delay),
        ),
        clock=lambda: virtual_time[0],
        user_agent="ArgosBot/9.2 (+https://argos.example/contact)",
        jitter=lambda: -1.0,
    ) as portal:
        portal.open_session()
        portal.list_block(141)
    assert all(
        request.headers["user-agent"] == "ArgosBot/9.2 (+https://argos.example/contact)"
        for request in requests
    )
    assert sleeps and min(sleeps) >= 2.0


def test_live_client_requires_explicit_contact_in_user_agent():
    with pytest.raises(ValueError, match="contato explícito"):
        PortalClient()
    portal = PortalClient(user_agent="ArgosBot/0.1 (+mailto:ops@example.org)")
    assert portal._http.headers["User-Agent"] == "ArgosBot/0.1 (+mailto:ops@example.org)"
    portal.close()


def test_session_and_pagination_parameters_are_validated():
    portal = make_client(lambda request: response(request, GRID_HTML))
    with pytest.raises(PortalError):
        portal.download("a" * 32)
    with pytest.raises(ValueError):
        portal.list_block(0)
    with pytest.raises(ValueError):
        portal.list_block(1, page_size=501)
    portal.close()


class RecordingCoordinator:
    """Shared-circuit double: records durations passed to open_circuit; no enforcement."""

    def __init__(self):
        self.opened = []

    def acquire(self):
        pass

    def release(self, delay_seconds):
        pass

    def record_success(self):
        pass

    def record_failure(self):
        pass

    def open_circuit(self, duration_seconds):
        self.opened.append(duration_seconds)


@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("60", 60.0),
        (" 60 ", 60.0),
        ("0", 0.0),
        ("1e20", 1e20),
        ("inf", float("inf")),
        ("nan", None),
        ("-5", None),
        ("-inf", None),
        ("", None),
        (None, None),
        ("soon", None),
    ],
)
def test_retry_after_parsing_rejects_invalid_and_keeps_excessive_requests(header, expected):
    assert _retry_after(header) == expected


def test_retry_after_http_date_is_relative_and_past_or_malformed_dates_are_invalid():
    from datetime import datetime, timezone

    now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    assert _retry_after("Tue, 15 Dec 2026 12:01:30 GMT", now=now) == 90.0
    assert _retry_after("Tue, 15 Dec 2026 11:00:00 GMT", now=now) is None
    assert _retry_after("Fri, 99 Zzz 9999 99:99:99 GMT", now=now) is None


@pytest.mark.parametrize("header", ["nan", "-5", "soon"])
def test_429_with_invalid_retry_after_uses_conservative_default(header):
    now = [0.0]
    coordinator = RecordingCoordinator()

    def handler(request):
        if request.method == "GET":
            return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        return response(request, "slow down", status=429, headers={"Retry-After": header})

    portal = make_client(
        handler,
        clock=lambda: now[0],
        sleeper=lambda delay: now.__setitem__(0, now[0] + delay),
        request_coordinator=coordinator,
    )
    try:
        portal.open_session()
        with pytest.raises(PortalRateLimited) as exc:
            portal.list_block(141)
        assert exc.value.retry_after == DEFAULT_BLOCK_SECONDS
        assert coordinator.opened == [DEFAULT_BLOCK_SECONDS]
    finally:
        portal.close()


def test_invalid_retry_after_default_block_holds_in_process_without_coordinator():
    now = [0.0]

    def handler(request):
        if request.method == "GET":
            return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        return response(request, "slow down", status=429, headers={"Retry-After": "nan"})

    portal = make_client(
        handler,
        clock=lambda: now[0],
        sleeper=lambda delay: now.__setitem__(0, now[0] + delay),
    )
    try:
        portal.open_session()
        with pytest.raises(PortalRateLimited) as exc:
            portal.list_block(141)
        assert exc.value.retry_after == DEFAULT_BLOCK_SECONDS
        now[0] += DEFAULT_BLOCK_SECONDS - 1
        with pytest.raises(PortalCircuitOpen):
            portal.list_block(281)
    finally:
        portal.close()


@pytest.mark.parametrize("header", ["inf", "1e20", "1e300"])
def test_403_excessive_retry_after_is_bounded_for_shared_state_and_never_early(header):
    now = [0.0]
    coordinator = RecordingCoordinator()

    def handler(request):
        if request.method == "GET":
            return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        return response(request, "forbidden", status=403, headers={"Retry-After": header})

    portal = make_client(
        handler,
        clock=lambda: now[0],
        sleeper=lambda delay: now.__setitem__(0, now[0] + delay),
        request_coordinator=coordinator,
    )
    try:
        portal.open_session()
        with pytest.raises(PortalRateLimited) as exc:
            portal.list_block(141)
        assert exc.value.retry_after == MAX_FINITE_BLOCK_SECONDS
        assert exc.value.requested_retry_after == _retry_after(header)
        assert exc.value.persistent is True
        # The shared circuit receives the requested duration; the coordinator persists it.
        assert coordinator.opened == [_retry_after(header)]
    finally:
        portal.close()


@pytest.mark.parametrize("header", ["inf", "1e20"])
def test_excessive_retry_after_keeps_in_process_block_beyond_shared_ceiling(header):
    now = [0.0]

    def handler(request):
        if request.method == "GET":
            return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        return response(request, "slow down", status=429, headers={"Retry-After": header})

    portal = make_client(
        handler,
        clock=lambda: now[0],
        sleeper=lambda delay: now.__setitem__(0, now[0] + delay),
    )
    try:
        portal.open_session()
        with pytest.raises(PortalRateLimited):
            portal.list_block(141)
        now[0] += MAX_FINITE_BLOCK_SECONDS + 1
        with pytest.raises(PortalCircuitOpen):
            portal.list_block(281)
    finally:
        portal.close()


def test_download_429_with_infinite_retry_after_is_bounded_for_shared_state():
    now = [0.0]
    coordinator = RecordingCoordinator()

    def handler(request):
        if request.method == "GET":
            return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        assert request.url.path == "/blank_abrir_pdf_pastafile/"
        return response(request, "slow down", status=429, headers={"Retry-After": "inf"})

    portal = make_client(
        handler,
        clock=lambda: now[0],
        sleeper=lambda delay: now.__setitem__(0, now[0] + delay),
        request_coordinator=coordinator,
    )
    try:
        portal.open_session()
        with pytest.raises(PortalRateLimited) as exc:
            portal.download("a" * 32)
        assert exc.value.status_code == 429
        assert exc.value.retry_after == MAX_FINITE_BLOCK_SECONDS
        assert exc.value.persistent is True
        assert coordinator.opened == [float("inf")]
    finally:
        portal.close()


def test_download_403_with_negative_retry_after_uses_default_block():
    now = [0.0]

    def handler(request):
        if request.method == "GET":
            return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        return response(request, "forbidden", status=403, headers={"Retry-After": "-1"})

    portal = make_client(
        handler,
        clock=lambda: now[0],
        sleeper=lambda delay: now.__setitem__(0, now[0] + delay),
    )
    try:
        portal.open_session()
        with pytest.raises(PortalRateLimited) as exc:
            portal.download("a" * 32)
        assert exc.value.retry_after == DEFAULT_BLOCK_SECONDS
        assert exc.value.requested_retry_after == DEFAULT_BLOCK_SECONDS
        now[0] += DEFAULT_BLOCK_SECONDS - 1
        with pytest.raises(PortalCircuitOpen):
            portal.download("a" * 32)
    finally:
        portal.close()


def test_finite_representable_retry_after_keeps_full_duration_for_shared_circuit():
    thirty_days = 30 * 24 * 3600
    coordinator = RecordingCoordinator()

    def handler(request):
        if request.method == "GET":
            return response(request, GRID_HTML, headers={"Set-Cookie": "PHPSESSID=s"})
        return response(request, "slow down", status=429, headers={"Retry-After": str(thirty_days)})

    portal = make_client(handler, request_coordinator=coordinator)
    try:
        portal.open_session()
        with pytest.raises(PortalRateLimited) as exc:
            portal.list_block(141)
        assert exc.value.retry_after == thirty_days
        assert exc.value.requested_retry_after == thirty_days
        assert exc.value.persistent is False
        assert coordinator.opened == [float(thirty_days)]
    finally:
        portal.close()
