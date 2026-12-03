"""Drive actual HTTP traffic into the disposable systemd service."""
from concurrent.futures import ThreadPoolExecutor
import json
from time import perf_counter

import httpx


def main():
    started = perf_counter()
    deadline = started + 20

    def exercise(worker):
        samples = []
        with httpx.Client(base_url='http://127.0.0.1:8421', timeout=5, trust_env=False) as client:
            while perf_counter() < deadline:
                sent = perf_counter()
                path = '/api/health' if (worker + len(samples)) % 2 == 0 else '/'
                response = client.get(path)
                assert response.status_code == 200
                if path == '/api/health':
                    assert response.json()['status'] == 'ok'
                samples.append(perf_counter() - sent)
        return samples

    with ThreadPoolExecutor(max_workers=8) as workers:
        durations = sorted(duration for batch in workers.map(exercise, range(8)) for duration in batch)
    assert len(durations) >= 100
    print(json.dumps({
        'native_http_requests': len(durations), 'workers': 8,
        'seconds': round(perf_counter() - started, 1),
        'p95_ms': round(durations[(len(durations) * 95 - 1) // 100] * 1000, 1),
    }))


if __name__ == '__main__':
    main()
