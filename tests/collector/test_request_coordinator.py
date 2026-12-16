"""Redis coordination tests use a disposable service and mocked HTTP only."""

from __future__ import annotations

import os
import time

import httpx
import pytest
from testcontainers.community.redis import RedisContainer

from app.modules.collector.portal import (
    PortalCircuitOpen,
    PortalClient,
    PortalRateLimited,
)
from app.modules.collector.request_coordinator import (
    RedisCoordinatorUnavailable,
    RedisPortalCoordinator,
)

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("ARGOS_DOCKER_TESTS") != "1",
        reason="Defina ARGOS_DOCKER_TESTS=1 para usar Redis descartável",
    ),
]


@pytest.fixture(scope="module")
def redis_url():
    with RedisContainer("redis:7.2-alpine") as redis:
        yield f"redis://{redis.get_container_host_ip()}:{redis.get_exposed_port(6379)}/0"


def _portal(redis_url, handler):
    client = httpx.Client(
        base_url="https://mock.invalid",
        transport=httpx.MockTransport(handler),
    )
    coordinator = RedisPortalCoordinator.from_url(redis_url, scope="portal-tests")
    portal = PortalClient(
        base_url="https://mock.invalid",
        user_agent="test-agent",
        client=client,
        request_coordinator=coordinator,
    )
    return portal, coordinator, client


def test_successive_portal_clients_share_request_spacing(redis_url):
    timestamps: list[float] = []

    def handler(_request):
        timestamps.append(time.monotonic())
        return httpx.Response(200, text="ok")

    first = _portal(redis_url, handler)
    second = _portal(redis_url, handler)
    try:
        first[0]._request("GET", "/one")
        second[0]._request("GET", "/two")
    finally:
        for portal, coordinator, client in (first, second):
            portal.close()
            coordinator.close()
            client.close()

    assert len(timestamps) == 2
    assert timestamps[1] - timestamps[0] >= 1.9


def test_block_from_one_client_stops_successive_client(redis_url):
    calls = 0

    def blocked_handler(_request):
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"Retry-After": "30"})

    first = _portal(redis_url, blocked_handler)
    second = _portal(redis_url, blocked_handler)
    try:
        with pytest.raises(PortalRateLimited):
            first[0]._request("GET", "/blocked")
        with pytest.raises(PortalCircuitOpen):
            second[0]._request("GET", "/blocked-again")
    finally:
        for portal, coordinator, client in (first, second):
            portal.close()
            coordinator.close()
            client.close()

    assert calls == 1


def test_long_job_lock_is_shared_and_nonblocking(redis_url):
    first = RedisPortalCoordinator.from_url(redis_url, scope="job-lock-tests")
    second = RedisPortalCoordinator.from_url(redis_url, scope="job-lock-tests")
    try:
        token = first.acquire_job_lock("backfill", ttl_seconds=30)
        assert token is not None
        assert second.acquire_job_lock("backfill", ttl_seconds=30) is None
        first.release_job_lock("backfill", token)
        second_token = second.acquire_job_lock("backfill", ttl_seconds=30)
        assert second_token is not None
        second.release_job_lock("backfill", second_token)
    finally:
        first.close()
        second.close()


def test_job_lock_redis_outage_is_distinguished_from_portal_circuit(redis_url, monkeypatch):
    coordinator = RedisPortalCoordinator.from_url(redis_url, scope="job-lock-outage-tests")

    def fail_set(*_args, **_kwargs):
        import redis

        raise redis.ConnectionError("simulated transient lock backend outage")

    monkeypatch.setattr(coordinator.client, "set", fail_set)
    try:
        with pytest.raises(RedisCoordinatorUnavailable):
            coordinator.acquire_job_lock("backfill")
    finally:
        coordinator.close()


DAY = 24 * 3600
T0 = 1_800_000_000.0


def _coordinator_at(redis_url, scope, now):
    return RedisPortalCoordinator.from_url(redis_url, scope=scope, clock=lambda: now[0])


def test_excessive_retry_after_is_persistent_past_seven_days_until_explicit_release(redis_url):
    scope = "persistent-block-tests"
    now = [T0]
    blocker = _coordinator_at(redis_url, scope, now)
    blocked_client = httpx.Client(
        base_url="https://mock.invalid",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(429, headers={"Retry-After": "1e20"})
        ),
    )
    portal = PortalClient(
        base_url="https://mock.invalid",
        user_agent="test-agent",
        client=blocked_client,
        request_coordinator=blocker,
    )
    try:
        with pytest.raises(PortalRateLimited) as exc:
            portal._request("GET", "/blocked")
        assert exc.value.persistent is True
        assert exc.value.requested_retry_after == 1e20
        # The persistent key has no TTL, so Redis never expires it on its own.
        assert blocker.client.ttl(blocker.persistent_key) == -1
    finally:
        portal.close()
        blocker.close()
        blocked_client.close()

    # Another instance, 8 days and 1000 years later, is still blocked.
    other = [T0 + 8 * DAY]
    later = _coordinator_at(redis_url, scope, other)
    try:
        with pytest.raises(PortalCircuitOpen):
            later.acquire()
        assert later.circuit_is_open() is True
        assert later.persistent_block_active() is True
        other[0] = T0 + 1000 * 365 * DAY
        with pytest.raises(PortalCircuitOpen):
            later.acquire()

        with pytest.raises(ValueError):
            later.release_persistent_block(actor=" ", reason="reviewed")
        with pytest.raises(PortalCircuitOpen):
            later.acquire()

        assert later.release_persistent_block(actor="ops-oncall", reason="portal confirmed") is True
        assert later.persistent_block_active() is False
        later.acquire()
        later.release(0)
    finally:
        later.close()


def test_nan_and_infinite_shared_blocks_are_persistent_not_exceptions(redis_url):
    now = [T0]
    coordinator = _coordinator_at(redis_url, "persistent-nan-tests", now)
    try:
        coordinator.open_circuit(float("nan"))
        assert coordinator.persistent_block_active() is True
        coordinator.open_circuit(float("inf"))
        now[0] = T0 + 10**6 * DAY
        assert coordinator.circuit_is_open() is True
        with pytest.raises(PortalCircuitOpen):
            coordinator.acquire()
        coordinator.release_persistent_block(actor="ops", reason="cleanup test")
    finally:
        coordinator.close()


def test_finite_representable_block_is_exact_and_expires_on_schedule(redis_url):
    now = [T0]
    coordinator = _coordinator_at(redis_url, "finite-block-tests", now)
    try:
        coordinator.open_circuit(30 * DAY)
        assert coordinator.persistent_block_active() is False
        now[0] = T0 + 29 * DAY
        with pytest.raises(PortalCircuitOpen):
            coordinator.acquire()
        now[0] = T0 + 30 * DAY + 1
        coordinator.acquire()
        coordinator.release(0)
    finally:
        coordinator.close()
