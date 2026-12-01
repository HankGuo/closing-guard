package com.closingguard.app.ml

import android.content.Context
import android.util.Log
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.withContext
import java.util.concurrent.Executors

/**
 * Thread-safe singleton JNI bridge to `libclosingguard_native.so` (`llama.cpp-omni`).
 * Pre-loads `libggml-cpu-v82.so` on Kirin 980 (Huawei P30 Pro) or `v86` on ARMv8.6-A+.
 */
class OnDeviceLlamaBridge private constructor(context: Context) {

    private val nativeLibDir: String = context.applicationInfo.nativeLibraryDir
    private val dispatcher = Executors.newSingleThreadExecutor { r ->
        Thread(r, "closingguard-llama-jni").apply { priority = Thread.NORM_PRIORITY + 1 }
    }.asCoroutineDispatcher()

    @Volatile
    private var backendInitialized = false

    @Volatile
    private var loadedModelId: String? = null

    private external fun init(nativeLibDir: String)
    private external fun load(modelPath: String): Int
    private external fun loadMmproj(mmprojPath: String, imageMaxSliceNums: Int): Int
    private external fun setMinicpmvVersionNative(version: Int)
    private external fun setImageMaxSliceNumsNative(n: Int)
    private external fun setEnableThinkingNative(enable: Boolean)
    private external fun getMinicpmvVersionNative(): Int
    private external fun setInferenceProfileNative(
        nCtx: Int,
        temperature: Float,
        topK: Int,
        topP: Float,
        nUbatch: Int,
    )
    private external fun prepare(): Int
    private external fun clearKvNative()
    private external fun systemInfo(): String
    private external fun processSystemPrompt(systemPrompt: String): Int
    private external fun processUserPrompt(userPrompt: String, predictLength: Int): Int
    private external fun generateNextToken(): String?
    private external fun prefillImage(imageData: ByteArray, imageSize: Int): Int
    private external fun unload()
    private external fun nativeGetRssMb(): Long

    suspend fun ensureInitialized(): String = withContext(dispatcher) {
        if (!backendInitialized) {
            Log.i(TAG, CpuFeatures.summary())
            val variant = CpuFeatures.bestGgmlCpuVariant()
            if (variant != null) {
                runCatching { System.loadLibrary("ggml-cpu-$variant") }
                    .onFailure { Log.w(TAG, "ggml-cpu-$variant unavailable, using baseline") }
            }
            System.loadLibrary("closingguard_native")
            init(nativeLibDir)
            backendInitialized = true
        }
        systemInfo()
    }

    suspend fun getRssMb(): Long = withContext(dispatcher) {
        if (!backendInitialized) -1L else nativeGetRssMb()
    }

    suspend fun ensureLoaded(resolved: ResolvedClosingModel, sliceCap: Int = if (CpuFeatures.hasDotprod) 2 else 1) =
        withContext(dispatcher) {
            ensureInitialized()
            require(resolved.ready) { "本地模型尚未就绪: ${resolved.spec.id}" }

            if (loadedModelId == resolved.spec.id) {
                setImageMaxSliceNumsNative(sliceCap.coerceIn(1, 9))
                return@withContext
            }
            if (loadedModelId != null) {
                unload()
                loadedModelId = null
            }

            check(load(resolved.ggufFile.absolutePath) == 0) { "加载 GGUF 失败: ${resolved.ggufFile.name}" }
            check(loadMmproj(resolved.mmprojFile.absolutePath, sliceCap.coerceIn(1, 9)) == 0) {
                "加载 mmproj 失败: ${resolved.mmprojFile.name}"
            }
            setMinicpmvVersionNative(resolved.spec.minicpmvVersion)
            setInferenceProfileNative(
                nCtx = resolved.spec.recommendedNCtx,
                temperature = 0.0f,
                topK = 1,
                topP = 1.0f,
                nUbatch = 512,
            )
            check(prepare() == 0) { "初始化上下文失败: ${resolved.spec.id}" }
            setEnableThinkingNative(false)
            loadedModelId = resolved.spec.id
            Log.i(TAG, "Loaded ${resolved.spec.id} (mv=${getMinicpmvVersionNative()}, rss=${nativeGetRssMb()} MB)")
        }

    suspend fun runVisionTurn(
        imageBytes: ByteArray,
        systemPrompt: String?,
        userPrompt: String,
        maxTokens: Int = 256,
    ): String = withContext(dispatcher) {
        check(loadedModelId != null) { "No model loaded" }
        clearKvNative()
        if (!systemPrompt.isNullOrBlank()) {
            check(processSystemPrompt(systemPrompt) == 0) { "processSystemPrompt failed" }
        }
        check(prefillImage(imageBytes, imageBytes.size) == 0) { "prefillImage failed" }
        check(processUserPrompt(userPrompt, maxTokens) == 0) { "processUserPrompt failed" }

        val sb = StringBuilder()
        while (true) {
            val tok = generateNextToken() ?: break
            if (tok.isNotEmpty()) sb.append(tok)
        }
        sb.toString()
    }

    companion object {
        private const val TAG = "OnDeviceLlamaBridge"

        @Volatile
        private var instance: OnDeviceLlamaBridge? = null

        fun getInstance(context: Context): OnDeviceLlamaBridge =
            instance ?: synchronized(this) {
                instance ?: OnDeviceLlamaBridge(context.applicationContext).also { instance = it }
            }
    }
}
