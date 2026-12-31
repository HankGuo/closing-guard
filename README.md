# 打烊 · Closing Guard

<p align="center">
  <strong>让每次闭店都留下照片、AI 初审和人工复核记录。</strong><br/>
  <sub>OpenBMB MiniCPM 端侧多模态实战 · 支持「一部旧手机纯离线单机跑通」与「智能开关触发待办、员工拍照复核」双模部署</sub>
</p>


### 昨晚有 4 个店要关门，为什么只收到 3 份台账？

打开 Hub 首页 → **核对本周闭店排班**。先发布每店的闭店时段，哪怕无人开单、门磁没有上报，第四家店到点也会显示「到期未关联」。可核对已有检查、安排补查、记录复盘，或打开「两单留图比对」检查同店同项的重复图片。按店下载数量简报或班次 CSV，无须把照片发到群里。

**按时封存只描述时间，不是安全证明。** 排班不会替人签收、确认、放行。新流程仅适用于本机 Hub，不改 Android。[不装模型先试一次 / Quick start](docs/DUTIES.md)

### 多个工位，交班只填一次

在 Hub 的「交接看板」筛出有关键待办的巡检，选择同店尚未指派的检查单，核对待办后一次交给下一班。若已有同事提交或待办有变化，整批退回，不会覆盖接手人。签收、现场核验和完成仍逐单进行。见[交接流程和复验步骤](docs/SHIFT-HANDOVER.md)。

### English Summary

**Closing Guard** is a local-first assistant for a human-run closing checklist.
A standalone Android app and a store hub support image review and logging.
A smart-switch event opens an **unfinished task** on the hub. It is not a camera
capture, a sign-off or proof of safety. Capture evidence and have a person review
critical items before generating a report.

- **Local by default** — local models and SQLite on the hub; an external notification service is optional.
- **[Plan-first shift ledger](docs/DUTIES.md)** — see missing checks even if no device reports in. Reconcile an existing task, inspect matching photo hashes side by side and download a per-store briefing. A sealed record is not a safety certification.
- **Shift queue** — filter open checks and assign up to 20 unclaimed sessions of the same named shop at once. A stale selection rejects the whole batch. Review and acknowledgment stay individual.
- **Recovery** — the hub keeps tasks and hook deduplication in SQLite across process restarts.
- **Evidence integrity** — the chain checks normalized photos and selected fields, not a cryptographic manager signature.
- **Real hardware benchmarks** — Huawei P30 Pro and Apple M1, published in [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md)
- **Stack** — Python · FastAPI · Android JNI · React · MiniCPM-V · MiniCPM-OCR

> Keywords: `store closing safety` · `retail security agent` · `tamper-evident audit log` · `on-device VLM`
> `local-first AI` · `shop closing checklist automation` · `offline computer vision` · `SHA-256 hash chain` ·
> `MiniCPM-V 4.7 1B` · `MiniCPM-OCR 1.0` · `MiniCPM-OCR-Jev` · `OpenBMB MiniCPM` · `on-device MiniCPM` ·
> `edge VLM` · `OpenBMB` · `llama.cpp on-device` · `Android computer vision`

<p align="center">
  <a href="https://github.com/HankGuo/closing-guard/actions/workflows/ci.yml"><img src="https://github.com/HankGuo/closing-guard/actions/workflows/ci.yml/badge.svg" alt="CI"/></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache_2.0-blue.svg" alt="License"/></a>
  <a href="android/"><img src="https://img.shields.io/badge/Android_APK-v0.2.0_On--Device_JNI-10b981.svg" alt="Android On-Device"/></a>
  <a href="https://github.com/OpenBMB/MiniCPM-V"><img src="https://img.shields.io/badge/MiniCPM--V-4.7_1B-0f766e.svg" alt="MiniCPM-V 4.7 1B"/></a>
  <a href="https://github.com/OpenBMB/MiniCPM-OCR"><img src="https://img.shields.io/badge/MiniCPM--OCR-1.0-0f766e.svg" alt="MiniCPM-OCR 1.0"/></a>
  <a href="https://huggingface.co/openbmb/MiniCPM-OCR-Jev"><img src="https://img.shields.io/badge/MiniCPM--OCR--Jev-2B-d97706.svg" alt="MiniCPM-OCR-Jev"/></a>
</p>

<p align="center">
  <a href="https://github.com/HankGuo/closing-guard/releases/latest"><strong>📲 下载真机离线版 Android APK (v0.2.0)</strong></a> ·
  <a href="docs/p30pro_sample_closing_certificate.pdf"><strong>📄 查看 P30 Pro 真机生成的 A4 PDF 台账原件</strong></a> ·
  <a href="https://github.com/HankGuo/closing-guard/releases/download/v0.1.5/demo_v2.mp4"><strong>🎬 观看 58 秒闭环演示视频</strong></a> ·
  <a href="docs/BENCHMARKS.md"><strong>📊 华为 P30 Pro &amp; M1 实测基准</strong></a>
</p>

![Closing Guard v0.2 双模架构图](docs/screenshots/dual_mode_architecture.svg)

---

## 一句话看懂它能干什么

餐饮与街边小店每天打烊都要做**「闭店三关一闭 + 抄表」**（**关气、关水、关电、锁门、抄表**）。现实里大多数小店靠店员往微信群丢一张随手拍的模糊照片配文“已闭店”——阀门到底转没转到 90°、净水器进水阀关没关、挂锁是不是虚挂，没人细看，出了事也拿不出可信记录。

**打烊（Closing Guard）v0.2** 用 **OpenBMB MiniCPM 端侧小模型家族 + 传统视觉硬门禁 + SHA-256 证据哈希链**，把闭店巡检做成了**本地运行、外发通知可选**的两种即用形态：

1. **形态 A · 单机纯端侧版（零硬件增购，街边独立小店首选）**  
   直接在一台淘汰闲置安卓手机（真机实测 **华为 P30 Pro · 麒麟 980 · HarmonyOS 4.0**）里通过 C++ JNI 本地运行 **`MiniCPM-V 4.7 1B` + `MiniCPM-OCR 1.0`**。**不需要买电脑、不需要配服务器、断网可用**：明火 `142ms` 硬阻断并锁死签字键 → 关键项强制店员现场目视双签 → 手机端秒出 **A4《闭店安全核验与防篡改存证台账 PDF》** 一键发群留档。
2. **形态 B · 门店边缘盒 + 员工现场复核**
   开关或门磁事件可以创建检查任务。员工从 Web 首页继续检查，逐项采集照片，
   查看本地推理结果、复核关键项，再生成台账。**没有自动抓流、静默放行或告警时效保证。**
   详见[事件接入、断点恢复与试点验收](docs/HUB-PILOT.md)。

---

## 华为 P30 Pro 真机实测界面（物理真机 · 零 Mock）

> 测试终端：**HUAWEI P30 Pro (`VOG-AL00`)** · Kirin 980 (`2×A76@2.60GHz + 2×A76@1.92GHz + 4×A55@1.80GHz`) · 8GB RAM · HarmonyOS 4.0.0。权重存放于手机本地 `/sdcard/Android/data/com.closingguard.app/files/models/`，全程无云端请求。

| ① 端侧 VLM 合格初审 + 待人工复核双签 | ② CV 明火硬阻断（142ms 锁死放行） | ③ 五防线全闭环 + SHA-256 封存台账 |
| :---: | :---: | :---: |
| ![P30 Pro VLM Pass](docs/screenshots/p30pro_01_workbench.png) | ![P30 Pro Flame Blocked](docs/screenshots/p30pro_02_flame_blocked.png) | ![P30 Pro Sealed Report](docs/screenshots/p30pro_03_sealed_report.png) |
| `MiniCPM-V 4.7 1B (v82)` 判读阀门垂直关闭，仍强制要求值班店长点按琥珀色签字键 | 检出灶头高饱和蓝橙火焰立即硬判 `FAIL`，物理禁用签字按钮，强制排除隐患重拍 | 完成「关气·关水·关电·锁门·抄表 (`00123.456 m³`)」，生成防篡改 PDF 与 CSV 证书 |

桌面与门店边缘盒 Web 督导看板同样开箱即用：

![Closing Guard Web Hub](docs/screenshots/web_01_home.png)

---

## 为什么不是“又一个拍照打卡表”？

起心动念来自一次深夜在街边面馆吃饭：打烊时店员对着灶台随手拍了张照发进工作群说“关好了”，其实燃气总阀在画面最边缘根本看不清开闭；更常见的是后厨净水器/洗碗机进水球阀没关，半夜水压升高软管爆裂，第二天把楼下商铺吊顶泡穿赔上数万元。

传统方案在街边小店身上有两道死结：
- **纯表单打卡（问卷星 / 群接龙）**：只要传张图就能点提交，拍糊了、没关死、拿昨晚旧图糊弄都能混过去。
- **重型物联网改造（智能机械手阀 + 工业云平台）**：动辄数千元施工费加每年数百元云服务费，高毛利商场付得起，利润微薄的夫妻老婆店根本不会装。

**打烊（Closing Guard）走的是第三条路——「AI 有权拒绝放行 + 关键项必须人签字 + 照片和判定记录可校验」：**

| 防线检查点 | 核验方式 | 拦截什么真实隐患 | 放行规则 |
|---|---|---|---|
| **① 关气 · 燃气总阀** | 彩色手柄 90° 几何 + `MiniCPM-V 4.7 1B` + 蓝橙明火/暗场余火检测 | 忘关总阀、灶具小火慢炖忘关火 | 明火一票否决 `FAIL`；AI `PASS` 后仍须人工复核签字 |
| **② 关水 · 给水总球阀** | 球阀长柄 90° 垂直度 CV + `MiniCPM-V 4.7 1B` 积水渗漏判读 | 夜间市政水压升高冲爆净水器/波纹软管泡店 | 手柄平行 (`0°`) 判 `FAIL`；关键项强制人工签字 |
| **③ 关电 · 配电箱总闸** | `MiniCPM-V 4.7 1B` 断路器状态判读 | 排烟风机、电磁大锅灶、灯箱未断电过热起火（保留冷链常开电） | 关键项强制人工目视核对各回路后签字 |
| **④ 锁门 · 后门/卷帘门** | `MiniCPM-V 4.7 1B` 锁梁/地锁插销咬合判读 | 挂锁虚挂假锁、消防后门半掩失窃 | 锁梁张开判 `FAIL`；关键项强制人工签字 |
| **⑤ 抄表 · 燃气/水电表** | `MiniCPM-OCR 1.0` 字轮提取 + `MiniCPM-OCR-Jev 2B` 一致性门控 | 建立闭店读数基线，次日早班比对揪出夜间暗管微漏气/跑水 | 字轮半滚或 Jev 低分自动转人工核对，不瞎编数字 |

> **行业背景参考**：据国家消防救援局及公开行业消防统计通报（2023–2025 公开报道口径），餐饮场所火灾绝大部分集中于中小型沿街门店，电气线路故障、用火遗留与燃气隐患居首；同时商业物业管理规范普遍要求餐饮租户落实闭店「关水、关电、关气、锁门」台账备查（具体统计口径请以应急管理部门原始公报为准）。

---

## 硬核工程亮点（为什么能在旧手机上跑稳？）

### 1. 三档 ARM64 SIMD 运行时自动派发（麒麟 980 实测提速 `2.61×`）
针对不同年代闲置安卓手机的指令集差异，Android APK 内置运行时 `/proc/cpuinfo` 探针（[`CpuFeatures.kt`](android/app/src/main/java/com/closingguard/app/ml/CpuFeatures.kt)），在启动时动态预加载最优算子库：
- **`v86` 档（ARMv8.6-A+，`i8mm + bf16 + dotprod`）**：骁龙 8 Gen 1+ / 天玑 9000+ 旗舰芯满血矩阵加速；
- **`v82` 档（ARMv8.2-A+，`dotprod + fp16 + KleidiAI neon_dotprod`）**：精准命中 **华为 P30 Pro（麒麟 980）**、骁龙 855/865/778G 等主力退役神机；
- **`baseline` 档（ARMv8.0-A）**：兼容骁龙 636（如 Nokia X6）等十年前入门旧机不崩溃。

在 **华为 P30 Pro (`HUAWEI VOG-AL00`)** 上对 `MiniCPM-V-4_7-1B-Q4_K_M.gguf` 的实测吞吐对比：
- **Prompt 预填充 (`pp128`)**：从基线 `39.59 ± 1.05 tok/s` 跃升至 **`103.51 ± 0.42 tok/s`（`2.61×` 提速）**
- **Token 解码 (`tg64`)**：从基线 `21.23 ± 0.26 tok/s` 提升至 **`26.91 ± 0.83 tok/s`（`1.27×` 提速）**

### 2. 攻克鸿蒙外部存储 `mmap` 死锁与异构大小核木桶效应
- **流式加载绕过 FUSE 页锁**：实测发现华为 HarmonyOS 4.0 的 `/sdcard/Android/data/`（HMDFS/SDCardFS 层）对 GB 级 GGUF 执行默认 `mmap` 会触发内核 `mmap_sem` 阻塞。[`llama_jni.cpp`](android/app/src/main/cpp/llama_jni.cpp) 自动识别外部存储路径并切换为顺序 `fread` + KleidiAI 权重重排，**641MB 语言模型仅需 `1.85 秒` 完成加载**。
- **Cortex-A76 大核亲和性绑定**：在 8 核异构 SoC 上自动通过 `sched_setaffinity` 将推理线程池绑定至高频性能核（`cpu4..7`），避免 OpenMP 同步屏障被低频 A55 小核拖慢。

### 3. 确定性视觉安全门禁优先于大模型幻觉
1B 视觉模型并非万能——我们从架构上禁止大模型单点决定安全：
```text
1) Laplacian 清晰度 / 暗场亮度不合格   ──► 直接拦截返回 unsure（提示开补光灯重拍，不白烧算力）
2) HSV 蓝橙火焰 / 熄灯暗场余火热斑命中 ──► 142ms 直接硬判 FAIL（哪怕 VLM 误判 pass 也一票否决！）
3) 饱和度加权球阀手柄角度偏差 > 容差   ──► 分离红/黄/蓝手柄与金属水管边缘（实测开关阀角度差精准 90.0°），越界即拦截
4) MiniCPM-OCR + Jev 2B 一致性核验     ──► 测试卡正确读数 Jev 0.983 放行；字轮半滚水表 Jev 0.004 自动转人工核对
5) 四大关键安全项全部通过后            ──► 仍须值班责任人点按「本人已现场目视复核无误」签字，方可解锁封存
```

### 4. 会话级 SHA-256 校验

Hub 在照片标准化后计算摘要，把检查点、采集时间、来源、判定、置信度等字段串联。
`GET /api/verify/{session_id}` 可复算图片和记录，已封存会话还须检查 `matches_session`。
**人工复核动作及备注未纳入此链**；点击确认不是密码学签名，不提供防抵赖或安全保证。

---

## 快速开始（3 种方式任选）

### 方式 A：一部安卓手机纯离线体验（零电脑依赖）

1. 从 [GitHub Releases](https://github.com/HankGuo/closing-guard/releases/latest) 下载安装 **`closing-guard-arm64-v0.2.0.apk`**（Android 7.0+，`arm64-v8a`）。
2. **零权重即刻预演**：安装后直接打开 App，点击任意检查点的「**合格样张 / 隐患阻断**」，即可立即体验 CV 明火 142ms 硬阻断、球阀 90° 角度门禁、人工双签与 A4 PDF 安全存证台账生成。
3. **推入端侧 GGUF 模型开启 100% 手机本地推理**（手机连接电脑执行一条脚本，免 Root）：
   ```bash
   make models                              # 下载 MiniCPM-V 4.7 1B 与 MiniCPM-OCR 1.0 GGUF
   bash scripts/push_models_to_phone.sh     # 推送权重至 /sdcard/Android/data/com.closingguard.app/files/models/
   ```
   重启 App 顶部状态栏即自动点亮 `SIMD:v82 · V4.7-1B + OCR-1.0 已就绪`。

### 方式 B：电脑 / 店内边缘盒一键跑通三模型全栈（Mac / Linux / WSL2）

```bash
git clone https://github.com/HankGuo/closing-guard.git
cd closing-guard
make demo          # 自动检查环境 → 装依赖 → 下载模型 → 拉起 llama-server 与 FastAPI → 打开 http://localhost:8010
```

> 环境要求：Python 3.11+、Node 20+、`llama-server` 在 `PATH`（macOS 可 `brew install llama.cpp`），内存 ≥ 8GB（三模型常驻建议 16GB）。只想快速跑单元测试验证代码逻辑无需下载模型：`make setup && make test`。

### 方式 C：接入智能开关，创建检查待办

先按方式 B 启动 Hub。默认只监听 `127.0.0.1`。打开页面后输入启动日志或 `runs/hub.token` 中的访问令牌。下面的本机请求只发起待办；没有图片时不能封存或下载正式报告：

```bash
TOKEN="${CG_API_TOKEN:-$(tr -d '\n' < runs/hub.token)}"
curl -X POST http://127.0.0.1:8010/api/hooks/trigger \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"event":"lights_off","store_id":"shop_01","store_name":"演示店","checklist_id":"restaurant_full_3guan1bi"}'
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8010/api/hooks/runs
```

局域网演示需要同时显式放开监听地址并保管令牌，例如 `HOST=0.0.0.0 CG_API_TOKEN=choose-a-long-secret make api`。`GET /api/health` 不需要令牌。

轮班时，打开 **交接看板** 区分缺图、待重拍、待人工复核；即使旧任务不在首页最近记录中也能找到。
交班人与接手人可记录待办及签收状态，签收不替代闭店复核。详见[班次交接与门店试点](docs/SHIFT-HANDOVER.md)。

在首页找到「事件触发」任务，点「继续检查」。默认 5 分钟内相同门店、相同事件复用原任务；
重启 Hub 后仍有效。通知地址在服务端以 `CG_ALERT_WEBHOOK_URL` 配置，不写在开关请求里。
[迁移与验证说明](docs/HUB-PILOT.md)包括旧客户端兼容规则和回滚要求。

内置三套检查表模板（位于 [`config/checklists/`](config/checklists/)，支持自定义新增）：
- [`restaurant_full_3guan1bi.yaml`](config/checklists/restaurant_full_3guan1bi.yaml)：餐饮门店全量闭店（关气 · 关水 · 关电 · 锁门 + 抄表，5 项）
- [`cafe_tea_closing.yaml`](config/checklists/cafe_tea_closing.yaml)：茶饮 / 咖啡 / 烘焙门店闭店（净水进水总阀 · 萃茶蒸汽开水机断电且保留冷链 · 锁门 + 水表基线，4 项）
- [`restaurant_closing.yaml`](config/checklists/restaurant_closing.yaml)：经典四项兼容模板

---

## 测试与基准矩阵

| 测试层级 | 复现命令 | 实测结果 |
|---|---|---|
| **服务端单元与 Hub 流程回归** | `.venv/bin/pytest -q server/tests -m "not e2e"` | 覆盖质量门槛、并发去重、Hub 重启续检、复核、PDF 与校验。重启回归使用固定本地视觉响应，不代表真实模型效果。 |
| **Android JVM 单元测试** | `cd android && ./gradlew testDebugUnitTest` | **4 passed**（SHA-256 规范化链、JSON 容错解析、字轮抄表正则、五防线放行门禁） |
| **华为 P30 Pro 真机端侧实测** | 安装 APK + `push_models_to_phone.sh` | **`HUAWEI VOG-AL00` 真机跑通**：明火 `142ms` 硬阻断、开关水阀角度差 `90.0°`、`MiniCPM-V 4.7 1B` 语义判读、`MiniCPM-OCR 1.0` 读出 `00123.456 m³`、A4 PDF 与 CSV 导出校验通过 |
| **Apple M1 三模型 HTTP 端到端** | `make e2e` & `make eval` | **87.5% 判定准确率，0 false pass**；正确表卡 Jev `0.983` 自动放行，滚动末位水表 Jev `0.004` 自动转人工（详见 [`reports/eval.md`](reports/eval.md)） |

详细硬件吞吐、内存占用与温升数据见 [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md)。

---

## 坦诚说明：能力边界与安全红线

好用的安全工具必须把“不能做什么”写在明处：

1. **它是闭店辅助核验与记录工具，绝不替代法定消防与燃气硬件。** 秒级燃气泄漏切断必须靠合规的可燃气体报警器与电磁紧急切断阀；发现异味、明火或电气打火请立即撤离并拨打 **119**。
2. **为什么关键项坚持「人工复核签字」？** 在评测中，1B 模型对密集配电箱单回路拨杆朝向存在 `unsure` 波动，机械水表末位滚动字轮亦存在抄读不确定性。因此系统将「AI 初审 + 人工目视签字」设为不可绕过的硬约束，不伪造“100% 全自动免责安全”假象。
3. **样张与现场校准说明**：仓库内置 10 张测试样张由 Wikimedia Commons 开放授权图片（详见 [`data/reference/LICENSES.md`](data/reference/LICENSES.md)）与标准化测试图组成，用于开源可复现验证；真实门店落地建议先采集本店阀门与配电箱基准参考图，并在固定点位使用定时充电保护插座避免旧手机电池长期满电鼓包。

---

## 与现有方案的差异（Prior Art）

| 参照方案 | 现有做法 | 打烊（Closing Guard）v0.2 的差异化定位 |
|---|---|---|
| 微信群拍照 / 电子巡检表 | 传图即可提交，无人逐张验真 | **端侧多模态当场审图 + 明火/角度硬阻断**，不合格物理锁死提交键 |
| 商场综合体三关一闭平台 | 专用传感器施工 + 云平台年费 | **本地检查，外部消息通知按需开启**；盘活抽屉里的淘汰旧手机 |
| 商用云 AI 摄像机 | 按路购买硬件 + 每年云存储/AI 订阅费 | 支持 **单机手持离线 APK** 与 **智能开关关灯触发本地边缘盒** 双形态自由切换 |
| 通用端侧对话 App (`MiniCPM-V-Apps`) | 通用图文聊天问答 | 面向闭店高价值垂直场景构建 **五防线状态机 + 多模型/CV 融合 + SHA-256 签字存证台账** |

---

## 目录结构

```text
closing-guard/
├── android/               # 形态 A：纯端侧离线核验 APK（C++ JNI llama.cpp-omni + 3档SIMD + CameraX + 原生PDF）
├── server/                # 形态 B：门店边缘盒 FastAPI 服务（VLM + OCR + Jev 三模型 + /api/hooks 智能开关触发）
├── web/                   # React + TypeScript + Vite 督导与巡检前端
├── config/checklists/     # 多业态闭店检查表 YAML（全量餐饮三关一闭 / 茶饮咖啡 / 经典四项）
├── data/samples/          # 10 张闭店正负向评测与演练样张（含燃气、给水球阀、电箱、门锁、表计）
├── scripts/               # 一键模型下载、手机端权重推送、真机/模拟器端到端验证脚本
├── docs/                  # 双模架构图、华为 P30 Pro 真机截图、基准测试、路线图与安全边界文档
└── reports/               # 真实模型运行评测原始记录（eval.json / eval.md）
```

---

## 开源许可与致谢

- 本项目源代码采用 **Apache-2.0** 许可发布（见 [`LICENSE`](LICENSE) 与 [`CITATION.cff`](CITATION.cff)）。
- **第三方开源致谢**：Android 端侧 C++ JNI 多模态推理桥接层基于 [`OpenBMB/MiniCPM-V-Apps`](https://github.com/OpenBMB/MiniCPM-V-Apps) 与 [`tc-mb/llama.cpp-omni`](https://github.com/tc-mb/llama.cpp-omni)（MIT License）二次开发适配，完整版权声明见 [`NOTICE`](NOTICE)。
- 模型权重遵循 OpenBMB 官方模型许可协议（通过 `scripts/download_models.sh` 按需获取，不内置于 Git 仓库）。

<details>
<summary><sub>微信公众号 · 扫码关注「算力白肉」</sub></summary>

<img src="./assets/wechat_qr.jpg" alt="公众号「算力白肉」二维码" width="120"/>

</details>


---

## Author & Links

- **HANK**（五花肉 / 算力白肉）· Chengdu AI & FDE practitioner · [aichi.food](https://aichi.food/)
- **RAYDA-TECH · 睿达技术 · 成都** · [rayda-tech.com](https://rayda-tech.com/)
