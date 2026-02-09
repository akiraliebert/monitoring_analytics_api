"""Wait for infrastructure services (TimescaleDB, Redis) to become available.

Usage:
    python wait_for_services.py              # Wait for both DB and Redis
    python wait_for_services.py --skip-db    # Wait for Redis only (used by beat)
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
import time
from typing import TYPE_CHECKING
from urllib.parse import urlparse

if TYPE_CHECKING:
    from collections.abc import Callable


def _check_tcp(host: str, port: int, timeout: float = 2.0) -> bool:
    """Attempt a TCP connection. Returns True if the port is accepting connections."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except (OSError, ConnectionRefusedError):
        return False


def _check_redis(host: str, port: int, timeout: float = 2.0) -> bool:
    """Send a PING command to Redis over a raw socket. Returns True on +PONG."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.sendall(b"PING\r\n")
            response = sock.recv(32)
            return b"+PONG" in response
    except (OSError, ConnectionRefusedError):
        return False


def _parse_host_port(url: str, default_port: int) -> tuple[str, int]:
    """Extract host and port from a URL string."""
    parsed = urlparse(url)
    host = parsed.hostname or "localhost"
    port = parsed.port or default_port
    return host, port


def wait_for_service(
    name: str,
    check_fn: Callable[[str, int], bool],
    host: str,
    port: int,
    max_wait: float,
    initial_delay: float = 0.5,
    max_delay: float = 5.0,
) -> None:
    """Wait for a service using exponential backoff."""
    delay = initial_delay
    elapsed = 0.0
    attempt = 0

    while elapsed < max_wait:
        attempt += 1
        if check_fn(host, port):
            print(f"  {name} is ready ({host}:{port}, attempt {attempt})")
            return

        if elapsed + delay > max_wait:
            delay = max_wait - elapsed

        time.sleep(delay)
        elapsed += delay
        delay = min(delay * 2, max_delay)

    print(f"  FAILED: {name} not available at {host}:{port} after {max_wait:.0f}s", file=sys.stderr)
    sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Wait for infrastructure services.")
    parser.add_argument("--skip-db", action="store_true", help="Skip TimescaleDB check")
    parser.add_argument(
        "--timeout", type=float, default=60.0, help="Max wait time in seconds (default: 60)"
    )
    args = parser.parse_args()

    print("Waiting for services...")

    # Redis
    redis_url = os.environ.get("REDIS_URL", "redis://redis:6379/0")
    redis_host, redis_port = _parse_host_port(redis_url, default_port=6379)
    wait_for_service("Redis", _check_redis, redis_host, redis_port, max_wait=args.timeout)

    # TimescaleDB
    if not args.skip_db:
        db_url = os.environ.get(
            "DATABASE_URL",
            "postgresql://monitoring_user:monitoring_pass@timescaledb:5432/monitoring",
        )
        db_host, db_port = _parse_host_port(db_url, default_port=5432)
        wait_for_service("TimescaleDB", _check_tcp, db_host, db_port, max_wait=args.timeout)

    print("All services ready.")


if __name__ == "__main__":
    main()
