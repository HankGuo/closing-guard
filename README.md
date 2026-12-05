# 打烊 · Closing Guard

<p align="center">
  <strong>让每一次拉闸锁门，都留下一份「AI 核验过、店长签过字、篡改即失效」的本地安全台账。</strong><br/>
  <sub>OpenBMB MiniCPM 端侧多模态实战 · 支持「一部旧手机纯离线单机跑通」与「智能开关关灯自动抓拍告警」双模部署</sub>
</p>


### English Summary

**Closing Guard** is a **local-first, on-device retail store-closing safety agent**. A reused Android phone
runs a vision + OCR stack (`MiniCPM-V 4.7 1B` + `MiniCPM-OCR 1.0`) to verify that the shutter, door and
spotlights are actually off when the store closes — then writes a **SHA-256 hash-chain evidence ledger** that
is tamper-evident, signed by the store manager, and never leaves the device.

- **100% offline** — no cloud, no network dependency, works in a dead-store / no-signal shop
- **Two deployment modes** — manual close-time audit, or event-triggered auto capture on smart-switch power-off
- **Tamper-evident evidence** — hash chain + manager signature; altering any entry invalidates the record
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

**打烊（Closing Guard）v0.2** 用 **OpenBMB MiniCPM 端侧小模型家族 + 传统视觉硬门禁 + SHA-256 证据哈希链**，把闭店巡检做成了**零云端月费、数据不出店**的两种即用形态：

1. **形态 A · 单机纯端侧版（零硬件增购，街边独立小店首选）**  
   直接在一台淘汰闲置安卓手机（真机实测 **华为 P30 Pro · 麒麟 980 · HarmonyOS 4.0**）里通过 C++ JNI 本地运行 **`MiniCPM-V 4.7 1B` + `MiniCPM-OCR 1.0`**。**不需要买电脑、不需要配服务器、断网可用**：明火 `142ms` 硬阻断并锁死签字键 → 关键项强制店员现场目视双签 → 手机端秒出 **A4《闭店安全核验与防篡改存证台账 PDF》** 一键发群留档。
2. **形态 B · 门店边缘盒无人值守版（连锁门店 / 多摄像头督导首选）**  
   店员拉下照明智能开关（米家 / 涂鸦 / Home Assistant 调用 `POST /api/hooks/trigger`），店内迷你主机自动抓取各点位 RTSP 画面，串联 **`MiniCPM-V 4.7 1B` + `MiniCPM-OCR 1.0` + `MiniCPM-OCR-Jev 2B`** 三模型交叉校验；全部合格静默归档，任一防线异常 **30 秒内推送飞书 / 企业微信告警**，趁店员还没走远立刻折返整改。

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

**打烊（Closing Guard）走的是第三条路——「AI 有权拒绝放行 + 关键项必须人签字 + 全链路防抵赖留痕」：**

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

### 4. 会话级 SHA-256 防篡改哈希链（改 1 字节原图即整链爆红）
每张取证原图入库即计算 `image_sha256`，并与前序证据串联：
$$H_i = \text{SHA256}\Big(H_{i-1} \;\|\; \text{SHA256}\big(\text{canonical\_json}(\text{id}, \text{img\_sha256}, \text{captured\_at}, \text{verdict}, \text{reason})\big)\Big)$$
无论是手机单机版导出的 PDF 台账，还是边缘盒的 `/api/verify/{session_id}` 接口，事后只要有人替换旧照片或涂改时间，哈希链校验立即返回 `INVALID`（已分别在 `ClosingEngineUnitTest`、服务端 `test_chain.py` 单测中验证字段篡改拦截，并在华为 P30 Pro 真机端到端跑通全链路 `chain_valid: true` 封存）。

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

### 方式 C：接入智能开关「拉闸关灯自动巡检」Webhook（形态 B 无人值守）

当米家 / 涂鸦 / Home Assistant 智能开关监测到营业区关灯或卷帘门磁闭合时，调用边缘盒钩子即可自动完成全店核验并在异常时秒推飞书 / 企业微信告警：

```bash
curl -X POST http://127.0.0.1:8010/api/hooks/trigger \
  -H "Content-Type: application/json" \
  -d '{
    "event": "lights_off",
    "store_id": "noodle_shop_01",
    "store_name": "示范面馆总店",
    "checklist_id": "restaurant_full_3guan1bi",
    "notify_channel": "feishu",
    "notify_webhook_url": "https://open.feishu.cn/open-apis/bot/v2/hook/your-token",
    "use_sample_fallback": true
  }'
```

内置两套行业检查表模板（位于 [`config/checklists/`](config/checklists/)，支持自定义新增）：
- [`restaurant_full_3guan1bi.yaml`](config/checklists/restaurant_full_3guan1bi.yaml)：餐饮门店全量闭店（关气 · 关水 · 关电 · 锁门 + 抄表，5 项）
- [`cafe_tea_closing.yaml`](config/checklists/cafe_tea_closing.yaml)：茶饮 / 咖啡 / 烘焙门店闭店（净水进水总阀 · 萃茶蒸汽开水机断电且保留冷链 · 锁门 + 水表基线，4 项）
- [`restaurant_closing.yaml`](config/checklists/restaurant_closing.yaml)：经典四项兼容模板

---

## 真实测试与基准矩阵（零 Mock）

| 测试层级 | 复现命令 | 实测结果 |
|---|---|---|
| **服务端单元与钩子测试** | `.venv/bin/pytest -q server/tests -m "not e2e"` | **10 passed**（覆盖 CV 门禁、暗场余火、哈希链防篡改、Webhook 5 分钟防抖与告警载荷） |
| **Android JVM 单元测试** | `cd android && ./gradlew testDebugUnitTest` | **4 passed**（SHA-256 规范化链、JSON 容错解析、字轮抄表正则、五防线放行门禁） |
| **华为 P30 Pro 真机端侧实测** | 安装 APK + `push_models_to_phone.sh` | **`HUAWEI VOG-AL00` 真机跑通**：明火 `142ms` 硬阻断、开关水阀角度差 `90.0°`、`MiniCPM-V 4.7 1B` 语义判读、`MiniCPM-OCR 1.0` 读出 `00123.456 m³`、A4 PDF 与 CSV 导出校验通过 |
| **Apple M1 三模型 HTTP 端到端** | `make e2e` & `make eval` | **87.5% 判定准确率，0 false pass**；正确表卡 Jev `0.983` 自动放行，滚动末位水表 Jev `0.004` 自动转人工（详见 [`reports/eval.md`](reports/eval.md)） |

详细硬件吞吐、内存占用与温升数据见 [`docs/BENCHMARKS.md`](docs/BENCHMARKS.md)。

---

## 坦诚说明：能力边界与安全红线

好用的安全工具必须把“不能做什么”写在明处：

1. **它是闭店辅助核验与防抵赖台账工具，绝不替代法定消防与燃气硬件。** 秒级燃气泄漏切断必须靠合规的可燃气体报警器与电磁紧急切断阀；发现异味、明火或电气打火请立即撤离并拨打 **119**。
2. **为什么关键项坚持「人工复核签字」？** 在评测中，1B 模型对密集配电箱单回路拨杆朝向存在 `unsure` 波动，机械水表末位滚动字轮亦存在抄读不确定性。因此系统将「AI 初审 + 人工目视签字」设为不可绕过的硬约束，不伪造“100% 全自动免责安全”假象。
3. **样张与现场校准说明**：仓库内置 10 张测试样张由 Wikimedia Commons 开放授权图片（详见 [`data/reference/LICENSES.md`](data/reference/LICENSES.md)）与标准化测试图组成，用于开源可复现验证；真实门店落地建议先采集本店阀门与配电箱基准参考图，并在固定点位使用定时充电保护插座避免旧手机电池长期满电鼓包。

---

## 与现有方案的差异（Prior Art）

| 参照方案 | 现有做法 | 打烊（Closing Guard）v0.2 的差异化定位 |
|---|---|---|
| 微信群拍照 / 电子巡检表 | 传图即可提交，无人逐张验真 | **端侧多模态当场审图 + 明火/角度硬阻断**，不合格物理锁死提交键 |
| 商场综合体三关一闭平台 | 专用传感器施工 + 云平台年费 | **零传感器改造、零云月费、数据不出店**；盘活抽屉里的淘汰旧手机 |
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
