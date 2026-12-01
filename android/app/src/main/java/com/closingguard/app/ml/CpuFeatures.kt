package com.closingguard.app.ml

import java.io.File

/**
 * Runtime ARM64 CPU feature probe supporting 3-tier dynamic ggml-cpu dispatch:
 * - "v86"     : ARMv8.6-A+ (dotprod + fp16 + i8mm + bf16)
 * - "v82"     : ARMv8.2-A+ (dotprod + fp16 + KleidiAI neon_dotprod, e.g. Huawei P30 Pro Kirin 980)
 * - null      : baseline ARMv8.0-A (legacy chips without dotprod/fp16)
 */
object CpuFeatures {
    private val features: Set<String> by lazy { readFeatures() }

    val hasI8mm: Boolean get() = "i8mm" in features
    val hasBf16: Boolean get() = "bf16" in features
    val hasDotprod: Boolean get() = "asimddp" in features
    val hasFp16: Boolean get() = "fphp" in features || "asimdhp" in features

    fun bestGgmlCpuVariant(): String? = when {
        hasI8mm && hasBf16 -> "v86"
        hasDotprod && hasFp16 -> "v82"
        else -> null
    }

    fun summary(): String =
        "dotprod=$hasDotprod, fp16=$hasFp16, i8mm=$hasI8mm -> variant=${bestGgmlCpuVariant() ?: "baseline"}"

    private fun readFeatures(): Set<String> = try {
        File("/proc/cpuinfo").readLines()
            .firstOrNull { it.startsWith("Features") }
            ?.substringAfter(":")
            ?.trim()
            ?.split(Regex("\\s+"))
            ?.filter { it.isNotBlank() }
            ?.toSet()
            ?: emptySet()
    } catch (_: Throwable) {
        emptySet()
    }
}
