"""peatbriq-12 · 夹具乙：检定页把错挂刷成同源假绿。

收口要求：同源/可检/结论三类状态一律以服务端核验真值为准——
- 跨塘袋的核验接口必须返回 match=false / source_match=0 / same_source=false；
- 被拒取样不进检定样真值表，拒绝痕迹为红；
- 五个页面（绑袋页、检定页、塘口页、总览页、登录页）与导航真实接线，
  检定页渲染函数对 match=0 必出红色「跨塘错挂」，只有 match=1 才绿；
- 若环境有 node，则跑 scripts/f12_mirage_render_check.js 做真实 DOM 字符串渲染核验。
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.pb_f12_common import bind_bag, build_source_chain, sample_with_bag

ROOT = Path(__file__).resolve().parents[1]


def test_verify_endpoint_reports_cross_pond_truth(client, auth):
    chain = build_source_chain(client, auth, tag="MIRAGE", pit_id=2, batch=False)
    sid = chain["shift_id"]
    assert bind_bag(client, auth, "YB-MIRAGE-X", 3).status_code == 200
    assert bind_bag(client, auth, "YB-MIRAGE-OK", 2).status_code == 200

    bad = client.get(
        "/api/bags/verify",
        headers=auth,
        params={"bag_code": "YB-MIRAGE-X", "shift_id": sid},
    )
    assert bad.status_code == 200, bad.text
    cb = bad.json()
    assert cb["match"] is False
    assert cb["source_match"] == 0
    assert cb["same_source"] is False
    assert cb["verdict"] == "跨塘错挂"
    assert "跨塘" in cb["message"]
    # 任何别名口径都不得把错挂说成同源
    assert cb["outcome"] == "跨塘拒绝"

    good = client.get(
        "/api/bags/verify",
        headers=auth,
        params={"bag_code": "YB-MIRAGE-OK", "shift_id": sid},
    ).json()
    assert good["match"] is True
    assert good["source_match"] == 1
    assert good["same_source"] is True


def test_rejected_mis_hang_leaves_red_trace_and_no_sample_row(client, auth):
    chain = build_source_chain(client, auth, tag="MIRAGE2", pit_id=2, batch=False)
    sid = chain["shift_id"]
    assert bind_bag(client, auth, "YB-MIRAGE-REJ", 3).status_code == 200

    r = sample_with_bag(client, auth, sid, "YB-MIRAGE-REJ")
    assert r.status_code == 400

    # 检定页溯源真值表：错挂袋没有任何成功样行
    rows = client.get("/api/cal-samples", headers=auth).json()
    assert [s for s in rows if s["bag_code"] == "YB-MIRAGE-REJ"] == []

    # 核验痕迹表：最新一条为 mismatch 红
    checks = client.get("/api/bag-checks", headers=auth).json()
    rej = [c for c in checks if c["bag_code"] == "YB-MIRAGE-REJ"]
    assert rej and all(c["match_ok"] == 0 for c in rej)

    # 总览看板的跨塘拦截计数与最近痕迹
    dash = client.get("/api/dashboard", headers=auth).json()
    assert dash["bags"]["cross_rejected"] >= 1
    assert any(c["bag_code"] == "YB-MIRAGE-REJ" and c["match_ok"] == 0
               for c in dash["bags"]["recent_checks"])


def test_five_pages_served_and_f12_wired(client):
    for page in ("bag.html", "calorific.html", "cut.html", "index.html", "login.html"):
        r = client.get(f"/{page}")
        assert r.status_code == 200, page
        assert "text/html" in r.headers["content-type"]

    bag_html = client.get("/bag.html").text
    assert 'data-page="bag"' in bag_html
    assert "/assets/app.js" in bag_html

    cal_html = client.get("/calorific.html").text
    assert 'data-page="calorific"' in cal_html

    login_html = client.get("/login.html").text
    assert "peatbriq-12" in login_html
    assert "样袋挂塘锁" in login_html

    app_js = client.get("/assets/app.js").text
    assert "renderBag" in app_js
    assert "bag: renderBag" in app_js
    assert "/api/bags/verify" in app_js
    assert "跨塘错挂" in app_js
    # 徽标 helper 的真值分支：match===false/0 必出 bad 红标
    assert "match === false || match === 0" in app_js
    assert "badge bad" in app_js
    # 检定页取样体携带袋号
    assert 'bag_code: fd.get("bag_code") || null' in app_js
    # 塘口页与总览页都消费样袋台账/看板
    assert "/api/bags" in app_js
    assert "dash.bags" in app_js

    shell_js = client.get("/assets/vue-shell.js").text
    assert "/bag.html" in shell_js and "样袋挂塘" in shell_js

    meta = client.get("/api/meta").json()
    assert "样袋挂塘号" in meta["trace_chain"]
    assert any("样袋挂塘" in b["title"] for b in meta["handbook"])


def test_frontend_render_harness_no_fake_green():
    node = shutil.which("node")
    if not node:
        pytest.skip("环境无 node，跳过前端 DOM 渲染核验")
    harness = ROOT / "scripts" / "f12_mirage_render_check.js"
    assert harness.is_file()
    proc = subprocess.run(
        [node, str(harness)],
        capture_output=True,
        text=True,
        cwd=str(ROOT),
        timeout=60,
    )
    assert proc.returncode == 0, f"node harness failed:\nSTDOUT:{proc.stdout}\nSTDERR:{proc.stderr}"
    assert "F12 MIRAGE RENDER CHECK PASS" in proc.stdout
