"""peatbriq-12 · 争用夹具：「争用双挂双成」。

同一袋号被两个工班（或两个线程）同时挂到不同塘别时，旧实现式的
check-then-write 会双挂双成、袋源二义。收口后由「样袋挂塘锁」
（进程内串行锁 + backend.mutex 持久锁痕迹 + sample_bags.bag_code
唯一约束 + 锁内重读状态）保证：

- 跨塘双挂：恰好一成，其余 409/400；
- 一个袋号只有一条首挂绑定，流水首挂仅一条；
- 锁痕迹可见 ``样袋挂塘锁:<袋号>`` 的 won；
- 多 contender 各争不同塘时仍只许一成；
- scripts/race_pb_f12_bag.py 独立竞态脚本退出码为 0。
"""
from __future__ import annotations

import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tests.pb_f12_common import login

ROOT = Path(__file__).resolve().parents[1]


def _bind(client, auth, code: str, pit_id: int, barrier: threading.Barrier) -> tuple[int, str]:
    barrier.wait()
    r = client.post(
        "/api/bags",
        headers=auth,
        json={"bag_code": code, "pit_id": pit_id, "note": "race"},
    )
    try:
        detail = r.json().get("detail", "")
    except Exception:
        detail = r.text[:200]
    return r.status_code, str(detail)


def test_http_cross_pond_double_hang_exactly_one_wins(client, auth):
    code = "YB-RACE-DOUBLE"
    barrier = threading.Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [
            pool.submit(_bind, client, auth, code, 2, barrier),
            pool.submit(_bind, client, auth, code, 3, barrier),
        ]
        outcomes = [f.result() for f in futs]

    statuses = [s for s, _ in outcomes]
    assert sorted(statuses) == [200, 409], outcomes
    assert sum(1 for s in statuses if s == 200) == 1

    bags = client.get("/api/bags", headers=auth).json()
    mine = [b for b in bags if b["bag_code"] == code]
    assert len(mine) == 1
    assert mine[0]["pit_id"] in (2, 3)

    hangs = client.get("/api/bag-hangs", headers=auth, params={"bag_code": code}).json()
    first = [h for h in hangs if h["action"] == "首挂"]
    assert len(first) == 1
    rejected = [h for h in hangs if h["action"] == "跨塘双挂拒绝"]
    assert len(rejected) == 1
    assert rejected[0]["outcome"] == "lost"

    mutex_state = client.get("/api/mutex", headers=auth).json()
    traces = [
        t for t in mutex_state["traces"]
        if t["lock_name"] == "样袋挂塘锁"
    ]
    assert any(t["outcome"] == "won" for t in traces)


def test_repeated_race_on_fresh_bag_pits_1_and_2(client, auth):
    code = "YB-RACE-REPEAT"
    barrier = threading.Barrier(2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = [
            pool.submit(_bind, client, auth, code, 1, barrier),
            pool.submit(_bind, client, auth, code, 2, barrier),
        ]
        statuses = sorted(f.result()[0] for f in outcomes)
    assert statuses[0] == 200 and statuses[1] in (400, 409)

    mine = [b for b in client.get("/api/bags", headers=auth).json() if b["bag_code"] == code]
    assert len(mine) == 1


def test_burst_four_contenders_distinct_ponds_only_one_binding(client, auth):
    # 先开四个互不相同的塘口，保证四个争用请求指向四个不同塘别
    pit_ids = []
    for i in range(4):
        r = client.post(
            "/api/pits",
            headers=auth,
            json={
                "pit_code": f"PT-RACE-{i:02d}",
                "zone_name": "西门采补区",
                "wet_reserve_t": 50.0,
                "note": "race pond",
            },
        )
        assert r.status_code == 200, r.text
        pit_ids.append(r.json()["id"])

    code = "YB-RACE-BURST"
    barrier = threading.Barrier(4)
    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [
            pool.submit(_bind, client, auth, code, pid, barrier)
            for pid in pit_ids
        ]
        statuses = [f.result()[0] for f in futs]

    assert statuses.count(200) == 1, statuses
    assert all(s in (200, 409) for s in statuses), statuses

    mine = [b for b in client.get("/api/bags", headers=auth).json() if b["bag_code"] == code]
    assert len(mine) == 1
    assert mine[0]["pit_id"] in pit_ids

    hangs = client.get("/api/bag-hangs", headers=auth, params={"bag_code": code}).json()
    assert len([h for h in hangs if h["action"] == "首挂"]) == 1
    assert len([h for h in hangs if h["action"] == "跨塘双挂拒绝"]) == 3


def test_viewer_race_write_still_forbidden(client):
    vh = login(client, "viewer")
    # 只读账号即便并发也不能挂袋：权限模型不随锁改造改变
    r = client.post(
        "/api/bags",
        headers=vh,
        json={"bag_code": "YB-RACE-VIEWER", "pit_id": 2},
    )
    assert r.status_code == 401


def test_race_script_passes():
    script = ROOT / "scripts" / "race_pb_f12_bag.py"
    assert script.is_file()
    proc = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
        timeout=120,
    )
    assert proc.returncode == 0, f"race script failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    assert "RACE PASS" in proc.stdout
