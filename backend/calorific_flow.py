"""热值检定采样与正式出证。"""
from __future__ import annotations

from datetime import datetime, timezone

from backend import store
from backend import calorimeter_stub
from backend import press_batch_flow
from backend import bag_flow
from backend.mutex import acquire, release, require_holder
from backend.policy import PolicyError, assert_shift_batched, grade_from_mj


def list_samples(conn, shift_id: int) -> list[dict]:
    return store.fetchall(
        conn,
        "SELECT * FROM calorific_samples WHERE shift_id=? ORDER BY seq",
        (shift_id,),
    )


def list_recent_bag_samples(conn, shift_id: int | None = None, limit: int = 30) -> list[dict]:
    """带样袋溯源的检定样（检定页同源真值表）。"""
    sql = """
        SELECT s.*, sh.shift_code, p.pit_code AS source_pit_code
        FROM calorific_samples s
        LEFT JOIN press_shifts sh ON sh.id = s.shift_id
        LEFT JOIN cut_pits p ON p.id = s.source_pit_id
        WHERE s.bag_code IS NOT NULL AND s.bag_code != ''
    """
    args: tuple = ()
    if shift_id is not None:
        sql += " AND s.shift_id=?"
        args = (shift_id,)
    sql += " ORDER BY s.id DESC LIMIT ?"
    return store.fetchall(conn, sql, args + (limit,))


def list_certs(conn) -> list[dict]:
    return store.fetchall(
        conn,
        """
        SELECT c.*, s.shift_code, s.batched, s.batch_token
        FROM calorific_certs c
        JOIN press_shifts s ON s.id=c.shift_id
        ORDER BY c.id DESC
        """,
    )


def get_cert(conn, cert_id: int) -> dict | None:
    return store.fetchone(
        conn,
        """
        SELECT c.*, s.shift_code, s.batched, s.batch_token
        FROM calorific_certs c
        JOIN press_shifts s ON s.id=c.shift_id
        WHERE c.id=?
        """,
        (cert_id,),
    )


def capture_sample(
    conn,
    *,
    shift_id: int,
    mj_per_kg: float | None,
    moisture_pct: float,
    use_stub: bool,
    actor: str,
    bag_code: str | None = None,
) -> dict:
    shift = press_batch_flow.get_shift(conn, shift_id)
    if not shift:
        raise LookupError("机次不存在")
    if use_stub:
        mj = calorimeter_stub.require_reading(conn)
        source = "热量计"
    else:
        if mj_per_kg is None:
            raise PolicyError("未联机时须手工录入热值")
        mj = float(mj_per_kg)
        source = "手工"

    # peatbriq-12 甲路径：样袋挂塘绑定与检定取样同事务同源校验。
    # 跨塘 → 拒绝痕迹先落审计，随后整笔失败，检定样主行绝不 INSERT。
    bag_id = None
    source_pit_id = None
    source_match = None
    if bag_code and str(bag_code).strip():
        check = bag_flow.verify_source(
            conn, bag_code=str(bag_code).strip(), shift_id=shift_id
        )
        if not check["match"]:
            bag_flow.record_check(conn, check, actor)
            store.write_journal(
                conn,
                actor,
                "bag.cross_pond_reject",
                f"shift:{shift_id}",
                {
                    "bag_code": check["bag_code"],
                    "bag_pit_code": check["bag_pit_code"],
                    "shift_pit_codes": check["shift_pit_codes"],
                    "message": check["message"],
                },
            )
            conn.commit()
            raise PolicyError(check["message"])
        bag_flow.record_check(conn, check, actor)
        bag_id = check["bag_id"]
        source_pit_id = check["bag_pit_id"]
        source_match = 1

    rows = list_samples(conn, shift_id)
    seq = len(rows) + 1
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """INSERT INTO calorific_samples(
               shift_id, seq, mj_per_kg, moisture_pct, source, captured_at,
               bag_id, bag_code, source_pit_id, source_match
           ) VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            shift_id,
            seq,
            mj,
            moisture_pct,
            source,
            now,
            bag_id,
            (str(bag_code).strip() if bag_code and str(bag_code).strip() else ""),
            source_pit_id,
            source_match,
        ),
    )
    store.write_journal(
        conn,
        actor,
        "cal.sample",
        f"shift:{shift_id}",
        {
            "seq": seq,
            "mj": mj,
            "bag_code": (str(bag_code).strip() if bag_code and str(bag_code).strip() else ""),
            "source_match": source_match,
        },
    )
    conn.commit()
    return store.fetchone(
        conn,
        "SELECT * FROM calorific_samples WHERE shift_id=? AND seq=?",
        (shift_id, seq),
    )


def issue_cert(
    conn,
    *,
    cert_code: str,
    shift_id: int,
    as_shadow: bool,
    actor: str,
) -> dict:
    shift = press_batch_flow.get_shift(conn, shift_id)
    if not shift:
        raise LookupError("机次不存在")
    if not as_shadow:
        assert_shift_batched(shift)
    samples = list_samples(conn, shift_id)
    if not samples:
        raise PolicyError("尚无热值样，禁止出证")
    if not as_shadow and any(
        s.get("source_match") is not None and int(s["source_match"]) == 0 for s in samples
    ):
        raise PolicyError("机次存在跨塘错挂核验失败的样袋，禁止出具正式热值结论")

    mj = sum(float(s["mj_per_kg"]) for s in samples) / len(samples)
    moist = sum(float(s["moisture_pct"]) for s in samples) / len(samples)
    grade = grade_from_mj(mj, moist)
    now = datetime.now(timezone.utc).isoformat()
    status = "影子" if as_shadow else "正式"
    lock_name = f"cert:{shift_id}"

    if not as_shadow:
        acquire(conn, lock_name, actor)
    try:
        if not as_shadow:
            require_holder(conn, lock_name, actor)
        cur = conn.execute(
            """INSERT INTO calorific_certs(
                 cert_code, shift_id, grade, mj_per_kg, moisture_pct,
                 is_shadow, status, operator, created_at
               ) VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                cert_code,
                shift_id,
                grade,
                round(mj, 3),
                round(moist, 2),
                1 if as_shadow else 0,
                status,
                actor,
                now,
            ),
        )
        cid = cur.lastrowid
        store.write_journal(
            conn,
            actor,
            "cal.cert",
            f"cert:{cid}",
            {"grade": grade, "shadow": as_shadow},
        )
        conn.commit()
        return get_cert(conn, cid)
    finally:
        if not as_shadow:
            release(conn, lock_name, actor)


def calorific_board(conn) -> dict:
    certs = list_certs(conn)[:12]
    formal = sum(
        1
        for c in store.fetchall(conn, "SELECT is_shadow, status FROM calorific_certs")
        if not c.get("is_shadow") and c.get("status") == "正式"
    )
    return {
        "cert_recent": certs,
        "formal_count": formal,
        "bag_samples_recent": list_recent_bag_samples(conn, limit=10),
        "bag_checks_recent": bag_flow.list_checks(conn, limit=8),
    }