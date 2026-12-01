package com.closingguard.app

import com.closingguard.app.domain.ChecklistCatalog
import com.closingguard.app.domain.ClosingParser
import com.closingguard.app.domain.EvidenceRecord
import com.closingguard.app.domain.Sha256Chain
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ClosingEngineUnitTest {

    @Test
    fun sha256Chain_isDeterministicAndDetectsTampering() {
        val genesis = Sha256Chain.sha256Hex("cg_test_session")
        val p1 = Sha256Chain.canonicalPayload(
            id = "ev_01",
            sessionId = "cg_test_session",
            checkpointId = "gas_valve",
            imageSha256 = "abc123",
            capturedAt = "2026-12-01T22:30:00+08:00",
            source = "camera",
            verdict = "pass",
            confidence = 0.92,
            reason = "燃气总阀把手与管道呈90度垂直，无明火",
        )
        val h1 = Sha256Chain.computeChainHash(genesis, p1)
        assertEquals(64, h1.length)

        val tampered = Sha256Chain.canonicalPayload(
            id = "ev_01",
            sessionId = "cg_test_session",
            checkpointId = "gas_valve",
            imageSha256 = "abc123",
            capturedAt = "2026-12-01T22:30:00+08:00",
            source = "camera",
            verdict = "fail",
            confidence = 0.92,
            reason = "燃气总阀把手与管道呈90度垂直，无明火",
        )
        val hTampered = Sha256Chain.computeChainHash(genesis, tampered)
        assertNotEquals(h1, hTampered)
    }

    @Test
    fun parseVlmJson_handlesCodeFencesAndVerdictSynonyms() {
        val raw = """
            ```json
            {"verdict": "closed", "confidence": 91, "reason": "进水球阀已旋至90度垂直关闭位，地面干燥"}
            ```
        """.trimIndent()
        val parsed = ClosingParser.parseVlmJson(raw)
        assertEquals("pass", parsed.verdict)
        assertEquals(0.91, parsed.confidence, 0.001)
        assertTrue(parsed.reason.contains("90度"))
    }

    @Test
    fun extractMeterReading_prefersCounterWheelOverModelCode() {
        val noisyOcr = """燃气表型号 G2.5 制造年份 2025 累计流量 00123.456 m³ NO.8920384920"""
        assertEquals("00123.456", ClosingParser.extractMeterReading(noisyOcr))

        val jsonOcr = """{"reading": "00482.19", "unit": "m³"}"""
        assertEquals("00482.19", ClosingParser.extractMeterReading(jsonOcr))
    }

    @Test
    fun completionGate_requiresAllFiveCheckpointsAndBlocksFailOrUnsignedCritical() {
        val specs = ChecklistCatalog.FULL_3GUAN_1BI
        assertEquals(5, specs.size)
        assertTrue(specs.any { it.id == "water_valve" && it.critical })

        // Critical PASS without human sign-off must remain unresolved
        val unsignedGas = EvidenceRecord(
            id = "ev1",
            sessionId = "s1",
            checkpointId = "gas_valve",
            imagePath = "/tmp/gas.jpg",
            imageSha256 = "111",
            capturedAt = "2026-12-01T22:00:00Z",
            source = "camera",
            verdict = "pass",
            confidence = 0.95,
            reason = "已关阀",
            engineTag = "MiniCPM-V 4.7 1B (v82)",
            latencyMs = 1800,
            rssMb = 1420,
            humanAction = null,
            prevHash = "000",
            chainHash = "222",
        )
        val unresolved1 = ClosingParser.evaluateUnresolved(specs, mapOf("gas_valve" to unsignedGas))
        assertTrue(unresolved1.any { it.contains("燃气总阀") && it.contains("签字") })

        // FAIL cannot be bypassed even if humanAction were set
        val failedWater = unsignedGas.copy(
            checkpointId = "water_valve",
            verdict = "fail",
            humanAction = "confirm",
        )
        val unresolved2 = ClosingParser.evaluateUnresolved(
            specs,
            mapOf("gas_valve" to unsignedGas.copy(humanAction = "confirm"), "water_valve" to failedWater),
        )
        assertTrue(unresolved2.any { it.contains("后厨给水总阀") && it.contains("未通过") })
    }
}
