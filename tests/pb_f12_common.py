"""pb_f12 测试共享构造器：在临时库上搭出「塘→采掘单→晾晒架→收杆→机次」源塘链。

仅被 tests/pb_f12_*.py 导入，本身不含用例。
种子库自带已清塘：pit 2 = PT-藓丘-02（中央藓丘）、pit 3 = PT-南缘-03（南缘退化带）；
pit 1 = PT-北洼-01 未核清。
"""
from __future__ import annotations


def login(client, name: str = "briquer", password: str = "peat-demo") -> dict:
    r = client.post("/api/login", json={"login_name": name, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def build_source_chain(
    client,
    auth: dict,
    *,
    tag: str = "F12",
    pit_id: int = 2,
    wet_tons: float = 10.0,
    moisture: float = 24.0,
    bricks: int = 300,
    batch: bool = True,
) -> dict:
    """在指定塘上建一条完整源塘链，返回各环节 id/编码。"""
    ledger_code = f"CL-{tag}-SRC"
    r = client.post(
        "/api/ledgers",
        headers=auth,
        json={
            "ledger_code": ledger_code,
            "pit_id": pit_id,
            "wet_tons": wet_tons,
            "fibre_grade": "藓丘" if pit_id == 2 else "混合",
        },
    )
    assert r.status_code == 200, r.text
    ledger_id = r.json()["id"]

    rack_code = f"DR-{tag}-SRC"
    r = client.post(
        "/api/racks",
        headers=auth,
        json={
            "rack_code": rack_code,
            "drying_mode": "棚内翻晒",
            "ledger_ids": [ledger_id],
            "note": "pb_f12",
        },
    )
    assert r.status_code == 200, r.text
    rack_id = r.json()["id"]

    r = client.post(
        "/api/dry-readings",
        headers=auth,
        json={"rack_id": rack_id, "moisture_pct": moisture, "use_stub": False},
    )
    assert r.status_code == 200, r.text

    r = client.post(f"/api/racks/{rack_id}/close", headers=auth)
    assert r.status_code == 200, r.text
    assert r.json()["closed"] == 1

    shift_code = f"SH-{tag}-SRC"
    r = client.post(
        "/api/shifts",
        headers=auth,
        json={
            "shift_code": shift_code,
            "machine_id": 1,
            "rack_ids": [rack_id],
            "brick_plan": bricks,
            "note": "pb_f12",
        },
    )
    assert r.status_code == 200, r.text
    shift_id = r.json()["id"]

    if batch:
        r = client.patch(
            f"/api/shifts/{shift_id}/bricks",
            headers=auth,
            json={"brick_count": bricks},
        )
        assert r.status_code == 200, r.text
        r = client.post(f"/api/shifts/{shift_id}/batch", headers=auth)
        assert r.status_code == 200, r.text
        assert r.json()["batched"] == 1

    return {
        "pit_id": pit_id,
        "ledger_id": ledger_id,
        "ledger_code": ledger_code,
        "rack_id": rack_id,
        "rack_code": rack_code,
        "shift_id": shift_id,
        "shift_code": shift_code,
    }


def bind_bag(client, auth: dict, bag_code: str, pit_id: int, note: str = ""):
    return client.post(
        "/api/bags",
        headers=auth,
        json={"bag_code": bag_code, "pit_id": pit_id, "note": note},
    )


def get_bag(client, auth: dict, bag_code: str) -> dict:
    rows = client.get("/api/bags", headers=auth).json()
    return next(b for b in rows if b["bag_code"] == bag_code)


def sample_with_bag(
    client,
    auth: dict,
    shift_id: int,
    bag_code: str,
    *,
    moisture: float = 21.0,
    mj: float = 19.8,
    use_stub: bool = False,
):
    return client.post(
        "/api/cal-samples",
        headers=auth,
        json={
            "shift_id": shift_id,
            "moisture_pct": moisture,
            "mj_per_kg": mj,
            "use_stub": use_stub,
            "bag_code": bag_code,
        },
    )


def shift_samples(client, auth: dict, shift_id: int) -> list[dict]:
    r = client.get(f"/api/shifts/{shift_id}", headers=auth)
    assert r.status_code == 200, r.text
    return r.json()["samples"]
