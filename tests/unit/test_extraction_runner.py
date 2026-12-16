"""O runner sobrevive ao extrator: queda, travamento, saída absurda e lixo viram falha de página.

Aqui o extrator é um script falso (o protocolo é o contrato sob teste, não o PDFium); o extrator
real roda contra PDFs reais em `test_native_extraction.py`.
"""

import os
import subprocess
import time
from pathlib import Path
from typing import Any, cast

import pytest

from app.pipeline.extraction import runner
from app.pipeline.extraction.runner import (
    ExtractionFatal,
    Opened,
    PageFailure,
    PipelineTimeout,
    RawPage,
    extract,
)
from tests.conftest import make_settings

FAKE_TEMPLATE = """
import json, os, signal, sys, time
PLAN = {plan!r}
TRACE = {trace!r}
pages = [int(p) for p in sys.argv[6].split(",")]
with open(TRACE, "a") as fh:
    fh.write(json.dumps({{"pid": os.getpid(), "pages": pages, "cwd": os.getcwd(),
                          "path": sys.argv[2], "env": sorted(os.environ)}}) + "\\n")

def emit(obj):
    sys.stdout.write(json.dumps(obj) + "\\n")
    sys.stdout.flush()

if PLAN.get("die_before_open"):
    os._exit(3)
if PLAN.get("fatal"):
    emit({{"event": "fatal", "code": PLAN["fatal"]}})
    sys.exit(0)
if PLAN.get("bad_opened"):
    emit({{"event": "opened", "kind": "pdf", "pages": "x", "engine": {{}}}})
    sys.exit(0)
emit({{"event": "opened", "kind": "pdf", "pages": 9, "engine": {{"name": "fake", "version": "1"}}}})
for n in pages:
    action = PLAN.get(n, "ok")
    if action == "ok":
        emit({{"event": "page", "page": n, "lines": []}})
    elif action == "error":
        emit({{"event": "page_error", "page": n, "code": "page_failed"}})
    elif action == "wrong_page":
        emit({{"event": "page", "page": n + 1, "lines": []}})
    elif action == "crash":
        os.kill(os.getpid(), signal.SIGSEGV)
    elif action == "hang":
        time.sleep(300)
    elif action == "huge":
        sys.stdout.write("x" * (4 * 1024 * 1024))
        sys.stdout.flush()
        time.sleep(300)
    elif action == "garbage":
        sys.stdout.write("isto não é json\\n")
        sys.stdout.flush()
        time.sleep(300)
    elif action == "unknown_event":
        emit({{"event": "surprise"}})
        time.sleep(300)
    elif action == "die_after_last":
        emit({{"event": "page", "page": n, "lines": []}})
        os._exit(7)
if not PLAN.get("no_done"):
    emit({{"event": "done"}})
"""


class Fake:
    def __init__(self, tmp_path: Path, plan: dict[int | str, object]) -> None:
        self.trace = tmp_path / "trace.jsonl"
        self.script = tmp_path / "fake_extractor.py"
        self.script.write_text(FAKE_TEMPLATE.format(plan=plan, trace=str(self.trace)))
        self.pdf = tmp_path / "arquivo.pdf"
        self.pdf.write_bytes(b"%PDF-1.4\n")

    def runs(self) -> list[dict[str, object]]:
        import json

        return [json.loads(line) for line in self.trace.read_text().splitlines()]


def run(
    fake: Fake,
    pages: list[int],
    *,
    timeout: int = 1,
    deadline: float | None = None,
    should_stop: object = None,
    path: Path | None = None,
) -> list[Opened | RawPage | PageFailure]:
    settings = make_settings(extractor_page_timeout_seconds=timeout)
    kwargs: dict[str, object] = {}
    if should_stop is not None:
        kwargs["should_stop"] = should_stop
    return list(
        extract(
            path or fake.pdf,
            "pdf",
            pages,
            settings,
            deadline=deadline or time.monotonic() + 60,
            script=fake.script,
            **kwargs,  # type: ignore[arg-type]
        )
    )


def summary(events: list[Opened | RawPage | PageFailure]) -> list[tuple[str, int | str]]:
    out: list[tuple[str, int | str]] = []
    for event in events:
        if isinstance(event, Opened):
            out.append(("opened", event.pages))
        elif isinstance(event, RawPage):
            out.append(("page", event.number))
        else:
            out.append((event.code, event.number))
    return out


def test_happy_path_yields_opened_then_pages_in_order(tmp_path: Path) -> None:
    fake = Fake(tmp_path, {})
    events = run(fake, [1, 2, 3])
    assert summary(events) == [("opened", 9), ("page", 1), ("page", 2), ("page", 3)]
    assert isinstance(events[0], Opened)
    assert events[0].engine.name == "fake"
    assert len(fake.runs()) == 1


def test_a_crash_marks_only_that_page_and_the_rest_is_still_extracted(tmp_path: Path) -> None:
    fake = Fake(tmp_path, {2: "crash"})
    events = run(fake, [1, 2, 3, 4])
    assert summary(events) == [
        ("opened", 9),
        ("page", 1),
        ("extraction_crashed", 2),
        ("page", 3),
        ("page", 4),
    ]
    # Segunda execução recomeça na página seguinte à que caiu (e não repete as boas).
    assert [r["pages"] for r in fake.runs()] == [[1, 2, 3, 4], [3, 4]]


def test_consecutive_crashes_each_cost_one_page_and_terminate(tmp_path: Path) -> None:
    fake = Fake(tmp_path, {1: "crash", 2: "crash", 3: "crash"})
    events = run(fake, [1, 2, 3])
    assert summary(events) == [
        ("opened", 9),
        ("extraction_crashed", 1),
        ("extraction_crashed", 2),
        ("extraction_crashed", 3),
    ]
    assert len(fake.runs()) == 3


def test_hang_is_killed_at_the_page_timeout_and_reported(tmp_path: Path) -> None:
    fake = Fake(tmp_path, {2: "hang"})
    started = time.monotonic()
    events = run(fake, [1, 2, 3], timeout=1)
    elapsed = time.monotonic() - started
    assert summary(events) == [
        ("opened", 9),
        ("page", 1),
        ("extraction_timeout", 2),
        ("page", 3),
    ]
    assert elapsed < 20  # nunca espera o sleep(300) do filho
    pid = int(fake.runs()[0]["pid"])  # type: ignore[call-overload]
    with pytest.raises(ProcessLookupError):  # o filho travado foi morto e recolhido
        os.kill(pid, 0)


def test_oversize_output_is_cut_without_buffering_it_all(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "MAX_LINE_BYTES", 64 * 1024)
    fake = Fake(tmp_path, {1: "huge"})
    events = run(fake, [1, 2])
    assert summary(events) == [("opened", 9), ("output_too_large", 1), ("page", 2)]


def test_garbage_and_unknown_events_are_protocol_errors(tmp_path: Path) -> None:
    fake = Fake(tmp_path, {1: "garbage", 2: "unknown_event"})
    events = run(fake, [1, 2, 3])
    assert summary(events) == [
        ("opened", 9),
        ("extraction_protocol_error", 1),
        ("extraction_protocol_error", 2),
        ("page", 3),
    ]


def test_page_reported_out_of_sequence_is_a_protocol_error(tmp_path: Path) -> None:
    fake = Fake(tmp_path, {1: "wrong_page"})
    events = run(fake, [1, 2])
    assert summary(events)[:2] == [("opened", 9), ("extraction_protocol_error", 1)]


def test_page_error_from_the_extractor_is_passed_through(tmp_path: Path) -> None:
    fake = Fake(tmp_path, {2: "error"})
    events = run(fake, [1, 2, 3])
    assert summary(events) == [("opened", 9), ("page", 1), ("page_failed", 2), ("page", 3)]
    failure = events[2]
    assert isinstance(failure, PageFailure)
    assert failure.message  # mensagem legível, sem detalhe interno


def test_child_dying_right_after_the_last_page_is_not_an_error(tmp_path: Path) -> None:
    """Sem 'done' e com saída abrupta depois da última página: tudo já foi entregue."""
    fake = Fake(tmp_path, {3: "die_after_last"})
    events = run(fake, [1, 2, 3])
    assert summary(events) == [("opened", 9), ("page", 1), ("page", 2), ("page", 3)]


def test_missing_done_after_all_pages_is_tolerated(tmp_path: Path) -> None:
    fake = Fake(tmp_path, {"no_done": True})
    assert summary(run(fake, [1])) == [("opened", 9), ("page", 1)]


@pytest.mark.parametrize("code", ["encrypted_pdf", "invalid_file"])
def test_fatal_event_raises_with_its_code(tmp_path: Path, code: str) -> None:
    fake = Fake(tmp_path, {"fatal": code})
    with pytest.raises(ExtractionFatal) as exc:
        run(fake, [1])
    assert exc.value.code == code
    assert str(exc.value)  # mensagem em português, sem caminho nem stack


def test_dying_before_opening_is_fatal_not_a_page_failure(tmp_path: Path) -> None:
    fake = Fake(tmp_path, {"die_before_open": True})
    with pytest.raises(ExtractionFatal) as exc:
        run(fake, [1, 2])
    assert exc.value.code == "extraction_failed"
    assert len(fake.runs()) == 1  # não fica tentando em loop


def test_malformed_opened_event_is_fatal_when_nothing_opened(tmp_path: Path) -> None:
    fake = Fake(tmp_path, {"bad_opened": True})
    with pytest.raises(ExtractionFatal):
        run(fake, [1])


def test_should_stop_ends_quietly_and_kills_the_child(tmp_path: Path) -> None:
    fake = Fake(tmp_path, {2: "hang"})
    stop = {"now": False}
    seen: list[int] = []
    started = time.monotonic()
    generator = extract(
        fake.pdf,
        "pdf",
        [1, 2, 3],
        make_settings(extractor_page_timeout_seconds=30),
        deadline=time.monotonic() + 60,
        should_stop=lambda: stop["now"],
        script=fake.script,
    )
    for event in generator:
        if isinstance(event, RawPage):
            seen.append(event.number)
            stop["now"] = True  # o job foi cancelado enquanto a página 2 trava
    assert seen == [1]
    assert time.monotonic() - started < 15  # não esperou o timeout de 30 s nem o sleep(300)
    pid = int(fake.runs()[0]["pid"])  # type: ignore[call-overload]
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_expired_deadline_raises_pipeline_timeout_and_kills_the_child(tmp_path: Path) -> None:
    fake = Fake(tmp_path, {1: "hang"})
    with pytest.raises(PipelineTimeout):
        run(fake, [1], timeout=30, deadline=time.monotonic() + 1.5)
    pid = int(fake.runs()[0]["pid"])  # type: ignore[call-overload]
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_closing_the_generator_early_kills_the_child(tmp_path: Path) -> None:
    fake = Fake(tmp_path, {2: "hang"})
    generator = extract(
        fake.pdf,
        "pdf",
        [1, 2],
        make_settings(extractor_page_timeout_seconds=30),
        deadline=time.monotonic() + 60,
        script=fake.script,
    )
    next(generator)  # opened
    next(generator)  # página 1
    generator.close()
    pid = int(fake.runs()[0]["pid"])  # type: ignore[call-overload]
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_child_gets_clean_env_root_cwd_and_an_absolute_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Segredos do worker (DATABASE_URL, JWT_SECRET...) nunca chegam ao processo que lê o PDF."""
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:segredo@db/x")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "segredo")
    fake = Fake(tmp_path, {})
    monkeypatch.chdir(tmp_path)
    run(fake, [1], path=Path("arquivo.pdf"))  # relativo de propósito
    (trace,) = fake.runs()
    assert set(cast("list[str]", trace["env"])) <= {"PATH", "LANG", "LC_CTYPE"}
    assert trace["cwd"] == "/"
    assert Path(str(trace["path"])).is_absolute()
    assert Path(str(trace["path"])).samefile(fake.pdf)


def test_command_line_carries_limits_from_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Memória, CPU e teto de caracteres chegam ao filho como argumentos (ele aplica rlimits)."""
    spawned: list[list[str]] = []
    real_popen = subprocess.Popen

    def spy(command: list[str], **kwargs: Any) -> object:
        spawned.append(command)
        return real_popen(command, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", spy)
    fake = Fake(tmp_path, {})
    settings = make_settings(
        extractor_memory_limit_mb=512,
        extractor_page_timeout_seconds=7,
        extractor_max_page_chars=123_456,
    )
    list(
        extract(
            fake.pdf, "pdf", [4, 5], settings, deadline=time.monotonic() + 60, script=fake.script
        )
    )
    # CPU = 7 s por página x 2 páginas + 30 s de folga para abrir o arquivo.
    assert spawned[0][-4:] == ["512", "44", "123456", "4,5"]
