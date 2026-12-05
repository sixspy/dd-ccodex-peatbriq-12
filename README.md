# peatbriq · 泥炭压砖燃料台

**所属领域**：其它垂类  
**子方向**：泥炭·压砖结批与热值检定发运

贯通湿基采掘登记 → 晾晒含水采集 → 压砖机次结批 → 热值检定出证 → 垛码入库 → 发运扣垛吨。

## 技术栈

- FastAPI + SQLite（环境变量 `PEATBRIQ_DB`，默认 `data/peatbriq.db`）
- Vue 3 CDN（顶栏导航）+ 静态多页 + 原生 JS 表单，泥炭褐/苔藓绿英雄区
- Docker 单服务，宿主机端口 **13440**

## 演示账号

| 工号 | 口令 | 角色 |
| --- | --- | --- |
| `briquer` | `peat-demo` | 压砖工（可写） |
| `viewer` | `peat-demo` | 只读巡察 |

## 一键起（交付）

```bash
cd projects/30-peatbriq
docker compose up -d --build
```

浏览器打开 http://localhost:13440/login.html

## 本机开发 / 测试

```bash
cd projects/30-peatbriq
pip install -r requirements.txt
uvicorn app:app --reload --port 13440
pytest -q
python scripts/loc_count.py
```

## 业务不变量

1. 采掘塘未核清湿吨 → 禁止挂晾晒架次  
2. 晾晒架未收杆 → 禁止接入压砖机次  
3. 机次未结批 → 禁止出具**正式**热值证（影子证可试算）  
4. 无合格正式热值证 → 禁止垛入库与发运扣吨  
5. 外置氧弹热量计 / 含水快测仪默认为空桩，须联机或手工录入并留痕
6. **peatbriq-12 样袋挂塘**：袋号与塘别强绑定，挂塘写口持「样袋挂塘锁」，争用双挂只许一成；
   检定取样按袋绑塘与机次源塘链同事务核验同源，跨塘整笔失败且检定主行不增；
   检定页红绿徽标只取服务端核验真值，禁止假同源绿标；错挂须纠挂改源确认后方可检定（选定**甲路径**）。

## peatbriq-12 · 样袋号跨塘错挂事故收口

事故主链路：**样袋号跨塘错挂 → 检定取样跟错源 → 检定结论落错源**（编号 peatbriq-12）。
按工单「写路径择一」选定**甲路径（强绑定 + 同事务校验）**，权限与既有路径不变，仅新增：

- `backend/bag_flow.py`：样袋绑定服务（`sample_bags` / `bag_hang_records` / `bag_source_checks`），
  源塘链 `机次→shift_rack_links→rack_ledger_links→cut_ledgers→cut_pits` 核验，
  挂塘写口统一持工单点名的「样袋挂塘锁」= 进程内串行锁 + `mutex_holders/traces` 持久锁痕迹
  + 锁内重读状态 + `sample_bags.bag_code` 唯一约束，多层保证争用双挂只许一成。
- `backend/calorific_flow.py`：`capture_sample` 新增 `bag_code`，同源校验与样主行插入同事务；
  跨塘先留拒绝痕（`bag_source_checks.match_ok=0` + journal）再 400，检定主行不增；
  正式出证对 `source_match=0` 再设一道闸。
- `app.py` 新接口（登录/写权限沿用原 `identity` 口径）：
  `GET/POST /api/bags`、`POST /api/bags/{id}/rebind`、`GET /api/bags/verify`、
  `GET /api/bag-hangs`、`GET /api/bag-checks`、`GET /api/cal-samples`（溯源真值表）；
  `/api/dashboard` 增加 `bags` 板。
- 五页接线：新增 `frontend/bag.html` + `app.js#renderBag`（绑袋/纠挂/核验/台账/锁态）；
  检定页加样袋选择、服务端同源核验面板与溯源表（`sourceBadge` 只认真值）；
  塘口页（cut）加塘口样袋挂塘台账；总览页加 F12 统计与核验痕迹；登录页加事故收束告示；
  顶栏导航加「样袋挂塘」。
- 验收：`tests/pb_f12_bag_pond.py`（夹具甲：跨塘错挂仍检定 → 拒检且主行不增 + 纠挂收束）、
  `tests/pb_f12_mirage_bag.py`（夹具乙：假同源假绿 → 接口真值 + 五页接线 + node DOM 渲染核验
  `scripts/f12_mirage_render_check.js`）、`tests/pb_f12_race_bag.py`（争用双挂双成 → HTTP 多线程/
  四争用者 + 脚本回归）；竞态脚本 `scripts/race_pb_f12_bag.py`（服务层 + HTTP 双场景，`RACE PASS`）。

```bash
.venv/bin/python -m pytest tests/pb_f12_bag_pond.py tests/pb_f12_mirage_bag.py tests/pb_f12_race_bag.py -v
.venv/bin/python scripts/race_pb_f12_bag.py
node scripts/f12_mirage_render_check.js
```

## 后端模块（≥5）

`cut_flow` `dry_flow` `press_batch_flow` `calorific_flow` `bag_flow` `stack_flow` `ship_flow`  
`calorimeter_stub` `moisture_stub` · `store` `identity` `mutex` `policy` · `peat_rules` `domain_ref`

## 前端视图（≥3）

总览、湿基采掘、**样袋挂塘**、晾晒含水、机次结批、热值检定、垛码入库、发运扣垛、外置空桩（9 页）