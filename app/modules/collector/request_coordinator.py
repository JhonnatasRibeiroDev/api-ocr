"""Redis-backed request spacing and circuit state shared by collector processes."""

from __future__ import annotations

import logging
import secrets
import time
from collections.abc import Callable

import redis

from app.modules.collector.portal import (
    PortalCircuitOpen,
    PortalError,
    is_representable_block,
)

logger = logging.getLogger(__name__)

# Sentinel returned by the acquire script when a persistent block is active.
_PERSISTENT_BLOCK_CODE = -2

_ACQUIRE_SCRIPT = """
if redis.call('EXISTS', KEYS[4]) == 1 then
    return -2
end
local now = tonumber(ARGV[1])
local blocked_until = tonumber(redis.call('GET', KEYS[3]) or '0')
if blocked_until > now then
    return -(blocked_until - now)
end
local lock_ttl = redis.call('PTTL', KEYS[1])
if lock_ttl > 0 then
    return lock_ttl
end
local next_request = tonumber(redis.call('GET', KEYS[2]) or '0')
if next_request > now then
    return next_request - now
end
redis.call('SET', KEYS[1], ARGV[2], 'PX', ARGV[3])
return 0
"""

_RELEASE_SCRIPT = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    redis.call('DEL', KEYS[1])
    local now = tonumber(ARGV[2])
    local candidate = now + tonumber(ARGV[3])
    local existing = tonumber(redis.call('GET', KEYS[2]) or '0')
    if candidate > existing then
        redis.call('SET', KEYS[2], candidate, 'PX', math.max(60000, tonumber(ARGV[3]) + 60000))
    end
    return 1
end
return 0
"""

_BLOCK_SCRIPT = """
local now = tonumber(ARGV[1])
local candidate = now + tonumber(ARGV[2])
local existing = tonumber(redis.call('GET', KEYS[1]) or '0')
if candidate > existing then
    redis.call('SET', KEYS[1], candidate, 'PX', tonumber(ARGV[2]))
end
return math.max(candidate, existing) - now
"""

_FAILURE_SCRIPT = """
local failures = redis.call('INCR', KEYS[1])
redis.call('EXPIRE', KEYS[1], 3600)
if failures >= tonumber(ARGV[2]) then
    local now = tonumber(ARGV[1])
    local candidate = now + tonumber(ARGV[3])
    local existing = tonumber(redis.call('GET', KEYS[2]) or '0')
    if candidate > existing then
        redis.call('SET', KEYS[2], candidate, 'PX', tonumber(ARGV[3]))
    end
end
return failures
"""

_UNLOCK_SCRIPT = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""


class RedisPortalCoordinator:
    """Serializes portal requests and shares delay/failure state across workers.

    The request lease is acquired before HTTP I/O and released after the response
    body is consumed. Waiting happens in this object, outside all DB sessions.
    """

    def __init__(
        self,
        client: redis.Redis,
        *,
        scope: str = "alepi",
        lock_ttl_seconds: float = 360,
        failure_threshold: int = 5,
        circuit_seconds: float = 900,
        clock: Callable[[], float] = time.time,
        sleeper: Callable[[float], None] = time.sleep,
        poll_seconds: float = 0.25,
    ) -> None:
        if lock_ttl_seconds <= 0 or failure_threshold <= 0 or circuit_seconds <= 0:
            raise ValueError("coordinator limits must be positive")
        self.client = client
        self.prefix = f"argos:collector:{scope}"
        self.lock_key = f"{self.prefix}:request-lock"
        self.next_key = f"{self.prefix}:next-request-ms"
        self.blocked_key = f"{self.prefix}:blocked-until-ms"
        self.failures_key = f"{self.prefix}:consecutive-failures"
        # No TTL on purpose: only release_persistent_block() removes it.
        self.persistent_key = f"{self.prefix}:blocked-persistent"
        self.lock_ttl_ms = max(1, int(lock_ttl_seconds * 1000))
        self.failure_threshold = failure_threshold
        self.circuit_ms = max(1, int(circuit_seconds * 1000))
        self.clock = clock
        self.sleeper = sleeper
        self.poll_seconds = max(0.01, poll_seconds)
        self._token: str | None = None

    @classmethod
    def from_url(cls, url: str, **kwargs) -> RedisPortalCoordinator:
        client = redis.Redis.from_url(
            url,
            socket_connect_timeout=5,
            socket_timeout=5,
            health_check_interval=30,
        )
        return cls(client, **kwargs)

    def acquire(self) -> None:
        if self._token is not None:
            raise RuntimeError("portal request slot already acquired")
        token = secrets.token_hex(16)
        while True:
            now_ms = int(self.clock() * 1000)
            try:
                wait_ms = int(
                    self.client.eval(
                        _ACQUIRE_SCRIPT,
                        4,
                        self.lock_key,
                        self.next_key,
                        self.blocked_key,
                        self.persistent_key,
                        now_ms,
                        token,
                        self.lock_ttl_ms,
                    )
                )
            except redis.RedisError:
                raise PortalError(
                    "Redis indisponível para controlar a cortesia do portal"
                ) from None
            if wait_ms == 0:
                self._token = token
                return
            if wait_ms == _PERSISTENT_BLOCK_CODE:
                raise PortalCircuitOpen(
                    "Circuito compartilhado bloqueado até liberação administrativa explícita"
                )
            if wait_ms < 0:
                remaining = -wait_ms / 1000
                raise PortalCircuitOpen(f"Circuito compartilhado aberto por mais {remaining:.1f}s")
            self.sleeper(min(wait_ms / 1000, self.poll_seconds))

    def release(self, delay_seconds: float) -> None:
        token = self._token
        if token is None:
            return
        self._token = None
        now_ms = int(self.clock() * 1000)
        delay_ms = max(0, int(delay_seconds * 1000))
        try:
            self.client.eval(
                _RELEASE_SCRIPT,
                2,
                self.lock_key,
                self.next_key,
                token,
                now_ms,
                delay_ms,
            )
        except redis.RedisError:
            # The lease expires if Redis is unavailable during release. Fail
            # closed so a task cannot send another request without coordination.
            raise PortalError("Redis indisponível ao liberar a cortesia do portal") from None

    def record_success(self) -> None:
        try:
            self.client.delete(self.failures_key)
        except redis.RedisError:
            raise PortalError("Redis indisponível para atualizar o circuito do portal") from None

    def record_failure(self) -> None:
        now_ms = int(self.clock() * 1000)
        try:
            self.client.eval(
                _FAILURE_SCRIPT,
                2,
                self.failures_key,
                self.blocked_key,
                now_ms,
                self.failure_threshold,
                self.circuit_ms,
            )
        except redis.RedisError:
            raise PortalError("Redis indisponível para atualizar o circuito do portal") from None

    def open_circuit(self, duration_seconds: float) -> None:
        """Open the shared circuit for a finite duration, or persist it until released.

        Non-finite or longer-than-representable durations fail closed: the block has
        no expiry and stays until release_persistent_block() is called.
        """
        now_ms = int(self.clock() * 1000)
        if not is_representable_block(duration_seconds):
            self._set_persistent_block(now_ms, "portal_retry_after_not_representable")
            return
        duration_ms = max(1, int(duration_seconds * 1000))
        try:
            self.client.eval(
                _BLOCK_SCRIPT,
                1,
                self.blocked_key,
                now_ms,
                duration_ms,
            )
        except redis.RedisError:
            raise PortalError("Redis indisponível ao abrir o circuito do portal") from None

    def _set_persistent_block(self, now_ms: int, reason: str) -> None:
        try:
            # NX keeps the first timestamp; repeated 403/429 responses do not rewrite it.
            self.client.set(self.persistent_key, f"{now_ms}:{reason}", nx=True)
        except redis.RedisError:
            raise PortalError("Redis indisponível ao abrir o circuito do portal") from None

    def persistent_block_active(self) -> bool:
        try:
            return bool(self.client.exists(self.persistent_key))
        except redis.RedisError:
            raise PortalError("Redis indisponível para consultar o circuito do portal") from None

    def release_persistent_block(self, *, actor: str, reason: str) -> bool:
        """Administrative release of a persistent block; requires who and why for the audit log."""
        if not actor.strip() or not reason.strip():
            raise ValueError("actor and reason are required to release a persistent block")
        try:
            released = bool(self.client.delete(self.persistent_key))
        except redis.RedisError:
            raise PortalError("Redis indisponível para liberar o circuito do portal") from None
        logger.warning(
            "portal_persistent_block_released",
            extra={"actor": actor, "reason": reason, "released": released},
        )
        return released

    def circuit_is_open(self) -> bool:
        """Read only the shared breaker state; return no keys or timestamps to callers."""
        if self.persistent_block_active():
            return True
        try:
            blocked_until = self.client.get(self.blocked_key)
        except redis.RedisError:
            raise PortalError("Redis indisponível para consultar o circuito do portal") from None
        if blocked_until is None:
            return False
        try:
            return int(blocked_until) > int(self.clock() * 1000)
        except (TypeError, ValueError):
            raise PortalError("Estado do circuito do portal inválido") from None

    def close(self) -> None:
        self.client.close()

    def acquire_job_lock(self, name: str, *, ttl_seconds: int = 900) -> str | None:
        """Nonblocking lease for long jobs; the TTL recovers locks after worker loss."""
        token = secrets.token_hex(16)
        try:
            acquired = self.client.set(f"{self.prefix}:job:{name}", token, nx=True, ex=ttl_seconds)
        except redis.RedisError:
            raise RedisCoordinatorUnavailable(
                "Redis indisponível para coordenar tarefa histórica"
            ) from None
        return token if acquired else None

    def release_job_lock(self, name: str, token: str) -> None:
        try:
            self.client.eval(
                _UNLOCK_SCRIPT,
                1,
                f"{self.prefix}:job:{name}",
                token,
            )
        except redis.RedisError:
            raise RedisCoordinatorUnavailable("Redis indisponível ao liberar tarefa histórica") from None


class RedisCoordinatorUnavailable(PortalError):
    """A job lease could not be acquired or released because Redis is unavailable."""
