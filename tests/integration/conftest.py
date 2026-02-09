from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
import redis as redis_lib
from testcontainers.redis import RedisContainer

if TYPE_CHECKING:
    from collections.abc import Generator


@pytest.fixture(scope="module")
def redis_container() -> Generator[RedisContainer, None, None]:
    with RedisContainer("redis:7.4-alpine") as container:
        yield container


@pytest.fixture()
def redis_conn(redis_container: RedisContainer) -> Generator[redis_lib.Redis, None, None]:  # type: ignore[type-arg]
    client: redis_lib.Redis = redis_lib.Redis(  # type: ignore[type-arg]
        host=redis_container.get_container_host_ip(),
        port=int(redis_container.get_exposed_port(6379)),
        db=0,
        decode_responses=True,
    )
    yield client
    client.flushdb()
