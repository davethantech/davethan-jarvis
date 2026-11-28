"""Reserve a conservative, operator-configured cost before agent provider calls."""
import os
from datetime import datetime, timezone

from fastapi import HTTPException


def reserve(m):
    try:
        values = [int(os.getenv(name, default)) for name, default in (
            ('JARVIS_AGENT_DAILY_CALLS', '100'),
            ('JARVIS_AGENT_DAILY_MICROS', '0'),
            ('JARVIS_AGENT_CALL_CEILING_MICROS', '0'),
        )]
        if any(value < 0 or value > 1_000_000_000 for value in values):
            raise ValueError
    except ValueError:
        raise HTTPException(503, 'Invalid agent provider budget')
    calls, budget, ceiling = values
    if (budget or ceiling) and not 0 < ceiling <= budget:
        raise HTTPException(503, 'Invalid agent provider cost ceiling')
    day = datetime.now(timezone.utc).date().isoformat()
    with m.db() as db:
        db.execute('''INSERT INTO provider_daily_budget(day,calls,micros)
            VALUES(?,0,0) ON CONFLICT DO NOTHING''', (day,))
        used = db.execute('''UPDATE provider_daily_budget SET calls=calls+1,micros=micros+?
            WHERE day=? AND calls<? AND micros+?<=?''', (ceiling, day, calls, ceiling, budget))
        if used.rowcount != 1:
            raise HTTPException(429, 'Agent provider budget exhausted')
