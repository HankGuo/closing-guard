"""Unit tests for the orchestration kernel `app/agent.py`.

只测确定性决策逻辑：VLM / OCR / Jev 三个后端全部换成假的，
不需要本地模型服务、不联网、不写生产目录（DB 与 runs 目录都落在 tmp_path）。
"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image

from app import agent, config, db
from app.schemas import CheckpointConfig

pytestmark = pytest.mark.unit

# 测试用的迷你清单：一个 critical 的 VLM 点 + 一个非 critical 的 OCR 点
CHECKLIST_YAML = """
id: unit_closing
name: 单元测试闭店清单
version: 1
checkpoints:
  - id: gas_valve
    name: 燃气总阀
    instruction: 对准燃气总阀
    method: vlm
    vlm_prompt: 判断阀门是否处于关闭状态
    critical: true
  - id: gas_meter
    name: 燃气表读数
    instruction: 对准燃气表
    method: ocr
    ocr_prompt: 读取表盘读数
    ocr:
      fields: [reading, unit]
      unit: m³
    critical: false
"""

GOOD_QUALITY = {"ok": True, "blur": 120.0, "brightness": 128.0, "contrast": 60.0, "reason": ""}


class FakeBackends:
    """记录调用并返回固定结果的假模型后端。"""

    def __init__(self) -> None:
        self.vlm_result: dict[str, Any] = {
            "verdict": "pass",
            "confidence": 0.9,
            "reason": "阀门已关闭",
            "observations": [],
            "raw": None,
        }
        self.ocr_result: dict[str, Any] = {
            "reading": "00123.456",
            "unit": "m³",
            "raw_text": "00123.456",
            "structured": {"reading": "00123.456", "unit": "m³"},
            "conflict": False,
            "confidence": 0.9,
            "reason": "读数已识别",
        }
        self.jev_result: dict[str, Any] = {"prob_1": 0.97}
        self.quality_result: dict[str, Any] = dict(GOOD_QUALITY)
        self.cv_result: dict[str, Any] | None = None
        self.calls: dict[str, list[dict[str, Any]]] = {"vlm": [], "ocr": [], "jev": []}

    async def vlm_verdict(
        self, image_b64: str, prompt: str, *, reference_b64: str | None = None, **_: Any
    ) -> dict[str, Any]:
        self.calls["vlm"].append({"prompt": prompt, "reference_b64": reference_b64})
        return dict(self.vlm_result)

    async def verify_reading(
        self, image_b64: str, *, expected_unit: str | None = None, instruction: str = "", **_: Any
    ) -> dict[str, Any]:
        self.calls["ocr"].append({"expected_unit": expected_unit, "instruction": instruction})
        return dict(self.ocr_result)

    async def score(self, image_bytes: bytes, text: str) -> dict[str, Any]:
        self.calls["jev"].append({"text": text})
        return dict(self.jev_result)

    def quality(self, image_bytes: bytes) -> dict[str, Any]:
        return dict(self.quality_result)

    def valve_geometry(
        self, current_bytes: bytes, reference_bytes: bytes | None, roi: Any = None, tolerance: Any = None
    ) -> dict[str, Any]:
        if self.cv_result is not None:
            return dict(self.cv_result)
        return {
            "ok": True,
            "angle": 90.0,
            "reference_angle": 90.0,
            "delta": None,
            "confidence": 0.9,
            "reason": "无参考图，仅记录主方向",
            "flame": {"suspected": False, "ratio": 0.0, "reason": "未检测到明显火焰色"},
        }


@pytest.fixture
def cg(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeBackends:
    """隔离的 DB / runs 目录 + 假模型后端。"""

    runs_dir = tmp_path / "runs"
    runs_dir.mkdir()
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "cg.db")
    monkeypatch.setattr(config, "RUNS_DIR", runs_dir)
    db.init_db()

    checklist_dir = tmp_path / "checklists"
    checklist_dir.mkdir()
    (checklist_dir / "unit_closing.yaml").write_text(CHECKLIST_YAML, encoding="utf-8")
    monkeypatch.setattr(config, "CHECKLIST_DIR", checklist_dir)

    def fake_write_report(session_id: str) -> Path:
        path = runs_dir / session_id / "report.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"%PDF-1.4 fake")
        return path

    # PDF 渲染（weasyprint）不是本次测试对象，换成轻量假实现
    monkeypatch.setattr(agent.report, "write_report", fake_write_report)

    backends = FakeBackends()
    monkeypatch.setattr(agent.llama, "vlm_verdict", backends.vlm_verdict)
    monkeypatch.setattr(agent.ocr, "verify_reading", backends.verify_reading)
    monkeypatch.setattr(agent.jev, "score", backends.score)
    monkeypatch.setattr(agent.cv, "quality", backends.quality)
    monkeypatch.setattr(agent.cv, "valve_geometry", backends.valve_geometry)
    return backends


def make_session(checklist_id: str = "unit_closing") -> str:
    return db.create_session("单元测试门店", checklist_id, "pytest")["id"]


def make_image(seed: int = 7) -> bytes:
    """随机噪声图：PIL 能解码即可，内容与断言无关。"""

    rng = np.random.default_rng(seed)
    arr = rng.integers(0, 256, (240, 320, 3), dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def vlm_checkpoint(**overrides: Any) -> CheckpointConfig:
    data: dict[str, Any] = {"id": "gas_valve", "name": "燃气总阀", "instruction": "对准阀门", "method": "vlm"}
    data.update(overrides)
    return CheckpointConfig(**data)


def ocr_checkpoint(**overrides: Any) -> CheckpointConfig:
    data: dict[str, Any] = {
        "id": "gas_meter",
        "name": "燃气表读数",
        "instruction": "对准燃气表",
        "method": "ocr",
        "ocr": {"fields": ["reading", "unit"], "unit": "m³"},
    }
    data.update(overrides)
    return CheckpointConfig(**data)


def ocr_signal(reading: str | None = "00123.456", confidence: float = 0.9, prob: float | None = 0.97, **over: Any):
    """构造一份 OCR 结果；prob=None 表示 Jev 不可用。"""

    signal: dict[str, Any] = {
        "reading": reading,
        "unit": "m³",
        "conflict": False,
        "confidence": confidence,
        "reason": "读数已识别",
    }
    if prob is not None:
        signal["jev"] = {"prob_1": prob}
    signal.update(over)
    return signal


# --------------------------------------------------------------------------
# 1. _chain_hash / _chain_payload
# --------------------------------------------------------------------------


def chain_record(**over: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "id": "ev_1",
        "session_id": "ses_1",
        "checkpoint_id": "gas_valve",
        "image_sha256": "a" * 64,
        "captured_at": "2026-12-05T00:00:00+00:00",
        "source": "camera",
        "verdict": "pass",
        "confidence": 0.9,
        "reason": "阀门已关闭",
    }
    record.update(over)
    return record


def test_chain_payload_covers_the_tamper_evident_fields():
    payload = agent._chain_payload(chain_record())
    assert set(payload) == {
        "id",
        "session_id",
        "checkpoint_id",
        "image_sha256",
        "captured_at",
        "source",
        "verdict",
        "confidence",
        "reason",
    }
    # 上一条的链哈希是种子，不在 payload 里，但仍然参与哈希计算
    assert "prev_hash" not in payload


def test_chain_hash_changes_when_any_payload_field_changes():
    payload = agent._chain_payload(chain_record())
    baseline = agent._chain_hash("seed", payload)
    for field in payload:
        changed = dict(payload)
        changed[field] = 0.11 if field == "confidence" else "tampered"
        assert agent._chain_hash("seed", changed) != baseline, f"{field} 改动后链哈希必须变化"


def test_chain_hash_is_deterministic_and_prev_sensitive():
    payload = agent._chain_payload(chain_record())
    assert agent._chain_hash("seed", payload) == agent._chain_hash("seed", payload)
    assert agent._chain_hash("seed-a", payload) != agent._chain_hash("seed-b", payload)


def test_chain_payload_does_not_cover_human_action():
    """已知缺口：人工确认/驳回不进入链哈希，因此改 human_action 不会让链断裂。"""

    payload = agent._chain_payload(chain_record())
    assert "human_action" not in payload
    confirmed = agent._chain_payload(chain_record(human_action="confirm"))
    assert agent._chain_hash("seed", payload) == agent._chain_hash("seed", confirmed)


# --------------------------------------------------------------------------
# 2. _fuse —— 多信号融合的决策矩阵
# --------------------------------------------------------------------------


def test_fuse_quality_gate_blocks_even_a_fail_verdict():
    bad = {"ok": False, "blur": 1.0, "brightness": 2.0, "contrast": 1.0, "reason": "画面过暗"}
    verdict, confidence, reason = agent._fuse(
        vlm_checkpoint(), bad, None, {"verdict": "fail", "confidence": 0.99}, None
    )
    assert (verdict, confidence, reason) == ("unsure", 0.0, "画面过暗")


def test_fuse_without_any_result_is_unsure():
    verdict, confidence, reason = agent._fuse(vlm_checkpoint(), dict(GOOD_QUALITY), None, None, None)
    assert (verdict, confidence, reason) == ("unsure", 0.0, "没有可用的核验结果")


def test_fuse_vlm_pass_keeps_its_confidence():
    verdict, confidence, reason = agent._fuse(
        vlm_checkpoint(), dict(GOOD_QUALITY), None, {"verdict": "pass", "confidence": 0.88}, None
    )
    assert verdict == "pass"
    assert confidence == pytest.approx(0.88)
    assert reason == "模型判断符合闭店标准"


def test_fuse_vlm_pass_below_threshold_is_unsure():
    verdict, confidence, reason = agent._fuse(
        vlm_checkpoint(), dict(GOOD_QUALITY), None, {"verdict": "pass", "confidence": 0.4}, None
    )
    assert verdict == "unsure"
    assert confidence == pytest.approx(0.4)
    assert reason == "模型置信度不足，请重拍或人工确认"


def test_fuse_vlm_fail_short_circuits_the_geometry_check():
    """VLM 判 fail 时直接 fail，置信度不与几何信号取 min。"""

    cv_result = {"delta": 40.0, "confidence": 0.9, "reason": "与参考图夹角差 40°（容差 12°）"}
    verdict, confidence, reason = agent._fuse(
        vlm_checkpoint(),
        dict(GOOD_QUALITY),
        cv_result,
        {"verdict": "fail", "confidence": 0.8, "reason": "阀门未关闭"},
        None,
    )
    assert verdict == "fail"
    assert confidence == pytest.approx(0.8)
    assert reason == "阀门未关闭"


def test_fuse_geometry_over_tolerance_forces_fail():
    cv_result = {"delta": 30.0, "confidence": 0.8, "reason": "与参考图夹角差 30°（容差 12°）"}
    verdict, confidence, reason = agent._fuse(
        vlm_checkpoint(), dict(GOOD_QUALITY), cv_result, {"verdict": "pass", "confidence": 0.9}, None
    )
    assert verdict == "fail"
    assert confidence == pytest.approx(0.8)  # min(模型置信度, 几何置信度)
    assert reason.startswith("几何交叉检查未通过")


def test_fuse_geometry_within_tolerance_keeps_the_vlm_verdict():
    cv_result = {"delta": 5.0, "confidence": 0.9, "reason": "与参考图夹角差 5°（容差 12°）"}
    verdict, confidence, _ = agent._fuse(
        vlm_checkpoint(), dict(GOOD_QUALITY), cv_result, {"verdict": "pass", "confidence": 0.9}, None
    )
    assert verdict == "pass"
    assert confidence == pytest.approx(0.9)


def test_fuse_geometry_with_low_confidence_is_unsure_not_fail():
    cv_result = {"delta": 30.0, "confidence": 0.2, "reason": "与参考图夹角差 30°（容差 12°）"}
    verdict, confidence, reason = agent._fuse(
        vlm_checkpoint(), dict(GOOD_QUALITY), cv_result, {"verdict": "pass", "confidence": 0.9}, None
    )
    assert verdict == "unsure"
    assert confidence == pytest.approx(0.2)
    assert "几何交叉检查与语义判断冲突" in reason


def test_fuse_uses_the_checkpoint_angle_tolerance():
    """同一份几何结果，容差 12° 放行、容差 5° 判 fail。"""

    cv_result = {"delta": 8.0, "confidence": 0.9, "reason": "夹角差 8°"}
    loose = vlm_checkpoint(method="angle_vlm", angle={"expected": 90, "tolerance": 12})
    tight = vlm_checkpoint(method="angle_vlm", angle={"expected": 90, "tolerance": 5})
    assert agent._fuse(loose, dict(GOOD_QUALITY), cv_result, {"verdict": "pass", "confidence": 0.9}, None)[0] == "pass"
    assert agent._fuse(tight, dict(GOOD_QUALITY), cv_result, {"verdict": "pass", "confidence": 0.9}, None)[0] == "fail"


def test_fuse_geometry_also_applies_to_an_unsure_vlm_verdict():
    cv_result = {"delta": 30.0, "confidence": 0.8, "reason": "夹角差 30°"}
    verdict, confidence, _ = agent._fuse(
        vlm_checkpoint(), dict(GOOD_QUALITY), cv_result, {"verdict": "unsure", "confidence": 0.5}, None
    )
    assert verdict == "fail"
    assert confidence == pytest.approx(0.5)


def test_fuse_vlm_checkpoint_ignores_the_ocr_signal():
    """method=vlm 的检查点不看 OCR 读数，即使 OCR 读不出来也不影响判定。"""

    verdict, confidence, _ = agent._fuse(
        vlm_checkpoint(),
        dict(GOOD_QUALITY),
        None,
        {"verdict": "pass", "confidence": 0.9},
        ocr_signal(reading=None, confidence=0.0, prob=None),
    )
    assert verdict == "pass"
    assert confidence == pytest.approx(0.9)


def test_fuse_ocr_checkpoint_ignores_the_vlm_signal():
    verdict, confidence, _ = agent._fuse(
        ocr_checkpoint(),
        dict(GOOD_QUALITY),
        None,
        {"verdict": "fail", "confidence": 0.99},
        ocr_signal(prob=0.97),
    )
    assert verdict == "pass"
    assert confidence == pytest.approx(0.97)


def test_fuse_ocr_conflict_is_unsure():
    signal = ocr_signal(conflict=True, confidence=0.45, reason="原始 OCR 与结构化结果不一致")
    verdict, confidence, reason = agent._fuse(ocr_checkpoint(), dict(GOOD_QUALITY), None, None, signal)
    assert verdict == "unsure"
    assert confidence == pytest.approx(0.45)
    assert reason == "原始 OCR 与结构化结果不一致"


def test_fuse_ocr_without_jev_score_cannot_auto_pass():
    """Jev 一致性不可用时不允许自动放行，置信度直接归零。"""

    signal = ocr_signal(confidence=0.95, prob=None)
    verdict, confidence, reason = agent._fuse(ocr_checkpoint(), dict(GOOD_QUALITY), None, None, signal)
    assert verdict == "unsure"
    assert confidence == pytest.approx(0.0)
    assert "Jev 一致性检查不可用" in reason


@pytest.mark.parametrize(
    ("prob", "expected_reason"),
    [
        (0.1, "Jev 一致性分数很低，读数与图像可能不一致，请人工确认"),
        (0.5, "Jev 一致性分数未达自动接受阈值，请人工确认读数"),
    ],
)
def test_fuse_ocr_low_jev_score_is_unsure(prob: float, expected_reason: str):
    signal = ocr_signal(confidence=0.95, prob=prob)
    verdict, confidence, reason = agent._fuse(ocr_checkpoint(), dict(GOOD_QUALITY), None, None, signal)
    assert verdict == "unsure"
    assert confidence == pytest.approx(prob)
    assert reason == expected_reason


def test_fuse_ocr_pass_confidence_is_the_max_of_ocr_and_jev():
    signal = ocr_signal(confidence=0.8, prob=0.97)
    verdict, confidence, reason = agent._fuse(ocr_checkpoint(), dict(GOOD_QUALITY), None, None, signal)
    assert verdict == "pass"
    assert confidence == pytest.approx(0.97)
    assert reason == "读数已识别；Jev 一致性 0.97"


def test_fuse_ocr_low_confidence_is_unsure():
    signal = ocr_signal(confidence=0.5, prob=0.97)
    verdict, confidence, reason = agent._fuse(ocr_checkpoint(), dict(GOOD_QUALITY), None, None, signal)
    assert verdict == "unsure"
    assert confidence == pytest.approx(0.5)
    assert reason == "读数已识别"


def test_fuse_ocr_without_reading_is_unsure():
    signal = ocr_signal(reading=None, confidence=0.95, prob=0.97)
    verdict, confidence, _ = agent._fuse(ocr_checkpoint(), dict(GOOD_QUALITY), None, None, signal)
    assert verdict == "unsure"
    assert confidence == pytest.approx(0.95)


# --------------------------------------------------------------------------
# 3. process_capture
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_process_capture_stores_evidence_and_links_the_chain(cg: FakeBackends):
    sid = make_session()
    evidence = await agent.process_capture(sid, vlm_checkpoint(), make_image())

    assert evidence.verdict == "pass"
    assert evidence.confidence == pytest.approx(0.9)
    assert evidence.reason == "阀门已关闭"
    assert evidence.session_id == sid
    assert evidence.checkpoint_id == "gas_valve"
    # 第一条证据的 prev 是 session_id 的 sha256
    assert evidence.prev_hash == hashlib.sha256(sid.encode("utf-8")).hexdigest()
    assert len(evidence.chain_hash) == 64

    # 落库的证据与返回对象一致
    stored = db.get_evidence(evidence.id)
    assert stored is not None
    assert stored["verdict"] == "pass"
    assert stored["chain_hash"] == evidence.chain_hash
    assert stored["human_action"] is None

    # 图片确实落盘，且哈希与入库记录一致
    image_path = Path(evidence.image_path)
    assert image_path.exists()
    assert hashlib.sha256(image_path.read_bytes()).hexdigest() == evidence.image_sha256


@pytest.mark.asyncio
async def test_process_capture_chain_is_session_wide(cg: FakeBackends):
    """链是会话级的：换一个检查点，新证据仍然接在上一条后面。"""

    sid = make_session()
    first = await agent.process_capture(sid, vlm_checkpoint(), make_image(seed=1))
    second = await agent.process_capture(sid, ocr_checkpoint(), make_image(seed=2))

    assert second.checkpoint_id == "gas_meter"
    assert second.prev_hash == first.chain_hash

    verify = agent.verify_chain(sid)
    assert verify["valid"] is True
    assert verify["count"] == 2
    assert verify["chain_hash"] == second.chain_hash


@pytest.mark.asyncio
async def test_process_capture_rejects_an_unknown_session(cg: FakeBackends):
    with pytest.raises(ValueError, match="session not found"):
        await agent.process_capture("ses_nope", vlm_checkpoint(), make_image())


@pytest.mark.asyncio
async def test_process_capture_rejects_a_closed_session(cg: FakeBackends):
    sid = make_session()
    db.set_session_status(sid, "completed")
    with pytest.raises(ValueError, match="session is not open"):
        await agent.process_capture(sid, vlm_checkpoint(), make_image())


@pytest.mark.asyncio
async def test_process_capture_skips_the_model_when_quality_fails(cg: FakeBackends):
    cg.quality_result = {"ok": False, "blur": 1.0, "brightness": 2.0, "contrast": 1.0, "reason": "画面过暗"}
    sid = make_session()
    evidence = await agent.process_capture(sid, vlm_checkpoint(), make_image())

    assert evidence.verdict == "unsure"
    assert evidence.confidence == pytest.approx(0.0)
    assert evidence.reason == "画面过暗"
    # 画面不合格时不应该去打扰模型
    assert cg.calls["vlm"] == []


@pytest.mark.asyncio
async def test_process_capture_flame_overrides_a_vlm_pass(cg: FakeBackends):
    """检测到明火时，哪怕模型说 pass 也必须判 fail。"""

    cg.vlm_result = {"verdict": "pass", "confidence": 0.95, "reason": "阀门已关闭"}
    cg.cv_result = {
        "ok": True,
        "angle": 90.0,
        "reference_angle": 90.0,
        "delta": 2.0,
        "confidence": 0.9,
        "reason": "与参考图夹角差 2°（容差 12°）",
        "flame": {"suspected": True, "ratio": 0.02, "reason": "检测到高饱和火焰色区域"},
    }
    sid = make_session()
    checkpoint = vlm_checkpoint(method="angle_vlm", angle={"expected": 90, "tolerance": 12})
    evidence = await agent.process_capture(sid, checkpoint, make_image())

    assert evidence.verdict == "fail"
    assert evidence.confidence == pytest.approx(0.95)
    assert evidence.reason == "火焰颜色交叉检查：画面中检测到明火/高饱和火焰色，燃气未关闭"


@pytest.mark.asyncio
async def test_process_capture_flame_raises_confidence_to_the_floor(cg: FakeBackends):
    cg.vlm_result = {"verdict": "pass", "confidence": 0.4, "reason": "阀门已关闭"}
    cg.cv_result = {
        "ok": True,
        "angle": 90.0,
        "reference_angle": 90.0,
        "delta": 2.0,
        "confidence": 0.9,
        "reason": "与参考图夹角差 2°",
        "flame": {"suspected": True, "ratio": 0.02, "reason": "检测到高饱和火焰色区域"},
    }
    sid = make_session()
    checkpoint = vlm_checkpoint(method="angle_vlm", angle={"expected": 90, "tolerance": 12})
    evidence = await agent.process_capture(sid, checkpoint, make_image())

    assert evidence.verdict == "fail"
    assert evidence.confidence == pytest.approx(0.85)


@pytest.mark.asyncio
async def test_process_capture_ocr_path_uses_jev(cg: FakeBackends):
    sid = make_session()
    evidence = await agent.process_capture(sid, ocr_checkpoint(), make_image())

    assert evidence.verdict == "pass"
    assert evidence.confidence == pytest.approx(0.97)  # max(OCR 0.9, Jev 0.97)
    assert evidence.ocr is not None
    assert evidence.ocr.reading == "00123.456"
    assert evidence.ocr.jev is not None
    assert evidence.ocr.jev["prob_1"] == 0.97
    # Jev 是拿候选读数去比对图像，候选串必须带上读数和单位
    assert len(cg.calls["jev"]) == 1
    assert "00123.456" in cg.calls["jev"][0]["text"]
    assert "m³" in cg.calls["jev"][0]["text"]
    assert cg.calls["ocr"][0]["expected_unit"] == "m³"


@pytest.mark.asyncio
async def test_process_capture_ocr_low_jev_is_unsure(cg: FakeBackends):
    cg.jev_result = {"prob_1": 0.5}
    sid = make_session()
    evidence = await agent.process_capture(sid, ocr_checkpoint(), make_image())

    assert evidence.verdict == "unsure"
    assert evidence.confidence == pytest.approx(0.5)
    assert "Jev 一致性分数未达自动接受阈值" in evidence.reason


@pytest.mark.asyncio
async def test_process_capture_passes_prompt_and_reference_to_the_model(cg: FakeBackends):
    sid = make_session()
    checkpoint = vlm_checkpoint(
        method="angle_vlm",
        reference="samples/gas_valve_closed.jpg",
        angle={"expected": 90, "tolerance": 12},
        vlm_prompt="判断阀门是否处于关闭状态",
    )
    await agent.process_capture(sid, checkpoint, make_image())

    assert len(cg.calls["vlm"]) == 1
    call = cg.calls["vlm"][0]
    assert "判断阀门是否处于关闭状态" in call["prompt"]
    assert "只输出 JSON" in call["prompt"]
    # angle_vlm 会把参考图一起送进模型
    assert call["reference_b64"] is not None


# --------------------------------------------------------------------------
# 4. confirm
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_confirm_unknown_checkpoint_raises(cg: FakeBackends):
    sid = make_session()
    with pytest.raises(ValueError, match="no evidence for this checkpoint"):
        agent.confirm(sid, "gas_valve", "confirm", "人工复核")


@pytest.mark.asyncio
async def test_confirm_unknown_session_raises(cg: FakeBackends):
    with pytest.raises(ValueError):
        agent.confirm("ses_nope", "gas_valve", "confirm", "人工复核")


@pytest.mark.asyncio
async def test_confirm_sets_the_human_action_on_the_latest_evidence(cg: FakeBackends):
    sid = make_session()
    evidence = await agent.process_capture(sid, vlm_checkpoint(), make_image())

    confirmed = agent.confirm(sid, "gas_valve", "confirm", "人工复核通过")
    assert confirmed.id == evidence.id
    assert confirmed.human_action == "confirm"
    assert confirmed.human_note == "人工复核通过"

    stored = db.get_evidence(evidence.id)
    assert stored["human_action"] == "confirm"
    assert stored["human_note"] == "人工复核通过"


@pytest.mark.asyncio
async def test_confirm_is_idempotent_for_the_same_action(cg: FakeBackends):
    sid = make_session()
    await agent.process_capture(sid, vlm_checkpoint(), make_image())

    first = agent.confirm(sid, "gas_valve", "confirm", "人工复核通过")
    second = agent.confirm(sid, "gas_valve", "confirm", "人工复核通过")
    assert second.human_action == first.human_action == "confirm"
    assert second.human_note == first.human_note


@pytest.mark.asyncio
async def test_confirm_targets_only_the_latest_evidence(cg: FakeBackends):
    sid = make_session()
    first = await agent.process_capture(sid, vlm_checkpoint(), make_image(seed=1))
    await agent.process_capture(sid, vlm_checkpoint(), make_image(seed=2))

    agent.confirm(sid, "gas_valve", "confirm", "复核第二轮")
    assert db.get_evidence(first.id)["human_action"] is None
    latest = db.latest_evidence(sid, "gas_valve")
    assert latest["human_action"] == "confirm"


@pytest.mark.asyncio
async def test_confirm_does_not_alter_the_chain(cg: FakeBackends):
    """人工确认不写入链哈希（已知缺口），所以确认后链仍然有效。"""

    sid = make_session()
    evidence = await agent.process_capture(sid, vlm_checkpoint(), make_image())
    agent.confirm(sid, "gas_valve", "confirm", "人工复核通过")

    assert db.get_evidence(evidence.id)["chain_hash"] == evidence.chain_hash
    assert agent.verify_chain(sid)["valid"] is True


# --------------------------------------------------------------------------
# 5. complete
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_complete_blocks_until_the_critical_checkpoint_is_confirmed(cg: FakeBackends):
    sid = make_session()
    await agent.process_capture(sid, vlm_checkpoint(), make_image())
    await agent.process_capture(sid, ocr_checkpoint(), make_image(seed=2))

    with pytest.raises(ValueError) as exc:
        agent.complete(sid)
    assert "燃气总阀" in str(exc.value)
    assert "人工确认" in str(exc.value)

    agent.confirm(sid, "gas_valve", "confirm", "人工复核通过")
    session = agent.complete(sid)

    assert session.status == "completed"
    assert session.completed_at is not None
    assert session.progress == {"pass": 1, "fail": 0, "unsure": 0, "pending": 0, "confirmed": 1}
    assert agent.verify_chain(sid)["matches_session"] is True


@pytest.mark.asyncio
async def test_complete_requires_every_checkpoint_to_be_captured(cg: FakeBackends):
    sid = make_session()
    await agent.process_capture(sid, vlm_checkpoint(), make_image())

    with pytest.raises(ValueError) as exc:
        agent.complete(sid)
    assert "燃气表读数：未检查" in str(exc.value)


@pytest.mark.asyncio
async def test_complete_is_blocked_by_a_fail_verdict_even_after_a_human_resolve(cg: FakeBackends):
    """fail 优先于人工动作：人工标 resolved 也无法完成，只能重拍。"""

    cg.vlm_result = {"verdict": "fail", "confidence": 0.9, "reason": "阀门未关闭"}
    sid = make_session()
    await agent.process_capture(sid, vlm_checkpoint(), make_image())
    agent.confirm(sid, "gas_valve", "resolved", "人工已处理")

    with pytest.raises(ValueError) as exc:
        agent.complete(sid)
    assert "判定未通过" in str(exc.value)


@pytest.mark.asyncio
async def test_complete_on_an_unknown_session_raises(cg: FakeBackends):
    with pytest.raises(ValueError, match="session not found"):
        agent.complete("ses_nope")


@pytest.mark.asyncio
async def test_complete_records_the_chain_hash_and_the_report(cg: FakeBackends):
    sid = make_session()
    await agent.process_capture(sid, vlm_checkpoint(), make_image())
    await agent.process_capture(sid, ocr_checkpoint(), make_image(seed=2))
    agent.confirm(sid, "gas_valve", "confirm", "人工复核通过")
    agent.complete(sid)

    session = db.get_session(sid)
    last = db.list_evidence(sid)[-1]
    assert session["chain_hash"] == last["chain_hash"]
    assert session["report_path"].endswith("report.pdf")
    assert Path(session["report_path"]).exists()


# --------------------------------------------------------------------------
# 6. session_state
# --------------------------------------------------------------------------


def test_session_state_unknown_session_raises(cg: FakeBackends):
    with pytest.raises(ValueError, match="session not found"):
        agent.session_state("ses_nope")


def test_session_state_reports_pending_checkpoints(cg: FakeBackends):
    sid = make_session()
    state = agent.session_state(sid)
    assert state.status == "open"
    assert len(state.checkpoints) == 2
    assert all(cp.status == "pending" for cp in state.checkpoints)
    assert state.progress == {"pass": 0, "fail": 0, "unsure": 0, "pending": 2, "confirmed": 0}


@pytest.mark.asyncio
async def test_session_state_counts_the_verdicts(cg: FakeBackends):
    cg.vlm_result = {"verdict": "unsure", "confidence": 0.3, "reason": "看不清"}
    sid = make_session()
    await agent.process_capture(sid, vlm_checkpoint(), make_image())
    state = agent.session_state(sid)
    assert state.progress["unsure"] == 1
    assert state.progress["pending"] == 1
    assert state.checkpoints[0].status == "unsure"
    assert state.checkpoints[0].evidence is not None


@pytest.mark.asyncio
async def test_session_state_maps_human_actions_to_status(cg: FakeBackends):
    cg.vlm_result = {"verdict": "unsure", "confidence": 0.3, "reason": "看不清"}
    sid = make_session()
    await agent.process_capture(sid, vlm_checkpoint(), make_image())
    agent.confirm(sid, "gas_valve", "confirm", "人工复核通过")
    state = agent.session_state(sid)
    assert state.checkpoints[0].status == "confirmed"
    assert state.progress["confirmed"] == 1


@pytest.mark.asyncio
async def test_session_state_maps_a_rejection_to_fail(cg: FakeBackends):
    sid = make_session()
    await agent.process_capture(sid, vlm_checkpoint(), make_image())
    agent.confirm(sid, "gas_valve", "reject", "人工判定不合格")
    state = agent.session_state(sid)
    assert state.checkpoints[0].status == "fail"
    assert state.progress["fail"] == 1


# --------------------------------------------------------------------------
# 7. verify_chain —— 防篡改承诺
# --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_verify_chain_is_valid_for_untouched_evidence(cg: FakeBackends):
    sid = make_session()
    await agent.process_capture(sid, vlm_checkpoint(), make_image())
    await agent.process_capture(sid, ocr_checkpoint(), make_image(seed=2))

    verify = agent.verify_chain(sid)
    assert verify["valid"] is True
    assert verify["count"] == 2
    assert verify["chain_hash"] == db.list_evidence(sid)[-1]["chain_hash"]
    # 会话还没完成，session 上的 chain_hash 是空的
    assert verify["matches_session"] is False


@pytest.mark.asyncio
async def test_verify_chain_detects_a_tampered_record(cg: FakeBackends):
    sid = make_session()
    evidence = await agent.process_capture(sid, vlm_checkpoint(), make_image())

    with db.get_conn() as conn:
        conn.execute("UPDATE evidence SET verdict = 'pass', reason = '被改过的理由' WHERE id = ?", (evidence.id,))

    verify = agent.verify_chain(sid)
    assert verify["valid"] is False
    assert verify["count"] == 1


@pytest.mark.asyncio
async def test_verify_chain_detects_deleted_evidence(cg: FakeBackends):
    sid = make_session()
    first = await agent.process_capture(sid, vlm_checkpoint(), make_image())
    await agent.process_capture(sid, ocr_checkpoint(), make_image(seed=2))

    with db.get_conn() as conn:
        conn.execute("DELETE FROM evidence WHERE id = ?", (first.id,))

    verify = agent.verify_chain(sid)
    assert verify["valid"] is False
    assert verify["count"] == 1


@pytest.mark.asyncio
async def test_verify_chain_detects_a_modified_image(cg: FakeBackends):
    sid = make_session()
    evidence = await agent.process_capture(sid, vlm_checkpoint(), make_image())

    Path(evidence.image_path).write_bytes(b"tampered image")

    verify = agent.verify_chain(sid)
    assert verify["valid"] is False


@pytest.mark.asyncio
async def test_verify_chain_detects_a_broken_link(cg: FakeBackends):
    """把一条证据的 prev_hash 改掉，链就接不上了。"""

    sid = make_session()
    first = await agent.process_capture(sid, vlm_checkpoint(), make_image())
    await agent.process_capture(sid, ocr_checkpoint(), make_image(seed=2))

    with db.get_conn() as conn:
        conn.execute("UPDATE evidence SET prev_hash = ? WHERE id = ?", ("0" * 64, first.id))

    assert agent.verify_chain(sid)["valid"] is False


def test_verify_chain_unknown_session_raises(cg: FakeBackends):
    with pytest.raises(ValueError, match="session not found"):
        agent.verify_chain("ses_nope")


def test_verify_chain_of_an_empty_session_is_not_valid(cg: FakeBackends):
    sid = make_session()
    verify = agent.verify_chain(sid)
    assert verify["valid"] is False
    assert verify["count"] == 0
    assert verify["chain_hash"] == hashlib.sha256(sid.encode("utf-8")).hexdigest()

@pytest.mark.asyncio
async def test_rejected_noncritical_result_requires_new_photo(cg: FakeBackends):
    sid = make_session()
    await agent.process_capture(sid, vlm_checkpoint(), make_image())
    agent.confirm(sid, "gas_valve", "confirm", "人工确认")
    await agent.process_capture(sid, ocr_checkpoint(), make_image(seed=2))
    agent.confirm(sid, "gas_meter", "reject", "读数不符")
    with pytest.raises(ValueError, match="人工驳回"):
        agent.complete(sid)
    with pytest.raises(ValueError, match="已驳回"):
        agent.confirm(sid, "gas_meter", "confirm", "不可直接覆盖")
    await agent.process_capture(sid, ocr_checkpoint(), make_image(seed=3))
    assert agent.complete(sid).status == "completed"


@pytest.mark.asyncio
async def test_missing_photo_cannot_be_sealed(cg: FakeBackends):
    sid = make_session()
    ev = await agent.process_capture(sid, vlm_checkpoint(), make_image())
    agent.confirm(sid, "gas_valve", "confirm", "人工确认")
    await agent.process_capture(sid, ocr_checkpoint(), make_image(seed=2))
    Path(ev.image_path).unlink()
    with pytest.raises(ValueError, match="无法封存"):
        agent.complete(sid)
    assert db.get_session(sid)["status"] == "open"
