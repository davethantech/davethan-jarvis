from concurrent.futures import ThreadPoolExecutor

from fastapi import HTTPException

from provider_budget import reserve
from test_app import clients, m


def test_concurrent_reservations_enforce_cost_ceiling(clients, monkeypatch):
    monkeypatch.setenv('JARVIS_AGENT_DAILY_CALLS', '5')
    monkeypatch.setenv('JARVIS_AGENT_DAILY_MICROS', '30')
    monkeypatch.setenv('JARVIS_AGENT_CALL_CEILING_MICROS', '10')

    def attempt(_):
        try:
            reserve(m)
        except HTTPException as error:
            return error.status_code
        return 200

    with ThreadPoolExecutor(max_workers=6) as workers:
        assert sorted(workers.map(attempt, range(6))) == [200, 200, 200, 429, 429, 429]
