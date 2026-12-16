from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.models import Document
from app.models.source import CollectionRun
from app.modules.collector.bronze import BlobStore, LocalBlobStore, PdfValidationError
from app.modules.collector.portal import (
    PortalClient,
    Edition,
    PortalError,
    PortalFile,
    PortalRequestCoordinator,
)
from app.repositories import collector as repository

_PORTAL_HASH_RE = re.compile(r"^[0-9a-f]{32}$")
_FETCH_RECOVERY_SECONDS = 15 * 60


@dataclass(frozen=True, slots=True)
class FetchRequest:
    issue_id: UUID
    portal_file_hash: str
    original_filename: str
    file_key: str
    file_role: str
    file_ordinal: int
    publication_date: date | None = None
    collection_run_id: UUID | None = None

    @property
    def checkpoint_key(self) -> str:
        return f"{self.issue_id}:{self.file_key}:{self.portal_file_hash}"


@dataclass(frozen=True, slots=True)
class DiscoveryOutcome:
    run_id: UUID
    status: str
    discovered_count: int
    no_file_count: int
    fetch_requests: tuple[FetchRequest, ...]
    ambiguous_files: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class FetchOutcome:
    run_id: UUID
    status: str
    document_id: UUID | None
    sha256: str | None
    storage_uri: str | None


@dataclass(frozen=True, slots=True)
class BackfillOutcome:
    run_id: UUID
    status: str
    scanned_count: int
    no_file_count: int
    queued_fetches: int
    has_more: bool
    error: str | None = None
    inflight_fetches: int = 0


class CollectorExecutionError(RuntimeError):
    """Safe public error that never exposes a portal response or secret value."""


class CollectorService:
    """Coordinates portal I/O, Bronze storage and short PostgreSQL transactions."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        *,
        blob_store: BlobStore | None = None,
        portal_factory: Callable[..., Any] = PortalClient,
        user_agent: str | None = None,
        storage_path: str | Path | None = None,
        discovery_page_size: int = 140,
        max_download_bytes: int = 50 * 1024 * 1024,
        max_pdf_pages: int = 2_000,
        clock: Callable[[], datetime] | None = None,
        request_coordinator: PortalRequestCoordinator | None = None,
    ) -> None:
        if not 1 <= discovery_page_size <= 500:
            raise ValueError("discovery_page_size must be between 1 and 500")
        self.session_factory = session_factory
        self.blob_store = blob_store or LocalBlobStore(
            storage_path or settings.BRONZE_STORAGE_PATH,
            max_bytes=max_download_bytes,
            max_pages=max_pdf_pages,
        )
        self.portal_factory = portal_factory
        self.user_agent = user_agent or settings.PORTAL_USER_AGENT
        self.discovery_page_size = discovery_page_size
        self.max_download_bytes = max_download_bytes
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.request_coordinator = request_coordinator

    def discover_source(
        self,
        source_ref: UUID | str = "alepi",
        *,
        enqueue_fetch: Callable[[FetchRequest], None] | None = None,
        run_type: str = "discover",
        page_size: int | None = None,
    ) -> DiscoveryOutcome:
        if run_type not in {"discover", "reconcile"}:
            raise ValueError("run_type must be discover or reconcile")
        effective_page_size = page_size or self.discovery_page_size
        if not 1 <= effective_page_size <= 500:
            raise ValueError("page_size must be between 1 and 500")
        with self.session_factory.begin() as session:
            source = repository.get_source(session, source_ref)
            if source is None:
                raise LookupError("collector source not found")
            if not source.is_active:
                raise ValueError("collector source is inactive")
            source_id = source.id
            source_code = source.code
            base_url = source.base_url
            run = repository.create_run(session, source_id, run_type, self.clock())
            run_id = run.id

        try:
            with self.portal_factory(
                base_url=base_url,
                user_agent=self.user_agent,
                request_coordinator=self.request_coordinator,
            ) as portal:
                editions = portal.list_block(start=1, page_size=effective_page_size)

            requests: list[FetchRequest] = []
            ambiguous: list[str] = []
            no_file_count = sum(not edition.files for edition in editions)
            duplicate_counts: dict[tuple[int, int, date], int] = defaultdict(int)
            with self.session_factory.begin() as session:
                for edition in editions:
                    number = _edition_number(edition.number)
                    identity = (edition.year, number, edition.publication_date)
                    dup_seq = duplicate_counts[identity]
                    duplicate_counts[identity] += 1
                    issue = repository.upsert_issue(
                        session,
                        source_id=source_id,
                        edition_key=(
                            f"{source_code}:{edition.year}:{number}:"
                            f"{edition.publication_date.isoformat()}:{dup_seq}"
                        ),
                        year=edition.year,
                        number=number,
                        publication_date=edition.publication_date,
                        dup_seq=dup_seq,
                        issue_type=_issue_type(edition.files),
                        file_count=len(edition.files),
                        now=self.clock(),
                    )
                    for ordinal, portal_file in enumerate(edition.files, start=1):
                        if repository.has_current_portal_file(
                            session, issue.id, portal_file.portal_hash
                        ):
                            continue
                        matching_keys = repository.current_file_keys_for_name(
                            session, issue.id, portal_file.name
                        )
                        if len(matching_keys) > 1:
                            ambiguous.append(
                                f"issue={issue.id}; filename={portal_file.name!r}; "
                                f"reason=multiple_current_documents"
                            )
                            continue
                        if not matching_keys and repository.has_current_documents(
                            session, issue.id
                        ):
                            ambiguous.append(
                                f"issue={issue.id}; filename={portal_file.name!r}; "
                                "reason=unmatched_filename_requires_review"
                            )
                            continue
                        stable_file_key = matching_keys[0] if matching_keys else None
                        requests.append(
                            FetchRequest(
                                issue_id=issue.id,
                                portal_file_hash=portal_file.portal_hash.lower(),
                                original_filename=portal_file.name,
                                file_key=stable_file_key or portal_file.portal_hash.lower(),
                                file_role=_file_role(portal_file.name),
                                file_ordinal=ordinal,
                                publication_date=edition.publication_date,
                                collection_run_id=run_id,
                            )
                        )
                serialized = [_serialize_request(request) for request in requests]
                initial_status = "partial" if requests or ambiguous else "succeeded"
                repository.finish_run(
                    session,
                    run_id,
                    status=initial_status,
                    now=self.clock(),
                    discovered_count=len(editions),
                    no_file_count=no_file_count,
                    error_count=len(ambiguous),
                    error_summary=(
                        "Arquivos ambíguos; associação de versões requer revisão"
                        if ambiguous
                        else "Aguardando enfileiramento dos downloads"
                        if requests
                        else None
                    ),
                    metrics={
                        "pending_fetches": len(requests),
                        "ambiguous_files": len(ambiguous),
                        "page_size": effective_page_size,
                    },
                    checkpoint={
                        "fetch_requests": serialized,
                        "queued_fetch_keys": [],
                        "completed_fetch_keys": [],
                        "fetch_states": {
                            _request_key(request): {"status": "pending"} for request in requests
                        },
                        "ambiguous_files": ambiguous,
                    },
                )
            if enqueue_fetch is not None and requests:
                for request in requests:
                    try:
                        enqueue_fetch(request)
                    except Exception:
                        # Keep the request in its durable checkpoint for retry.
                        break
                    self._mark_fetch_enqueued(run_id, request)
                self._refresh_dispatch_status(run_id)
            elif not requests and not ambiguous:
                pass
            status = self._get_run_status(run_id)
            return DiscoveryOutcome(
                run_id=run_id,
                status=status,
                discovered_count=len(editions),
                no_file_count=no_file_count,
                fetch_requests=tuple(requests),
                ambiguous_files=tuple(ambiguous),
            )
        except Exception as exc:
            summary = self._fail_run(run_id, "discover", exc)
            raise CollectorExecutionError(summary) from None

    def recover_pending_fetches(
        self,
        enqueue_fetch: Callable[[FetchRequest], None],
        *,
        batch_size: int = 50,
    ) -> int:
        """Retry pending or stale queue deliveries from durable PostgreSQL outboxes."""
        if not 1 <= batch_size <= 500:
            raise ValueError("batch_size must be between 1 and 500")
        with self.session_factory.begin() as session:
            runs = list(
                session.scalars(
                    select(CollectionRun)
                    .where(
                        CollectionRun.run_type.in_(
                            ["discover", "reconcile", "backfill", "revalidate"]
                        ),
                        CollectionRun.status.in_(["partial", "failed", "succeeded"]),
                    )
                    .order_by(CollectionRun.started_at)
                )
            )
            work = [
                (run.id, dict(run.checkpoint or {}))
                for run in runs
                if (run.checkpoint or {}).get("fetch_requests")
            ]
        queued = 0
        for run_id, checkpoint in work:
            for item in checkpoint.get("fetch_requests", []):
                request = _deserialize_request(item)
                if request.collection_run_id is None:
                    request = replace(request, collection_run_id=run_id)
                key = _request_key(request)
                state = checkpoint.get("fetch_states", {}).get(key, {})
                if state.get("status") == "complete" or not _fetch_state_due(state, self.clock()):
                    continue
                try:
                    enqueue_fetch(request)
                except Exception:
                    break
                self._mark_fetch_enqueued(run_id, request)
                state.update(status="queued", queued_at=self.clock().isoformat())
                state.pop("retry_at", None)
                queued += 1
                if queued >= batch_size:
                    break
            if queued >= batch_size:
                self._refresh_dispatch_status(run_id)
                break
            self._refresh_dispatch_status(run_id)
        return queued

    def backfill_source(
        self,
        source_ref: UUID | str = "alepi",
        *,
        run_id: UUID | str | None = None,
        page_size: int = 500,
        batch_size: int = 50,
        enqueue_fetch: Callable[[FetchRequest], None] | None = None,
        revalidate_no_file: bool = False,
    ) -> BackfillOutcome:
        """Scan exactly one historical grid page and persist its cursor before dispatch."""
        if not 1 <= page_size <= 500 or not 1 <= batch_size <= 500:
            raise ValueError("historical page and fetch batch sizes must be between 1 and 500")
        run_type = "revalidate" if revalidate_no_file else "backfill"
        with self.session_factory.begin() as session:
            source = repository.get_source(session, source_ref)
            if source is None:
                raise LookupError("collector source not found")
            if not source.is_active:
                raise ValueError("collector source is inactive")
            source_id = source.id
            source_code = source.code
            base_url = source.base_url
            run = None
            if run_id is not None:
                run = session.get(CollectionRun, UUID(str(run_id)), with_for_update=True)
                if run is None or run.source_id != source_id or run.run_type != run_type:
                    raise LookupError("historical collection run not found")
            else:
                run = session.scalar(
                    select(CollectionRun)
                    .where(
                        CollectionRun.source_id == source_id,
                        CollectionRun.run_type == run_type,
                        CollectionRun.status.in_(["running", "partial"]),
                    )
                    .order_by(CollectionRun.started_at.desc())
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
            if run is None:
                run = repository.create_run(session, source_id, run_type, self.clock())
            historical_run_id = run.id
            checkpoint = dict(run.checkpoint or {})
            checkpoint.setdefault("next_start", 1)
            checkpoint.setdefault("page_size", page_size)
            checkpoint.setdefault("total_editions", None)
            checkpoint.setdefault("scanned_count", 0)
            checkpoint.setdefault("no_file_count", 0)
            checkpoint.setdefault("duplicate_counts", {})
            checkpoint.setdefault("fetch_requests", [])
            checkpoint.setdefault("queued_fetch_keys", [])
            checkpoint.setdefault("completed_fetch_keys", [])
            checkpoint.setdefault("fetch_states", {})
            checkpoint.setdefault("ambiguous_files", [])
            checkpoint.setdefault("scan_done", False)
            checkpoint.setdefault("scan_phase", "scan")
            checkpoint.setdefault("page_signatures", {})
            checkpoint.setdefault("census_pages", {})
            checkpoint.setdefault("validation_start", 1)
            checkpoint.setdefault("validation_pass", 0)
            checkpoint.setdefault("ingest_start", 1)
            checkpoint.setdefault("duplicate_review_checked", False)
            checkpoint.setdefault("duplicate_review_groups", [])
            fetch_states = dict(checkpoint.get("fetch_states", {}))
            queued_keys = set(checkpoint.get("queued_fetch_keys", []))
            for item in checkpoint.get("fetch_requests", []):
                request = _deserialize_request(item)
                fetch_states.setdefault(
                    _request_key(request),
                    {"status": "queued" if _request_key(request) in queued_keys else "pending"},
                )
            checkpoint["fetch_states"] = fetch_states
            if checkpoint["page_size"] != page_size:
                raise ValueError("page_size cannot change while resuming a historical run")
            all_terminal = all(
                checkpoint.get("fetch_states", {})
                .get(_request_key(_deserialize_request(item)), {})
                .get("status")
                == "complete"
                for item in checkpoint.get("fetch_requests", [])
            )
            if checkpoint["scan_done"] and all_terminal:
                resumable_ambiguities = checkpoint.get("ambiguous_files", [])
                run.status = "partial" if resumable_ambiguities else "succeeded"
                run.finished_at = self.clock()
                run.error_count = len(resumable_ambiguities)
                run.error_summary = (
                    "Arquivos ambíguos; associação de versões requer revisão"
                    if resumable_ambiguities
                    else None
                )
                return BackfillOutcome(
                    historical_run_id,
                    run.status,
                    int(checkpoint["scanned_count"]),
                    int(checkpoint["no_file_count"]),
                    0,
                    False,
                    run.error_summary,
                    0,
                )
            run.status = "running"
            run.finished_at = None
            run.error_count = 0
            run.error_summary = None
            run.checkpoint = checkpoint

        scan_phase = str(checkpoint.get("scan_phase", "scan"))
        if (
            scan_phase == "scan"
            and int(checkpoint["next_start"]) > 1
            and not checkpoint.get("page_signatures")
        ):
            return self._historical_page_error(
                historical_run_id,
                "Checkpoint antigo sem assinaturas de páginas; reinício controlado requer revisão",
            )
        start = int(
            checkpoint.get("validation_start", 1)
            if scan_phase == "validate"
            else checkpoint.get("ingest_start", 1)
            if scan_phase == "ingest"
            else checkpoint["next_start"]
        )
        raw_total = checkpoint.get("total_editions")
        total_editions: int | None = (
            raw_total if isinstance(raw_total, int) and not isinstance(raw_total, bool) else None
        )
        editions: list[Edition] = []
        if scan_phase == "ingest":
            staged_page = checkpoint.get("census_pages", {}).get(str(start))
            if staged_page is None:
                return self._historical_page_error(
                    historical_run_id, "Página validada ausente no checkpoint; revisão necessária"
                )
            editions = [_deserialize_edition(item) for item in staged_page]
        elif checkpoint["scan_done"]:
            if total_editions is None:
                return self._historical_page_error(
                    historical_run_id, "Checkpoint histórico sem total validado"
                )
        elif total_editions is None or start == 1:
            try:
                with self.portal_factory(
                    base_url=base_url,
                    user_agent=self.user_agent,
                    request_coordinator=self.request_coordinator,
                ) as portal:
                    portal.open_session()
                    session_total = portal.total_editions
                    if session_total is None or session_total < 0:
                        return self._historical_page_error(
                            historical_run_id,
                            "Contador total do portal ausente ou inválido",
                        )
                    if total_editions is not None and session_total != total_editions:
                        return self._historical_page_error(
                            historical_run_id,
                            "Contagem do portal mudou durante a retomada; cursor preservado",
                        )
                    if total_editions is None:
                        total_editions = session_total
                        checkpoint["total_editions"] = total_editions
                        self._save_historical_checkpoint(historical_run_id, checkpoint)
                    if start > total_editions:
                        editions = []
                    else:
                        editions = portal.list_block(start=start, page_size=page_size)
            except Exception as exc:
                return self._historical_page_error(
                    historical_run_id, _safe_error_summary(run_type, exc)
                )
        else:
            try:
                with self.portal_factory(
                    base_url=base_url,
                    user_agent=self.user_agent,
                    request_coordinator=self.request_coordinator,
                ) as portal:
                    portal.open_session()
                    session_total = portal.total_editions
                    if session_total is None or session_total != total_editions:
                        return self._historical_page_error(
                            historical_run_id,
                            "Contagem do portal mudou durante a retomada; cursor preservado",
                        )
                    editions = portal.list_block(start=start, page_size=page_size)
            except Exception as exc:
                return self._historical_page_error(
                    historical_run_id, _safe_error_summary(run_type, exc)
                )

        if total_editions is None or total_editions < 0:
            return self._historical_page_error(
                historical_run_id, "Contador total do portal ausente ou inválido"
            )
        expected = max(0, min(page_size, total_editions - start + 1))
        if len(editions) != expected:
            return self._historical_page_error(
                historical_run_id,
                f"Bloco incompleto no offset {start}: esperado {expected}, recebido {len(editions)}",
            )

        page_signature = _page_signature(editions)
        if scan_phase == "scan":
            with self.session_factory.begin() as session:
                run = session.get(CollectionRun, historical_run_id, with_for_update=True)
                assert run is not None
                checkpoint = dict(run.checkpoint or {})
                page_signatures = dict(checkpoint.get("page_signatures", {}))
                staged_pages = dict(checkpoint.get("census_pages", {}))
                page_signatures[str(start)] = page_signature
                staged_pages[str(start)] = [_serialize_edition(edition) for edition in editions]
                checkpoint["page_signatures"] = page_signatures
                checkpoint["census_pages"] = staged_pages
                checkpoint["scanned_count"] = int(checkpoint["scanned_count"]) + len(editions)
                checkpoint["no_file_count"] = int(checkpoint["no_file_count"]) + sum(
                    not edition.files for edition in editions
                )
                checkpoint["next_start"] = start + page_size
                if start + page_size > total_editions:
                    checkpoint["scan_phase"] = "validate"
                    checkpoint["validation_start"] = 1
                    checkpoint["validation_pass"] = 0
                run.checkpoint = checkpoint
                run.discovered_count = int(checkpoint["scanned_count"])
                run.no_file_count = int(checkpoint["no_file_count"])
                run.status = "partial"
                run.finished_at = self.clock()
                run.metrics = {
                    "page_size": page_size,
                    "total_editions": total_editions,
                    "next_start": checkpoint["next_start"],
                    "census_pages": len(staged_pages),
                    "mode": "revalidate_no_file" if revalidate_no_file else "backfill",
                }
                return BackfillOutcome(
                    historical_run_id,
                    run.status,
                    int(checkpoint["scanned_count"]),
                    int(checkpoint["no_file_count"]),
                    0,
                    True,
                    "Censo em progresso; edições ainda não foram persistidas",
                )
        if scan_phase == "validate":
            known_signature = checkpoint.get("page_signatures", {}).get(str(start))
            if known_signature != page_signature:
                return self._historical_page_error(
                    historical_run_id,
                    f"Censo do portal divergiu durante validação no offset {start}; "
                    "identidades preservadas para revisão",
                )
            with self.session_factory.begin() as session:
                run = session.get(CollectionRun, historical_run_id, with_for_update=True)
                assert run is not None
                checkpoint = dict(run.checkpoint or {})
                next_start = start + page_size
                if next_start > total_editions:
                    validation_pass = int(checkpoint.get("validation_pass", 0)) + 1
                    if validation_pass < 2:
                        checkpoint["validation_pass"] = validation_pass
                        checkpoint["validation_start"] = 1
                    else:
                        checkpoint["validation_pass"] = validation_pass
                        checkpoint["scan_phase"] = "ingest"
                        checkpoint["ingest_start"] = 1
                else:
                    checkpoint["validation_start"] = next_start
                run.checkpoint = checkpoint
                run.status = "partial"
                run.finished_at = self.clock()
                metrics = dict(run.metrics or {})
                metrics["validation_pass"] = int(checkpoint.get("validation_pass", 0)) + 1
                metrics["validation_start"] = int(checkpoint.get("validation_start", 1))
                run.metrics = metrics
                return BackfillOutcome(
                    historical_run_id,
                    run.status,
                    int(checkpoint["scanned_count"]),
                    int(checkpoint["no_file_count"]),
                    0,
                    True,
                    "Censo validado em progresso; checkpoint retomável",
                )

        # The portal groups by month and may sort dates ascending inside each
        # group. Reverse each bounded block and preserve DOM order for exact ties.
        ordered_editions = sorted(
            enumerate(editions),
            key=lambda item: (
                item[1].publication_date,
                _edition_number(item[1].number),
                -item[0],
            ),
            reverse=True,
        )
        requests: list[FetchRequest] = []
        ambiguous: list[str] = list(checkpoint.get("ambiguous_files", []))
        duplicate_counts: dict[str, int] = dict(checkpoint.get("duplicate_counts", {}))
        no_file_count = int(checkpoint["no_file_count"])
        candidate_duplicate_groups: dict[str, list[list[tuple[str, str]]]] = (
            _candidate_duplicate_groups(checkpoint.get("census_pages", {}))
            if scan_phase == "ingest"
            else {}
        )
        try:
            with self.session_factory.begin() as session:
                ambiguous_duplicate_groups = set(checkpoint.get("duplicate_review_groups", []))
                if scan_phase == "ingest" and not checkpoint.get("duplicate_review_checked"):
                    for (
                        duplicate_identity,
                        candidate_signatures,
                    ) in candidate_duplicate_groups.items():
                        if len(candidate_signatures) < 2:
                            continue
                        existing_issues = [
                            repository.get_issue_by_identity(
                                session,
                                source_id=source_id,
                                year=int(duplicate_identity.split(":", 2)[0]),
                                number=int(duplicate_identity.split(":", 2)[1]),
                                publication_date=date.fromisoformat(
                                    duplicate_identity.split(":", 2)[2]
                                ),
                                dup_seq=dup_seq,
                            )
                            for dup_seq in range(len(candidate_signatures))
                        ]
                        if not any(existing_issues):
                            continue
                        if any(
                            issue is not None
                            and repository.current_document_identities(session, issue.id)
                            != candidate_signature
                            for issue, candidate_signature in zip(
                                existing_issues, candidate_signatures, strict=True
                            )
                        ):
                            ambiguous_duplicate_groups.add(duplicate_identity)
                    checkpoint["duplicate_review_groups"] = sorted(ambiguous_duplicate_groups)
                    checkpoint["duplicate_review_checked"] = True
                for _, edition in ordered_editions:
                    number = _edition_number(edition.number)
                    identity = f"{edition.year}:{number}:{edition.publication_date.isoformat()}"
                    dup_seq = int(duplicate_counts.get(identity, 0))
                    duplicate_counts[identity] = dup_seq + 1
                    if identity in ambiguous_duplicate_groups:
                        marker = f"identity={identity}; reason=duplicate_rows_require_review"
                        if marker not in ambiguous:
                            ambiguous.append(marker)
                        continue
                    issue = repository.get_issue_by_identity(
                        session,
                        source_id=source_id,
                        year=edition.year,
                        number=number,
                        publication_date=edition.publication_date,
                        dup_seq=dup_seq,
                    )
                    existed_no_file = issue is not None and issue.status == "no_file"
                    issue = repository.upsert_issue(
                        session,
                        source_id=source_id,
                        edition_key=(
                            f"{source_code}:{edition.year}:{number}:"
                            f"{edition.publication_date.isoformat()}:{dup_seq}"
                        ),
                        year=edition.year,
                        number=number,
                        publication_date=edition.publication_date,
                        dup_seq=dup_seq,
                        issue_type=_issue_type(edition.files),
                        file_count=len(edition.files),
                        now=self.clock(),
                    )
                    if not edition.files:
                        if scan_phase != "ingest":
                            no_file_count += 1
                        if revalidate_no_file and existed_no_file:
                            issue.last_revalidated_at = self.clock()
                            issue.revalidation_count += 1
                    for ordinal, portal_file in enumerate(edition.files, start=1):
                        if repository.has_current_portal_file(
                            session, issue.id, portal_file.portal_hash
                        ):
                            continue
                        matching_keys = repository.current_file_keys_for_name(
                            session, issue.id, portal_file.name
                        )
                        if len(matching_keys) > 1:
                            ambiguous.append(
                                f"issue={issue.id}; filename={portal_file.name!r}; "
                                "reason=multiple_current_documents"
                            )
                            continue
                        if not matching_keys and repository.has_current_documents(
                            session, issue.id
                        ):
                            ambiguous.append(
                                f"issue={issue.id}; filename={portal_file.name!r}; "
                                "reason=unmatched_filename_requires_review"
                            )
                            continue
                        requests.append(
                            FetchRequest(
                                issue_id=issue.id,
                                portal_file_hash=portal_file.portal_hash.lower(),
                                original_filename=portal_file.name,
                                file_key=(matching_keys[0] if matching_keys else None)
                                or portal_file.portal_hash.lower(),
                                file_role=_file_role(portal_file.name),
                                file_ordinal=ordinal,
                                publication_date=edition.publication_date,
                                collection_run_id=historical_run_id,
                            )
                        )
                checkpoint["duplicate_counts"] = duplicate_counts
                was_scan_done = bool(checkpoint.get("scan_done"))
                if scan_phase not in {"ingest", "done"} and not was_scan_done:
                    page_signatures = dict(checkpoint.get("page_signatures", {}))
                    page_signatures[str(start)] = page_signature
                    checkpoint["page_signatures"] = page_signatures
                if scan_phase not in {"ingest", "done"}:
                    checkpoint["scanned_count"] = int(checkpoint["scanned_count"]) + len(editions)
                    checkpoint["no_file_count"] = no_file_count
                census_finished = was_scan_done or start + page_size > total_editions
                scan_done = was_scan_done
                pending_requests = list(checkpoint["fetch_requests"]) + [
                    _serialize_request(request) for request in requests
                ]
                if census_finished:
                    pending_requests.sort(
                        key=lambda item: str(item.get("publication_date") or ""),
                        reverse=True,
                    )
                checkpoint["fetch_requests"] = pending_requests
                states = dict(checkpoint.get("fetch_states", {}))
                for request in requests:
                    states.setdefault(_request_key(request), {"status": "pending"})
                checkpoint["fetch_states"] = states
                checkpoint["ambiguous_files"] = ambiguous
                if scan_phase == "ingest":
                    next_ingest_start = start + page_size
                    if next_ingest_start > total_editions:
                        checkpoint["scan_phase"] = "done"
                        checkpoint["scan_done"] = True
                        checkpoint["census_pages"] = {}
                    else:
                        checkpoint["ingest_start"] = next_ingest_start
                        checkpoint["scan_done"] = False
                else:
                    checkpoint["next_start"] = start + page_size
                    checkpoint["scan_done"] = scan_done
                if census_finished and scan_phase == "scan" and not was_scan_done:
                    checkpoint["scan_phase"] = "validate"
                    checkpoint["validation_start"] = 1
                    checkpoint["validation_pass"] = 0
                run = session.get(CollectionRun, historical_run_id, with_for_update=True)
                assert run is not None
                run.checkpoint = checkpoint
                run.discovered_count = int(checkpoint["scanned_count"])
                run.no_file_count = no_file_count
                run.error_count = len(ambiguous)
                run.metrics = {
                    "page_size": page_size,
                    "total_editions": total_editions,
                    "next_start": checkpoint["next_start"],
                    "pending_fetches": len(checkpoint["fetch_requests"])
                    - len(checkpoint["queued_fetch_keys"]),
                    "ambiguous_files": len(ambiguous),
                    "mode": "revalidate_no_file" if revalidate_no_file else "backfill",
                }
        except Exception as exc:
            return self._historical_page_error(
                historical_run_id, _safe_error_summary(run_type, exc)
            )

        queued = 0
        if enqueue_fetch is not None and checkpoint.get("scan_done"):
            states = dict(checkpoint.get("fetch_states", {}))
            for request_data in checkpoint["fetch_requests"]:
                request = _deserialize_request(request_data)
                if request.collection_run_id is None:
                    request = replace(request, collection_run_id=historical_run_id)
                key = _request_key(request)
                state = dict(states.get(key, {"status": "pending"}))
                if state.get("status") == "complete" or not _fetch_state_due(state, self.clock()):
                    continue
                if queued >= batch_size:
                    break
                try:
                    enqueue_fetch(request)
                except Exception:
                    break
                self._mark_fetch_enqueued(historical_run_id, request)
                state.update(status="queued", queued_at=self.clock().isoformat())
                state.pop("retry_at", None)
                states[key] = state
                queued += 1

        with self.session_factory.begin() as session:
            run = session.get(CollectionRun, historical_run_id, with_for_update=True)
            assert run is not None
            checkpoint = dict(run.checkpoint or {})
            states = checkpoint.get("fetch_states", {})
            pending = sum(
                states.get(_request_key(_deserialize_request(item)), {}).get("status") == "pending"
                for item in checkpoint.get("fetch_requests", [])
            )
            inflight = sum(
                states.get(_request_key(_deserialize_request(item)), {}).get("status") == "queued"
                for item in checkpoint.get("fetch_requests", [])
            )
            incomplete = pending + inflight
            ambiguous = checkpoint.get("ambiguous_files", [])
            complete = bool(checkpoint.get("scan_done")) and incomplete == 0 and not ambiguous
            run.status = "succeeded" if complete else "partial"
            run.finished_at = self.clock()
            run.error_summary = (
                "Arquivos ambíguos; associação de versões requer revisão"
                if ambiguous
                else "Enfileiramento pendente; o checkpoint será retomado"
                if pending
                else "Downloads enfileirados aguardando confirmação persistida"
                if inflight
                else None
            )
            metrics = dict(run.metrics or {})
            metrics["pending_fetches"] = pending
            metrics["inflight_fetches"] = inflight
            run.metrics = metrics
            outcome = BackfillOutcome(
                run_id=historical_run_id,
                status=run.status,
                scanned_count=int(checkpoint["scanned_count"]),
                no_file_count=int(checkpoint["no_file_count"]),
                queued_fetches=queued,
                has_more=not bool(checkpoint["scan_done"]) or pending > 0,
                error=run.error_summary,
                inflight_fetches=inflight,
            )
        return outcome

    def _save_historical_checkpoint(self, run_id: UUID, checkpoint: dict[str, Any]) -> None:
        with self.session_factory.begin() as session:
            run = session.get(CollectionRun, run_id, with_for_update=True)
            if run is not None:
                run.checkpoint = checkpoint

    def _historical_page_error(self, run_id: UUID, message: str) -> BackfillOutcome:
        safe_message = message[:240]
        with self.session_factory.begin() as session:
            run = session.get(CollectionRun, run_id, with_for_update=True)
            if run is None:
                raise LookupError("historical collection run not found")
            run.status = "partial"
            run.finished_at = self.clock()
            run.error_count = max(1, run.error_count)
            run.error_summary = safe_message
            checkpoint = dict(run.checkpoint or {})
            run.checkpoint = checkpoint
            return BackfillOutcome(
                run_id,
                "partial",
                int(checkpoint.get("scanned_count", 0)),
                int(checkpoint.get("no_file_count", 0)),
                0,
                False,
                safe_message,
            )

    def _mark_fetch_enqueued(self, run_id: UUID, request: FetchRequest) -> None:
        with self.session_factory.begin() as session:
            run = session.get(CollectionRun, run_id, with_for_update=True)
            if run is None:
                return
            checkpoint = dict(run.checkpoint or {})
            key = _request_key(request)
            queued_keys = list(checkpoint.get("queued_fetch_keys", []))
            if key not in queued_keys:
                queued_keys.append(key)
            checkpoint["queued_fetch_keys"] = queued_keys
            states = dict(checkpoint.get("fetch_states", {}))
            state = dict(states.get(key, {"status": "pending"}))
            # A fast worker can finish between broker acceptance and this DB write.
            if state.get("status") != "complete":
                state.update(status="queued", queued_at=self.clock().isoformat())
                state.pop("retry_at", None)
            states[key] = state
            checkpoint["fetch_states"] = states
            run.checkpoint = checkpoint
            _sync_fetch_outbox_run(run, self.clock())

    def _mark_fetch_complete_in_session(
        self, session: Session, run_id: UUID | None, request_key: str | None
    ) -> None:
        if run_id is None or not request_key:
            return
        run = session.get(CollectionRun, run_id, with_for_update=True)
        if run is None:
            return
        checkpoint = dict(run.checkpoint or {})
        states = dict(checkpoint.get("fetch_states", {}))
        state = dict(states.get(request_key, {}))
        state.update(status="complete", completed_at=self.clock().isoformat())
        state.pop("retry_at", None)
        states[request_key] = state
        checkpoint["fetch_states"] = states
        completed_keys = list(checkpoint.get("completed_fetch_keys", []))
        if request_key not in completed_keys:
            completed_keys.append(request_key)
        checkpoint["completed_fetch_keys"] = completed_keys
        run.checkpoint = checkpoint
        _sync_fetch_outbox_run(run, self.clock())

    def _mark_fetch_pending(
        self, run_id: UUID | None, request_key: str | None, reason: str
    ) -> None:
        if run_id is None or not request_key:
            return
        with self.session_factory.begin() as session:
            run = session.get(CollectionRun, run_id, with_for_update=True)
            if run is None:
                return
            checkpoint = dict(run.checkpoint or {})
            states = dict(checkpoint.get("fetch_states", {}))
            state = dict(states.get(request_key, {}))
            state.update(
                status="pending",
                last_error=reason,
                retry_at=(self.clock() + timedelta(seconds=30)).isoformat(),
            )
            states[request_key] = state
            checkpoint["fetch_states"] = states
            run.checkpoint = checkpoint
            _sync_fetch_outbox_run(run, self.clock())

    def _refresh_dispatch_status(self, run_id: UUID) -> None:
        with self.session_factory.begin() as session:
            run = session.get(CollectionRun, run_id, with_for_update=True)
            if run is None:
                return
            _sync_fetch_outbox_run(run, self.clock())

    def _get_run_status(self, run_id: UUID) -> str:
        with self.session_factory() as session:
            run = session.get(CollectionRun, run_id)
            if run is None:
                raise LookupError("collection run not found")
            return run.status

    def fetch_document(
        self,
        issue_id: UUID | str,
        portal_file_hash: str,
        *,
        original_filename: str = "",
        file_key: str | None = None,
        file_role: str | None = None,
        file_ordinal: int = 1,
        parent_run_id: UUID | str | None = None,
        parent_request_key: str | None = None,
    ) -> FetchOutcome:
        issue_id = UUID(str(issue_id))
        portal_file_hash = portal_file_hash.lower()
        if not _PORTAL_HASH_RE.fullmatch(portal_file_hash):
            raise ValueError("portal_file_hash must be a 32-character hexadecimal hash")
        file_key = file_key or portal_file_hash
        role = file_role or _file_role(original_filename)
        parent_id = UUID(str(parent_run_id)) if parent_run_id is not None else None
        expected_parent_key = f"{issue_id}:{file_key}:{portal_file_hash}"
        if parent_request_key is not None and parent_request_key != expected_parent_key:
            raise ValueError("parent_request_key does not match the requested file identity")
        if parent_id is not None and parent_request_key is None:
            raise ValueError("parent_request_key is required with parent_run_id")

        with self.session_factory.begin() as session:
            issue = repository.get_issue_with_source(session, issue_id)
            if issue is None:
                raise LookupError("gazette issue not found")
            source = repository.get_source(session, issue.source_id)
            if source is None:
                raise LookupError("collector source not found")
            source_id = source.id
            base_url = source.base_url
            run = repository.create_run(session, source_id, "fetch", self.clock())
            run_id = run.id
            issue_year = issue.year
            issue_number = issue.number
            issue_date = issue.publication_date
            current = repository.get_current_document(session, issue.id, file_key)
            if current and current.portal_file_hash == portal_file_hash:
                repository.finish_run(
                    session,
                    run_id,
                    status="skipped",
                    now=self.clock(),
                    metrics={"reason": "portal_file_already_current"},
                )
                self._mark_fetch_complete_in_session(session, parent_id, parent_request_key)
                return FetchOutcome(
                    run_id, "skipped", current.id, current.sha256, current.storage_uri
                )
            if issue.status in {"discovered", "no_file", "failed", "fetched", "fetching"}:
                issue.status = "fetching"

        try:
            with self.portal_factory(
                base_url=base_url,
                user_agent=self.user_agent,
                request_coordinator=self.request_coordinator,
            ) as portal:
                # A historical issue may lie beyond the first 140 rows. Verify
                # membership in the same HTTP session across bounded grid pages.
                listed_editions = portal.list_all(page_size=500)
                if not any(
                    _edition_number(edition.number) == issue_number
                    and edition.publication_date == issue_date
                    and any(file.portal_hash.lower() == portal_file_hash for file in edition.files)
                    for edition in listed_editions
                ):
                    raise PortalError("requested portal hash is no longer listed for this issue")
                pdf_content = portal.download(
                    portal_file_hash,
                    max_bytes=self.max_download_bytes,
                )

            issue_key = f"edicao={issue_number}-{issue_date.isoformat()}-{issue_id}"
            blob = self.blob_store.put_if_absent(
                pdf_content,
                year=issue_year,
                issue_key=issue_key,
            )

            with self.session_factory.begin() as session:
                issue = repository.get_issue_with_source(session, issue_id)
                if issue is None:
                    raise LookupError("gazette issue disappeared during fetch")
                current = repository.get_current_document(session, issue.id, file_key)
                same_hash = repository.get_document_by_sha(session, issue.id, blob.sha256)
                if current and current.sha256 == blob.sha256:
                    current.portal_file_hash = portal_file_hash
                    current.original_filename = original_filename or current.original_filename
                    document = current
                elif same_hash is not None:
                    if current is not None and current.id != same_hash.id:
                        current.is_current = False
                    same_hash.is_current = True
                    same_hash.file_key = file_key
                    same_hash.portal_file_hash = portal_file_hash
                    document = same_hash
                else:
                    supersedes_id = current.id if current is not None else None
                    if current is not None:
                        current.is_current = False
                    document = Document(
                        gazette_issue_id=issue.id,
                        file_key=file_key,
                        portal_file_hash=portal_file_hash,
                        sha256=blob.sha256,
                        storage_uri=blob.storage_uri,
                        original_filename=original_filename or None,
                        file_role=role,
                        file_ordinal=file_ordinal,
                        media_type=blob.mime_type,
                        bytes=blob.size_bytes,
                        page_count=blob.page_count,
                        fetched_at=self.clock(),
                        status="verified",
                        source_url=None,
                        source_url_status="unavailable",
                        is_current=True,
                        supersedes_document_id=supersedes_id,
                    )
                    session.add(document)
                    session.flush()

                current_count = repository.count_current_documents(session, issue.id)
                issue.file_count = max(issue.file_count, current_count)
                if current_count >= issue.file_count:
                    issue.status = "fetched"
                repository.finish_run(
                    session,
                    run_id,
                    status="succeeded",
                    now=self.clock(),
                    fetched_count=1,
                    metrics={"sha256": blob.sha256, "size_bytes": blob.size_bytes},
                )
                self._mark_fetch_complete_in_session(session, parent_id, parent_request_key)
                document_id = document.id
            return FetchOutcome(run_id, "succeeded", document_id, blob.sha256, blob.storage_uri)
        except Exception as exc:
            summary = self._fail_run(
                run_id,
                "fetch",
                exc,
                issue_id=issue_id,
                parent_run_id=parent_id,
                parent_request_key=parent_request_key,
            )
            raise CollectorExecutionError(summary) from None

    def _fail_run(
        self,
        run_id: UUID,
        stage: str,
        exc: Exception,
        *,
        issue_id: UUID | None = None,
        parent_run_id: UUID | None = None,
        parent_request_key: str | None = None,
    ) -> str:
        summary = _safe_error_summary(stage, exc)
        with self.session_factory.begin() as session:
            repository.finish_run(
                session,
                run_id,
                status="failed",
                now=self.clock(),
                error_count=1,
                error_summary=summary,
            )
            if issue_id is not None:
                issue = repository.get_issue_with_source(session, issue_id)
                if issue is not None and issue.status == "fetching":
                    issue.status = "failed"
            if parent_run_id is not None and parent_request_key is not None:
                parent = session.get(CollectionRun, parent_run_id, with_for_update=True)
                if parent is not None:
                    checkpoint = dict(parent.checkpoint or {})
                    states = dict(checkpoint.get("fetch_states", {}))
                    state = dict(states.get(parent_request_key, {}))
                    state.update(
                        status="pending",
                        last_error=summary,
                        retry_at=(self.clock() + timedelta(seconds=30)).isoformat(),
                    )
                    states[parent_request_key] = state
                    checkpoint["fetch_states"] = states
                    parent.checkpoint = checkpoint
                    _sync_fetch_outbox_run(parent, self.clock())
        return summary


def _edition_number(value: str) -> int:
    try:
        number = int(value.strip())
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("portal returned an invalid edition number") from exc
    if number <= 0:
        raise ValueError("portal returned a non-positive edition number")
    return number


def _page_signature(editions: list[Edition]) -> str:
    """Hash ordered portal rows and file identities, ignoring file DOM order."""
    rows = [
        {
            "year": edition.year,
            "number": _edition_number(edition.number),
            "date": edition.publication_date.isoformat(),
            "files": sorted(
                (item.portal_hash.lower(), item.name.casefold()) for item in edition.files
            ),
        }
        for edition in editions
    ]
    canonical = json.dumps(rows, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _serialize_edition(edition: Edition) -> dict[str, Any]:
    return {
        "number": edition.number,
        "publication_date": edition.publication_date.isoformat(),
        "files": [{"name": item.name, "portal_hash": item.portal_hash} for item in edition.files],
    }


def _deserialize_edition(item: dict[str, Any]) -> Edition:
    return Edition(
        number=str(item["number"]),
        publication_date=date.fromisoformat(str(item["publication_date"])),
        files=tuple(
            PortalFile(str(file_item["name"]), str(file_item["portal_hash"]))
            for file_item in item.get("files", [])
        ),
    )


def _candidate_duplicate_groups(
    pages: dict[str, list[dict[str, Any]]],
) -> dict[str, list[list[tuple[str, str]]]]:
    groups: dict[str, list[list[tuple[str, str]]]] = defaultdict(list)
    for page_offset in sorted(pages, key=int):
        editions = [_deserialize_edition(item) for item in pages[page_offset]]
        ordered = sorted(
            enumerate(editions),
            key=lambda item: (
                item[1].publication_date,
                _edition_number(item[1].number),
                -item[0],
            ),
            reverse=True,
        )
        for _, edition in ordered:
            identity = (
                f"{edition.year}:{_edition_number(edition.number)}:"
                f"{edition.publication_date.isoformat()}"
            )
            groups[identity].append(
                sorted((item.portal_hash.lower(), item.name.casefold()) for item in edition.files)
            )
    return dict(groups)


def _issue_type(files: tuple[PortalFile, ...]) -> str:
    name = " ".join(file.name.upper() for file in files)
    if "EXTRAORDIN" in name:
        return "extraordinary"
    if "SUPLEMENT" in name:
        return "supplement"
    return "ordinary"


def _file_role(filename: str) -> str:
    name = filename.upper()
    if "ANEXO" in name:
        return "annex"
    if "PARTE" in name:
        return "part"
    return "main"


def _safe_error_summary(stage: str, exc: Exception) -> str:
    # Store only a stable class label, never exception text, headers, bodies or URLs.
    if isinstance(exc, PdfValidationError):
        category = "PdfValidationError"
    else:
        category = type(exc).__name__
    return f"Falha em {stage} ({category})"


def _request_key(request: FetchRequest) -> str:
    return request.checkpoint_key


def _serialize_request(request: FetchRequest) -> dict[str, Any]:
    return {
        "issue_id": str(request.issue_id),
        "portal_file_hash": request.portal_file_hash,
        "original_filename": request.original_filename,
        "file_key": request.file_key,
        "file_role": request.file_role,
        "file_ordinal": request.file_ordinal,
        "publication_date": (
            request.publication_date.isoformat() if request.publication_date else None
        ),
        "collection_run_id": str(request.collection_run_id) if request.collection_run_id else None,
    }


def _deserialize_request(item: dict[str, Any]) -> FetchRequest:
    return FetchRequest(
        issue_id=UUID(str(item["issue_id"])),
        portal_file_hash=str(item["portal_file_hash"]),
        original_filename=str(item["original_filename"]),
        file_key=str(item["file_key"]),
        file_role=str(item["file_role"]),
        file_ordinal=int(item["file_ordinal"]),
        publication_date=(
            date.fromisoformat(str(item["publication_date"]))
            if item.get("publication_date")
            else None
        ),
        collection_run_id=(
            UUID(str(item["collection_run_id"])) if item.get("collection_run_id") else None
        ),
    )


def _fetch_state_due(state: dict[str, Any], now: datetime) -> bool:
    status = state.get("status", "pending")
    if status == "complete":
        return False
    if status == "pending":
        retry_at = state.get("retry_at")
        if retry_at:
            parsed = datetime.fromisoformat(str(retry_at))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed <= now
        return True
    if status == "queued":
        queued_at = state.get("queued_at")
        if not queued_at:
            return True
        parsed = datetime.fromisoformat(str(queued_at))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return (now - parsed).total_seconds() >= _FETCH_RECOVERY_SECONDS
    return True


def _sync_fetch_outbox_run(run: CollectionRun, now: datetime) -> None:
    checkpoint = dict(run.checkpoint or {})
    requests = checkpoint.get("fetch_requests", [])
    states = dict(checkpoint.get("fetch_states", {}))
    queued_keys = set(checkpoint.get("queued_fetch_keys", []))
    pending = 0
    inflight = 0
    completed = 0
    failed = 0
    for item in requests:
        key = _request_key(_deserialize_request(item))
        state = states.get(key)
        if state is None:
            state = {"status": "queued" if key in queued_keys else "pending"}
        status = state.get("status")
        if status == "complete":
            completed += 1
        elif status == "queued":
            inflight += 1
        else:
            pending += 1
            failed += int(bool(state.get("last_error")))
    ambiguous = checkpoint.get("ambiguous_files", [])
    scan_done = bool(checkpoint.get("scan_done", True))
    run.status = (
        "succeeded" if scan_done and pending == 0 and inflight == 0 and not ambiguous else "partial"
    )
    run.finished_at = now
    run.error_count = len(ambiguous) + failed
    run.error_summary = (
        "Arquivos ambíguos; associação de versões requer revisão"
        if ambiguous
        else "Downloads enfileirados aguardando confirmação persistida"
        if inflight
        else "Enfileiramento pendente; o checkpoint será retomado"
        if pending
        else None
    )
    metrics = dict(run.metrics or {})
    metrics["pending_fetches"] = pending
    metrics["inflight_fetches"] = inflight
    metrics["completed_fetches"] = completed
    run.metrics = metrics
