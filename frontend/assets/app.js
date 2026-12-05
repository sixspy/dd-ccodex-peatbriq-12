/** 泥炭压砖燃料台 · 页内逻辑 */
(function () {
  const PAGE = document.body.dataset.page || "home";
  const main = document.getElementById("main");
  const flashEl = document.getElementById("flash");

  function flash(msg, kind) {
    if (!flashEl) return;
    flashEl.className = "flash " + (kind || "");
    flashEl.textContent = msg;
    flashEl.hidden = !msg;
  }

  function el(tag, cls, html) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }

  function tableFrom(rows, cols) {
    if (!rows || !rows.length) return "<p class='muted'>暂无记录</p>";
    let h = "<table class='data'><thead><tr>";
    cols.forEach((c) => {
      h += `<th>${c.label}</th>`;
    });
    h += "</tr></thead><tbody>";
    rows.forEach((row) => {
      h += "<tr>";
      cols.forEach((c) => {
        const v = c.fmt ? c.fmt(row) : row[c.key];
        h += `<td>${v ?? ""}</td>`;
      });
      h += "</tr>";
    });
    h += "</tbody></table>";
    return h;
  }

  // peatbriq-12：同源状态只渲染服务端核验真值。
  // match=true 才允许绿；false/0 一律红「跨塘错挂」；null/undefined 为未绑袋中性灰。
  function sourceBadge(match) {
    if (match === true || match === 1) {
      return "<span class='badge ok'>同源一致</span>";
    }
    if (match === false || match === 0) {
      return "<span class='badge bad'>跨塘错挂</span>";
    }
    return "<span class='badge gray'>未绑袋</span>";
  }

  function verdictHtml(check) {
    if (!check) return "<div class='verdict muted'>选择样袋与机次后核验同源；跨塘将禁止检定取样。</div>";
    if (check.match) {
      return `<div class="verdict ok">✅ ${check.message || "同源一致，允许检定取样"}</div>`;
    }
    return `<div class="verdict bad">⛔ ${check.message || "跨塘错挂，禁止检定"}</div>`;
  }

  async function renderHome() {
    const [dash, meta] = await Promise.all([API.get("/api/dashboard"), API.get("/api/meta")]);
    const chain = (meta.trace_chain || [])
      .map((s) => `<span>${s}</span>`)
      .join("");
    const bags = dash.bags || { bag_total: 0, hung_total: 0, cross_rejected: 0, recent_checks: [] };
    main.innerHTML = `
      <div class="card"><h2>主链路追溯</h2><div class="chain">${chain}</div>
      <p class="muted">${meta.blurb || ""}</p></div>
      <div class="grid">
        <div class="card"><h2>湿基采掘</h2><div class="stat">${dash.cut.wet_tons_total}</div>
          <span class="muted">累计湿吨 · 已清塘 ${dash.cut.cleared_count}/${dash.cut.pit_count}</span></div>
        <div class="card"><h2>样袋挂塘（peatbriq-12）</h2><div class="stat">${bags.bag_total}</div>
          <span class="muted">在册样袋 · 在挂 ${bags.hung_total} · 跨塘拦截 ${bags.cross_rejected}</span>
          <p style="margin-top:.5rem"><a href="/bag.html">前往样袋绑塘 →</a></p></div>
        <div class="card"><h2>晾晒架次</h2><div class="stat">${dash.dry.open_racks}</div>
          <span class="muted">进行中 / 共 ${dash.dry.rack_total} 架</span></div>
        <div class="card"><h2>压砖机次</h2><div class="stat">${dash.press.batched_count}</div>
          <span class="muted">已结批</span></div>
        <div class="card"><h2>垛场余吨</h2><div class="stat">${dash.stack.remain_tons_total}</div>
          <span class="muted">垛位 ${dash.stack.stack_count}</span></div>
        <div class="card"><h2>累计发运</h2><div class="stat">${dash.ship.shipped_tons}</div>
          <span class="muted">扣垛吨</span></div>
        <div class="card"><h2>外置仪器</h2>
          <p>热量计：<span class="badge ${dash.calorimeter.linked ? "ok" : "warn"}">${dash.calorimeter.linked ? "已联" : "空桩"}</span></p>
          <p>含水仪：<span class="badge ${dash.moisture_meter.linked ? "ok" : "warn"}">${dash.moisture_meter.linked ? "已联" : "空桩"}</span></p>
        </div>
      </div>
      <div class="card"><h2>样袋同源核验痕迹</h2>
        ${tableFrom(bags.recent_checks || [], [
          { key: "bag_code", label: "样袋号" },
          { key: "shift_code", label: "机次" },
          { key: "bag_pit_code", label: "袋绑塘" },
          {
            key: "match_ok",
            label: "同源判定",
            fmt: (r) => sourceBadge(r.match_ok),
          },
          { key: "outcome", label: "处置" },
          { key: "actor", label: "工号" },
        ])}
        <p class="muted">跨塘错挂在检定取样同事务被拒，检定主行不增；页面红/绿均取自服务端核验。</p>
      </div>
      <div class="card handbook"><h2>作业手册</h2><ul>
        ${(meta.handbook || []).map((b) => `<li><strong>${b.title}</strong> — ${b.body}</li>`).join("")}
      </ul></div>`;
  }

  async function renderCut() {
    const [pits, ledgers, zones, bags] = await Promise.all([
      API.get("/api/pits"),
      API.get("/api/ledgers"),
      API.get("/api/ref/zones"),
      API.get("/api/bags"),
    ]);
    const zoneOpts = zones.map((z) => `<option value="${z.zone}">${z.zone}</option>`).join("");
    main.innerHTML = `
      <div class="grid">
        <div class="card">
          <h2>新建采掘塘</h2>
          <form class="inline" id="form-pit">
            <label>塘号<input name="pit_code" required /></label>
            <label>采区<select name="zone_name">${zoneOpts}</select></label>
            <label>预报湿吨<input name="wet_reserve_t" type="number" step="0.1" required /></label>
            <label>备注<input name="note" /></label>
            <button type="submit">登记塘</button>
          </form>
        </div>
        <div class="card">
          <h2>湿基采掘单</h2>
          <form class="inline" id="form-ledger">
            <label>单号<input name="ledger_code" required /></label>
            <label>塘<select name="pit_id">${pits.map((p) => `<option value="${p.id}">${p.pit_code}</option>`).join("")}</select></label>
            <label>湿吨<input name="wet_tons" type="number" step="0.1" required /></label>
            <label>品级<input name="fibre_grade" value="混合" /></label>
            <button type="submit">登记湿吨</button>
          </form>
        </div>
      </div>
      <div class="card">
        <h2>采掘塘一览</h2>
        ${tableFrom(pits, [
          { key: "pit_code", label: "塘号" },
          { key: "zone_name", label: "采区" },
          { key: "wet_reserve_t", label: "余量预报" },
          {
            key: "cleared",
            label: "核清",
            fmt: (r) =>
              r.cleared
                ? "<span class='badge ok'>已清</span>"
                : "<span class='badge warn'>未清</span>",
          },
          { key: "operator", label: "工长" },
        ])}
        <p class="muted">未核清塘禁止挂晾晒架次。</p>
        <div id="pit-actions"></div>
      </div>
      <div class="card">
        <h2>采掘单</h2>
        ${tableFrom(ledgers, [
          { key: "ledger_code", label: "单号" },
          { key: "pit_code", label: "塘" },
          { key: "wet_tons", label: "湿吨" },
          { key: "fibre_grade", label: "纤维品级" },
          { key: "status", label: "状态" },
        ])}
      </div>
      <div class="card">
        <h2>塘口样袋挂塘台账 <span class="badge ok">peatbriq-12</span></h2>
        <div class="guard-note">袋号与塘别强绑；跨塘错挂的样袋在热值检定取样同事务被拒，检定主行不增。
          <a href="/bag.html">前往绑袋页办理挂塘 / 纠挂 →</a></div>
        ${tableFrom(bags, [
          { key: "bag_code", label: "样袋号" },
          { key: "pit_code", label: "绑定塘别" },
          { key: "pit_zone", label: "采区" },
          {
            key: "pit_cleared",
            label: "塘核清",
            fmt: (r) => (r.pit_cleared ? "<span class='badge ok'>已清</span>" : "<span class='badge warn'>未清</span>"),
          },
          { key: "status", label: "袋状态" },
          { key: "bound_by", label: "绑定工号" },
        ])}
      </div>`;
    const act = document.getElementById("pit-actions");
    pits
      .filter((p) => !p.cleared)
      .forEach((p) => {
        const b = el("button", "secondary", `核清 ${p.pit_code}`);
        b.type = "button";
        b.onclick = async () => {
          try {
            await API.post(`/api/pits/${p.id}/clear`, {});
            flash("已核清湿吨", "ok");
            renderCut();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        act.appendChild(b);
      });
    document.getElementById("form-pit").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/pits", Object.fromEntries(fd));
        flash("采掘塘已登记", "ok");
        renderCut();
      } catch (e) {
        flash(e.message, "err");
      }
    };
    document.getElementById("form-ledger").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const body = Object.fromEntries(fd);
      body.pit_id = parseInt(body.pit_id, 10);
      body.wet_tons = parseFloat(body.wet_tons);
      try {
        await API.post("/api/ledgers", body);
        flash("采掘单已入账", "ok");
        renderCut();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderDry() {
    const racks = await API.get("/api/racks");
    const ledgers = await API.get("/api/ledgers");
    const elig = ledgers.filter((l) => l.cleared && l.status !== "晾晒中");
    main.innerHTML = `
      <div class="card">
        <h2>开晾晒架次</h2>
        <form class="inline" id="form-rack">
          <label>架号<input name="rack_code" required /></label>
          <label>模式<select name="drying_mode">
            <option>露天条架</option><option>棚内翻晒</option><option>热风辅助</option>
          </select></label>
          <label>挂接采掘单<select name="ledger_id">${elig.map((l) => `<option value="${l.id}">${l.ledger_code}</option>`).join("")}</select></label>
          <label>备注<input name="note" /></label>
          <button type="submit">开架</button>
        </form>
      </div>
      <div class="card">
        <h2>含水采集</h2>
        <form class="inline" id="form-moist">
          <label>架次<select name="rack_id">${racks.filter((r) => !r.closed).map((r) => `<option value="${r.id}">${r.rack_code}</option>`).join("")}</select></label>
          <label>手工含水%<input name="moisture_pct" type="number" step="0.1" /></label>
          <label><input name="use_stub" type="checkbox" /> 用快测仪空桩</label>
          <button type="submit">记含水</button>
        </form>
      </div>
      <div class="card">
        <h2>晾晒架一览</h2>
        ${tableFrom(racks, [
          { key: "rack_code", label: "架号" },
          { key: "drying_mode", label: "模式" },
          { key: "target_moisture", label: "目标%" },
          {
            key: "closed",
            label: "收杆",
            fmt: (r) => (r.closed ? `已收 ${r.avg_moisture?.toFixed?.(1) ?? r.avg_moisture}%` : "进行中"),
          },
        ])}
        <div id="rack-close"></div>
      </div>`;
    const rc = document.getElementById("rack-close");
    racks
      .filter((r) => !r.closed)
      .forEach((r) => {
        const b = el("button", "", `收杆 ${r.rack_code}`);
        b.onclick = async () => {
          try {
            await API.post(`/api/racks/${r.id}/close`, {});
            flash("架次已收杆", "ok");
            renderDry();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        rc.appendChild(b);
      });
    document.getElementById("form-rack").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const lid = parseInt(fd.get("ledger_id"), 10);
      try {
        await API.post("/api/racks", {
          rack_code: fd.get("rack_code"),
          drying_mode: fd.get("drying_mode"),
          ledger_ids: [lid],
          note: fd.get("note") || "",
        });
        flash("晾晒架已开启", "ok");
        renderDry();
      } catch (e) {
        flash(e.message, "err");
      }
    };
    document.getElementById("form-moist").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/dry-readings", {
          rack_id: parseInt(fd.get("rack_id"), 10),
          moisture_pct: fd.get("moisture_pct") ? parseFloat(fd.get("moisture_pct")) : null,
          use_stub: fd.get("use_stub") === "on",
        });
        flash("含水已采集", "ok");
        renderDry();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderPress() {
    const machines = await API.get("/api/machines");
    const racks = (await API.get("/api/racks")).filter((r) => r.closed);
    const shifts = await API.get("/api/shifts");
    main.innerHTML = `
      <div class="card">
        <h2>开压砖机次</h2>
        <form class="inline" id="form-shift">
          <label>机次号<input name="shift_code" required /></label>
          <label>机台<select name="machine_id">${machines.map((m) => `<option value="${m.id}">${m.machine_code}</option>`).join("")}</select></label>
          <label>晾晒架<select name="rack_id">${racks.map((r) => `<option value="${r.id}">${r.rack_code}</option>`).join("")}</select></label>
          <label>计划砖数<input name="brick_plan" type="number" value="300" /></label>
          <button type="submit">开机次</button>
        </form>
      </div>
      <div class="card">
        <h2>结批</h2>
        <p class="muted">须先录入实际砖数，再点结批。未结批禁止正式热值证。</p>
        <div id="shift-ops"></div>
      </div>
      <div class="card">
        <h2>机次列表</h2>
        ${tableFrom(shifts, [
          { key: "shift_code", label: "机次" },
          { key: "machine_code", label: "机台" },
          { key: "brick_count", label: "砖数" },
          { key: "feed_tons", label: "投料干吨" },
          {
            key: "batched",
            label: "结批",
            fmt: (r) => (r.batched ? `<span class="badge ok">${r.batch_token}</span>` : "进行中"),
          },
        ])}
      </div>`;
    const ops = document.getElementById("shift-ops");
    shifts
      .filter((s) => !s.batched)
      .forEach((s) => {
        const wrap = el("div", "inline");
        const inp = el("input");
        inp.type = "number";
        inp.value = s.brick_count || s.brick_plan || 100;
        const b1 = el("button", "", "记砖数");
        b1.onclick = async () => {
          try {
            await API.patch(`/api/shifts/${s.id}/bricks`, { brick_count: parseInt(inp.value, 10) });
            flash("砖数已更新", "ok");
            renderPress();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        const b2 = el("button", "secondary", "结批");
        b2.onclick = async () => {
          try {
            await API.post(`/api/shifts/${s.id}/batch`, {});
            flash("机次已结批", "ok");
            renderPress();
          } catch (e) {
            flash(e.message, "err");
          }
        };
        wrap.append(`机次 ${s.shift_code} `, inp, b1, b2);
        ops.appendChild(wrap);
      });
    document.getElementById("form-shift").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/shifts", {
          shift_code: fd.get("shift_code"),
          machine_id: parseInt(fd.get("machine_id"), 10),
          rack_ids: [parseInt(fd.get("rack_id"), 10)],
          brick_plan: parseInt(fd.get("brick_plan"), 10) || 0,
          note: "",
        });
        flash("机次已开启", "ok");
        renderPress();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderCalorific() {
    const [shifts, certs, bags, bagSamples] = await Promise.all([
      API.get("/api/shifts"),
      API.get("/api/certs"),
      API.get("/api/bags"),
      API.get("/api/cal-samples"),
    ]);
    const open = shifts.filter((s) => s.batched || true);
    const bagOpts = bags
      .map((b) => `<option value="${b.bag_code}">${b.bag_code} ｜ ${b.pit_code}</option>`)
      .join("");
    const shiftOpts = shifts.map((s) => `<option value="${s.id}">${s.shift_code}</option>`).join("");
    main.innerHTML = `
      <div class="card">
        <h2>热值采样（样袋跨塘同事务校验）</h2>
        <form class="inline" id="form-sample">
          <label>机次<select name="shift_id">${open.map((s) => `<option value="${s.id}">${s.shift_code}</option>`).join("")}</select></label>
          <label>样袋号<select name="bag_code">
            <option value="">不绑袋（旧口径手工样）</option>
            ${bagOpts}
          </select></label>
          <label>绑水%<input name="moisture_pct" type="number" step="0.1" value="22" required /></label>
          <label>手工 MJ/kg<input name="mj_per_kg" type="number" step="0.01" /></label>
          <label><input name="use_stub" type="checkbox" checked /> 热量计空桩</label>
          <button type="submit">记样</button>
        </form>
        <p class="muted">选择样袋后，服务端按「袋绑塘 ↔ 机次源塘」同事务核验；跨塘整笔拒绝且检定主行不增。</p>
      </div>
      <div class="card">
        <h2>样袋同源核验（页面红绿只认服务端）</h2>
        <form class="inline" id="form-verify-bag">
          <label>样袋<select name="bag_code">${bagOpts || "<option value=''>暂无样袋</option>"}</select></label>
          <label>机次<select name="shift_id">${shiftOpts}</select></label>
          <button type="submit">核验同源</button>
        </form>
        <div id="verify-result">${verdictHtml(null)}</div>
      </div>
      <div class="card">
        <h2>出热值证</h2>
        <form class="inline" id="form-cert">
          <label>证号<input name="cert_code" required /></label>
          <label>机次<select name="shift_id">${shiftOpts}</select></label>
          <label><input name="as_shadow" type="checkbox" /> 影子证</label>
          <button type="submit">出证</button>
        </form>
        <p class="muted">正式证须机次已结批。影子证不能垛入库或发运；跨塘错源样袋禁止落正式结论。</p>
      </div>
      <div class="card">
        <h2>检定样袋溯源（服务端核验真值）</h2>
        ${tableFrom(bagSamples, [
          { key: "id", label: "样行" },
          { key: "shift_code", label: "机次" },
          { key: "bag_code", label: "样袋号" },
          { key: "source_pit_code", label: "取样源塘" },
          { key: "mj_per_kg", label: "MJ/kg" },
          {
            key: "source_match",
            label: "同源",
            fmt: (r) => sourceBadge(r.source_match),
          },
          { key: "source", label: "录入来源" },
        ])}
      </div>
      <div class="card">
        <h2>热值证列表</h2>
        ${tableFrom(certs, [
          { key: "cert_code", label: "证号" },
          { key: "shift_code", label: "机次" },
          { key: "grade", label: "档位" },
          { key: "mj_per_kg", label: "MJ/kg" },
          { key: "status", label: "状态" },
        ])}
      </div>`;
    const verifyBox = document.getElementById("verify-result");
    document.getElementById("form-verify-bag").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      const code = fd.get("bag_code");
      const sid = fd.get("shift_id");
      if (!code) {
        verifyBox.innerHTML = verdictHtml({ match: false, message: "请先选择已登记样袋" });
        return;
      }
      try {
        const check = await API.get(
          `/api/bags/verify?bag_code=${encodeURIComponent(code)}&shift_id=${encodeURIComponent(sid)}`
        );
        verifyBox.innerHTML = verdictHtml(check);
      } catch (e) {
        verifyBox.innerHTML = verdictHtml({ match: false, message: e.message });
      }
    };
    document.getElementById("form-sample").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/cal-samples", {
          shift_id: parseInt(fd.get("shift_id"), 10),
          moisture_pct: parseFloat(fd.get("moisture_pct")),
          mj_per_kg: fd.get("mj_per_kg") ? parseFloat(fd.get("mj_per_kg")) : null,
          use_stub: fd.get("use_stub") === "on",
          bag_code: fd.get("bag_code") || null,
        });
        flash("热值样已记（同源校验通过）", "ok");
        renderCalorific();
      } catch (e) {
        flash(e.message, "err");
        // 跨塘被拒后整页刷新，再把新核验面板刷成服务端判定的红色真值；
        // 绝不在前端把错挂乐观渲染成同源绿。
        await renderCalorific();
        try {
          const code = fd.get("bag_code");
          const sid = fd.get("shift_id");
          if (code) {
            const check = await API.get(
              `/api/bags/verify?bag_code=${encodeURIComponent(code)}&shift_id=${encodeURIComponent(sid)}`
            );
            const box = document.getElementById("verify-result");
            if (box) box.innerHTML = verdictHtml(check);
          }
        } catch (_) { /* 核验回读失败时保留顶部错误 flash */ }
      }
    };
    document.getElementById("form-cert").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/certs", {
          cert_code: fd.get("cert_code"),
          shift_id: parseInt(fd.get("shift_id"), 10),
          as_shadow: fd.get("as_shadow") === "on",
        });
        flash("热值证已出", "ok");
        renderCalorific();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderStack() {
    const stacks = await API.get("/api/stacks");
    const certs = (await API.get("/api/certs")).filter((c) => !c.is_shadow && c.status === "正式");
    const intakes = await API.get("/api/intakes");
    main.innerHTML = `
      <div class="card">
        <h2>垛码入库</h2>
        <form class="inline" id="form-intake">
          <label>入库单<input name="intake_code" required /></label>
          <label>垛<select name="stack_id">${stacks.map((s) => `<option value="${s.id}">${s.stack_code}</option>`).join("")}</select></label>
          <label>热值证<select name="cert_id">${certs.map((c) => `<option value="${c.id}">${c.cert_code}</option>`).join("")}</select></label>
          <label>吨<input name="tons_in" type="number" step="0.1" required /></label>
          <button type="submit">入库</button>
        </form>
      </div>
      <div class="card">
        <h2>垛位</h2>
        ${tableFrom(stacks, [
          { key: "stack_code", label: "垛码" },
          { key: "yard_slot", label: "场位" },
          { key: "remain_tons", label: "余吨" },
          { key: "cap_tons", label: "容量" },
          { key: "status", label: "状态" },
        ])}
      </div>
      <div class="card">
        <h2>入库记录</h2>
        ${tableFrom(intakes, [
          { key: "intake_code", label: "单号" },
          { key: "stack_code", label: "垛" },
          { key: "cert_code", label: "热值证" },
          { key: "tons_in", label: "吨" },
          { key: "status", label: "状态" },
        ])}
      </div>`;
    document.getElementById("form-intake").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/intakes", {
          intake_code: fd.get("intake_code"),
          stack_id: parseInt(fd.get("stack_id"), 10),
          cert_id: parseInt(fd.get("cert_id"), 10),
          tons_in: parseFloat(fd.get("tons_in")),
          as_shadow: false,
        });
        flash("已垛入库", "ok");
        renderStack();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderShip() {
    const stacks = (await API.get("/api/stacks")).filter((s) => s.remain_tons > 0);
    const certs = (await API.get("/api/certs")).filter(
      (c) => !c.is_shadow && c.status === "正式" && (c.grade === "优燃" || c.grade === "合格")
    );
    const rows = await API.get("/api/dispatches");
    const berths = await API.get("/api/ref/berths");
    main.innerHTML = `
      <div class="card">
        <h2>发运扣垛</h2>
        <form class="inline" id="form-ship">
          <label>发运单<input name="dispatch_code" required /></label>
          <label>垛<select name="stack_id">${stacks.map((s) => `<option value="${s.id}">${s.stack_code} (${s.remain_tons}t)</option>`).join("")}</select></label>
          <label>热值证<select name="cert_id">${certs.map((c) => `<option value="${c.id}">${c.cert_code}</option>`).join("")}</select></label>
          <label>吨<input name="tons_out" type="number" step="0.1" required /></label>
          <label>泊位<select name="berth">${berths.map((b) => `<option>${b.berth}</option>`).join("")}</select></label>
          <button type="submit">扣垛发运</button>
        </form>
        <p class="muted">无合格正式热值证禁止扣吨。</p>
      </div>
      <div class="card">
        <h2>发运记录</h2>
        ${tableFrom(rows, [
          { key: "dispatch_code", label: "单号" },
          { key: "stack_code", label: "垛" },
          { key: "tons_out", label: "吨" },
          { key: "berth", label: "泊位" },
          { key: "grade", label: "证档" },
        ])}
      </div>`;
    document.getElementById("form-ship").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      try {
        await API.post("/api/dispatches", {
          dispatch_code: fd.get("dispatch_code"),
          stack_id: parseInt(fd.get("stack_id"), 10),
          cert_id: parseInt(fd.get("cert_id"), 10),
          tons_out: parseFloat(fd.get("tons_out")),
          berth: fd.get("berth"),
        });
        flash("发运已记账", "ok");
        renderShip();
      } catch (e) {
        flash(e.message, "err");
      }
    };
  }

  async function renderStubs() {
    const cal = await API.get("/api/stubs/calorimeter");
    const moist = await API.get("/api/stubs/moisture");
    const mutex = await API.get("/api/mutex");
    main.innerHTML = `
      <div class="grid">
        <div class="card">
          <h2>氧弹热量计空桩</h2>
          <p>联机：${cal.linked ? "是" : "否"} · 最近 ${cal.last_mj_kg ?? "—"} MJ/kg</p>
          <form class="inline" id="form-cal">
            <label><input name="linked" type="checkbox" ${cal.linked ? "checked" : ""}/> 联机</label>
            <label>MJ/kg<input name="last_mj_kg" type="number" step="0.01" value="${cal.last_mj_kg ?? 19}" /></label>
            <button type="submit">保存</button>
          </form>
        </div>
        <div class="card">
          <h2>含水快测仪空桩</h2>
          <p>联机：${moist.linked ? "是" : "否"} · 最近 ${moist.last_pct ?? "—"} %</p>
          <form class="inline" id="form-mst">
            <label><input name="linked" type="checkbox" ${moist.linked ? "checked" : ""}/> 联机</label>
            <label>含水%<input name="last_pct" type="number" step="0.1" value="${moist.last_pct ?? 25}" /></label>
            <button type="submit">保存</button>
          </form>
        </div>
      </div>
      <div class="card">
        <h2>互斥痕迹</h2>
        ${tableFrom(mutex.traces || [], [
          { key: "lock_name", label: "锁" },
          { key: "actor", label: "工号" },
          { key: "outcome", label: "结果" },
          { key: "created_at", label: "时间" },
        ])}
      </div>`;
    document.getElementById("form-cal").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      await API.patch("/api/stubs/calorimeter", {
        linked: fd.get("linked") === "on",
        last_mj_kg: parseFloat(fd.get("last_mj_kg")),
      });
      flash("热量计桩已更新", "ok");
      renderStubs();
    };
    document.getElementById("form-mst").onsubmit = async (ev) => {
      ev.preventDefault();
      const fd = new FormData(ev.target);
      await API.patch("/api/stubs/moisture", {
        linked: fd.get("linked") === "on",
        last_pct: parseFloat(fd.get("last_pct")),
      });
      flash("含水仪桩已更新", "ok");
      renderStubs();
    };
  }

  async function renderBag() {
    const [pits, bags, hangs, shifts, mutexState] = await Promise.all([
      API.get("/api/pits"),
      API.get("/api/bags"),
      API.get("/api/bag-hangs?limit=60"),
      API.get("/api/shifts"),
      API.get("/api/mutex"),
    ]);
    const pitOpts = pits
      .map((p) => `<option value="${p.id}">${p.pit_code}｜${p.zone_name}${p.cleared ? "｜已清" : "｜未清"}</option>`)
      .join("");
    const bagOpts = bags.map((b) => `<option value="${b.bag_code}">${b.bag_code} ｜ ${b.pit_code}</option>`).join("");
    const shiftOpts = shifts.map((s) => `<option value="${s.id}">${s.shift_code}</option>`).join("");
    const bagLockHolders = (mutexState.holders || []).filter((h) => (h.lock_name || "").startsWith("样袋挂塘锁"));
    const bagLockTraces = (mutexState.traces || [])
      .filter((t) => (t.lock_name || "").startsWith("样袋挂塘锁"))
      .slice(0, 20);

    main.innerHTML = `
      <div class="card">
        <h2>样袋挂塘绑定（甲路径 · 袋号↔塘别强绑）</h2>
        <div class="guard-note">挂塘写口持「样袋挂塘锁」；同一袋号跨塘重复挂直接冲突失败，争用双挂只许一成。
          跨塘错挂的样袋在检定取样时同事务被拒，检定主行不增。</div>
        <form class="inline" id="form-bag-bind">
          <label>样袋号<input name="bag_code" required placeholder="YB-F12-01" /></label>
          <label>挂塘塘别<select name="pit_id">${pitOpts}</select></label>
          <label>备注<input name="note" placeholder="塘口挂袋说明" /></label>
          <button type="submit">绑定挂塘</button>
        </form>
      </div>
      <div class="grid">
        <div class="card">
          <h2>纠挂改源（错挂纠错出口）</h2>
          <form class="inline" id="form-bag-rebind">
            <label>样袋<select name="bag_id">${bags.map((b) => `<option value="${b.id}">${b.bag_code}（现绑 ${b.pit_code}）</option>`).join("")}</select></label>
            <label>正确塘别<select name="pit_id">${pitOpts}</select></label>
            <label>纠挂原因<input name="reason" placeholder="如：塘口换班错挂，核清实物源塘" /></label>
            <button type="submit" class="secondary">确认纠挂改源</button>
          </form>
          <p class="muted">纠挂在锁内原子改绑并留痕；确认后同源核验通过方可检定写入。</p>
        </div>
        <div class="card">
          <h2>取样前同源核验</h2>
          <form class="inline" id="form-bag-verify">
            <label>样袋<select name="bag_code">${bagOpts || "<option value=''>暂无样袋</option>"}</select></label>
            <label>机次<select name="shift_id">${shiftOpts}</select></label>
            <button type="submit">核验</button>
          </form>
          <div id="bag-verify-result">${verdictHtml(null)}</div>
        </div>
      </div>
      <div class="card">
        <h2>样袋绑定台账</h2>
        ${tableFrom(bags, [
          { key: "bag_code", label: "样袋号" },
          { key: "pit_code", label: "绑定塘别" },
          { key: "pit_zone", label: "采区" },
          {
            key: "pit_cleared",
            label: "塘核清",
            fmt: (r) => (r.pit_cleared ? "<span class='badge ok'>已清</span>" : "<span class='badge warn'>未清</span>"),
          },
          { key: "status", label: "状态" },
          { key: "bound_by", label: "绑定工号" },
          { key: "bound_at", label: "绑定时间" },
          { key: "note", label: "备注" },
        ])}
      </div>
      <div class="card">
        <h2>挂塘 / 纠挂流水（塘别台账）</h2>
        ${tableFrom(hangs, [
          { key: "created_at", label: "时间" },
          { key: "bag_code", label: "样袋号" },
          { key: "action", label: "动作" },
          { key: "pit_code", label: "塘别" },
          { key: "actor", label: "工号" },
          {
            key: "outcome",
            label: "结果",
            fmt: (r) =>
              r.outcome === "won"
                ? "<span class='badge ok'>成</span>"
                : r.outcome === "lost"
                  ? "<span class='badge bad'>拒</span>"
                  : "<span class='badge gray'>幂等</span>",
          },
          { key: "reason", label: "说明" },
        ])}
      </div>
      <div class="card">
        <h2>「样袋挂塘锁」争用状态</h2>
        ${
          bagLockHolders.length
            ? tableFrom(bagLockHolders, [
                { key: "lock_name", label: "锁名" },
                { key: "holder", label: "持锁人" },
                { key: "generation", label: "代次" },
                { key: "expires_at", label: "到期" },
              ])
            : "<p class='muted'>当前无持锁（临界区结束即释放）。</p>"
        }
        <h2 style="margin-top:1rem">锁痕迹</h2>
        ${tableFrom(bagLockTraces, [
          { key: "lock_name", label: "锁" },
          { key: "actor", label: "工号" },
          {
            key: "outcome",
            label: "结果",
            fmt: (r) => (r.outcome === "won" ? "<span class='badge ok'>won</span>" : "<span class='badge bad'>lost</span>"),
          },
          { key: "created_at", label: "时间" },
        ])}
      </div>`;

  const verifyBox = document.getElementById("bag-verify-result");
  document.getElementById("form-bag-verify").onsubmit = async (ev) => {
    ev.preventDefault();
    const fd = new FormData(ev.target);
    const code = fd.get("bag_code");
    const sid = fd.get("shift_id");
    if (!code) {
      verifyBox.innerHTML = verdictHtml({ match: false, message: "请先绑定样袋" });
      return;
    }
    try {
      const check = await API.get(
        `/api/bags/verify?bag_code=${encodeURIComponent(code)}&shift_id=${encodeURIComponent(sid)}`
      );
      verifyBox.innerHTML = verdictHtml(check);
    } catch (e) {
      verifyBox.innerHTML = verdictHtml({ match: false, message: e.message });
    }
  };

  document.getElementById("form-bag-bind").onsubmit = async (ev) => {
    ev.preventDefault();
    const fd = new FormData(ev.target);
    try {
      await API.post("/api/bags", {
        bag_code: fd.get("bag_code"),
        pit_id: parseInt(fd.get("pit_id"), 10),
        note: fd.get("note") || "",
      });
      flash("样袋已绑定挂塘", "ok");
      renderBag();
    } catch (e) {
      flash(e.message, "err");
    }
  };

  document.getElementById("form-bag-rebind").onsubmit = async (ev) => {
    ev.preventDefault();
    const fd = new FormData(ev.target);
    try {
      await API.post(`/api/bags/${fd.get("bag_id")}/rebind`, {
        pit_id: parseInt(fd.get("pit_id"), 10),
        reason: fd.get("reason") || "",
      });
      flash("纠挂改源已原子完成，可重新核验检定", "ok");
      renderBag();
    } catch (e) {
      flash(e.message, "err");
    }
  };
}

  function bindNav() {
    /* 顶栏由 vue-shell.js 托管 */
  }

  const routes = {
    home: renderHome,
    cut: renderCut,
    bag: renderBag,
    dry: renderDry,
    press: renderPress,
    calorific: renderCalorific,
    stack: renderStack,
    ship: renderShip,
    stubs: renderStubs,
  };

  async function boot() {
    if (PAGE !== "login") API.requireAuth();
    bindNav();
    const fn = routes[PAGE];
    if (fn && main) {
      try {
        await fn();
      } catch (e) {
        flash(e.message, "err");
      }
    }
  }

  if (PAGE === "login") {
    const form = document.getElementById("login-form");
    if (form) {
      form.onsubmit = async (ev) => {
        ev.preventDefault();
        const fd = new FormData(form);
        try {
          const res = await API.login(fd.get("login_name"), fd.get("password"));
          localStorage.setItem("peatbriq_token", res.token);
          localStorage.setItem("peatbriq_user", JSON.stringify(res.user));
          window.location.href = "/index.html";
        } catch (e) {
          flash(e.message, "err");
        }
      };
    }
  } else {
    boot();
  }
})();