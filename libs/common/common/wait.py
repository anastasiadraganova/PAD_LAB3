"""Block until TCP dependencies accept connections.

Used as a Kubernetes init container (`python -m common.wait order-db:5432 rabbitmq:5672`):
Kubernetes has no `depends_on`, so a pod waits here instead of crash-looping while its
database or broker is still starting. Exits 1 after the timeout so the problem is visible.
"""

import os
import socket
import sys
import time


def wait_for(targets: list[str], timeout: float, interval: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    pending = list(targets)
    while pending:
        for target in list(pending):
            host, _, port = target.rpartition(":")
            try:
                with socket.create_connection((host, int(port)), timeout=2):
                    print(f"[wait] {target} is up", flush=True)
                    pending.remove(target)
            except OSError as exc:
                print(f"[wait] {target} not ready: {exc}", flush=True)
        if pending:
            if time.monotonic() > deadline:
                print(f"[wait] timed out waiting for: {', '.join(pending)}", flush=True)
                return False
            time.sleep(interval)
    return True


def main() -> None:
    targets = sys.argv[1:]
    if not targets:
        sys.exit("usage: python -m common.wait host:port [host:port ...]")
    timeout = float(os.environ.get("WAIT_TIMEOUT_SECONDS", "180"))
    sys.exit(0 if wait_for(targets, timeout) else 1)


if __name__ == "__main__":
    main()
