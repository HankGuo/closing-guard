package com.closingguard.app.ml

import android.content.Context
import java.io.File

data class ClosingModelSpec(
    val id: String,
    val displayName: String,
    val minicpmvVersion: Int,
    val recommendedNCtx: Int,
    val ggufCandidates: List<String>,
    val mmprojCandidates: List<String>,
)

data class ResolvedClosingModel(
    val spec: ClosingModelSpec,
    val ggufFile: File,
    val mmprojFile: File,
    val ready: Boolean,
)

/**
 * Resolves on-device MiniCPM-V 4.7 1B (F16 or 4x projector) and MiniCPM-OCR 1.0 weights
 * from unrooted external app storage (`/sdcard/Android/data/com.closingguard.app/files/models/`)
 * or internal `filesDir/models/`.
 */
object ClosingModelRegistry {

    val VLM_V47_1B = ClosingModelSpec(
        id = "minicpm-v-4_7-1b",
        displayName = "MiniCPM-V 4.7 1B (Q4_K_M)",
        minicpmvVersion = 471,
        recommendedNCtx = 2048,
        ggufCandidates = listOf("MiniCPM-V-4_7-1B-Q4_K_M.gguf"),
        mmprojCandidates = listOf("mmproj-model-f16-4x.gguf", "mmproj-model-f16.gguf", "mmproj-v47-f16.gguf"),
    )

    val OCR_1_0 = ClosingModelSpec(
        id = "minicpm-ocr-1.0",
        displayName = "MiniCPM-OCR 1.0",
        minicpmvVersion = 471,
        recommendedNCtx = 2048,
        ggufCandidates = listOf("MiniCPM-OCR-1_0-Q4_K_M.gguf", "MiniCPM-OCR-1_0-Q8_0.gguf"),
        mmprojCandidates = listOf("MiniCPM-OCR-1_0-mmproj-F16-4x.gguf", "mmproj-ocr-4x.gguf", "mmproj-model-f16-4x.gguf"),
    )

    fun resolve(context: Context, spec: ClosingModelSpec): ResolvedClosingModel {
        val candidateDirs = buildList {
            context.getExternalFilesDir("models")?.let { ext ->
                add(File(ext, spec.id))
                add(ext)
            }
            add(File(context.filesDir, "models/${spec.id}"))
            add(File(context.filesDir, "models"))
        }

        for (dir in candidateDirs) {
            if (!dir.isDirectory) continue
            val gguf = spec.ggufCandidates.map { File(dir, it) }.firstOrNull { it.isFile && it.length() > 1024L }
            val mmproj = spec.mmprojCandidates.map { File(dir, it) }.firstOrNull { it.isFile && it.length() > 1024L }
            if (gguf != null && mmproj != null) {
                return ResolvedClosingModel(spec, gguf, mmproj, ready = true)
            }
        }

        val fallbackDir = context.getExternalFilesDir("models")?.let { File(it, spec.id) }
            ?: File(context.filesDir, "models/${spec.id}")
        fallbackDir.mkdirs()
        return ResolvedClosingModel(
            spec = spec,
            ggufFile = File(fallbackDir, spec.ggufCandidates.first()),
            mmprojFile = File(fallbackDir, spec.mmprojCandidates.first()),
            ready = false,
        )
    }
}
