# 闭店排班 · Plan-first closing ledger

**Where is the report that never arrived?** Publish expected shifts before work starts. The local Hub shows unlinked checks even if the switch, model or operator never started a session. Link an eligible inspection by hand, compare repeated photos and download a store-level brief. No external scheduler, photo hosting or automated sign-off. Hub only; the Android app does not sync with this ledger.

## 五分钟试用 / Try without model weights

在隔离的测试机上使用 Python 3.11+、IANA 时区数据、Node 22 和 [Hub 所需系统库](HUB-PILOT.md)。已有在用数据库请先备份。下面使用全新的临时目录；默认只允许本机连接。打开页面后输入 Hub 令牌（`CG_API_TOKEN` 或 `runs/hub.token`）。**不要公开到互联网**。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r server/requirements-lock.txt
(cd web && npm ci && npm run build)
export CG_RUNS_DIR="$(mktemp -d)"
export CG_DB_PATH="$CG_RUNS_DIR/pilot.db"
export CG_ALERT_WEBHOOK_URL=""
.venv/bin/python -m uvicorn app.main:app --app-dir server --host 127.0.0.1 --port 8010
# 令牌在启动日志里，或查看 "$CG_RUNS_DIR/hub.token"。浏览器打开后先输入该令牌。
```

1. 打开 <http://127.0.0.1:8010/duties>，选 **新增排班**。填「人民路店」「晚班 A」，选择检查表与门店时区。把开始时间设为当前时间的前一分钟，截止设为两分钟后，天数选 2。若刚过零点，首个营业日填开始时间所属日期。核对预览再发布。不会自动创建两张已检查的单据。
2. 首班先不要开单。到点再等一个刷新周期（约 20 秒），或手动刷新。**按时封存 / 已到期 = 0 / 1**。次日班次不会提前计入分母。即使关掉网页再打开，首班仍会显示「到期未关联」。不要把这个状态等同于员工未到岗。
3. 选 **补充复盘**，写明原因与下一次怎么避免。复盘只能提交一次，不会消除缺口。可在允许的补查时段内开单，或在尚未开始的班次注明理由后取消。模型离线也能查看排班与开单，但真实拍摄判读另需配置模型。
4. 打开 **门店复盘摘要**，按门店下钻，或 **恢复同期全部门店**。下载 TXT 发给督导，或下载班次 CSV 对账。导出取整个查询结果，不限当前标签页。简报仅含门店、时间和数量；CSV 另含排班编号和标记。都不含员工字段、照片、复盘与取消原文，店名本身也请勿写个人信息。
5. 在配置好模型的 Hub 上，另一场演练可先用[开关事件](HUB-PILOT.md)创建同店任务，再点 **核对关联**，比对时间、来源和单号。只选确属该班的记录，不要因同名就认领。未明确归属时保留缺口；系统不自动选人或判定已完成。

## 怎么读这张表

| 看到什么 | 实际含义与动作 |
| --- | --- |
| 到期未关联 | 发布的班次已到截止点，仍没有链接巡检。先检查同班候选、设备和排班，再决定是否现场补查。 |
| 超时未封存 | 已关联但仍在进行。可继续检查，或进入[班次交接](SHIFT-HANDOVER.md)，签收不等于检查完成。 |
| 按时 / 逾期封存 | 按巡检的完成时间与截止点比较。截止时刻完成计按时；提前封存的班次在截止后才进入汇总。样张也能形成演示台账，因此这一列不能当合规率。 |
| 截止前未关联 | 统计从未关联或到截止点才关联的班次。即使事后补做，或发现原本已按时封存的旧单，仍保留这条时间提示。 |
| 记录需核对 | 已关联但状态异常，例如没有图片、封存摘要或合理完成时间。不要把它当完成。 |
| 需核对 | 包含超时、缺失、逾期、迟关联、待签收、候选任务、异常记录、样张、重复图或模板变化。门店表中的「待复盘」只数已到期、需要核对且尚无复盘的班次。各指标可重叠。 |

分母只含**在当前查询里已发布、已到期、未取消的班次**。未排班的门店不会凭空出现；店长应核对真实营业表和下一批排班。没有推送时限承诺，网页关闭时不运行定时提醒。默认查询从 UTC 当天前 7 天起共 14 个营业日，按门店当地开始日期归属，不按跨夜后的日期归属。

### 相同照片提示，不是自动定责

- 同店、同检查表、同检查点、不同巡检，且标准化后存入的图片 SHA-256 一致才提示。按入库顺序找上一次匹配；比较页最多展示最近 20 对，不在列表预取图片。
- 点 **两单留图比对** 同时看两次的原件、时点、检查点及编号。点 **重算两单原件与证据链** 重新读取两单文件与链字段，比对已封存的摘要。原件不可用或不匹配时回到现场核对，不能仅靠截图判断。
- 样张由来源标识提示。改图、裁切、转码、翻拍或另行上传样张都可能避开提示；相同画面也可能是演练或重复上传。摘要校验不是防伪签名，不能证明拍摄位置、拍摄人或真实现场状态。页面统计不逐张重算文件。

## 集成约定 / Hub contract

| 方法与路径 | 说明 |
| --- | --- |
| POST `/api/duties/preview` | 传 `store, responsible, checklist, zone, first, days, weekdays, start, end`。首日格式 YYYY-MM-DD，周一 0 至周日 6，时间 HH:MM。返回 UTC 窗口和指纹，不写库。 |
| POST `/api/duties/publish` | 传 `{plan, fingerprint}`。重新核对已解析的检查表版本和班次冲突，返回排班 ID 列表。指纹不是授权凭证。 |
| GET `/api/duties?start=YYYY-MM-DD&days=7&store=...` | 日期、天数、精确店名均可选。最多 31 天、500 班，超出范围返回 422，避免不完整统计。单次读取对每个不同检查表只加载一次。 |
| GET `/api/duties/{id}/options` | 最多列 50 个最近候选。需要核对的单不在列表时不要随便选别单。 |
| POST `/api/duties/{id}/claim` | 传 `{operator}` 开单，或 `{operator, existing}` 显式关联。返回 `session` 和 `reused`。已有关联时相同操作人对同一单重试返回原单，竞争写入不会重复开单。 |
| POST `/api/duties/{id}/cancel` 或 `/review` | 两者均传 `{author, reason}`。前者仅在开始前，后者仅在已到期且未取消时允许一次。 |
| GET `/api/duties/{id}/repeats` | 返回成对的证据 ID、单号、拍摄时点、检查点和摘要，不返回磁盘路径。原件和校验复用已有 Hub 接口。 |

- 以门店 IANA 时区发布 1–31 天的固定窗口，首日在门店昨天至未来 365 天之间。结束时间较早表示跨夜，单班最长 16 小时。已截止、夏令时歧义或跳时拒绝整批。发布后不随时区规则更新而重新排期。
- SQLite 写事务内重新核对同店同表重叠、取消、接手与版本状态。冲突返回 409。若响应丢失先查再操作。配置文件不参与数据库事务，**不要在巡检中覆盖原 YAML**。模板缺失或内容变化时不提供新的接手，已有巡检走原流程，需人工核验当时标准。排班存指纹，不保存历史 YAML。
- 在同一 Hub 上使用唯一、稳定的店名。候选仅限同店名同表、未关联且创建时间不早于发布与开始、严格早于截止的单据，时间精度为秒。迟关联不修改原记录时间。无候选时最晚在截止后 6 小时或下一同店同表班次开始前补开，取较早者。超窗后仍可核对原窗口内已有候选，不能补填一张当时不存在的单据。
- 时间取自 Hub 系统时钟。店名不是租户边界，姓名只是操作标签。此功能不提供身份认证、集中式多租户隔离、自动同步、电子签章、监管审计或安全认证。只在受控设备和有访问控制的内网使用；按门店规则管理、备份、清理照片与导出件。

## 复现 / Reproduce

在仓库根目录完成上述依赖与 Web 构建。在 POSIX 环境安装 Python Playwright，指定可执行 Chromium 路径；未指定时浏览器测试会跳过。

```sh
.venv/bin/python -m pip install playwright
.venv/bin/python -m pytest -q server/tests/test_duties.py
CG_BROWSER_PATH=/path/to/chromium .venv/bin/python -m pytest -q server/tests/test_duties_browser.py
CG_BROWSER_PATH=/path/to/chromium .venv/bin/python -m pytest -q server/tests -m "not e2e"
```

The two browser journeys use the production build, real Uvicorn and isolated SQLite databases. One runs with model services unavailable and simulates a past deadline in the test database. The other posts a synthetic switch event, supplies a deterministic VLM HTTP reply and exercises human confirmation, PDF generation, a repeated image and a missing original. These tests do not benchmark inference or real hardware. The existing `e2e` pytest marker is reserved for the separate live three-model suite (`make e2e`).

场景参考：[7shifts 多店执行报表](https://kb.7shifts.com/hc/en-us/articles/6492980351763-Tasks-Report)、[门店任务未显示的排查](https://kb.7shifts.com/hc/en-us/articles/43999217272467-Why-Aren-t-My-Daily-Task-Lists-Showing-for-Employees)、[Jolt 门店清单](https://www.jolt.com/blog/restaurant-checklists/)、[店主对漏项与交班的讨论](https://www.reddit.com/r/restaurantowners/comments/1aj7a0n/)。仅作需求参考，不代表上述团队使用或认可本项目。
