"""Serve a disposable local frontend and workers on localhost."""

import time
from pathlib import Path

import httpx2

from .qualify_jobs import service


def main():
    if not Path("apps/web/out/index.html").is_file():
        raise SystemExit("Build apps/web first.")
    stop = Path("out/stop-local-web")
    stop.parent.mkdir(exist_ok=True)
    started = time.time()
    with service(web=True, http_port=8012) as (origin, _, _, _, _):
        for _ in range(100):
            try:
                with httpx2.Client(trust_env=False) as client:
                    assert (
                        client.get(origin + "/api/capabilities")
                        .raise_for_status()
                        .json()["browserToken"]
                    )
                break
            except httpx2.ConnectError:
                time.sleep(0.1)
        else:
            raise SystemExit("Local web service did not start.")
        print(origin, flush=True)
        try:
            while not stop.exists() or stop.stat().st_mtime < started:
                time.sleep(2)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
