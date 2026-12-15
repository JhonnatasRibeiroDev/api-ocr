"""Courteously acquire a resumable local sample for the G1 study."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin
from urllib.robotparser import RobotFileParser

import httpx

from app.core.config import settings
from app.modules.collector import portal as portal_module
from app.modules.collector.bronze import DEFAULT_MAX_BYTES, DEFAULT_MAX_PAGES, LocalBlobStore
from classificacao_falhas import classify_download_error  # PROPOSTA: módulo separado
from app.modules.collector.portal import (
    BASE_URL,
    Edition,
    PortalCircuitOpen,
    PortalClient,
    PortalError,
    PortalHTTPError,
    PortalParseError,
    PortalRateLimited,
    is_representable_block,
)
from app.modules.extract.study import EditionMetadata, build_manifest, render_report, run_study

ROBOTS_PATH = "/robots.txt"
GRID_PATH = "/grid_transp_publico_diario/"
DEFAULT_ROOT = Path("data/study-g1")
MANIFEST_NAME = "manifest.json"
CATALOG_NAME = "study-catalog.json"
STUDY_MANIFEST_NAME = "study-analysis-manifest.json"
REPORT_NAME = "study-report.md"
MAX_ROBOTS_BYTES = 256 * 1024
TIMEOUT = httpx.Timeout(connect=10, read=180, write=45, pool=10)


class AcquisitionError(RuntimeError):
    """Safe local acquisition error. Remote response bodies are never embedded."""


class RobotsBlocked(AcquisitionError):
    def __init__(
        self,
        status_code: int,
        retry_after: float | None = None,
        *,
        grid_allowed: bool | None = None,
        download_allowed: bool | None = None,
        rules_sha256: str | None = None,
    ):
        super().__init__(f"robots.txt respondeu HTTP {status_code}")
        self.status_code = status_code
        self.retry_after = retry_after
        self.grid_allowed = grid_allowed
        self.download_allowed = download_allowed
        self.rules_sha256 = rules_sha256


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Discover and download a resumable, seeded G1 sample into an ignored local directory. "
            "Uses the configured PORTAL_USER_AGENT, one connection and a minimum 2-second interval."
        )
    )
    parser.add_argument(
        "--root", type=Path, default=DEFAULT_ROOT, help="Destino ignorado, padrão data/study-g1"
    )
    parser.add_argument("--seed", type=int, default=20261215, help="Semente de amostragem")
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Tentar novamente falhas finais registradas (respeita cooldown do circuito)",
    )
    parser.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=None,
        help="Data de referência YYYY-MM-DD; numa retomada sem esta opção usa a data do manifesto",
    )
    parser.add_argument(
        "--release-persistent-block",
        action="store_true",
        help="Liberação administrativa de bloqueio persistente (não consulta o portal)",
    )
    parser.add_argument(
        "--actor", default="", help="Quem libera (obrigatório com --release-persistent-block)"
    )
    parser.add_argument(
        "--reason",
        default="",
        help="Motivo da liberação (obrigatório com --release-persistent-block)",
    )
    args = parser.parse_args(argv)
    if args.release_persistent_block:
        try:
            released = release_persistent_block(args.root, actor=args.actor, reason=args.reason)
        except (AcquisitionError, OSError, ValueError) as exc:
            print(f"Liberação recusada: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2
        print(f"Bloqueio persistente liberado; estado={released['status']}")
        return 0
    try:
        result = acquire_sample(
            root=args.root,
            seed=args.seed,
            as_of=args.as_of,
            retry_failed=args.retry_failed,
        )
    except (AcquisitionError, OSError, ValueError, PortalError) as exc:
        # Portal/client exceptions are intentionally reported by type and safe message only.
        print(f"Amostra interrompida: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    if result.get("selection_plan") is None:
        print(
            "Amostra: seleção não iniciada; "
            f"{result['stored_pdf_count']} PDFs; estado={result['status']}"
        )
    else:
        print(
            "Amostra: "
            f"{result['acquired_issue_count']}/{result['selected_issue_count']} edições planejadas; "
            f"{result['stored_pdf_count']} PDFs; estado={result['status']}"
        )
    print(f"Manifesto: {args.root / MANIFEST_NAME}")
    print(f"Relatório parcial: {args.root / REPORT_NAME}")
    return 0 if result["status"] in {"complete", "partial_final"} else 2


def acquire_sample(
    *,
    root: Path = DEFAULT_ROOT,
    seed: int = 20261215,
    as_of: date | None = None,
    user_agent: str | None = None,
    base_url: str = BASE_URL,
    page_size: int = 500,
    retry_failed: bool = False,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_pages: int = DEFAULT_MAX_PAGES,
    http_client_factory: Callable[..., httpx.Client] = httpx.Client,
    portal_client_factory: Callable[..., PortalClient] = PortalClient,
    sleeper: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """Acquire/resume an immutable PDF sample; no database or remote writes."""
    if not 1 <= page_size <= 500:
        raise ValueError("page_size deve estar entre 1 e 500")
    if not 0 < max_bytes <= DEFAULT_MAX_BYTES:
        raise ValueError(f"max_bytes deve estar entre 1 e {DEFAULT_MAX_BYTES}")
    if not 0 < max_pages <= DEFAULT_MAX_PAGES:
        raise ValueError(f"max_pages deve estar entre 1 e {DEFAULT_MAX_PAGES}")
    if seed < 0:
        raise ValueError("seed deve ser não negativo")

    user_agent = user_agent or settings.PORTAL_USER_AGENT
    if "transparencia.al.pi.leg.br" in base_url and not re.search(
        r"\(\+(?:https?://[^\s)]+|mailto:[^\s)]+|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,})\)",
        user_agent,
        re.IGNORECASE,
    ):
        raise AcquisitionError(
            "PORTAL_USER_AGENT para uso real precisa conter contato explícito; nenhuma requisição feita"
        )
    root = root.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    manifest_path = root / MANIFEST_NAME
    if as_of is None and manifest_path.exists():
        try:
            existing = json.loads(manifest_path.read_text(encoding="utf-8"))
            as_of = date.fromisoformat(existing["as_of"])
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise AcquisitionError(
                "manifesto existente não contém uma data de referência válida"
            ) from exc
    as_of = as_of or date.today()
    blob_store = LocalBlobStore(root / "blobs", max_bytes=max_bytes, max_pages=max_pages)
    manifest = _load_or_create_manifest(manifest_path, seed=seed, as_of=as_of)

    # PROPOSTA: só o bloqueio persistente interrompe a retomada sem prazo. Bloqueio finito
    # ('blocked' com circuit_retry_after) é reavaliado pelo prazo abaixo, sem tráfego antes dele.
    if manifest.get("status") == "blocked_persistent" or manifest.get("circuit_persistent") is True:
        _refresh_totals(manifest)
        _generate_study_report(root, manifest, as_of=as_of, seed=seed)
        _save_manifest(manifest_path, manifest)
        return manifest

    cooldown_remaining = _cooldown_remaining(manifest)
    if cooldown_remaining > 0:
        manifest["status"] = "paused_circuit_open"
        manifest["cooldown_remaining_seconds"] = round(cooldown_remaining, 1)
        _refresh_totals(manifest)
        _generate_study_report(root, manifest, as_of=as_of, seed=seed)
        _save_manifest(manifest_path, manifest)
        return manifest

    # A completed run needs no more portal traffic; only refresh its local report.
    if manifest.get("status") == "complete" and _all_planned_files_stored(manifest):
        _generate_study_report(root, manifest, as_of=as_of, seed=seed)
        return manifest
    if (
        manifest.get("status") == "partial_final"
        and _all_work_settled(manifest)
        and not retry_failed
    ):
        _refresh_totals(manifest)
        _generate_study_report(root, manifest, as_of=as_of, seed=seed)
        _save_manifest(manifest_path, manifest)
        return manifest

    manifest["status"] = "running"
    _record_run(manifest, page_size=page_size)

    limits = httpx.Limits(max_connections=1, max_keepalive_connections=1)
    client = http_client_factory(
        base_url=base_url,
        timeout=TIMEOUT,
        limits=limits,
        follow_redirects=False,
        headers={
            "User-Agent": user_agent,
            "Accept": "text/html,application/pdf,text/plain",
            "Accept-Encoding": "gzip",
            "Accept-Language": "pt-BR,pt;q=0.9",
        },
    )
    try:
        try:
            robots = _check_robots(client, base_url, user_agent)
            manifest["policy_check"]["robots"] = robots
            _save_manifest(manifest_path, manifest)
            # PortalClient's own clock begins at the next request; preserve the same
            # courtesy interval after the robots preflight on this shared connection.
            sleeper(2.001)
        except RobotsBlocked as exc:
            manifest["policy_check"]["robots"] = {
                "url": urljoin(base_url.rstrip("/") + "/", ROBOTS_PATH.lstrip("/")),
                "http_status": exc.status_code,
                # PROPOSTA: inf/NaN não são JSON válido; registra só durações representáveis.
                "retry_after_seconds": exc.retry_after
                if is_representable_block(exc.retry_after or 0.0)
                else None,
                "grid_allowed": exc.grid_allowed,
                "download_allowed": exc.download_allowed,
                "rules_sha256": exc.rules_sha256,
                "outcome": "blocked; no grid requests made",
            }
            manifest["blocked_at"] = _utc_now()
            _block_from_retry(
                manifest,
                exc.retry_after,
                http_status=exc.status_code,
                stage="robots",
            )
            _add_failure(manifest, "robots", exc, http_status=exc.status_code)
            _save_manifest(manifest_path, manifest)
            _generate_study_report(root, manifest, as_of=as_of, seed=seed)
            return manifest
        except AcquisitionError as exc:
            manifest["status"] = "preflight_failed"
            manifest["policy_check"]["robots"] = {
                "url": urljoin(base_url.rstrip("/") + "/", ROBOTS_PATH.lstrip("/")),
                "outcome": "preflight_failed; no grid requests made",
                "error": _safe_error(exc),
            }
            _add_failure(manifest, "robots", exc)
            _save_manifest(manifest_path, manifest)
            _generate_study_report(root, manifest, as_of=as_of, seed=seed)
            return manifest

        portal = portal_client_factory(
            base_url=base_url,
            user_agent=user_agent,
            timeout=TIMEOUT,
            client=client,
            min_delay=2.0,
            sleeper=sleeper,
            clock=clock,
            max_attempts=5,
        )
        try:
            editions = portal.list_all(page_size=page_size)
            keyed_editions = _key_editions(editions)
            listing_sha256 = _listing_sha256(keyed_editions)
            candidates = [entry for entry in keyed_editions if entry["edition"].files]
            manifest["source_listing"] = {
                "total_editions": len(keyed_editions),
                "editions_with_pdf": len(candidates),
                "source_listing_sha256": listing_sha256,
                "page_size": page_size,
            }

            if not manifest["issues"]:
                source_metadata = [
                    EditionMetadata(
                        issue_id=entry["issue_id"],
                        number=entry["edition"].number,
                        publication_date=entry["edition"].publication_date,
                        year=entry["edition"].year,
                    )
                    for entry in candidates
                ]
                selection = build_manifest(
                    source_metadata, seed=seed, as_of=as_of, catalog_base=root
                )
                candidate_by_id = {entry["issue_id"]: entry for entry in candidates}
                manifest["selection_plan"] = {
                    "method": selection["selection_method"],
                    "seed": seed,
                    "as_of": as_of.isoformat(),
                    "candidate_issue_count": len(candidates),
                    "source_listing_sha256": listing_sha256,
                    "selected_issue_count": selection["selected_count"],
                    "sample_target": selection["sample_target"],
                    "targets": selection["selection_targets"],
                    "size_page_intent_limits": [
                        "portal grid supplies no file size or page count; size terciles and page extremes cannot be selected before local acquisition",
                        "no human intent tags were provided; intentional type quota remains unfilled",
                    ],
                }
                manifest["issues"] = [
                    _new_issue_state(candidate_by_id[item["issue_id"]], item["selection_reason"])
                    for item in selection["items"]
                ]
                manifest["selected_issue_count"] = len(manifest["issues"])
                manifest["selection_issue_ids"] = [item["issue_id"] for item in manifest["issues"]]
                _save_manifest(manifest_path, manifest)
            else:
                _refresh_selected_files(manifest, keyed_editions)
                _save_manifest(manifest_path, manifest)

            current_by_id = {entry["issue_id"]: entry for entry in keyed_editions}
            stopped = False
            for issue_state in manifest["issues"]:
                if issue_state.get("superseded_by"):
                    # PROPOSTA: edição perdida já substituída; não consultar o portal por ela.
                    continue
                current = current_by_id.get(issue_state["issue_id"])
                if current is None:
                    _set_issue_failure(
                        issue_state, "selected_issue_missing_from_current_portal_list"
                    )
                    manifest["status"] = "partial"
                    _save_manifest(manifest_path, manifest)
                    continue
                for file_state in issue_state["files"]:
                    if file_state["status"] == "stored" and _blob_still_exists(
                        blob_store, issue_state, file_state
                    ):
                        continue
                    if file_state["status"] == "failed_final" and not retry_failed:
                        continue
                    portal_file = next(
                        (
                            file
                            for file in current["edition"].files
                            if file.portal_hash == file_state["portal_hash"]
                        ),
                        None,
                    )
                    if portal_file is None:
                        file_state["status"] = "source_hash_missing"
                        file_state["last_error"] = "portal_file_hash_not_in_current_session_listing"
                        _set_issue_failure(issue_state, file_state["last_error"])
                        manifest["status"] = "partial"
                        _save_manifest(manifest_path, manifest)
                        continue
                    file_state["status"] = "downloading"
                    file_state.pop("last_error", None)
                    _save_manifest(manifest_path, manifest)
                    try:
                        content = portal.download(portal_file.portal_hash, max_bytes=max_bytes)
                        stored = blob_store.put_if_absent(
                            content,
                            year=issue_state["year"],
                            issue_key=issue_state["storage_issue_key"],
                        )
                        file_state.update(
                            {
                                "status": "stored",
                                "sha256": stored.sha256,
                                "size_bytes": stored.size_bytes,
                                "page_count": stored.page_count,
                                "storage_uri": stored.storage_uri,
                                "stored_at": _utc_now(),
                            }
                        )
                    except Exception as exc:
                        # PROPOSTA: uma única decisão por tipo verificável (ver classificacao_falhas.py).
                        outcome = classify_download_error(
                            exc, prior_failed_runs=int(file_state.get("failed_runs", 0))
                        )
                        stop = _apply_download_outcome(
                            manifest, issue_state, file_state, portal_file, exc, outcome
                        )
                        _save_manifest(manifest_path, manifest)
                        if stop:
                            stopped = True
                            break
                        continue
                    _save_manifest(manifest_path, manifest)
                _refresh_issue_status(issue_state)
                if stopped:
                    break
            if not stopped and manifest["status"] not in {"blocked", "paused_circuit_open"}:
                if _all_planned_files_stored(manifest):
                    manifest["status"] = "complete"
                elif _all_work_settled(manifest):
                    manifest["status"] = "partial_final"
                else:
                    manifest["status"] = "partial"
            manifest["updated_at"] = _utc_now()
            _save_manifest(manifest_path, manifest)
        except PortalRateLimited as exc:
            manifest["blocked_at"] = _utc_now()
            requested = (
                exc.requested_retry_after
                if exc.requested_retry_after is not None
                else exc.retry_after
            )
            _block_from_retry(manifest, requested, http_status=exc.status_code, stage="listing")
            _add_failure(
                manifest,
                "listing",
                exc,
                http_status=exc.status_code,
                retry_after_seconds=None if manifest.get("circuit_persistent") else requested,
                persistent=bool(manifest.get("circuit_persistent")),
            )
            _save_manifest(manifest_path, manifest)
        except PortalCircuitOpen as exc:
            manifest["status"] = "paused_circuit_open"
            _set_circuit_cooldown(manifest, 900)
            _add_failure(manifest, "listing", exc)
            _save_manifest(manifest_path, manifest)
        except Exception as exc:
            manifest["status"] = "failed"
            _add_failure(manifest, "listing", exc)
            _save_manifest(manifest_path, manifest)
        finally:
            portal.close()
    finally:
        client.close()

    _refresh_totals(manifest)
    _generate_study_report(root, manifest, as_of=as_of, seed=seed)
    _save_manifest(manifest_path, manifest)
    return manifest


def _check_robots(client: httpx.Client, base_url: str, user_agent: str) -> dict[str, Any]:
    url = urljoin(base_url.rstrip("/") + "/", ROBOTS_PATH.lstrip("/"))
    try:
        with client.stream("GET", ROBOTS_PATH, headers={"Accept": "text/plain"}) as response:
            status = response.status_code
            if status in {403, 429}:
                raise RobotsBlocked(status, _retry_after(response.headers.get("Retry-After")))
            if status == 404:
                return {
                    "url": url,
                    "http_status": 404,
                    "outcome": "not_found; no published robots rules",
                    "grid_allowed": None,
                    "download_allowed": None,
                }
            if not 200 <= status < 300:
                raise AcquisitionError(f"robots.txt respondeu HTTP {status}; coleta não iniciada")
            body = bytearray()
            for chunk in response.iter_bytes(chunk_size=16 * 1024):
                if len(body) + len(chunk) > MAX_ROBOTS_BYTES:
                    raise AcquisitionError(
                        f"robots.txt excedeu o limite de leitura de {MAX_ROBOTS_BYTES} bytes"
                    )
                body.extend(chunk)
    except RobotsBlocked:
        raise
    except AcquisitionError:
        raise
    except httpx.TimeoutException as exc:
        raise AcquisitionError("timeout ao consultar robots.txt; coleta não iniciada") from exc
    except httpx.RequestError as exc:
        raise AcquisitionError(
            f"falha de rede ao consultar robots.txt ({type(exc).__name__}); coleta não iniciada"
        ) from exc

    parser = RobotFileParser(url)
    parser.parse(body.decode("utf-8", errors="replace").splitlines())
    grid_allowed = parser.can_fetch(user_agent, urljoin(base_url, GRID_PATH))
    download_allowed = parser.can_fetch(
        user_agent, urljoin(base_url, "/blank_abrir_pdf_pastafile/")
    )
    outcome = (
        "rules allow requested paths"
        if grid_allowed and download_allowed
        else "explicit disallow; collection stopped"
    )
    result = {
        "url": url,
        "http_status": status,
        "outcome": outcome,
        "grid_allowed": grid_allowed,
        "download_allowed": download_allowed,
        "rules_sha256": hashlib.sha256(body).hexdigest(),
    }
    if not grid_allowed or not download_allowed:
        raise RobotsBlocked(
            status,
            grid_allowed=grid_allowed,
            download_allowed=download_allowed,
            rules_sha256=result["rules_sha256"],
        )
    return result


def _new_manifest(seed: int, as_of: date) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "seed": seed,
        "as_of": as_of.isoformat(),
        "status": "preflight",
        "created_at": _utc_now(),
        "updated_at": _utc_now(),
        "policy_check": {
            "documented_robots": "docs/research/portal-alepi.md records the prior GET as 404; no rules were documented",
            "live_robots": None,
            "documented_terms": "no portal terms found on pages reviewed; LGPD link was not opened; docs/13-roadmap-backlog.md Q1 remains unresolved",
            "explicit_documented_prohibition": False,
            "terms_status": "unverified; no explicit prohibition documented",
        },
        "source_listing": None,
        "selection_plan": None,
        "selected_issue_count": 0,
        "acquired_issue_count": 0,
        "stored_pdf_count": 0,
        "issues": [],
        "failures": [],
    }


def _load_or_create_manifest(path: Path, *, seed: int, as_of: date) -> dict[str, Any]:
    if not path.exists():
        manifest = _new_manifest(seed, as_of)
        _save_manifest(path, manifest)
        return manifest
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AcquisitionError(f"manifesto existente é ilegível: {path}") from exc
    if manifest.get("schema_version") != 1:
        raise AcquisitionError("manifesto existente tem versão incompatível; dados preservados")
    if manifest.get("seed") != seed or manifest.get("as_of") != as_of.isoformat():
        raise AcquisitionError("semente/as_of diferem do manifesto existente; dados preservados")
    return manifest


def _key_editions(editions: list[Edition]) -> list[dict[str, Any]]:
    duplicate_counts: dict[tuple[str, date], int] = {}
    result = []
    for edition in editions:
        identity = (edition.number, edition.publication_date)
        dup_seq = duplicate_counts.get(identity, 0)
        duplicate_counts[identity] = dup_seq + 1
        issue_id = (
            f"alepi:{edition.year}:{edition.number}:"
            f"{edition.publication_date.isoformat()}:{dup_seq}"
        )
        number_digits = re.sub(r"\D", "", edition.number) or "unknown"
        issue_key = f"n-{number_digits}-{edition.publication_date:%Y%m%d}-d{dup_seq}"
        result.append(
            {
                "issue_id": issue_id,
                "storage_issue_key": issue_key,
                "dup_seq": dup_seq,
                "edition": edition,
            }
        )
    return result


def _listing_sha256(entries: list[dict[str, Any]]) -> str:
    rows = []
    for item in sorted(entries, key=lambda entry: entry["issue_id"]):
        edition = item["edition"]
        rows.append(
            {
                "issue_id": item["issue_id"],
                "number": edition.number,
                "date": edition.publication_date.isoformat(),
                "files": sorted(
                    (
                        {"name": file.name, "portal_hash": file.portal_hash}
                        for file in edition.files
                    ),
                    key=lambda file: (file["portal_hash"], file["name"]),
                ),
            }
        )
    canonical = json.dumps(rows, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _new_issue_state(entry: dict[str, Any], selection_reason: str) -> dict[str, Any]:
    edition: Edition = entry["edition"]
    return {
        "issue_id": entry["issue_id"],
        "storage_issue_key": entry["storage_issue_key"],
        "number": edition.number,
        "publication_date": edition.publication_date.isoformat(),
        "year": edition.year,
        "dup_seq": entry["dup_seq"],
        "selection_reason": selection_reason,
        "status": "pending",
        "files": [
            {
                "original_filename": file.name,
                "portal_hash": file.portal_hash,
                "status": "pending",
            }
            for file in edition.files
        ],
    }


def _refresh_selected_files(manifest: dict[str, Any], current: list[dict[str, Any]]) -> None:
    current_by_id = {item["issue_id"]: item for item in current}
    for issue in manifest["issues"]:
        entry = current_by_id.get(issue["issue_id"])
        if entry is None:
            continue
        known = {file["portal_hash"] for file in issue["files"]}
        for file in entry["edition"].files:
            if file.portal_hash not in known:
                issue["files"].append(
                    {
                        "original_filename": file.name,
                        "portal_hash": file.portal_hash,
                        "status": "pending",
                    }
                )


def _blob_still_exists(store: LocalBlobStore, issue: dict[str, Any], file: dict[str, Any]) -> bool:
    sha256 = file.get("sha256")
    if not sha256:
        return False
    try:
        metadata = store.metadata(
            sha256,
            year=issue["year"],
            issue_key=issue["storage_issue_key"],
        )
    except (OSError, ValueError):
        return False
    return metadata is not None


def _active_issues(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    # PROPOSTA: edições substituídas ficam no manifesto como evidência, mas não contam para o status.
    return [issue for issue in manifest.get("issues", []) if not issue.get("superseded_by")]


def _all_planned_files_stored(manifest: dict[str, Any]) -> bool:
    active = _active_issues(manifest)
    return bool(active) and all(
        issue["files"] and all(file["status"] == "stored" for file in issue["files"])
        for issue in active
    )


def _all_work_settled(manifest: dict[str, Any]) -> bool:
    terminal_states = {"stored", "failed_final", "source_hash_missing"}
    active = _active_issues(manifest)
    return bool(active) and all(
        issue["files"] and all(file["status"] in terminal_states for file in issue["files"])
        for issue in active
    )


def _refresh_issue_status(issue: dict[str, Any]) -> None:
    # PROPOSTA: edição com todos os PDFs armazenados passa a 'stored' (hoje fica 'pending').
    files = issue.get("files") or []
    if files and all(file["status"] == "stored" for file in files):
        issue["status"] = "stored"


def _record_run(manifest: dict[str, Any], *, page_size: int) -> None:
    # PROPOSTA: procedência por execução (hash do script e do módulo do portal em uso).
    manifest.setdefault("runs", []).append(
        {
            "started_at": _utc_now(),
            "acquire_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "portal_module_sha256": hashlib.sha256(
                Path(portal_module.__file__).read_bytes()
            ).hexdigest(),
            "page_size": page_size,
        }
    )


def _apply_download_outcome(
    manifest: dict[str, Any],
    issue_state: dict[str, Any],
    file_state: dict[str, Any],
    portal_file: Any,
    exc: Exception,
    outcome: Any,
) -> bool:
    """Aplica a classificação ao estado do arquivo e ao manifesto. Retorna True se a execução para.

    Evidência preservada: o registro de falha é sempre acrescentado; nada é removido.
    """
    file_state["status"] = outcome.file_status
    safe_error = _safe_error(exc)
    file_state["last_error"] = safe_error
    _set_issue_failure(issue_state, safe_error)
    if outcome.file_status != "paused":
        # Uma falha por execução por arquivo: conta execuções que terminaram com falha.
        file_state["failed_runs"] = int(file_state.get("failed_runs", 0)) + 1
    context: dict[str, Any] = {
        "issue_id": issue_state["issue_id"],
        "portal_hash": portal_file.portal_hash,
        "final": outcome.final,
    }
    if outcome.http_status is not None:
        context["http_status"] = outcome.http_status
    if outcome.attempts is not None:
        context["attempts"] = outcome.attempts
    stage = (
        "download"
        if outcome.file_status in {"blocked", "paused"}
        else "download_or_bronze_validation"
    )
    _add_failure(manifest, stage, exc, **context)
    if outcome.file_status == "blocked":
        manifest["blocked_at"] = _utc_now()
        if outcome.persistent:
            _set_persistent_block(manifest, http_status=outcome.http_status, stage="download")
        else:
            _block_from_retry(
                manifest,
                outcome.cooldown_seconds,
                http_status=outcome.http_status,
                stage="download",
            )
    elif outcome.cooldown_seconds is not None:
        _set_circuit_cooldown(manifest, outcome.cooldown_seconds)
        manifest["status"] = "paused_circuit_open"
    elif outcome.stop_run:
        manifest["status"] = "paused_circuit_open"
    else:
        manifest["status"] = "partial"
    return outcome.stop_run


def _set_issue_failure(issue: dict[str, Any], error_code: str) -> None:
    issue["status"] = "partial"
    issue["last_error"] = error_code


def _add_failure(
    manifest: dict[str, Any],
    stage: str,
    error: Exception,
    **context: Any,
) -> None:
    entry = {
        "at": _utc_now(),
        "stage": stage,
        "error_type": type(error).__name__,
        "error": _safe_error(error),
    }
    if isinstance(error, PortalHTTPError):
        entry["http_status"] = error.status_code
    entry.update(context)
    manifest.setdefault("failures", []).append(entry)


def _safe_error(error: Exception) -> str:
    if isinstance(error, PortalRateLimited):
        return f"HTTP {error.status_code}; fila interrompida"
    if isinstance(error, RobotsBlocked):
        return f"HTTP {error.status_code}; coleta bloqueada no preflight"
    if isinstance(error, PortalCircuitOpen):
        return "circuito PortalClient aberto; solicitações pausadas"
    if isinstance(error, PortalHTTPError):
        return f"HTTP {error.status_code}; solicitação não concluída"
    if isinstance(error, PortalParseError):
        # PortalParseError messages are fixed parser diagnostics; parser code
        # never copies response bodies that could contain personal information.
        return str(error)
    if isinstance(error, PortalError):
        return type(error).__name__
    if isinstance(error, AcquisitionError):
        return str(error)
    return type(error).__name__


def _set_circuit_cooldown(manifest: dict[str, Any], seconds: float) -> None:
    # Guarda de defesa: durações não representáveis nunca chegam a timedelta.
    if not is_representable_block(seconds):
        raise ValueError("duração de bloqueio não representável; use bloqueio persistente")
    opened_at = datetime.now(timezone.utc)
    cooldown = max(0.0, seconds)
    manifest["circuit_persistent"] = False
    manifest["circuit_opened_at"] = opened_at.isoformat()
    manifest["circuit_cooldown_seconds"] = cooldown
    manifest["circuit_retry_after"] = (opened_at + timedelta(seconds=cooldown)).isoformat()


def _block_from_retry(
    manifest: dict[str, Any],
    requested: float | None,
    *,
    http_status: int | None,
    stage: str,
) -> bool:
    """Aplica um Retry-After. Finito e representável: prazo exato. Caso contrário: persistente.

    Retorna True se o bloqueio ficou persistente. Sem Retry-After, usa o padrão de 900 s.
    Nunca grava o prazo de 100 anos como se fosse um prazo real.
    """
    if requested is None:
        requested = 900.0
    if not is_representable_block(requested):
        _set_persistent_block(manifest, http_status=http_status, stage=stage)
        return True
    _set_circuit_cooldown(manifest, requested)
    manifest["status"] = "blocked"
    manifest.setdefault("blocks", []).append(
        {
            "at": _utc_now(),
            "stage": stage,
            "http_status": http_status,
            "persistent": False,
            "retry_after_seconds": requested,
            "retry_at": manifest["circuit_retry_after"],
        }
    )
    return False


def _set_persistent_block(manifest: dict[str, Any], *, http_status: int | None, stage: str) -> None:
    """Bloqueio sem expiração: nenhuma execução automática o retoma (ver release_persistent_block)."""
    now = _utc_now()
    manifest["status"] = "blocked_persistent"
    manifest["circuit_persistent"] = True
    manifest["circuit_retry_after"] = None
    manifest["circuit_cooldown_seconds"] = None
    manifest["circuit_opened_at"] = now
    manifest.setdefault("blocks", []).append(
        {
            "at": now,
            "stage": stage,
            "http_status": http_status,
            "persistent": True,
            "retry_after_seconds": None,
            "reason": "Retry-After não representável (inf, NaN ou acima de 100 anos)",
        }
    )


def release_persistent_block(root: Path, *, actor: str, reason: str) -> dict[str, Any]:
    """Liberação administrativa explícita. Não apaga falhas nem o histórico de bloqueios."""
    if not actor.strip() or not reason.strip():
        raise ValueError("actor e reason são obrigatórios para liberar bloqueio persistente")
    path = root.expanduser().resolve() / MANIFEST_NAME
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if manifest.get("circuit_persistent") is not True:
        raise AcquisitionError("não há bloqueio persistente ativo no manifesto")
    last_block = (manifest.get("blocks") or [{}])[-1]
    manifest.setdefault("block_releases", []).append(
        {
            "at": _utc_now(),
            "actor": actor.strip(),
            "reason": reason.strip(),
            "released_block_at": last_block.get("at"),
        }
    )
    manifest["circuit_persistent"] = False
    manifest["status"] = "partial"  # próxima execução volta a consultar o portal normalmente
    _save_manifest(path, manifest)
    return manifest


def _cooldown_remaining(manifest: dict[str, Any]) -> float:
    value = manifest.get("circuit_retry_after")
    if not value:
        return 0.0
    try:
        retry_at = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise AcquisitionError("manifesto contém circuit_retry_after inválido") from exc
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=timezone.utc)
    return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())


def _refresh_totals(manifest: dict[str, Any]) -> None:
    manifest["acquired_issue_count"] = sum(
        bool(issue["files"]) and all(file["status"] == "stored" for file in issue["files"])
        for issue in manifest["issues"]
    )
    manifest["stored_pdf_count"] = sum(
        file["status"] == "stored" for issue in manifest["issues"] for file in issue["files"]
    )
    manifest["failed_final_pdf_count"] = sum(
        file["status"] in {"failed_final", "source_hash_missing", "blocked"}
        for issue in manifest["issues"]
        for file in issue["files"]
    )
    manifest["retryable_pdf_count"] = sum(
        file["status"] not in {"stored", "failed_final", "source_hash_missing", "blocked"}
        for issue in manifest["issues"]
        for file in issue["files"]
    )


def _generate_study_report(root: Path, manifest: dict[str, Any], *, as_of: date, seed: int) -> None:
    catalog_entries = []
    for issue in manifest.get("issues", []):
        successful = next((file for file in issue["files"] if file.get("status") == "stored"), None)
        relative_pdf = None
        page_count = None
        if successful:
            relative_pdf = (
                Path("blobs")
                / "alepi"
                / str(issue["year"])
                / issue["storage_issue_key"]
                / f"{successful['sha256']}.pdf"
            ).as_posix()
            page_count = successful.get("page_count")
        catalog_entries.append(
            {
                "issue_id": issue["issue_id"],
                "number": issue["number"],
                "publication_date": issue["publication_date"],
                "year": issue["year"],
                "pdf_path": relative_pdf,
                "page_count": page_count,
            }
        )
    catalog_path = root / CATALOG_NAME
    _atomic_write(
        catalog_path, json.dumps({"editions": catalog_entries}, ensure_ascii=False, indent=2) + "\n"
    )
    analysis = run_study(catalog_path, as_of=as_of, seed=seed)
    _atomic_write(
        root / STUDY_MANIFEST_NAME,
        json.dumps(analysis, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    )
    report = render_report(analysis)
    report += (
        "\n## Aquisição real\n\n"
        f"- Edições distintas selecionadas: {manifest.get('selected_issue_count', 0)}; "
        f"edições com todos os PDFs listados armazenados: {manifest.get('acquired_issue_count', 0)}; "
        f"PDFs armazenados: {manifest.get('stored_pdf_count', 0)}.\n"
        "- O manifesto de aquisição é a fonte de verdade para hashes do portal, anexos, falhas e motivo de seleção. "
        "A análise textual do estudo usa o primeiro PDF armazenado de cada edição para manter uma linha por edição; "
        "anexos adicionais permanecem no armazenamento e no manifesto, mas não entram nessa contagem de páginas/texto.\n"
        f"- Status da coleta: `{manifest.get('status', 'unknown')}`.\n"
    )
    policy = manifest.get("policy_check", {})
    report += (
        f"- `robots.txt`: {policy.get('robots', {}).get('outcome', 'não verificado')}; "
        f"termos: {policy.get('terms_status', 'não verificados')}.\n"
    )
    if manifest.get("source_listing") is None:
        if manifest.get("status") in {"blocked", "preflight_failed"}:
            report += "- Listagem do portal: não consultada; seleção não iniciada.\n"
        else:
            report += "- Listagem do portal: total não determinado; seleção não iniciada.\n"
    if manifest.get("failures"):
        report += "\nFalhas registradas na aquisição (mensagens sanitizadas):\n\n"
        for failure in manifest["failures"]:
            report += (
                f"- `{failure.get('stage', 'unknown')}` / `{failure.get('error_type', 'Error')}`: "
                f"{failure.get('error', 'erro sem detalhe')}.\n"
            )
    final_failures = [
        (issue, file)
        for issue in manifest.get("issues", [])
        for file in issue.get("files", [])
        if file.get("status") in {"failed_final", "source_hash_missing", "blocked"}
    ]
    report += (
        f"\n- PDFs finais sem armazenamento: {len(final_failures)}; "
        f"PDFs que ainda podem ser retomados: {manifest.get('retryable_pdf_count', 0)}.\n"
    )
    if final_failures:
        report += "\nItens finais pendentes/falhos:\n\n"
        for issue, file in final_failures:
            report += (
                f"- Edição {issue['number']} de {issue['publication_date']}, "
                f"hash `{file['portal_hash']}`, status `{file['status']}`: "
                f"{file.get('last_error', 'erro sem detalhe')}.\n"
            )
    if manifest.get("selection_plan"):
        report += "\nCotas não satisfeitas na seleção sobre os metadados do portal:\n\n"
        for name, target in manifest["selection_plan"]["targets"].items():
            report += (
                f"- `{name}`: solicitado {target['requested']}, selecionado {target['selected']}, "
                f"lacuna {target['shortfall']}.\n"
            )
        report += (
            "- A listagem não fornece tamanho de arquivo nem páginas, portanto cotas de tercil de tamanho e extremos de páginas "
            "não foram fabricadas; não foram fornecidas tags humanas para seleção intencional.\n"
        )
    _atomic_write(root / REPORT_NAME, report)


def _save_manifest(path: Path, manifest: dict[str, Any]) -> None:
    manifest["updated_at"] = _utc_now()
    _atomic_write(path, json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, path)
    finally:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            retry_at = parsedate_to_datetime(value)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return None


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


if __name__ == "__main__":
    raise SystemExit(main())
