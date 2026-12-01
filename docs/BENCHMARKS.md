# Benchmarks（华为 P30 Pro 物理真机 + Apple M1 边缘盒双端实测）

> **口径说明**：所有指标均为本机与连接真机的真实推理记录，无任何 Mock。
> - **端侧单机版（形态 A）**：实测于 2019 年发布的退役旗舰手机 **华为 P30 Pro (`HUAWEI VOG-AL00`)**，C++ JNI 纯 CPU 本地运行。
> - **门店边缘盒版（形态 B）**：实测于 **Apple M1 (16GB)**，`llama.cpp` Metal 后端常驻三模型（`V4.7 1B + OCR 1.0 + OCR-Jev 2B`）。

---

## 一、华为 P30 Pro 物理真机端侧实测（形态 A · 纯离线 APK `v0.2.0`）

### 1. 真机硬件与系统环境

| 项目 | 实测参数 |
|---|---|
| 设备型号 | **HUAWEI P30 Pro (`VOG-AL00`)** |
| 操作系统 | HarmonyOS `4.0.0` (Android 10 / API 29) |
| 处理器 (SoC) | **HiSilicon Kirin 980**（`2×Cortex-A76 @ 2.60GHz` + `2×Cortex-A76 @ 1.92GHz` + `4×Cortex-A55 @ 1.80GHz`） |
| 内存 / 可用存储 | `7.43 GiB` RAM / `146 GB` 剩余存储 |
| CPU 指令集探针 | `asimddp (dotprod=true)` + `fphp/asimdhp (fp16=true)`，`i8mm=false` → 自动命中 **`libggml-cpu-v82.so`** |
| 激活加速特性 | `NEON = 1 | ARM_FMA = 1 | FP16_VA = 1 | DOTPROD = 1 | KLEIDIAI = 1 | REPACK = 1` |

### 2. `libggml-cpu-v82.so` (`dotprod + fp16 + KleidiAI`) 算子级吞吐对比

在 `HUAWEI VOG-AL00` 上使用 `llama-bench` 对 `MiniCPM-V-4_7-1B-Q4_K_M.gguf`（4 线程）实测对比：

| 算子后端 | Prompt 预填充 (`pp128`) | Token 生成 (`tg64`) | 相对基线提速 |
|---|---|---|---|
| `baseline` (`armv8-a`) | `39.59 ± 1.05 tok/s` | `21.23 ± 0.26 tok/s` | `1.00×` |
| **`v82` (`armv8.2-a+dotprod+fp16+KleidiAI`)** | **`103.51 ± 0.42 tok/s`** | **`26.91 ± 0.83 tok/s`** | **预填充 `2.61×` / 解码 `1.27×`** |

### 3. 五道闭店防线端到端真机实测明细（会话 `cg_20261201_155648_7217`）

在华为 P30 Pro 上使用本地存储的 `MiniCPM-V-4_7-1B-Q4_K_M.gguf` (`641 MiB`) + `mmproj-model-f16-4x.gguf` (`859 MiB`) 与 `MiniCPM-OCR-1_0-Q4_K_M.gguf` (`505 MiB`) + `MiniCPM-OCR-1_0-mmproj-F16-4x.gguf` (`859 MiB`) 连续跑完「隐患阻断 + 五项全闭环封存」：

| 检查点 / 场景 | 输入样本 | 激活引擎 | 判定结论 | 峰值进程 RSS | 真机实测输出摘要 |
|---|---|---|---|---|---|
| **燃气明火阻断** | `gas_stove_flame.jpg` | `ClosingCvGate` | **`FAIL`（142 ms 硬阻断）** | `136 MB` | 火焰颜色交叉检查命中（蓝/橙火焰占比 `1.18%`），锁死签字键 |
| **水阀开启阻断** | `water_valve_open.jpg` | `ClosingCvGate` (饱和度手柄角) | **`FAIL`（角度差 `90.0°`）** | `140 MB` | 关闭基准 `90.0°` vs 当前开启位 `0.0°`（`Δ = 90.0° > 16°`） |
| **① 关气 · 燃气总阀** | `gas_valve_closed.jpg` | `MiniCPM-V 4.7 1B (v82)` | `PASS` → 店长签字 `CONFIRMED` | `1839 MB` | “阀门把手垂直关闭，无火焰或烟雾，符合可靠关闭标准” |
| **② 关水 · 给水总阀** | `water_valve_closed.jpg` | `MiniCPM-V 4.7 1B (v82)` | `PASS` → 店长签字 `CONFIRMED` | `1846 MB` | “球阀长柄垂直于水管，处于关闭位置，无积水，符合安全巡检标准” |
| **③ 关电 · 配电箱总闸** | `power_panel_off.jpg` | `MiniCPM-V 4.7 1B (v82)` | `PASS` → 店长签字 `CONFIRMED` | `1851 MB` | “多个营业动力与照明断路器拨杆均处于朝下 OFF 断开状态” |
| **④ 锁门 · 后门挂锁** | `door_locked.jpg` | `MiniCPM-V 4.7 1B (v82)` | `PASS` → 店长签字 `CONFIRMED` | `1847 MB` | “挂锁锁梁完全扣入锁体，插销伸入锁孔，锁闭状态正常” |
| **⑤ 抄表 · 燃气表基线** | `gas_meter_card.jpg` | `MiniCPM-OCR 1.0 (v82)` | `PASS` (`00123.456 m³`) | `1716 MB` | 精确提取字轮读数 `00123.456 m³`，排除同图温度与日期干扰 |

- **分段耗时拆解（真实瓶颈披露）**：
  - 641MB Q4 语言模型流式加载（`use_mmap=false` 绕过鸿蒙 HMDFS 页锁）+ KleidiAI 重排：**`1.85 s`**；
  - 240 个视觉 Token 送入 Q4 语言模型解码（`batch 1/1`）：**`5.16 s`**；JSON 结构化文本生成：**`~6.2 s`**；
  - 主要耗时集中在 **未量化的 `859 MiB F16` SigLIP-400M 视觉编码器纯 CPU 编码**（麒麟 980 纯 CPU 编码单张高分切片约 `55–118 s`；发布包已默认启用 `448px` 单概览图输入与 `cpu4..7` Cortex-A76 大核亲和性绑定以消除多切片翻倍开销；在骁龙 8 Gen 2/3 等支持 `v86 i8mm` 的新机上可大幅缩短）。
- **整机内存与温升**：连续完成 5 项推理 + PDF 生成，进程峰值 RSS 稳定在 **`1.72–1.85 GB`**（8GB 机型余量充裕），电池温度保持在 **`32.0°C – 33.0°C`** 无过热降频，导出原生 A4 PDF 原件见 [`docs/p30pro_sample_closing_certificate.pdf`](p30pro_sample_closing_certificate.pdf)。

---

## 二、Apple M1 门店边缘盒实测（形态 B · 三模型全栈 Hub）

### 1. 测试主机环境

- Apple M1 (8 cores: 4P + 4E), 16GB unified memory, macOS, `llama.cpp` Metal backend, Python 3.11.5。

### 2. 三模型体积与运行内存

| 模型 | 权重文件 | 磁盘体积 | 观测峰值内存 |
|---|---|---|---|
| MiniCPM-V 4.7 1B | `MiniCPM-V-4_7-1B-Q4_K_M.gguf` + `mmproj-v47-f16.gguf` | `641 MiB + 1.0 GiB` | `~5.1 GB` (Metal) |
| MiniCPM-OCR 1.0 | `MiniCPM-OCR-1_0-Q8_0.gguf` + `mmproj-ocr-4x.gguf` | `774 MiB + 859 MiB` | `~2–4 GB` |
| MiniCPM-OCR-Jev 2B | `MiniCPM-OCR-Jev-Q4_K_M.gguf` + `mmproj-jev-f16.gguf` | `1.2 GiB + 640 MiB` | 二分类一致性模型 `~2–3 GB` |

### 3. M1 单模型与 Jev 门控指标

- **MiniCPM-V 4.7 1B (Metal)**：文本生成 **`60.9 tok/s`**，Prompt 处理 **`45.4 tok/s`**，单图视觉编码 `3.1–4.5 s`，warm cache 评测集平均端到端耗时 **`1.85 s`**（见 `reports/eval.json`）。
- **MiniCPM-OCR 1.0 (Metal)**：Prompt 处理 **`156 tok/s`**，生成 **`40 tok/s`**。
- **MiniCPM-OCR-Jev 2B (`/v1/systemone` 一致性打分)**：

| 候选读数 | 目标区域 | `prob_1` | 系统动作 |
|---|---|---|---|
| `00123.456 m³`（正确） | 燃气表测试卡裁剪区 | **`0.983`** | 自动接受 (`pass`) |
| `00123.999 m³`（错字） | 同一裁剪区 | **`0.0035`** | 拦截转人工复核 (`unsure`) |
| `00123.456 m`（错单位） | 同一裁剪区 | **`0.020`** | 拦截转人工复核 (`unsure`) |
| `0.056`（末位半滚真实水表） | 真实水表字轮裁剪区 | **`0.004`** | 拦截转人工复核 (`unsure`) |

- **8 张对抗样本集综合结果**（`reports/eval.md`）：**判定准确率 `87.5%`，危险项误放行率 (`false pass`) = `0%`**。

---

## 三、复现命令

```bash
# 1. 服务端单元测试 + Webhook 防抖测试（无需模型，秒级跑完）
.venv/bin/pytest -q server/tests -m "not e2e"

# 2. Android JVM 单元测试与端侧 APK 编译
make android

# 3. 推送模型至安卓真机（免 Root）
bash scripts/push_models_to_phone.sh

# 4. 本地边缘盒三模型端到端评测
make e2e
make eval
```
