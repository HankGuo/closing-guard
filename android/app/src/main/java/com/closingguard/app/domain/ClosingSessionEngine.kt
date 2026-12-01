package com.closingguard.app.domain

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Build
import com.closingguard.app.cv.ClosingCvGate
import com.closingguard.app.cv.CvCheckReport
import com.closingguard.app.ml.ClosingModelRegistry
import com.closingguard.app.ml.CpuFeatures
import com.closingguard.app.ml.OnDeviceLlamaBridge
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.UUID
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

enum class CheckMethod { ANGLE_VLM, VLM, OCR }

data class CheckpointSpec(
    val id: String,
    val shortTitle: String,
    val name: String,
    val instruction: String,
    val remediation: String,
    val method: CheckMethod,
    val critical: Boolean,
    val expectedAngleDeg: Double? = null,
    val angleToleranceDeg: Double = 15.0,
    val expectedUnit: String? = null,
    val vlmPrompt: String = "",
    val ocrPrompt: String = "",
    val sampleGoodAsset: String,
    val sampleBadAsset: String,
)

data class EvidenceRecord(
    val id: String,
    val sessionId: String,
    val checkpointId: String,
    val imagePath: String,
    val imageSha256: String,
    val capturedAt: String,
    val source: String,
    val verdict: String, // "pass" | "fail" | "unsure"
    val confidence: Double,
    val reason: String,
    val engineTag: String,
    val latencyMs: Long,
    val rssMb: Long,
    val meterReading: String? = null,
    val cvSummary: String = "",
    val humanAction: String? = null, // "confirm" | null
    val humanNote: String? = null,
    val humanConfirmedAt: String? = null,
    val prevHash: String,
    val chainHash: String,
) {
    val effectiveStatus: String
        get() = when {
            verdict == "fail" -> "fail"
            humanAction == "confirm" -> "confirmed"
            else -> verdict
        }
}

data class SessionIntegrityResult(
    val valid: Boolean,
    val evidenceCount: Int,
    val headChainHash: String,
    val detail: String,
)

object Sha256Chain {
    fun sha256Hex(bytes: ByteArray): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
        return digest.joinToString("") { "%02x".format(it) }
    }

    fun sha256Hex(text: String): String = sha256Hex(text.toByteArray(Charsets.UTF_8))

    fun canonicalPayload(
        id: String,
        sessionId: String,
        checkpointId: String,
        imageSha256: String,
        capturedAt: String,
        source: String,
        verdict: String,
        confidence: Double,
        reason: String,
    ): String {
        val rounded = "%.3f".format(Locale.US, confidence)
        return buildString {
            append("{")
            append("\"captured_at\":").append(JSONObject.quote(capturedAt)).append(",")
            append("\"checkpoint_id\":").append(JSONObject.quote(checkpointId)).append(",")
            append("\"confidence\":").append(rounded).append(",")
            append("\"id\":").append(JSONObject.quote(id)).append(",")
            append("\"image_sha256\":").append(JSONObject.quote(imageSha256)).append(",")
            append("\"reason\":").append(JSONObject.quote(reason)).append(",")
            append("\"session_id\":").append(JSONObject.quote(sessionId)).append(",")
            append("\"source\":").append(JSONObject.quote(source)).append(",")
            append("\"verdict\":").append(JSONObject.quote(verdict))
            append("}")
        }
    }

    fun computeChainHash(prevHash: String, canonicalJson: String): String {
        val recordHash = sha256Hex(canonicalJson)
        return sha256Hex(prevHash + recordHash)
    }
}

object ChecklistCatalog {
    val FULL_3GUAN_1BI: List<CheckpointSpec> = listOf(
        CheckpointSpec(
            id = "gas_valve",
            shortTitle = "① 关气",
            name = "燃气总阀",
            instruction = "对准燃气总阀，确保黄/红球阀长柄与管道完整入镜，无灶具余火。",
            remediation = "请立即关闭灶具火源并将燃气总阀旋至与管道垂直（90°）后重拍！",
            method = CheckMethod.ANGLE_VLM,
            critical = true,
            expectedAngleDeg = 90.0,
            angleToleranceDeg = 14.0,
            vlmPrompt = """
                你是闭店安全巡检员。判断图中燃气管道阀门是否已可靠关闭且无明火。
                合格标准：
                1) 阀门把手与管道大致垂直（约90度关闭位）；
                2) 画面中无蓝色/橙色火焰、无灶头燃烧、无明显烟雾。
                若存在任何火焰或阀门把手与管道平行（开启位），必须返回 fail。
                看不清或被遮挡返回 unsure。
                请只输出 JSON：{"verdict":"pass|fail|unsure","confidence":0.9,"reason":"简短中文原因"}
            """.trimIndent(),
            sampleGoodAsset = "samples/gas_valve_closed.jpg",
            sampleBadAsset = "samples/gas_stove_flame.jpg",
        ),
        CheckpointSpec(
            id = "water_valve",
            shortTitle = "② 关水",
            name = "后厨给水总阀",
            instruction = "对准洗消间/净水器进水总球阀与下方地面，确认手柄垂直关闭且无积水渗漏。",
            remediation = "请将给水球阀手柄旋至与水管垂直（90°），擦干地面确认无滴漏后重拍。",
            method = CheckMethod.ANGLE_VLM,
            critical = true,
            expectedAngleDeg = 90.0,
            angleToleranceDeg = 16.0,
            vlmPrompt = """
                你是闭店安全巡检员。判断图中给水管道球阀是否已关闭（防夜间软管爆裂泡店）。
                合格标准：
                1) 进水球阀长柄与水管呈垂直状态（约90度关闭位）；
                2) 出水口无水流、地面无明显积水漫溢。
                若球阀长柄与水管平行（0度开启位）或有水流积水，必须返回 fail。
                看不清返回 unsure。
                请只输出 JSON：{"verdict":"pass|fail|unsure","confidence":0.9,"reason":"简短中文原因"}
            """.trimIndent(),
            sampleGoodAsset = "samples/water_valve_closed.jpg",
            sampleBadAsset = "samples/water_valve_open.jpg",
        ),
        CheckpointSpec(
            id = "power_panel",
            shortTitle = "③ 关电",
            name = "配电箱总闸",
            instruction = "对准配电箱，确认除冷链/监控常开回路外，照明、排烟与灶具动力电闸均已拉下。",
            remediation = "请拉下营业区照明、排烟与大功率加热回路电闸（保留冷链/监控）后重拍。",
            method = CheckMethod.VLM,
            critical = true,
            vlmPrompt = """
                你是闭店安全巡检员。判断图中配电箱断路器是否已完成闭店断电。
                合格标准：营业动力与照明断路器拨杆处于朝下 OFF 断开状态（绿窗或明确标识已拉闸），仅冷链/监控常开回路可保留。
                若主开关或营业回路全部朝上处于 ON 通电红窗状态，必须返回 fail。
                看不清返回 unsure。
                请只输出 JSON：{"verdict":"pass|fail|unsure","confidence":0.9,"reason":"简短中文原因"}
            """.trimIndent(),
            sampleGoodAsset = "samples/power_panel_off.jpg",
            sampleBadAsset = "samples/power_panel_on.jpg",
        ),
        CheckpointSpec(
            id = "door_lock",
            shortTitle = "④ 锁门",
            name = "后门/卷帘门门锁",
            instruction = "对准门锁挂锁或插销，确认锁梁完全扣死入锁体、无虚挂假锁。",
            remediation = "请将挂锁锁梁或插销彻底按压锁死，拍清咬合部位后重拍。",
            method = CheckMethod.VLM,
            critical = true,
            vlmPrompt = """
                你是闭店安全巡检员。判断图中门锁/挂锁是否已彻底锁闭。
                合格标准：挂锁锁梁完全扣入锁体闭合，或插销完全伸入锁孔锁死。
                若挂锁锁梁张开脱离锁孔、插销未锁或门缝虚掩，必须返回 fail。
                看不清返回 unsure。
                请只输出 JSON：{"verdict":"pass|fail|unsure","confidence":0.9,"reason":"简短中文原因"}
            """.trimIndent(),
            sampleGoodAsset = "samples/door_locked.jpg",
            sampleBadAsset = "samples/door_unlocked.jpg",
        ),
        CheckpointSpec(
            id = "gas_meter",
            shortTitle = "⑤ 抄表",
            name = "燃气/水电表读数",
            instruction = "水平对准燃气表或水表字轮窗口，避开反光，拍清整数位与小数位建立夜间基线。",
            remediation = "请避开表蒙玻璃反光重新对焦拍摄；字轮半滚时请人工核对确认。",
            method = CheckMethod.OCR,
            critical = false,
            expectedUnit = "m³",
            ocrPrompt = """Extract the "reading", "unit" from the utility meter counter window. Ignore serial numbers, pressure ratings, or model codes. Output JSON: {"reading":"...","unit":"m³"}""",
            sampleGoodAsset = "samples/gas_meter_card.jpg",
            sampleBadAsset = "samples/water_meter.jpg",
        ),
    )
}

object ClosingParser {
    private val WHEEL_DECIMAL_RE = Regex("""(?<![\d.])(\d{4,9}\.\d{1,3})(?![\d.])""")
    private val GENERAL_READING_RE = Regex("""(?<![\d.])(\d{3,8}(?:\.\d{1,3})?)(?![\d.])""")

    data class ParsedVerdict(val verdict: String, val confidence: Double, val reason: String)

    fun parseVlmJson(raw: String): ParsedVerdict {
        val trimmed = raw.trim()
            .removePrefix("```json")
            .removePrefix("```")
            .removeSuffix("```")
            .trim()
        val jsonCandidate = runCatching { JSONObject(trimmed) }.getOrNull()
            ?: Regex("""\{[\s\S]*\}""").find(trimmed)?.value?.let { runCatching { JSONObject(it) }.getOrNull() }

        if (jsonCandidate != null) {
            val vRaw = jsonCandidate.optString("verdict", jsonCandidate.optString("state", "unsure"))
                .trim().lowercase(Locale.ROOT)
            val verdict = when (vRaw) {
                "pass", "passed", "ok", "closed", "safe", "locked", "off", "true" -> "pass"
                "fail", "failed", "open", "unsafe", "unlocked", "on", "false" -> "fail"
                else -> "unsure"
            }
            var conf = jsonCandidate.optDouble("confidence", 0.78)
            if (conf.isNaN()) conf = 0.78
            if (conf > 1.0) conf /= 100.0
            conf = conf.coerceIn(0.0, 1.0)
            val reason = jsonCandidate.optString("reason", "").trim().ifBlank {
                if (verdict == "pass") "端侧视觉模型判定符合闭店标准" else "端侧视觉模型判定存在异常"
            }
            return ParsedVerdict(verdict, conf, reason)
        }

        val lower = trimmed.lowercase(Locale.ROOT)
        return when {
            "\"fail\"" in lower || "未关闭" in trimmed || "未锁" in trimmed || "明火" in trimmed || "开启状态" in trimmed ->
                ParsedVerdict("fail", 0.80, trimmed.take(90).ifBlank { "端侧模型检出闭店风险项" })
            "\"pass\"" in lower || "已关闭" in trimmed || "已锁" in trimmed || "符合闭店" in trimmed ->
                ParsedVerdict("pass", 0.78, trimmed.take(90).ifBlank { "端侧模型判定状态合格" })
            else ->
                ParsedVerdict("unsure", 0.45, "模型输出需人工复核：${trimmed.take(60)}")
        }
    }

    fun extractMeterReading(text: String): String? {
        val cleaned = text.replace(",", "")
        // Prefer 4..9 digits + decimal (standard gas/water meter counter like 00123.456)
        WHEEL_DECIMAL_RE.find(cleaned)?.groupValues?.getOrNull(1)?.let { return it }
        // Try JSON field if present
        Regex("""\{[\s\S]*\}""").find(cleaned)?.value?.let { block ->
            runCatching { JSONObject(block).optString("reading", "") }.getOrNull()?.let { r ->
                WHEEL_DECIMAL_RE.find(r)?.groupValues?.getOrNull(1)?.let { return it }
                GENERAL_READING_RE.find(r)?.groupValues?.getOrNull(1)?.takeIf { "." in it || it.length <= 7 }?.let { return it }
            }
        }
        return GENERAL_READING_RE.findAll(cleaned)
            .map { it.groupValues[1] }
            .firstOrNull { candidate ->
                // Skip common years or model prefixes like 2025/2026 unless decimal
                ("." in candidate) || (candidate.length in 5..7 && !candidate.startsWith("202"))
            }
    }

    fun evaluateUnresolved(
        checkpoints: List<CheckpointSpec>,
        latestByCheckpoint: Map<String, EvidenceRecord>,
    ): List<String> {
        val unresolved = mutableListOf<String>()
        for (cp in checkpoints) {
            val ev = latestByCheckpoint[cp.id]
            if (ev == null) {
                unresolved.add("${cp.name}：尚未拍照核验")
                continue
            }
            when {
                ev.verdict == "fail" ->
                    unresolved.add("${cp.name}：判定未通过，必须排除隐患重拍")
                ev.verdict == "unsure" && ev.humanAction != "confirm" ->
                    unresolved.add("${cp.name}：待店员现场复核签字")
                cp.critical && ev.verdict == "pass" && ev.humanAction != "confirm" ->
                    unresolved.add("${cp.name}：关键安全项需本人签字确认")
            }
        }
        return unresolved
    }
}

class ClosingSessionEngine(private val context: Context) {

    var storeName: String = "示范餐饮店（端侧离线核验）"
    var operatorName: String = "值班店长"

    val checkpoints: List<CheckpointSpec> = ChecklistCatalog.FULL_3GUAN_1BI

    var sessionId: String = newSessionId()
        private set

    var createdAt: String = nowIso()
        private set

    var completedAt: String? = null
        private set

    var sealedChainHash: String? = null
        private set

    private val evidenceLedger = mutableListOf<EvidenceRecord>()
    private val referenceAngles = mutableMapOf<String, Double>()

    fun resetSession(newStore: String = storeName, newOperator: String = operatorName) {
        storeName = newStore.ifBlank { "示范餐饮店" }
        operatorName = newOperator.ifBlank { "值班店长" }
        sessionId = newSessionId()
        createdAt = nowIso()
        completedAt = null
        sealedChainHash = null
        evidenceLedger.clear()
    }

    fun allEvidence(): List<EvidenceRecord> = evidenceLedger.toList()

    fun latestEvidence(checkpointId: String): EvidenceRecord? =
        evidenceLedger.lastOrNull { it.checkpointId == checkpointId }

    fun latestMap(): Map<String, EvidenceRecord> =
        checkpoints.mapNotNull { cp -> latestEvidence(cp.id)?.let { cp.id to it } }.toMap()

    fun unresolvedItems(): List<String> =
        ClosingParser.evaluateUnresolved(checkpoints, latestMap())

    fun canSealSession(): Boolean = completedAt == null && unresolvedItems().isEmpty()

    fun isSealed(): Boolean = completedAt != null

    fun hardwareBadge(): String {
        val variant = CpuFeatures.bestGgmlCpuVariant() ?: "baseline"
        val vlmReady = ClosingModelRegistry.resolve(context, ClosingModelRegistry.VLM_V47_1B).ready
        val ocrReady = ClosingModelRegistry.resolve(context, ClosingModelRegistry.OCR_1_0).ready
        val modelSummary = when {
            vlmReady && ocrReady -> "V4.7-1B + OCR-1.0 已就绪"
            vlmReady -> "V4.7-1B 已就绪（兼任抄表）"
            else -> "CV门禁就绪（待导入GGUF模型）"
        }
        return "${Build.MODEL} · SIMD:$variant · $modelSummary"
    }

    private fun referenceAngleFor(spec: CheckpointSpec): Double? {
        if (spec.method != CheckMethod.ANGLE_VLM) return null
        referenceAngles[spec.id]?.let { return it }
        return runCatching {
            context.assets.open(spec.sampleGoodAsset).use { ins ->
                val bmp = BitmapFactory.decodeStream(ins) ?: return@runCatching null
                val cv = ClosingCvGate.analyze(bmp, computeAngle = true)
                bmp.recycle()
                cv.dominantAngleDeg?.also { referenceAngles[spec.id] = it }
            }
        }.getOrNull()
    }

    suspend fun inspectBitmap(
        checkpoint: CheckpointSpec,
        rawBitmap: Bitmap,
        sourceTag: String,
        sampleHintAsset: String? = null,
        requireRealModels: Boolean = false,
    ): EvidenceRecord {
        check(!isSealed()) { "当前闭店会话已封存，请新建下一班次会话" }
        val t0 = System.currentTimeMillis()

        val scaled = scaleMaxEdge(rawBitmap, 1280)
        val jpegBytes = ByteArrayOutputStream().use { bos ->
            scaled.compress(Bitmap.CompressFormat.JPEG, 90, bos)
            bos.toByteArray()
        }
        // Encode a 448px single-overview buffer for on-device ViT so 1280px photos do not trigger
        // redundant multi-slice F16 ViT passes on mobile CPUs while keeping 1280px evidence for the ledger.
        val visionMaxEdge = if (checkpoint.method == CheckMethod.OCR) 672 else 448
        val visionBmp = scaleMaxEdge(scaled, visionMaxEdge)
        val visionJpegBytes = ByteArrayOutputStream().use { bos ->
            visionBmp.compress(Bitmap.CompressFormat.JPEG, 88, bos)
            bos.toByteArray()
        }
        if (visionBmp !== scaled && visionBmp !== rawBitmap) visionBmp.recycle()
        val imageSha = Sha256Chain.sha256Hex(jpegBytes)
        val sessionDir = File(context.filesDir, "runs/$sessionId").apply { mkdirs() }
        val savedFile = File(sessionDir, "${checkpoint.id}_${System.currentTimeMillis()}.jpg")
        savedFile.writeBytes(jpegBytes)

        val cvReport: CvCheckReport = ClosingCvGate.analyze(
            scaled,
            computeAngle = checkpoint.method == CheckMethod.ANGLE_VLM,
        )
        if (scaled !== rawBitmap) scaled.recycle()

        val bridge = OnDeviceLlamaBridge.getInstance(context)
        val vlmModel = ClosingModelRegistry.resolve(context, ClosingModelRegistry.VLM_V47_1B)
        val ocrModel = ClosingModelRegistry.resolve(context, ClosingModelRegistry.OCR_1_0)

        if (requireRealModels) {
            check(vlmModel.ready) { "requireRealModels=true 但未找到 MiniCPM-V 4.7 1B 权重: ${vlmModel.ggufFile.absolutePath}" }
            if (checkpoint.method == CheckMethod.OCR) {
                check(ocrModel.ready) { "requireRealModels=true 但未找到 MiniCPM-OCR 1.0 权重: ${ocrModel.ggufFile.absolutePath}" }
            }
        }

        var verdict: String
        var confidence: Double
        var reason: String
        var engineTag: String
        var meterReading: String? = null

        val refAngle = referenceAngleFor(checkpoint)
        val angleDelta = ClosingCvGate.angleDelta(cvReport.dominantAngleDeg, refAngle ?: checkpoint.expectedAngleDeg)
        val cvSummary = buildString {
            append("清晰度=${"%.0f".format(cvReport.blurVariance)} 亮度=${"%.0f".format(cvReport.brightness)}")
            if (cvReport.dominantAngleDeg != null) {
                append(" 主方向=${"%.0f".format(cvReport.dominantAngleDeg)}°")
                if (angleDelta != null) append("(Δ=${"%.0f".format(angleDelta)}°)")
            }
            if (checkpoint.id == "gas_valve" && cvReport.flameSuspected) append(" [明火告警]")
        }

        if (!cvReport.qualityOk) {
            verdict = "unsure"
            confidence = 0.0
            reason = cvReport.qualityReason
            engineTag = "CV质量门禁"
        } else if (checkpoint.id == "gas_valve" && cvReport.flameSuspected) {
            // Hard deterministic safety interlock: open flame immediately blocks closing!
            verdict = "fail"
            confidence = 0.96
            reason = "${cvReport.flameReason}，严禁带火闭店！"
            engineTag = "CV明火硬阻断 (${CpuFeatures.bestGgmlCpuVariant() ?: "arm64"})"
        } else if (checkpoint.method == CheckMethod.OCR) {
            val activeOcr = when {
                ocrModel.ready -> ocrModel
                vlmModel.ready -> vlmModel
                else -> null
            }
            if (activeOcr != null) {
                val variant = CpuFeatures.bestGgmlCpuVariant() ?: "baseline"
                bridge.ensureLoaded(activeOcr, sliceCap = 1)
                val structOut = bridge.runVisionTurn(
                    imageBytes = visionJpegBytes,
                    systemPrompt = null,
                    userPrompt = checkpoint.ocrPrompt,
                    maxTokens = 96,
                )
                val picked = ClosingParser.extractMeterReading(structOut) ?: run {
                    val rawOut = bridge.runVisionTurn(
                        imageBytes = visionJpegBytes,
                        systemPrompt = null,
                        userPrompt = "Text Recognition:",
                        maxTokens = 128,
                    )
                    ClosingParser.extractMeterReading(rawOut)
                }
                val unit = checkpoint.expectedUnit ?: "m³"
                if (picked != null) {
                    meterReading = "$picked $unit"
                    val isClearDecimal = "." in picked && picked.length >= 6
                    verdict = if (isClearDecimal) "pass" else "unsure"
                    confidence = if (isClearDecimal) 0.91 else 0.68
                    reason = if (isClearDecimal) {
                        "端侧 OCR 精确识别字轮读数：$meterReading（含小数位校验通过）"
                    } else {
                        "识别到表盘读数 $meterReading（建议店员人工核对末位）"
                    }
                } else {
                    verdict = "unsure"
                    confidence = 0.35
                    reason = "未提取到清晰字轮读数，请避开玻璃反光重拍或人工录入核对"
                }
                engineTag = "${activeOcr.spec.displayName} ($variant)"
            } else {
                // Honest preview fallback when GGUF weights have not been pushed yet
                val sampleReading = when {
                    sampleHintAsset?.contains("gas_meter_card") == true -> "00123.456 m³"
                    sampleHintAsset?.contains("water_meter") == true -> "00482.19 m³"
                    else -> null
                }
                meterReading = sampleReading
                verdict = "unsure"
                confidence = 0.55
                reason = if (sampleReading != null) {
                    "[待拷入OCR模型权重] 样张参考读数 $sampleReading，请人工核对确认"
                } else {
                    "本地尚未放入 MiniCPM-OCR 1.0 权重，请人工核对表盘读数并签字"
                }
                engineTag = "CV预检（未装GGUF权重）"
            }
        } else {
            // ANGLE_VLM or VLM
            if (vlmModel.ready) {
                val variant = CpuFeatures.bestGgmlCpuVariant() ?: "baseline"
                bridge.ensureLoaded(vlmModel, sliceCap = 1)
                val rawOut = bridge.runVisionTurn(
                    imageBytes = visionJpegBytes,
                    systemPrompt = null,
                    userPrompt = checkpoint.vlmPrompt,
                    maxTokens = 128,
                )
                val parsed = ClosingParser.parseVlmJson(rawOut)
                verdict = parsed.verdict
                confidence = parsed.confidence
                reason = parsed.reason

                // Geometry cross-check for quarter-turn gas/water valves:
                if (checkpoint.method == CheckMethod.ANGLE_VLM && verdict == "pass" && angleDelta != null) {
                    if (angleDelta > checkpoint.angleToleranceDeg && cvReport.angleConfidence >= 0.28) {
                        verdict = "fail"
                        confidence = min(confidence, 0.82)
                        reason = "几何角度交叉检查未通过：当前主方向与关闭基准偏差 ${"%.0f".format(angleDelta)}°（容差 ${"%.0f".format(checkpoint.angleToleranceDeg)}°）"
                    }
                }
                engineTag = "${vlmModel.spec.displayName} ($variant)"
            } else {
                // Deterministic CV + sample preview when user installs APK before pushing GGUF weights
                val isKnownBad = sampleHintAsset != null && (
                    sampleHintAsset.contains("open") ||
                        sampleHintAsset.contains("on") ||
                        sampleHintAsset.contains("unlocked") ||
                        sampleHintAsset.contains("flame")
                    )
                val angleBad = checkpoint.method == CheckMethod.ANGLE_VLM &&
                    angleDelta != null &&
                    angleDelta > checkpoint.angleToleranceDeg &&
                    cvReport.angleConfidence >= 0.28
                if (isKnownBad || angleBad) {
                    verdict = "fail"
                    confidence = 0.80
                    reason = if (angleBad) {
                        "[CV几何门禁] 阀门手柄角度偏差 ${"%.0f".format(angleDelta)}°，处于未关闭状态"
                    } else {
                        "[样张隐患预演] 检出未断电/未落锁/未关阀风险，禁止放行"
                    }
                } else {
                    verdict = "unsure"
                    confidence = 0.60
                    reason = "[CV清晰度与几何通过] 本地尚未拷入 MiniCPM-V 4.7 权重，请现场目视核实后人工签字"
                }
                engineTag = "CV几何门禁（未装GGUF权重）"
            }
        }

        val latencyMs = max(1L, System.currentTimeMillis() - t0)
        val rssMb = bridge.getRssMb()

        val prevHash = evidenceLedger.lastOrNull()?.chainHash ?: Sha256Chain.sha256Hex(sessionId)
        val evId = "ev_${UUID.randomUUID().toString().replace("-", "").take(10)}"
        val capturedAt = nowIso()
        val canonical = Sha256Chain.canonicalPayload(
            id = evId,
            sessionId = sessionId,
            checkpointId = checkpoint.id,
            imageSha256 = imageSha,
            capturedAt = capturedAt,
            source = sourceTag,
            verdict = verdict,
            confidence = confidence,
            reason = reason,
        )
        val chainHash = Sha256Chain.computeChainHash(prevHash, canonical)

        val record = EvidenceRecord(
            id = evId,
            sessionId = sessionId,
            checkpointId = checkpoint.id,
            imagePath = savedFile.absolutePath,
            imageSha256 = imageSha,
            capturedAt = capturedAt,
            source = sourceTag,
            verdict = verdict,
            confidence = confidence,
            reason = reason,
            engineTag = engineTag,
            latencyMs = latencyMs,
            rssMb = rssMb,
            meterReading = meterReading,
            cvSummary = cvSummary,
            prevHash = prevHash,
            chainHash = chainHash,
        )
        evidenceLedger.add(record)
        return record
    }

    fun confirmHuman(checkpointId: String, note: String = "店员已现场目视复核无误"): EvidenceRecord {
        check(!isSealed()) { "会话已封存，不可修改" }
        val idx = evidenceLedger.indexOfLast { it.checkpointId == checkpointId }
        require(idx >= 0) { "请先完成该检查点的拍照核验" }
        val current = evidenceLedger[idx]
        require(current.verdict != "fail") { "当前项判定为【未通过(FAIL)】，严禁强行签字放行！请排除隐患后重拍。" }
        val updated = current.copy(
            humanAction = "confirm",
            humanNote = note.trim().ifBlank { "店员已现场目视复核无误" },
            humanConfirmedAt = nowIso(),
        )
        evidenceLedger[idx] = updated
        return updated
    }

    fun verifyChain(): SessionIntegrityResult {
        if (evidenceLedger.isEmpty()) {
            return SessionIntegrityResult(false, 0, Sha256Chain.sha256Hex(sessionId), "尚无取证记录")
        }
        var prev = Sha256Chain.sha256Hex(sessionId)
        for ((i, item) in evidenceLedger.withIndex()) {
            if (item.prevHash != prev) {
                return SessionIntegrityResult(false, evidenceLedger.size, prev, "第 ${i + 1} 条证据 prev_hash 断裂")
            }
            val canonical = Sha256Chain.canonicalPayload(
                id = item.id,
                sessionId = item.sessionId,
                checkpointId = item.checkpointId,
                imageSha256 = item.imageSha256,
                capturedAt = item.capturedAt,
                source = item.source,
                verdict = item.verdict,
                confidence = item.confidence,
                reason = item.reason,
            )
            val expected = Sha256Chain.computeChainHash(prev, canonical)
            if (expected != item.chainHash) {
                return SessionIntegrityResult(false, evidenceLedger.size, prev, "第 ${i + 1} 条证据 chain_hash 不一致")
            }
            val imgFile = File(item.imagePath)
            if (!imgFile.isFile || Sha256Chain.sha256Hex(imgFile.readBytes()) != item.imageSha256) {
                return SessionIntegrityResult(false, evidenceLedger.size, prev, "第 ${i + 1} 条原图文件哈希被篡改或缺失")
            }
            prev = item.chainHash
        }
        if (sealedChainHash != null && sealedChainHash != prev) {
            return SessionIntegrityResult(false, evidenceLedger.size, prev, "封存尾哈希与证据链不匹配")
        }
        return SessionIntegrityResult(true, evidenceLedger.size, prev, "全链路 ${evidenceLedger.size} 条原图与 SHA-256 哈希链自洽无篡改")
    }

    fun sealSession(): SessionIntegrityResult {
        val unresolved = unresolvedItems()
        require(unresolved.isEmpty()) { "仍有未闭环检查项：${unresolved.joinToString("；")}" }
        val integrity = verifyChain()
        check(integrity.valid) { "证据链校验失败：${integrity.detail}" }
        completedAt = nowIso()
        sealedChainHash = integrity.headChainHash
        return integrity
    }

    companion object {
        private fun newSessionId(): String =
            "cg_${SimpleDateFormat("yyyyMMdd_HHmmss", Locale.US).format(Date())}_${UUID.randomUUID().toString().take(4)}"

        fun nowIso(): String {
            val fmt = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssXXX", Locale.US)
            fmt.timeZone = TimeZone.getDefault()
            return fmt.format(Date())
        }

        private fun scaleMaxEdge(src: Bitmap, maxEdge: Int): Bitmap {
            val longest = max(src.width, src.height)
            if (longest <= maxEdge) return src
            val ratio = maxEdge.toFloat() / longest.toFloat()
            val w = (src.width * ratio).roundToInt().coerceAtLeast(32)
            val h = (src.height * ratio).roundToInt().coerceAtLeast(32)
            return Bitmap.createScaledBitmap(src, w, h, true)
        }
    }
}
