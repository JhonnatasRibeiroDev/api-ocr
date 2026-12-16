"""Rate limiting por janela fixa, em Redis."""

from dataclasses import dataclass

from redis import Redis
from redis.exceptions import RedisError

from app.core.logging import get_logger

logger = get_logger(__name__)

# INCR + EXPIRE atômicos: sem isso, uma queda entre os dois comandos deixaria uma chave sem
# validade e o cliente bloqueado para sempre.
_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
local ttl = redis.call('TTL', KEYS[1])
if ttl < 0 then redis.call('EXPIRE', KEYS[1], ARGV[1]); ttl = tonumber(ARGV[1]) end
return {count, ttl}
"""


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    limit: int
    remaining: int
    reset_seconds: int


class RateLimiter:
    def __init__(self, client: Redis, *, enabled: bool = True) -> None:
        self._client = client
        self._enabled = enabled
        self._script = client.register_script(_SCRIPT)

    def hit(self, key: str, limit: int, window_seconds: int = 60) -> RateLimitResult:
        if not self._enabled:
            return RateLimitResult(True, limit, limit, 0)
        try:
            count, ttl = self._script(keys=[f"ratelimit:{key}"], args=[window_seconds])
        except RedisError:
            # Redis fora não deve derrubar a API inteira: libera e registra. O /ready já avisa.
            logger.warning("rate_limit_unavailable", key=key, exc_info=True)
            return RateLimitResult(True, limit, limit, 0)
        count, ttl = int(count), max(int(ttl), 1)
        return RateLimitResult(
            allowed=count <= limit,
            limit=limit,
            remaining=max(limit - count, 0),
            reset_seconds=ttl,
        )
