"""peatbriq-12 · 夹具甲：「跨塘错挂仍检定」。

事故主链路：样袋号跨塘错挂 → 检定取样跟错源 → 检定结论落错源。
选定**甲路径**收口：袋号与塘别强绑定，检定取样同事务校验同源；
跨塘则整笔失败、检定主行（calorific_samples）不增、正式证无从落出。

本文件断言：
- 错挂袋对源塘机次取样被 400 拒绝，详情含双方塘号；
- 机次检定样主行不增，样袋溯源表无该袋；
- 拒绝留痕为 match_ok=0 / 跨塘拒绝；
- 纠挂改源到正确塘后核验同源、取样成功、正式证可出（事故收束）；
- 正确同塘袋可直接取样；未登记袋号 404；只读账号写绑定仍被拒（权限不改）。
"""
from __future__ import annotations

from tests.pb_f12_common import (
    bind_bag,
    build_source_chain,
    get_bag,
    login,
    sample_with_bag,
    shift_samples,
)


def test_cross_pond_mis_hang_sample_rejected_and_main_row_absent(client, auth):
    # 源塘链落在 PT-藓丘-02（pit 2，已核清）
    chain = build_source_chain(client, auth, tag="BAGPOND", pit_id=2, batch=False)
    sid = chain["shift_id"]

    # 错挂：同一只袋号绑到 PT-南缘-03（pit 3）
    r = bind_bag(client, auth, "YB-F12-CROSS-A", 3, note="塘口换班错挂")
    assert r.status_code == 200, r.text
    bag = r.json()
    assert bag["pit_id"] == 3
    assert bag["pit_code"] == "PT-南缘-03"

    assert shift_samples(client, auth, sid) == []

    # 夹具甲的攻击动作：跨塘错挂仍尝试检定取样
    r = sample_with_bag(client, auth, sid, "YB-F12-CROSS-A")
    assert r.status_code == 400, r.text
    detail = r.json()["detail"]
    assert "跨塘" in detail
    assert "PT-藓丘-02" in detail and "PT-南缘-03" in detail

    # 核心不变量：检定主行不增
    assert shift_samples(client, auth, sid) == []
    bag_samples = client.get("/api/cal-samples", headers=auth).json()
    assert all(s.get("bag_code") != "YB-F12-CROSS-A" for s in bag_samples)

    # 没有任何正式检定证挂到该机次
    certs = client.get("/api/certs", headers=auth).json()
    assert all(c["shift_id"] != sid for c in certs)

    # 拒绝必须留痕，且核验判定为不同源（不得写成假同源）
    checks = client.get("/api/bag-checks", headers=auth).json()
    mine = [c for c in checks if c["bag_code"] == "YB-F12-CROSS-A"]
    assert mine and mine[0]["match_ok"] == 0
    assert mine[0]["outcome"] == "跨塘拒绝"


def test_rebind_to_true_pond_then_same_source_cert_closes_incident(client, auth):
    chain = build_source_chain(client, auth, tag="BAGPOND2", pit_id=2, batch=True)
    sid = chain["shift_id"]

    r = bind_bag(client, auth, "YB-F12-FIX", 3)
    assert r.status_code == 200, r.text
    bag_id = r.json()["id"]

    # 错挂状态下先被拒
    r = sample_with_bag(client, auth, sid, "YB-F12-FIX")
    assert r.status_code == 400
    assert shift_samples(client, auth, sid) == []

    # 收束动作：纠挂改源到机次真实源塘 pit 2（原子改绑 + 留痕）
    r = client.post(
        f"/api/bags/{bag_id}/rebind",
        headers=auth,
        json={"pit_id": 2, "reason": "核清实物源为中央藓丘 PT-藓丘-02"},
    )
    assert r.status_code == 200, r.text
    rebind = r.json()
    assert rebind["pit_id"] == 2
    assert rebind["pit_code"] == "PT-藓丘-02"
    assert rebind["previous_pit_code"] == "PT-南缘-03"

    # 服务端同源核验转真
    v = client.get(
        "/api/bags/verify",
        headers=auth,
        params={"bag_code": "YB-F12-FIX", "shift_id": sid},
    )
    assert v.status_code == 200, v.text
    check = v.json()
    assert check["match"] is True
    assert check["source_match"] == 1
    assert check["same_source"] is True

    # 同事务校验通过，检定主行落库且溯源到正确塘
    r = sample_with_bag(client, auth, sid, "YB-F12-FIX", mj=19.8, moisture=21.0)
    assert r.status_code == 200, r.text
    sample = r.json()
    assert sample["bag_code"] == "YB-F12-FIX"
    assert sample["source_pit_id"] == 2
    assert sample["source_match"] == 1
    rows = shift_samples(client, auth, sid)
    assert len(rows) == 1

    # 机次已结批 → 正式热值证可出，结论跟对源
    r = client.post(
        "/api/certs",
        headers=auth,
        json={"cert_code": "CF-F12-FIX", "shift_id": sid, "as_shadow": False},
    )
    assert r.status_code == 200, r.text
    cert = r.json()
    assert cert["status"] == "正式" and cert["is_shadow"] == 0
    assert cert["grade"] in ("优燃", "合格")

    # 正式证可继续垛入库，事故链路在正确源上闭合
    r = client.post(
        "/api/intakes",
        headers=auth,
        json={
            "intake_code": "IN-F12-FIX",
            "stack_id": 1,
            "cert_id": cert["id"],
            "tons_in": 12.0,
            "as_shadow": False,
        },
    )
    assert r.status_code == 200, r.text


def test_correctly_bound_bag_samples_directly(client, auth):
    chain = build_source_chain(client, auth, tag="BAGPOND3", pit_id=3, batch=False)
    sid = chain["shift_id"]
    r = bind_bag(client, auth, "YB-F12-OK-03", 3)
    assert r.status_code == 200, r.text

    v = client.get(
        "/api/bags/verify",
        headers=auth,
        params={"bag_code": "YB-F12-OK-03", "shift_id": sid},
    )
    assert v.json()["match"] is True

    r = sample_with_bag(client, auth, sid, "YB-F12-OK-03", mj=18.6, moisture=23.0)
    assert r.status_code == 200, r.text
    assert r.json()["source_match"] == 1
    assert len(shift_samples(client, auth, sid)) == 1


def test_unknown_bag_code_is_not_sampled(client, auth):
    chain = build_source_chain(client, auth, tag="BAGPOND4", pit_id=2)
    r = sample_with_bag(client, auth, chain["shift_id"], "YB-F12-GHOST")
    assert r.status_code == 404
    assert "样袋" in r.json()["detail"]
    assert shift_samples(client, auth, chain["shift_id"]) == []


def test_viewer_may_read_bags_but_cannot_bind(client):
    vh = login(client, "viewer")
    r = client.get("/api/bags", headers=vh)
    assert r.status_code == 200
    assert isinstance(r.json(), list)

    r = client.post(
        "/api/bags",
        headers=vh,
        json={"bag_code": "YB-F12-VIEWER", "pit_id": 2},
    )
    # 权限与路径不改：只读账号写操作仍在入口被拒（actor_from → 401）
    assert r.status_code == 401
    assert "只读" in r.json()["detail"]

    # 未登录访问同样被拒
    r = client.get("/api/bags")
    assert r.status_code == 401


def test_bind_requires_existing_pit(client, auth):
    r = bind_bag(client, auth, "YB-F12-BADPIT", 9999)
    assert r.status_code == 404
    assert "塘口" in r.json()["detail"]
