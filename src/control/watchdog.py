from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from .store import ControlStore


def check_once(db_path: str | Path, output_path: str | Path) -> dict:
    store = ControlStore(db_path)
    try:
        status = store.status()
        now = datetime.now(timezone.utc)
        stale = []
        for heartbeat in status["heartbeats"]:
            if heartbeat['component']=='watchdog':
                continue
            seen = datetime.fromisoformat(heartbeat["last_seen"])
            age = (now - seen).total_seconds()
            if age > 120:
                stale.append({"component": heartbeat["component"], "ageSeconds": round(age, 1)})
        result = {
            "checkedAt": now.isoformat(),
            "status": "DEGRADED" if stale else "HEALTHY",
            "staleHeartbeats": stale,
            "restartAction": "NONE",
            "externalMonitor": "NOT_CONNECTED",
            "source": "local-non-ai-watchdog",
        }
        if not any(h['component']=='control.web' for h in status['heartbeats']):
            result['status']='UNKNOWN'
        if store.db.execute("SELECT 1 FROM sqlite_master WHERE name='content_steps'").fetchone():
            result['contentStates']={r[0]:r[1] for r in store.db.execute("SELECT state,COUNT(*) FROM owner_commands WHERE id IN (SELECT command_id FROM content_runs) GROUP BY state")}
            running=store.db.execute("SELECT command_id,step,updated_at FROM content_steps WHERE state='RUNNING'").fetchall()
            result['staleContentSteps']=[{'commandId':r[0],'step':r[1]} for r in running if (now-datetime.fromisoformat(r[2])).total_seconds()>360]
            if result['staleContentSteps']:
                result['status']='DEGRADED'
        store.daily_report()
        output = Path(output_path)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        store.heartbeat("watchdog", result["status"], "local check completed")
        return result
    finally:
        store.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="work/runtime/control.sqlite3")
    parser.add_argument("--output", default="work/runtime/watchdog.json")
    parser.add_argument('--interval',type=int,default=0)
    args = parser.parse_args()
    previous=None
    while True:
        result=check_once(args.db,args.output)
        key=(result['status'],json.dumps(result.get('contentStates',{}),sort_keys=True))
        if key!=previous:
            print(json.dumps(result,ensure_ascii=False),flush=True)
            previous=key
        if not args.interval:
            break
        time.sleep(max(10,args.interval))
