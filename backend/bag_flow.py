"""peatbriq-12 · 样袋挂塘绑定服务与「样袋挂塘锁」。

事故链路：样袋号跨塘错挂 → 检定取样跟错源 → 结论落错源。
本模块落地选定的**甲路径**：

1. 袋号与塘别（cut_pits）强绑定，一个袋号只有一条当前在挂绑定；
2. 挂塘写口持「样袋挂塘锁」——进程内串行锁 + ``mutex`` 持久锁痕迹 +
   ``sample_bags.bag_code`` 唯一约束，三层保证争用双挂只许一成；
3. 检定取样（calorific_flow.capture_sample）以袋号取绑定塘，与机次沿
   「机次→架次→采掘单→塘」链推出的源塘在同一事务内核验；跨塘即整笔
   失败，检定样主行不增，只留拒绝痕迹。

乙路径（纠挂影子袋 + 源冻结）按工单「择一」要求不实现；纠错走显式
``rebind_bag`` 改挂纠挂，留痕后才可重新取样。
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone

from fastapi import HTTPException

from backend import cut_flow, store
from backend.mutex import acquire as mutex_acquire
from backend.mutex import release as mutex_release
from backend.policy import PolicyError

# 工单点名的专用锁：样袋挂塘写路径（首挂 / 跨挂冲突 / 纠挂改源）统一持此锁。
BAG_LOCK_NAME = "样袋挂塘锁"

# 同一进程内挂塘写临界区串行化（HTTP 线程池 / 脚本多线程共用）。
_THREAD_LOCKS_GUARD = threading.Lock()
_THREAD_LOCKS: dict[str, threading.Lock] = {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def bag_lock_name(bag_code: str | None = None) -> str:
    """挂塘写口锁名。保留袋号入参仅为调用方语义清晰；统一使用工单锁名。"""
    return BAG_LOCK_NAME


def _process_lock(lock_name: str) -> threading.Lock:
    with _THREAD_LOCKS_GUARD:
        lk = _THREAD_LOCKS.get(lock_name)
        if lk is None:
            lk = threading.Lock()
            _THREAD_LOCKS[lock_name] = lk
        return lk


# ---------- 读模型 ----------

def list_bags(conn, pit_id: int | None = None) -> list[dict]:
    sql = """
        SELECT b.*, p.pit_code AS pit_code, p.zone_name AS pit_zone, p.cleared AS pit_cleared
        FROM sample_bags b
        JOIN cut_pits p ON p.id = b.pit_id
    """
    args: tuple = ()
    if pit_id is not None:
        sql += " WHERE b.pit_id=?"
        args = (pit_id,)
    sql += " ORDER BY b.id DESC"
    return store.fetchall(conn, sql, args)


def get_bag(conn, bag_id: int) -> dict | None:
    return store.fetchone(
        conn,
        """
        SELECT b.*, p.pit_code AS pit_code, p.zone_name AS pit_zone, p.cleared AS pit_cleared
        FROM sample_bags b
        JOIN cut_pits p ON p.id = b.pit_id
        WHERE b.id=?
        """,
        (bag_id,),
    )


def get_bag_by_code(conn, bag_code: str) -> dict | None:
    return store.fetchone(
        conn,
        """
        SELECT b.*, p.pit_code AS pit_code, p.zone_name AS pit_zone, p.cleared AS pit_cleared
        FROM sample_bags b
        JOIN cut_pits p ON p.id = b.pit_id
        WHERE b.bag_code=?
        """,
        (str(bag_code).strip(),),
    )


def list_hang_records(conn, bag_code: str | None = None, limit: int = 100) -> list[dict]:
    if bag_code:
        return store.fetchall(
            conn,
            "SELECT * FROM bag_hang_records WHERE bag_code=? ORDER BY id DESC LIMIT ?",
            (bag_code, limit),
        )
    return store.fetchall(
        conn,
        "SELECT * FROM bag_hang_records ORDER BY id DESC LIMIT ?",
        (limit,),
    )


def list_checks(conn, limit: int = 50) -> list[dict]:
    return store.fetchall(
        conn,
        "SELECT * FROM bag_source_checks ORDER BY id DESC LIMIT ?",
        (limit,),
    )


def shift_source_pits(conn, shift_id: int) -> list[dict]:
    """机次的真实源塘集合：机次→晾晒架→架/单链接→采掘单→采掘塘。"""
    return store.fetchall(
        conn,
        """
        SELECT DISTINCT p.id AS pit_id, p.pit_code AS pit_code, p.zone_name AS zone_name
        FROM press_shifts s
        JOIN shift_rack_links sl ON sl.shift_id = s.id
        JOIN rack_ledger_links rl ON rl.rack_id = sl.rack_id
        JOIN cut_ledgers l ON l.id = rl.ledger_id
        JOIN cut_pits p ON p.id = l.pit_id
        WHERE s.id=?
        ORDER BY p.pit_code
        """,
        (shift_id,),
    )


# ---------- 同源核验（检定页真值 / 取样同事务闸门共用） ----------

def verify_source(
    conn,
    *,
    bag_code: str | None = None,
    bag_id: int | None = None,
    shift_id: int,
) -> dict:
    """返回样袋绑定塘与机次源塘的同源判定。失败闭合：无源链即不判同源。"""
    if bag_id is not None:
        bag = get_bag(conn, int(bag_id))
    else:
        bag = get_bag_by_code(conn, str(bag_code or ""))
    if not bag:
        raise LookupError(f"样袋未登记或袋号有误: {bag_code or bag_id}")
    shift = store.fetchone(
        conn, "SELECT id, shift_code FROM press_shifts WHERE id=?", (int(shift_id),)
    )
    if not shift:
        raise LookupError(f"压砖机次不存在: {shift_id}")

    pits = shift_source_pits(conn, int(shift_id))
    pit_ids = {int(p["pit_id"]) for p in pits}
    bag_pit_id = int(bag["pit_id"])
    match = bool(pits) and bag_pit_id in pit_ids

    shift_codes = [p["pit_code"] for p in pits]
    bag_pit_code = bag.get("pit_code") or ""
    if not pits:
        outcome = "无源链"
        message = (
            f"机次 {shift['shift_code']} 未挂接晾晒架/采掘单，无法建立源塘链；"
            f"样袋 {bag['bag_code']} 绑定 {bag_pit_code}，按跨塘风险拒绝检定"
        )
    elif match:
        outcome = "同源放行"
        message = (
            f"样袋 {bag['bag_code']} 绑定塘 {bag_pit_code} 与机次 {shift['shift_code']} "
            f"源塘 {('、'.join(shift_codes))} 同源一致，允许检定取样"
        )
    else:
        outcome = "跨塘拒绝"
        message = (
            f"样袋 {bag['bag_code']} 跨塘错挂：袋绑 {bag_pit_code}"
            f"（{bag.get('pit_zone') or bag.get('zone_name') or ''}），"
            f"机次 {shift['shift_code']} 源塘为 {('、'.join(shift_codes))}；"
            "同事务校验失败，整笔取样不予落行"
        )

    import json

    return {
        "bag_id": bag["id"],
        "bag_code": bag["bag_code"],
        "bag_pit_id": bag_pit_id,
        "bag_pit_code": bag_pit_code,
        "bag_zone": bag.get("pit_zone") or bag.get("zone_name") or "",
        "shift_id": int(shift_id),
        "shift_code": shift["shift_code"],
        "shift_pits": pits,
        "shift_pit_codes": shift_codes,
        "match": bool(match),
        # 冗余别名，便于页面前端与外部夹具按任一惯名断言
        "source_match": 1 if match else 0,
        "same_source": bool(match),
        "outcome": outcome,
        "verdict": "同源" if match else ("跨塘错挂" if pits else "源链缺失"),
        "message": message,
    }


def record_check(conn, check: dict, actor: str) -> None:
    import json

    conn.execute(
        """
        INSERT INTO bag_source_checks(
            bag_id, bag_code, shift_id, shift_code, bag_pit_id, bag_pit_code,
            shift_pit_codes, match_ok, outcome, actor, created_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            check.get("bag_id"),
            check["bag_code"],
            check["shift_id"],
            check.get("shift_code", ""),
            check.get("bag_pit_id"),
            check.get("bag_pit_code", ""),
            json.dumps(check.get("shift_pit_codes", []), ensure_ascii=False),
            1 if check.get("match") else 0,
            check["outcome"],
            actor or "",
            _now(),
        ),
    )


# ---------- 写路径：挂塘绑定（甲路径入口） ----------

def _insert_hang(
    conn,
    *,
    bag_id: int,
    bag_code: str,
    pit: dict,
    action: str,
    lock_name: str,
    actor: str,
    outcome: str = "won",
    reason: str = "",
) -> None:
    conn.execute(
        """
        INSERT INTO bag_hang_records(
            bag_id, bag_code, pit_id, pit_code, zone_name, action,
            lock_name, actor, outcome, reason, created_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            bag_id,
            bag_code,
            pit["id"],
            pit.get("pit_code", ""),
            pit.get("zone_name", ""),
            action,
            lock_name,
            actor,
            outcome,
            reason or "",
            _now(),
        ),
    )


def bind_bag(
    conn,
    *,
    bag_code: str,
    pit_id: int,
    note: str = "",
    actor: str,
) -> dict:
    """袋号与塘别绑定挂塘。同袋跨塘重复挂一律冲突失败（争用双挂不成）。"""
    code = str(bag_code or "").strip()
    if not code:
        raise PolicyError("样袋号不能为空")
    try:
        pit_id = int(pit_id)
    except (TypeError, ValueError) as e:
        raise PolicyError("塘口编号非法") from e
    pit = cut_flow.get_pit(conn, pit_id)
    if not pit:
        raise LookupError(f"塘口不存在: {pit_id}")

    lock_name = bag_lock_name(code)
    with _process_lock(lock_name):
        mutex_acquire(conn, lock_name, actor)
        try:
            now = _now()
            bag = get_bag_by_code(conn, code)
            if bag is None:
                cur = conn.execute(
                    """
                    INSERT INTO sample_bags(
                        bag_code, bag_name, pit_id, zone_name, status,
                        bound_by, bound_at, note, created_at
                    ) VALUES (?,?,?,?,'在挂',?,?,?,?)
                    """,
                    (code, code, pit["id"], pit["zone_name"], actor, now, note or "", now),
                )
                bid = int(cur.lastrowid)
                _insert_hang(
                    conn,
                    bag_id=bid,
                    bag_code=code,
                    pit=pit,
                    action="首挂",
                    lock_name=lock_name,
                    actor=actor,
                    reason=note or "",
                )
                store.write_journal(
                    conn,
                    actor,
                    "bag.bind",
                    f"bag:{bid}",
                    {
                        "bag_code": code,
                        "pit_id": pit["id"],
                        "pit_code": pit["pit_code"],
                        "lock": lock_name,
                    },
                )
                conn.commit()
                return get_bag(conn, bid)

            if int(bag["pit_id"]) == pit["id"]:
                # 同塘重复提交：幂等返回当前绑定，不产生第二条在挂关系。
                _insert_hang(
                    conn,
                    bag_id=bag["id"],
                    bag_code=code,
                    pit=pit,
                    action="同塘核验",
                    lock_name=lock_name,
                    actor=actor,
                    outcome="idempotent",
                    reason=note or "",
                )
                store.write_journal(
                    conn,
                    actor,
                    "bag.bind.idempotent",
                    f"bag:{bag['id']}",
                    {"bag_code": code, "pit_code": pit["pit_code"]},
                )
                conn.commit()
                out = get_bag(conn, bag["id"])
                out["idempotent"] = True
                return out

            # 已挂别的塘：跨塘双挂必须失败并留痕，绝不允许一个袋号两条在挂源。
            _insert_hang(
                conn,
                bag_id=bag["id"],
                bag_code=code,
                pit=pit,
                action="跨塘双挂拒绝",
                lock_name=lock_name,
                actor=actor,
                outcome="lost",
                reason=f"当前绑定 {bag.get('pit_code')}，请求跨挂 {pit['pit_code']}：{note or ''}",
            )
            store.write_journal(
                conn,
                actor,
                "bag.double_hang_reject",
                f"bag:{bag['id']}",
                {
                    "bag_code": code,
                    "bound_pit_code": bag.get("pit_code"),
                    "request_pit_code": pit["pit_code"],
                    "lock": lock_name,
                },
            )
            conn.commit()
            raise HTTPException(
                status_code=409,
                detail=(
                    f"样袋 {code} 已挂塘 {bag.get('pit_code')}，禁止跨塘双挂；"
                    "确属错挂须由有权工班走「纠挂改源」确认后改绑"
                ),
            )
        finally:
            mutex_release(conn, lock_name, actor)


def rebind_bag(
    conn,
    *,
    bag_id: int | None = None,
    bag_code: str | None = None,
    pit_id: int,
    reason: str = "",
    actor: str,
) -> dict:
    """纠挂改源（甲路径下的纠错出口）：持锁原子改绑并留痕，之后才可重新检定。"""
    if bag_id is not None:
        bag = get_bag(conn, int(bag_id))
    else:
        bag = get_bag_by_code(conn, str(bag_code or ""))
    if not bag:
        raise LookupError("样袋不存在，无法纠挂")
    try:
        pit_id = int(pit_id)
    except (TypeError, ValueError) as e:
        raise PolicyError("目标塘口编号非法") from e
    pit = cut_flow.get_pit(conn, pit_id)
    if not pit:
        raise LookupError(f"目标塘口不存在: {pit_id}")
    if int(bag["pit_id"]) == pit["id"]:
        raise PolicyError(f"样袋 {bag['bag_code']} 已绑定 {pit['pit_code']}，无需纠挂")

    code = bag["bag_code"]
    lock_name = bag_lock_name(code)
    old_pit_code = bag.get("pit_code") or ""
    with _process_lock(lock_name):
        mutex_acquire(conn, lock_name, actor)
        try:
            now = _now()
            cur = conn.execute(
                """
                UPDATE sample_bags
                   SET pit_id=?, zone_name=?, status='在挂', bound_by=?, bound_at=?
                 WHERE id=? AND pit_id=?
                """,
                (pit["id"], pit["zone_name"], actor, now, bag["id"], bag["pit_id"]),
            )
            if cur.rowcount == 0:
                conn.rollback()
                raise HTTPException(status_code=409, detail="样袋绑定已被并发改动，请刷新后重试")
            _insert_hang(
                conn,
                bag_id=bag["id"],
                bag_code=code,
                pit=pit,
                action="改挂纠挂",
                lock_name=lock_name,
                actor=actor,
                outcome="won",
                reason=f"由 {old_pit_code} 纠挂至 {pit['pit_code']}；{reason or ''}".strip("；"),
            )
            store.write_journal(
                conn,
                actor,
                "bag.rebind",
                f"bag:{bag['id']}",
                {
                    "bag_code": code,
                    "from_pit_code": old_pit_code,
                    "to_pit_code": pit["pit_code"],
                    "reason": reason or "",
                    "lock": lock_name,
                },
            )
            conn.commit()
            out = get_bag(conn, bag["id"])
            out["previous_pit_code"] = old_pit_code
            return out
        finally:
            mutex_release(conn, lock_name, actor)


def ensure_demo_bags(conn) -> None:
    """演示库补两条正确同源的样袋绑定（幂等，不制造错挂）。"""
    if store.fetchone(conn, "SELECT id FROM sample_bags LIMIT 1"):
        return
    now = "2026-04-02T12:00:00+00:00"
    demos = (
        ("YB-DEMO-藓丘-02", 2, "中央藓丘塘口样袋，绑定 PT-藓丘-02"),
        ("YB-DEMO-南缘-03", 3, "南缘退化带塘口样袋，绑定 PT-南缘-03"),
    )
    for code, pid, note in demos:
        pit = cut_flow.get_pit(conn, pid)
        if not pit:
            continue
        cur = conn.execute(
            """
            INSERT INTO sample_bags(
                bag_code, bag_name, pit_id, zone_name, status,
                bound_by, bound_at, note, created_at
            ) VALUES (?,?,?,?,'在挂','briquer',?,?,?)
            """,
            (code, code, pit["id"], pit["zone_name"], now, note, now),
        )
        bid = int(cur.lastrowid)
        _insert_hang(
            conn,
            bag_id=bid,
            bag_code=code,
            pit=pit,
            action="首挂",
            lock_name=bag_lock_name(code),
            actor="briquer",
            reason=note,
        )
    conn.commit()


def bag_board(conn) -> dict:
    bags = list_bags(conn)
    checks = list_checks(conn, 10)
    hangs = list_hang_records(conn, limit=20)
    cross_rejected = sum(1 for c in checks if not c.get("match_ok"))
    rebound = sum(1 for h in hangs if h.get("action") == "改挂纠挂")
    return {
        "bag_total": len(bags),
        "hung_total": sum(1 for b in bags if b.get("status") == "在挂"),
        "rebound_total": rebound,
        "cross_rejected": cross_rejected,
        "same_source_passed": sum(1 for c in checks if c.get("match_ok")),
        "recent_bags": bags[:8],
        "recent_checks": checks,
        "recent_hangs": hangs[:10],
    }
