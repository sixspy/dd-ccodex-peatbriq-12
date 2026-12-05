#!/usr/bin/env python3
"""race_pb_f12_bag · peatbriq-12「样袋挂塘锁」争用脚本。

复现工单夹具「争用双挂双成」：同一袋号被两个执行体同时挂到两个不同塘。
收口后期望**恰好一成**，落败方拿到 409/400 且不留第二条首挂绑定。

两条独立链路各跑一遍：
  A. 服务层多线程直调 backend.bag_flow.bind_bag（每线程独立 SQLite 连接）；
  B. 进程内 TestClient 多线程打 HTTP /api/bags（与 tests/pb_f12_race_bag.py 同构）。

用法：
    .venv/bin/python scripts/race_pb_f12_bag.py
退出码 0 = 双挂双成已被锁消灭（RACE PASS）；1 = 仍存在双挂双成或脚本异常。
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _count_first_hangs(db_path: Path, code: str) -> tuple[int, int]:
    from backend import store

    conn = store.open_db(db_path)
    try:
        bags = store.fetchall(conn, "SELECT id, pit_id FROM sample_bags WHERE bag_code=?", (code,))
        first = store.fetchall(
            conn,
            "SELECT COUNT(*) AS n FROM bag_hang_records WHERE bag_code=? AND action='首挂'",
            (code,),
        )[0]["n"]
        return len(bags), int(first)
    finally:
        conn.close()


def scenario_service() -> tuple[bool, list[str]]:
    from backend import bag_flow, store

    tmp = Path(tempfile.mkdtemp(prefix="race_f12_svc_"))
    db_path = tmp / "race_service.db"
    store.bootstrap(db_path)  # 建表 + 种子塘（pit 2 / pit 3 已清）

    code = "YB-RACE-SVC"
    barrier = threading.Barrier(2)
    outcomes: list[tuple[int, int, str]] = []
    lock = threading.Lock()

    def hit(pit_id: int) -> None:
        conn = store.open_db(db_path)
        try:
            barrier.wait()
            try:
                bag = bag_flow.bind_bag(
                    conn, bag_code=code, pit_id=pit_id, note="race-service", actor="briquer"
                )
                with lock:
                    outcomes.append((pit_id, 200, f"ok -> 绑定 {bag.get('pit_code')}"))
            except Exception as e:  # noqa: BLE001 - 竞态脚本需收齐所有落败结果
                status = getattr(e, "status_code", 500)
                with lock:
                    outcomes.append((pit_id, status, str(getattr(e, "detail", e))[:160]))
        finally:
            conn.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(hit, [2, 3]))

    bag_rows, first_hangs = _count_first_hangs(db_path, code)
    wins = [o for o in outcomes if o[1] == 200]
    lines = [
        "[service] 双挂结果："
        + " | ".join(f"请求pit={pid} -> {s} {msg}" for pid, s, msg in outcomes),
        f"[service] sample_bags 行={bag_rows}，首挂流水={first_hangs}",
    ]
    ok = len(wins) == 1 and bag_rows == 1 and first_hangs == 1 and len(outcomes) == 2
    lines.append(f"[service] {'PASS：恰好一成' if ok else 'FAIL：出现双挂双成/数据二义'}")
    return ok, lines


def scenario_http() -> tuple[bool, list[str]]:
    tmp = Path(tempfile.mkdtemp(prefix="race_f12_http_"))
    db_path = tmp / "race_http.db"
    os.environ["PEATBRIQ_DB"] = str(db_path)

    from fastapi.testclient import TestClient

    import app as app_mod
    import backend.identity as identity

    app_mod._CONN = None
    identity._TOKENS.clear()
    lines: list[str] = []
    with TestClient(app_mod.app) as client:
        login = client.post(
            "/api/login", json={"login_name": "briquer", "password": "peat-demo"}
        )
        if login.status_code != 200:
            return False, [f"[http] 登录失败: {login.status_code} {login.text}"]
        headers = {"Authorization": f"Bearer {login.json()['token']}"}

        code = "YB-RACE-HTTP"
        barrier = threading.Barrier(2)
        outcomes: list[tuple[int, int, str]] = []
        olock = threading.Lock()

        def hit(pit_id: int) -> None:
            barrier.wait()
            r = client.post(
                "/api/bags",
                headers=headers,
                json={"bag_code": code, "pit_id": pit_id, "note": "race-http"},
            )
            try:
                detail = r.json().get("detail", r.text[:160])
            except Exception:  # noqa: BLE001
                detail = r.text[:160]
            with olock:
                outcomes.append((pit_id, r.status_code, str(detail)[:160]))

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(hit, [2, 3]))

        bags = client.get("/api/bags", headers=headers).json()
        mine = [b for b in bags if b["bag_code"] == code]
        hangs = client.get("/api/bag-hangs", headers=headers, params={"bag_code": code}).json()
        first_hangs = [h for h in hangs if h["action"] == "首挂"]
        traces = client.get("/api/mutex", headers=headers).json()["traces"]
        lock_traces = [t for t in traces if t["lock_name"] == "样袋挂塘锁"]

    lines.append(
        "[http] 双挂结果："
        + " | ".join(f"请求pit={pid} -> {s} {msg}" for pid, s, msg in outcomes)
    )
    lines.append(f"[http] 袋主行={len(mine)}，首挂流水={len(first_hangs)}，锁痕迹={len(lock_traces)}")
    wins = [o for o in outcomes if o[1] == 200]
    ok = (
        len(wins) == 1
        and sorted(s for _, s, _ in outcomes) == [200, 409]
        and len(mine) == 1
        and len(first_hangs) == 1
        and any(t["outcome"] == "won" for t in lock_traces)
    )
    lines.append(f"[http] {'PASS：恰好一成，败者 409' if ok else 'FAIL：双挂双成或锁未生效'}")
    return ok, lines


def main() -> int:
    print("=" * 72)
    print("race_pb_f12_bag · 样袋挂塘锁争用（peatbriq-12）")
    print("=" * 72)
    results = []
    for name, fn in (("service", scenario_service), ("http", scenario_http)):
        try:
            ok, lines = fn()
        except Exception as e:  # noqa: BLE001
            ok, lines = False, [f"[{name}] 脚本异常: {e!r}"]
        for line in lines:
            print(line)
        results.append(ok)
        print("-" * 72)

    if all(results):
        print("RACE PASS: 「样袋挂塘锁」消灭跨塘双挂双成，袋源唯一")
        return 0
    print("RACE FAIL: 仍存在争用双挂双成")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
