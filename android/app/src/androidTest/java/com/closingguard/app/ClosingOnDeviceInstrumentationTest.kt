package com.closingguard.app

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.os.Build
import android.util.Log
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.closingguard.app.cv.ClosingCvGate
import com.closingguard.app.domain.ClosingSessionEngine
import com.closingguard.app.ml.CpuFeatures
import com.closingguard.app.ml.OnDeviceLlamaBridge
import com.closingguard.app.report.ClosingReportExporter
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

@RunWith(AndroidJUnit4::class)
class ClosingOnDeviceInstrumentationTest {

    @Test
    fun nativeSimdAndCvGates_runOnRealHardware() = runBlocking {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val bridge = OnDeviceLlamaBridge.getInstance(ctx)
        val sysInfo = bridge.ensureInitialized()
        Log.i(TAG, "Hardware: ${Build.MANUFACTURER} ${Build.MODEL} | ${CpuFeatures.summary()}")
        Log.i(TAG, "llama.cpp systemInfo: $sysInfo")
        assertTrue("systemInfo should not be blank", sysInfo.isNotBlank())

        // 1) Blur / low-contrast gate must reject blank frame
        val blurry = Bitmap.createBitmap(240, 240, Bitmap.Config.ARGB_8888).apply {
            eraseColor(Color.rgb(90, 90, 90))
        }
        val blurReport = ClosingCvGate.analyze(blurry)
        assertFalse("Uniform gray image must fail quality gate", blurReport.qualityOk)

        // 2) Open flame image must trigger deterministic flame gate
        val flameBmp = ctx.assets.open("samples/gas_stove_flame.jpg").use { BitmapFactory.decodeStream(it)!! }
        val flameReport = ClosingCvGate.analyze(flameBmp)
        Log.i(TAG, "Flame report: ratio=${flameReport.flameRatio}, reason=${flameReport.flameReason}")
        assertTrue("gas_stove_flame.jpg must trigger flameSuspected", flameReport.flameSuspected)

        // 3) Water valve 90° closed vs 0° open angle delta check
        val waterClosed = ctx.assets.open("samples/water_valve_closed.jpg").use { BitmapFactory.decodeStream(it)!! }
        val waterOpen = ctx.assets.open("samples/water_valve_open.jpg").use { BitmapFactory.decodeStream(it)!! }
        val repClosed = ClosingCvGate.analyze(waterClosed, computeAngle = true)
        val repOpen = ClosingCvGate.analyze(waterOpen, computeAngle = true)
        val delta = ClosingCvGate.angleDelta(repClosed.dominantAngleDeg, repOpen.dominantAngleDeg)
        Log.i(
            TAG,
            "Water valve closedDeg=${repClosed.dominantAngleDeg} (conf=${repClosed.angleConfidence}), " +
                "openDeg=${repOpen.dominantAngleDeg} (conf=${repOpen.angleConfidence}), delta=$delta",
        )
        assertNotNull("Dominant angle should be computed", delta)
        assertTrue("Closed vs open valve angle delta should exceed 45 deg, got $delta", (delta ?: 0.0) > 45.0)
    }

    @Test
    fun endToEndFivePointClosingLoop_sealsAndDetectsTampering() = runBlocking {
        val args = InstrumentationRegistry.getArguments()
        val requireReal = args.getString("requireRealModels")?.toBooleanStrictOrNull() ?: false
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext

        val engine = ClosingSessionEngine(ctx).apply {
            storeName = "闭店示范面馆（真机实测）"
            operatorName = "张店长"
        }

        // Step A: Hazard sample (open stove flame) MUST hard-fail and block human sign-off
        val gasSpec = engine.checkpoints[0]
        val flameBmp = ctx.assets.open(gasSpec.sampleBadAsset).use { BitmapFactory.decodeStream(it)!! }
        val flameEv = engine.inspectBitmap(
            checkpoint = gasSpec,
            rawBitmap = flameBmp,
            sourceTag = "inst_hazard_check",
            sampleHintAsset = gasSpec.sampleBadAsset,
            requireRealModels = false,
        )
        assertEquals("fail", flameEv.verdict)
        val blockedSignOff = runCatching { engine.confirmHuman(gasSpec.id) }
        assertTrue("Signing off a FAIL checkpoint must throw", blockedSignOff.isFailure)

        // Step B: Also verify open water valve & unlocked door fail on real VLM/CV when requireReal=true
        val hazardRecords = JSONArray()
        hazardRecords.put(
            JSONObject()
                .put("sample", gasSpec.sampleBadAsset)
                .put("verdict", flameEv.verdict)
                .put("engine", flameEv.engineTag)
                .put("latency_ms", flameEv.latencyMs)
                .put("reason", flameEv.reason),
        )
        if (requireReal) {
            val waterSpec = engine.checkpoints[1]
            val waterOpenBmp = ctx.assets.open(waterSpec.sampleBadAsset).use { BitmapFactory.decodeStream(it)!! }
            val waterOpenEv = engine.inspectBitmap(
                checkpoint = waterSpec,
                rawBitmap = waterOpenBmp,
                sourceTag = "inst_water_open",
                sampleHintAsset = waterSpec.sampleBadAsset,
                requireRealModels = true,
            )
            Log.i(TAG, "Water open VLM+CV verdict=${waterOpenEv.verdict}, reason=${waterOpenEv.reason}")
            assertEquals("Open water valve must fail", "fail", waterOpenEv.verdict)
            hazardRecords.put(
                JSONObject()
                    .put("sample", waterSpec.sampleBadAsset)
                    .put("verdict", waterOpenEv.verdict)
                    .put("engine", waterOpenEv.engineTag)
                    .put("latency_ms", waterOpenEv.latencyMs)
                    .put("reason", waterOpenEv.reason),
            )

            val doorSpec = engine.checkpoints[3]
            val doorUnlockedBmp = ctx.assets.open(doorSpec.sampleBadAsset).use { BitmapFactory.decodeStream(it)!! }
            val doorUnlockedEv = engine.inspectBitmap(
                checkpoint = doorSpec,
                rawBitmap = doorUnlockedBmp,
                sourceTag = "inst_door_unlocked",
                sampleHintAsset = doorSpec.sampleBadAsset,
                requireRealModels = true,
            )
            Log.i(TAG, "Door unlocked VLM verdict=${doorUnlockedEv.verdict}, reason=${doorUnlockedEv.reason}")
            assertEquals("Unlocked door must fail", "fail", doorUnlockedEv.verdict)
            hazardRecords.put(
                JSONObject()
                    .put("sample", doorSpec.sampleBadAsset)
                    .put("verdict", doorUnlockedEv.verdict)
                    .put("engine", doorUnlockedEv.engineTag)
                    .put("latency_ms", doorUnlockedEv.latencyMs)
                    .put("reason", doorUnlockedEv.reason),
            )
        }

        // Step C: Complete all 5 compliant checkpoints, sign off critical items, seal & export PDF/CSV
        val passRecords = JSONArray()
        for (cp in engine.checkpoints) {
            val bmp = ctx.assets.open(cp.sampleGoodAsset).use { BitmapFactory.decodeStream(it)!! }
            val ev = engine.inspectBitmap(
                checkpoint = cp,
                rawBitmap = bmp,
                sourceTag = "inst_compliant_loop",
                sampleHintAsset = cp.sampleGoodAsset,
                requireRealModels = requireReal,
            )
            Log.i(
                TAG,
                "CP ${cp.id}: verdict=${ev.verdict}, reading=${ev.meterReading}, " +
                    "engine=${ev.engineTag}, latency=${ev.latencyMs}ms, rss=${ev.rssMb}MB, reason=${ev.reason}",
            )
            assertFalse("Compliant sample ${cp.sampleGoodAsset} should not FAIL (got: ${ev.reason})", ev.verdict == "fail")
            if (cp.id == "gas_meter" && requireReal) {
                assertNotNull("Real OCR must extract meter reading", ev.meterReading)
                assertTrue("Meter reading should contain 123.456, got ${ev.meterReading}", ev.meterReading!!.contains("123.456"))
            }
            engine.confirmHuman(cp.id, "张店长现场目视核实签字")
            passRecords.put(
                JSONObject()
                    .put("checkpoint", cp.id)
                    .put("name", cp.name)
                    .put("verdict", ev.verdict)
                    .put("meter_reading", ev.meterReading ?: "")
                    .put("engine", ev.engineTag)
                    .put("latency_ms", ev.latencyMs)
                    .put("rss_mb", ev.rssMb)
                    .put("reason", ev.reason),
            )
        }

        assertTrue("All 5 items should now be ready to seal", engine.canSealSession())
        val sealed = engine.sealSession()
        assertTrue("SHA-256 chain must be valid", sealed.valid)

        val pdfFile = ClosingReportExporter.exportPdf(ctx, engine)
        val csvFile = ClosingReportExporter.exportCsv(ctx, engine)
        assertTrue("PDF must exist and exceed 1.5KB", pdfFile.isFile && pdfFile.length() > 1500L)
        val header = pdfFile.inputStream().use { ins ->
            val b = ByteArray(5)
            ins.read(b)
            String(b, Charsets.US_ASCII)
        }
        assertEquals("%PDF-", header)
        assertTrue("CSV must exist", csvFile.isFile && csvFile.length() > 200L)

        // Write benchmark summary JSON for documentation retrieval
        val outDir = ctx.getExternalFilesDir("reports") ?: File(ctx.filesDir, "reports").apply { mkdirs() }
        val reportJson = JSONObject()
            .put("device_manufacturer", Build.MANUFACTURER)
            .put("device_model", Build.MODEL)
            .put("sdk_int", Build.VERSION.SDK_INT)
            .put("cpu_features", CpuFeatures.summary())
            .put("simd_variant", CpuFeatures.bestGgmlCpuVariant() ?: "baseline")
            .put("real_models_used", requireReal)
            .put("session_id", engine.sessionId)
            .put("head_chain_hash", sealed.headChainHash)
            .put("pdf_bytes", pdfFile.length())
            .put("hazards_blocked", hazardRecords)
            .put("compliant_loop", passRecords)
        File(outDir, "p30pro_benchmark_report.json").writeText(reportJson.toString(2))

        // Step D: Tamper 1 byte of the last saved evidence image -> chain verification MUST fail!
        val lastImg = File(engine.allEvidence().last().imagePath)
        val originalBytes = lastImg.readBytes()
        val mutated = originalBytes.copyOf()
        mutated[mutated.size / 2] = (mutated[mutated.size / 2].toInt() xor 0xFF).toByte()
        lastImg.writeBytes(mutated)
        assertFalse("Tampered image must break SHA-256 chain verification", engine.verifyChain().valid)
        lastImg.writeBytes(originalBytes)
        assertTrue("Restored image must pass SHA-256 chain verification", engine.verifyChain().valid)
    }

    companion object {
        private const val TAG = "CLOSING_BENCH"
    }
}
