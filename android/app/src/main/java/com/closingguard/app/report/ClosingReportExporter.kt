package com.closingguard.app.report

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.pdf.PdfDocument
import android.os.Build
import com.closingguard.app.domain.ClosingSessionEngine
import com.closingguard.app.ml.CpuFeatures
import java.io.File
import java.io.FileOutputStream

/**
 * Generates tamper-evident offline Closing Safety Certificates (`.pdf` + UTF-8 BOM `.csv`)
 * directly on Android using `android.graphics.pdf.PdfDocument` — zero cloud, zero external bloat.
 */
object ClosingReportExporter {

    fun exportPdf(context: Context, engine: ClosingSessionEngine): File {
        val integrity = engine.verifyChain()
        val doc = PdfDocument()
        val pageWidth = 595 // A4 @ 72dpi
        val pageHeight = 842
        val pageInfo = PdfDocument.PageInfo.Builder(pageWidth, pageHeight, 1).create()
        val page = doc.startPage(pageInfo)
        val canvas: Canvas = page.canvas

        val bgHeader = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#0B241E") }
        val accentEmerald = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#10B981") }
        val cardFill = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = Color.parseColor("#F4F8F6") }
        val borderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.parseColor("#CBDAD5")
            style = Paint.Style.STROKE
            strokeWidth = 1f
        }
        val titlePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.WHITE
            textSize = 18f
            typeface = Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD)
        }
        val subHeaderPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.parseColor("#A7F3D0")
            textSize = 10f
        }
        val sectionPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.parseColor("#0F172A")
            textSize = 11.5f
            typeface = Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD)
        }
        val bodyPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.parseColor("#1E293B")
            textSize = 9.5f
        }
        val monoPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.parseColor("#334155")
            textSize = 8.2f
            typeface = Typeface.MONOSPACE
        }

        // Top banner
        canvas.drawRect(0f, 0f, pageWidth.toFloat(), 86f, bgHeader)
        canvas.drawRect(0f, 82f, pageWidth.toFloat(), 86f, accentEmerald)
        canvas.drawText("打烊 Closing Guard · 闭店安全核验与防篡改存证台账", 28f, 36f, titlePaint)
        val simd = CpuFeatures.bestGgmlCpuVariant() ?: "baseline"
        canvas.drawText(
            "纯端侧离线核验（三关一闭 + 抄表） | 终端: ${Build.MANUFACTURER} ${Build.MODEL} (SIMD: $simd)",
            28f,
            58f,
            subHeaderPaint,
        )
        canvas.drawText(
            "OpenBMB MiniCPM-V 4.7 1B + MiniCPM-OCR 1.0 + 几何/明火交叉门禁 + 店员现场复核签字",
            28f,
            73f,
            subHeaderPaint,
        )

        var y = 104f
        val metaRect = RectF(28f, y, pageWidth - 28f, y + 66f)
        canvas.drawRoundRect(metaRect, 6f, 6f, cardFill)
        canvas.drawRoundRect(metaRect, 6f, 6f, borderPaint)

        canvas.drawText("门店名称：${engine.storeName}", 40f, y + 20f, sectionPaint)
        canvas.drawText("值班责任人：${engine.operatorName}", 330f, y + 20f, sectionPaint)
        canvas.drawText("会话编号：${engine.sessionId}", 40f, y + 39f, bodyPaint)
        canvas.drawText("封存时间：${engine.completedAt ?: "进行中（草稿导出）"}", 330f, y + 39f, bodyPaint)
        canvas.drawText(
            "SHA-256 链校验：${if (integrity.valid) "VALID (${integrity.evidenceCount} 条证据完好)" else "INVALID (${integrity.detail})"}",
            40f,
            y + 56f,
            monoPaint,
        )

        y += 84f
        canvas.drawText("五道闭店安全防线核验明细", 28f, y, sectionPaint)
        y += 10f

        val latest = engine.latestMap()
        for (cp in engine.checkpoints) {
            val ev = latest[cp.id]
            val rowRect = RectF(28f, y, pageWidth - 28f, y + 96f)
            canvas.drawRoundRect(rowRect, 6f, 6f, cardFill)
            canvas.drawRoundRect(rowRect, 6f, 6f, borderPaint)

            val statusText = when (ev?.effectiveStatus) {
                "confirmed" -> "已核验签字 (CONFIRMED)"
                "pass" -> "AI通过 (PASS)"
                "fail" -> "存在隐患 (FAIL)"
                "unsure" -> "待复核 (UNSURE)"
                else -> "未检查 (PENDING)"
            }
            val badgeColor = when (ev?.effectiveStatus) {
                "confirmed", "pass" -> "#15803D"
                "fail" -> "#B91C1C"
                else -> "#B45309"
            }
            val badgePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.parseColor(badgeColor)
                textSize = 9.5f
                typeface = Typeface.create(Typeface.SANS_SERIF, Typeface.BOLD)
            }

            canvas.drawText("${cp.shortTitle} · ${cp.name}${if (cp.critical) " [关键必签]" else " [台账抄表]"}", 38f, y + 19f, sectionPaint)
            canvas.drawText(statusText, 405f, y + 19f, badgePaint)

            if (ev != null) {
                val reasonLine = (ev.reason + (ev.meterReading?.let { " | 读数: $it" } ?: "")).take(68)
                canvas.drawText("核验结论：$reasonLine", 38f, y + 37f, bodyPaint)
                canvas.drawText(
                    "推理引擎：${ev.engineTag} | 耗时：${ev.latencyMs} ms | 置信度：${"%.2f".format(ev.confidence)} | ${ev.cvSummary}",
                    38f,
                    y + 53f,
                    bodyPaint,
                )
                val humanLine = if (ev.humanAction == "confirm") {
                    "人工复核：${engine.operatorName} 签字确认 (${ev.humanConfirmedAt?.takeLast(14) ?: ""}) — ${ev.humanNote ?: ""}"
                } else {
                    "人工复核：尚未签字"
                }
                canvas.drawText(humanLine.take(74), 38f, y + 69f, bodyPaint)
                canvas.drawText(
                    "img_sha256=${ev.imageSha256.take(24)}…  chain=${ev.chainHash.take(28)}…",
                    38f,
                    y + 85f,
                    monoPaint,
                )
            } else {
                canvas.drawText("尚未采集该检查点照片。", 38f, y + 44f, bodyPaint)
            }
            y += 104f
        }

        // Footer disclaimer & root chain hash
        y += 6f
        canvas.drawText("封存尾哈希 (Head SHA-256)：${integrity.headChainHash}", 28f, y, monoPaint)
        val disclaimerPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color = Color.parseColor("#64748B")
            textSize = 8f
        }
        canvas.drawText(
            "安全声明：本报告为端侧视觉辅助巡检与防抵赖台账存证，不能替代法定可燃气体报警器、烟感喷淋与值班人现场物理核实责任。",
            28f,
            pageHeight - 20f,
            disclaimerPaint,
        )

        doc.finishPage(page)

        val outDir = File(context.getExternalFilesDir("reports") ?: File(context.filesDir, "reports"), "")
            .apply { mkdirs() }
        val pdfFile = File(outDir, "${engine.sessionId}_closing_certificate.pdf")
        FileOutputStream(pdfFile).use { doc.writeTo(it) }
        doc.close()
        return pdfFile
    }

    fun exportCsv(context: Context, engine: ClosingSessionEngine): File {
        val outDir = File(context.getExternalFilesDir("reports") ?: File(context.filesDir, "reports"), "")
            .apply { mkdirs() }
        val csvFile = File(outDir, "${engine.sessionId}_closing_ledger.csv")
        val sb = StringBuilder()
        // UTF-8 BOM for Excel / WPS compatibility
        sb.append('\uFEFF')
        sb.appendLine("session_id,store_name,operator,checkpoint_id,checkpoint_name,effective_status,verdict,confidence,meter_reading,engine,latency_ms,human_action,human_note,captured_at,image_sha256,chain_hash")
        val latest = engine.latestMap()
        for (cp in engine.checkpoints) {
            val ev = latest[cp.id]
            val row = listOf(
                engine.sessionId,
                engine.storeName,
                engine.operatorName,
                cp.id,
                cp.name,
                ev?.effectiveStatus ?: "pending",
                ev?.verdict ?: "",
                ev?.let { "%.3f".format(it.confidence) } ?: "",
                ev?.meterReading ?: "",
                ev?.engineTag ?: "",
                ev?.latencyMs?.toString() ?: "",
                ev?.humanAction ?: "",
                ev?.humanNote ?: "",
                ev?.capturedAt ?: "",
                ev?.imageSha256 ?: "",
                ev?.chainHash ?: "",
            )
            sb.appendLine(row.joinToString(",") { csvEscape(it) })
        }
        csvFile.writeText(sb.toString(), Charsets.UTF_8)
        return csvFile
    }

    private fun csvEscape(value: String): String {
        if (value.contains(',') || value.contains('"') || value.contains('\n')) {
            return "\"${value.replace("\"", "\"\"")}\""
        }
        return value
    }
}
