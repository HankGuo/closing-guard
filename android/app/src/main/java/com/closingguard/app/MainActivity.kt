package com.closingguard.app

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Color
import android.graphics.Matrix
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.util.Log
import android.view.View
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.camera.core.Camera
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.core.content.ContextCompat
import androidx.core.content.FileProvider
import androidx.lifecycle.lifecycleScope
import com.closingguard.app.databinding.ActivityMainBinding
import com.closingguard.app.domain.CheckpointSpec
import com.closingguard.app.domain.ClosingSessionEngine
import com.closingguard.app.domain.EvidenceRecord
import com.closingguard.app.ml.OnDeviceLlamaBridge
import com.closingguard.app.report.ClosingReportExporter
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private lateinit var engine: ClosingSessionEngine
    private lateinit var tabViews: List<TextView>

    private var selectedIndex: Int = 0
    private var busy: Boolean = false
    private var torchEnabled: Boolean = false
    private var camera: Camera? = null
    private var imageCapture: ImageCapture? = null

    private val cameraPermissionLauncher = registerForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { granted ->
        if (granted) startCameraPreview()
    }

    private val galleryPicker = registerForActivityResult(
        ActivityResultContracts.GetContent(),
    ) { uri ->
        if (uri != null) {
            lifecycleScope.launch {
                val bmp = withContext(Dispatchers.IO) {
                    contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it) }
                }
                if (bmp != null) {
                    runInspection(bmp, sourceTag = "gallery")
                } else {
                    Toast.makeText(this@MainActivity, "无法解码所选图片", Toast.LENGTH_SHORT).show()
                }
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        if (intent.getBooleanExtra("hub_mode", false)) {
            startActivity(Intent(this, HubWebViewActivity::class.java).putExtras(intent))
            finish()
            return
        }

        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        engine = ClosingSessionEngine(applicationContext)
        intent.getStringExtra("store_name")?.takeIf { it.isNotBlank() }?.let { engine.storeName = it }
        intent.getStringExtra("operator_name")?.takeIf { it.isNotBlank() }?.let { engine.operatorName = it }

        tabViews = listOf(
            binding.tabCp0,
            binding.tabCp1,
            binding.tabCp2,
            binding.tabCp3,
            binding.tabCp4,
        )

        tabViews.forEachIndexed { idx, tv ->
            tv.setOnClickListener {
                if (!busy) {
                    selectedIndex = idx
                    refreshAllUi()
                }
            }
        }

        binding.btnHubMode.setOnClickListener {
            startActivity(Intent(this, HubWebViewActivity::class.java))
        }
        binding.btnStoreConfig.setOnClickListener { showShiftConfigDialog() }
        binding.btnTorch.setOnClickListener { toggleTorch() }

        binding.btnCaptureCamera.setOnClickListener { captureFromCamera() }
        binding.btnSampleGood.setOnClickListener {
            val cp = currentCheckpoint()
            runSampleAsset(cp.sampleGoodAsset, sourceTag = "sample_good")
        }
        binding.btnSampleBad.setOnClickListener {
            val cp = currentCheckpoint()
            runSampleAsset(cp.sampleBadAsset, sourceTag = "sample_hazard")
        }
        binding.btnPickGallery.setOnClickListener {
            if (!busy) galleryPicker.launch("image/*")
        }

        binding.btnHumanConfirm.setOnClickListener {
            if (busy) return@setOnClickListener
            runCatching {
                val cp = currentCheckpoint()
                engine.confirmHuman(cp.id, "值班人（${engine.operatorName}）现场目视复核无误")
                // Auto-advance to next unresolved item if available
                val nextPending = engine.checkpoints.indexOfFirst { item ->
                    val ev = engine.latestEvidence(item.id)
                    ev == null || ev.verdict == "fail" || (item.critical && ev.humanAction != "confirm")
                }
                if (nextPending >= 0 && nextPending != selectedIndex) {
                    selectedIndex = nextPending
                }
                refreshAllUi()
            }.onFailure {
                Toast.makeText(this, it.message ?: "签字失败", Toast.LENGTH_LONG).show()
            }
        }

        binding.btnSealAndExportPdf.setOnClickListener { handleSealAndExportPdf(shareAfter = true) }
        binding.btnExportCsv.setOnClickListener { handleExportCsv() }
        binding.btnResetSession.setOnClickListener {
            if (!busy) {
                engine.resetSession(engine.storeName, engine.operatorName)
                selectedIndex = 0
                binding.ivCapturedPreview.visibility = View.GONE
                refreshAllUi()
            }
        }

        lifecycleScope.launch {
            runCatching { OnDeviceLlamaBridge.getInstance(applicationContext).ensureInitialized() }
            binding.tvHardwareBadge.text = engine.hardwareBadge()
        }

        val autoScene = intent.getStringExtra("auto_scene")
        if (autoScene.isNullOrBlank()) {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) {
                startCameraPreview()
            } else {
                cameraPermissionLauncher.launch(Manifest.permission.CAMERA)
            }
        } else {
            runAutoVerificationScene(autoScene)
        }

        refreshAllUi()
    }

    private fun currentCheckpoint(): CheckpointSpec = engine.checkpoints[selectedIndex]

    private fun startCameraPreview() {
        val cameraProviderFuture = ProcessCameraProvider.getInstance(this)
        cameraProviderFuture.addListener({
            runCatching {
                val provider = cameraProviderFuture.get()
                val preview = Preview.Builder().build().also {
                    it.setSurfaceProvider(binding.cameraPreview.surfaceProvider)
                }
                imageCapture = ImageCapture.Builder()
                    .setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY)
                    .build()
                provider.unbindAll()
                camera = provider.bindToLifecycle(
                    this,
                    CameraSelector.DEFAULT_BACK_CAMERA,
                    preview,
                    imageCapture,
                )
            }.onFailure { Log.w(TAG, "Camera bind skipped: ${it.message}") }
        }, ContextCompat.getMainExecutor(this))
    }

    private fun toggleTorch() {
        val cam = camera
        if (cam == null || !cam.cameraInfo.hasFlashUnit()) {
            Toast.makeText(this, "当前相机未就绪或无补光灯", Toast.LENGTH_SHORT).show()
            return
        }
        torchEnabled = !torchEnabled
        cam.cameraControl.enableTorch(torchEnabled)
        binding.btnTorch.text = if (torchEnabled) "补光灯: 开" else "补光灯: 关"
    }

    private fun captureFromCamera() {
        if (busy) return
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            cameraPermissionLauncher.launch(Manifest.permission.CAMERA)
            return
        }
        val capture = imageCapture
        if (capture == null) {
            val previewBmp = binding.cameraPreview.bitmap
            if (previewBmp != null) {
                runInspection(previewBmp, sourceTag = "camera_preview")
            } else {
                startCameraPreview()
                Toast.makeText(this, "相机初始化中，也可先点「合格样张」体验", Toast.LENGTH_SHORT).show()
            }
            return
        }
        setBusyState(true, "正在采集高清取证帧…")
        capture.takePicture(
            ContextCompat.getMainExecutor(this),
            object : ImageCapture.OnImageCapturedCallback() {
                override fun onCaptureSuccess(image: ImageProxy) {
                    val bmp = imageProxyToBitmap(image)
                    image.close()
                    if (bmp != null) {
                        runInspection(bmp, sourceTag = "camera")
                    } else {
                        setBusyState(false)
                        Toast.makeText(this@MainActivity, "图像帧转换失败", Toast.LENGTH_SHORT).show()
                    }
                }

                override fun onError(exception: ImageCaptureException) {
                    setBusyState(false)
                    Toast.makeText(this@MainActivity, "拍照失败: ${exception.message}", Toast.LENGTH_SHORT).show()
                }
            },
        )
    }

    private fun imageProxyToBitmap(image: ImageProxy): Bitmap? {
        val plane = image.planes.firstOrNull() ?: return binding.cameraPreview.bitmap
        val buffer = plane.buffer
        val bytes = ByteArray(buffer.remaining())
        buffer.get(bytes)
        val raw = BitmapFactory.decodeByteArray(bytes, 0, bytes.size) ?: return binding.cameraPreview.bitmap
        val deg = image.imageInfo.rotationDegrees
        if (deg == 0) return raw
        val matrix = Matrix().apply { postRotate(deg.toFloat()) }
        val rotated = Bitmap.createBitmap(raw, 0, 0, raw.width, raw.height, matrix, true)
        if (rotated !== raw) raw.recycle()
        return rotated
    }

    private fun runSampleAsset(assetPath: String, sourceTag: String) {
        if (busy) return
        lifecycleScope.launch {
            val bmp = withContext(Dispatchers.IO) {
                assets.open(assetPath).use { BitmapFactory.decodeStream(it) }
            }
            if (bmp != null) {
                runInspection(bmp, sourceTag = sourceTag, sampleHintAsset = assetPath)
            }
        }
    }

    private fun runInspection(
        bitmap: Bitmap,
        sourceTag: String,
        sampleHintAsset: String? = null,
    ) {
        val cp = currentCheckpoint()
        binding.ivCapturedPreview.setImageBitmap(bitmap)
        binding.ivCapturedPreview.visibility = View.VISIBLE
        binding.tvViewportOverlayTag.text = "${cp.shortTitle} 取证帧 · 本地核验中…"
        setBusyState(true, "端侧 CV + MiniCPM 正在本地推理（零云端上传）…")

        lifecycleScope.launch {
            runCatching {
                withContext(Dispatchers.Default) {
                    engine.inspectBitmap(
                        checkpoint = cp,
                        rawBitmap = bitmap,
                        sourceTag = sourceTag,
                        sampleHintAsset = sampleHintAsset,
                    )
                }
            }.onSuccess { ev ->
                binding.tvViewportOverlayTag.text = "${cp.shortTitle} · ${ev.engineTag} (${ev.latencyMs}ms)"
                setBusyState(false)
                refreshAllUi()
            }.onFailure { err ->
                setBusyState(false)
                Toast.makeText(this@MainActivity, "核验异常: ${err.message}", Toast.LENGTH_LONG).show()
                refreshAllUi()
            }
        }
    }

    private fun setBusyState(isBusy: Boolean, message: String? = null) {
        busy = isBusy
        binding.btnCaptureCamera.isEnabled = !isBusy && !engine.isSealed()
        binding.btnSampleGood.isEnabled = !isBusy && !engine.isSealed()
        binding.btnSampleBad.isEnabled = !isBusy && !engine.isSealed()
        binding.btnPickGallery.isEnabled = !isBusy && !engine.isSealed()
        if (isBusy && message != null) {
            binding.tvVerdictBadge.text = "推理核验中…"
            binding.tvVerdictBadge.setBackgroundColor(Color.parseColor("#1E3A8A"))
            binding.tvVerdictBadge.setTextColor(Color.WHITE)
            binding.tvVerdictReason.text = message
            binding.btnHumanConfirm.isEnabled = false
        }
    }

    private fun refreshAllUi() {
        binding.tvHardwareBadge.text = engine.hardwareBadge()
        binding.tvSessionMeta.text = "门店：${engine.storeName} · 值班：${engine.operatorName}"

        val latestMap = engine.latestMap()
        val closedCount = engine.checkpoints.count { cp ->
            val ev = latestMap[cp.id]
            ev != null && ev.verdict != "fail" && (
                ev.humanAction == "confirm" || (!cp.critical && ev.verdict == "pass")
                )
        }
        binding.progressSession.progress = closedCount
        binding.tvProgressSummary.text = "$closedCount / ${engine.checkpoints.size} 已闭环"

        engine.checkpoints.forEachIndexed { idx, cp ->
            val tv = tabViews[idx]
            val ev = latestMap[cp.id]
            val glyph = when {
                ev == null -> "○"
                ev.verdict == "fail" -> "✗"
                ev.humanAction == "confirm" || (!cp.critical && ev.verdict == "pass") -> "✓"
                else -> "待签"
            }
            tv.text = "${cp.shortTitle}\n$glyph"
            val selected = idx == selectedIndex
            val bg = GradientDrawable().apply {
                cornerRadius = 18f
                setColor(Color.parseColor(if (selected) "#13332C" else "#07110F"))
                setStroke(
                    if (selected) 3 else 1,
                    Color.parseColor(
                        when {
                            ev?.verdict == "fail" -> "#EF4444"
                            glyph == "✓" -> "#22C55E"
                            selected -> "#10B981"
                            else -> "#1E3A34"
                        },
                    ),
                )
            }
            tv.background = bg
            tv.setTextColor(
                Color.parseColor(
                    when {
                        ev?.verdict == "fail" -> "#FCA5A5"
                        glyph == "✓" -> "#86EFAC"
                        selected -> "#F0FDF9"
                        else -> "#99B8B0"
                    },
                ),
            )
        }

        val cp = currentCheckpoint()
        binding.tvCheckpointTitle.text = "${cp.shortTitle} · ${cp.name}${if (cp.critical) " [关键必签]" else " [抄表基线]"}"
        binding.tvCheckpointInstruction.text = cp.instruction

        val ev: EvidenceRecord? = latestMap[cp.id]
        if (ev == null) {
            binding.ivCapturedPreview.visibility = View.GONE
            binding.tvViewportOverlayTag.text = "实时取景待命 · 纯本地零上传"
            binding.tvVerdictBadge.text = "待采集核验"
            binding.tvVerdictBadge.setBackgroundColor(Color.parseColor("#1E293B"))
            binding.tvVerdictBadge.setTextColor(Color.parseColor("#99B8B0"))
            binding.tvEngineTelemetry.text = "方法：${cp.method.name} · 零云端"
            binding.tvVerdictReason.text = "请对准【${cp.name}】点击「实拍核验」，或点击「合格样张 / 隐患阻断」进行端侧核验。"
            binding.tvCvAndHashMeta.text = "SHA-256 证据链待写入（会话 ${engine.sessionId}）"
            binding.btnHumanConfirm.isEnabled = false
            binding.btnHumanConfirm.text = "请先拍照核验后再签字确认"
        } else {
            val bmp = BitmapFactory.decodeFile(ev.imagePath)
            if (bmp != null) {
                binding.ivCapturedPreview.setImageBitmap(bmp)
                binding.ivCapturedPreview.visibility = View.VISIBLE
            }
            binding.tvViewportOverlayTag.text = "${cp.shortTitle} · ${ev.engineTag} (${ev.latencyMs}ms)"

            when (ev.effectiveStatus) {
                "confirmed" -> {
                    binding.tvVerdictBadge.text = "CONFIRMED · 已双签闭环"
                    binding.tvVerdictBadge.setBackgroundColor(Color.parseColor("#14532D"))
                    binding.tvVerdictBadge.setTextColor(Color.parseColor("#86EFAC"))
                }
                "pass" -> {
                    binding.tvVerdictBadge.text = "PASS · AI初审通过"
                    binding.tvVerdictBadge.setBackgroundColor(Color.parseColor("#065F46"))
                    binding.tvVerdictBadge.setTextColor(Color.parseColor("#A7F3D0"))
                }
                "fail" -> {
                    binding.tvVerdictBadge.text = "FAIL · 隐患硬阻断"
                    binding.tvVerdictBadge.setBackgroundColor(Color.parseColor("#7F1D1D"))
                    binding.tvVerdictBadge.setTextColor(Color.parseColor("#FECACA"))
                }
                else -> {
                    binding.tvVerdictBadge.text = "UNSURE · 待人工复核"
                    binding.tvVerdictBadge.setBackgroundColor(Color.parseColor("#78350F"))
                    binding.tvVerdictBadge.setTextColor(Color.parseColor("#FDE68A"))
                }
            }

            val rssPart = if (ev.rssMb > 0) " · RSS ${ev.rssMb}MB" else ""
            binding.tvEngineTelemetry.text = "${ev.engineTag} · ${ev.latencyMs}ms$rssPart"

            val readingHeadline = ev.meterReading?.let { "【抄表读数：$it】 " } ?: ""
            val remediationTail = if (ev.verdict == "fail") "\n整改指引：${cp.remediation}" else ""
            binding.tvVerdictReason.text = "$readingHeadline${ev.reason}$remediationTail"

            binding.tvCvAndHashMeta.text =
                "${ev.cvSummary}\nimg_sha256=${ev.imageSha256.take(18)}…  chain=${ev.chainHash.take(18)}…"

            when {
                engine.isSealed() -> {
                    binding.btnHumanConfirm.isEnabled = false
                    binding.btnHumanConfirm.text = "本班次闭店台账已封存锁定"
                }
                ev.verdict == "fail" -> {
                    binding.btnHumanConfirm.isEnabled = false
                    binding.btnHumanConfirm.text = "检出未闭店隐患 · 严禁签字放行（请整改重拍）"
                }
                ev.humanAction == "confirm" -> {
                    binding.btnHumanConfirm.isEnabled = false
                    binding.btnHumanConfirm.text = "✓ ${engine.operatorName} 已现场签字复核"
                }
                else -> {
                    binding.btnHumanConfirm.isEnabled = true
                    binding.btnHumanConfirm.text = "本人已现场目视复核无误 · 签字确认"
                }
            }
        }

        val unresolved = engine.unresolvedItems()
        if (engine.isSealed()) {
            val integrity = engine.verifyChain()
            binding.tvSealStatus.setTextColor(Color.parseColor("#4ADE80"))
            binding.tvSealStatus.text =
                "✓ 已完成闭店封存 (${engine.completedAt?.takeLast(14) ?: ""}) | SHA-256 链校验 VALID (${integrity.headChainHash.take(16)}…)"
            binding.btnSealAndExportPdf.text = "重新导出 PDF 存证台账"
        } else if (unresolved.isEmpty()) {
            binding.tvSealStatus.setTextColor(Color.parseColor("#34D399"))
            binding.tvSealStatus.text = "✓ 五项防线全部闭环！可立即封存并生成防篡改 PDF 台账"
            binding.btnSealAndExportPdf.text = "封存并导出 PDF 存证台账"
        } else {
            binding.tvSealStatus.setTextColor(Color.parseColor("#FBBF24"))
            binding.tvSealStatus.text = "待闭环 (${unresolved.size})：${unresolved.take(2).joinToString("；")}"
            binding.btnSealAndExportPdf.text = "封存并导出 PDF 存证台账"
        }
    }

    private fun handleSealAndExportPdf(shareAfter: Boolean) {
        if (busy) return
        if (!engine.isSealed()) {
            val unresolved = engine.unresolvedItems()
            if (unresolved.isNotEmpty()) {
                AlertDialog.Builder(this)
                    .setTitle("闭店门禁拦截：尚有未闭环安全项")
                    .setMessage(unresolved.joinToString("\n• ", prefix = "• "))
                    .setPositiveButton("返回继续核验", null)
                    .setNeutralButton("仅导出草稿PDF") { _, _ ->
                        val draft = ClosingReportExporter.exportPdf(this, engine)
                        Toast.makeText(this, "草稿已保存: ${draft.name}", Toast.LENGTH_LONG).show()
                    }
                    .show()
                return
            }
            engine.sealSession()
        }
        val pdfFile = ClosingReportExporter.exportPdf(this, engine)
        refreshAllUi()
        Toast.makeText(this, "已生成闭店安全台账: ${pdfFile.name}", Toast.LENGTH_LONG).show()
        if (shareAfter) {
            runCatching {
                val uri = FileProvider.getUriForFile(this, "$packageName.fileprovider", pdfFile)
                val shareIntent = Intent(Intent.ACTION_SEND).apply {
                    type = "application/pdf"
                    putExtra(Intent.EXTRA_STREAM, uri)
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }
                startActivity(Intent.createChooser(shareIntent, "分享闭店安全 PDF 存证台账"))
            }
        }
    }

    private fun handleExportCsv() {
        val csvFile = ClosingReportExporter.exportCsv(this, engine)
        Toast.makeText(this, "CSV 台账已导出: ${csvFile.absolutePath}", Toast.LENGTH_LONG).show()
    }

    private fun showShiftConfigDialog() {
        val container = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(48, 28, 48, 12)
        }
        val storeEdit = EditText(this).apply {
            setText(engine.storeName)
            hint = "门店名称"
        }
        val opEdit = EditText(this).apply {
            setText(engine.operatorName)
            hint = "值班责任人姓名/工号"
        }
        container.addView(storeEdit)
        container.addView(opEdit)
        AlertDialog.Builder(this)
            .setTitle("配置门店与值班责任人")
            .setView(container)
            .setPositiveButton("保存") { _, _ ->
                engine.storeName = storeEdit.text.toString().trim().ifBlank { engine.storeName }
                engine.operatorName = opEdit.text.toString().trim().ifBlank { engine.operatorName }
                refreshAllUi()
            }
            .setNegativeButton("取消", null)
            .show()
    }

    /**
     * Executes 100% genuine on-device C++ JNI + CV pipelines on the physical device
     * when launched with `--es auto_scene <name>`, writing telemetry JSON upon completion.
     */
    private fun runAutoVerificationScene(scene: String) {
        lifecycleScope.launch {
            val outDir = getExternalFilesDir("reports") ?: File(filesDir, "reports").apply { mkdirs() }
            val marker = File(outDir, "scene_${scene}_done.json")
            marker.delete()
            runCatching {
                when (scene) {
                    "workbench_pass" -> {
                        selectedIndex = 0
                        val cp = engine.checkpoints[0]
                        val bmp = withContext(Dispatchers.IO) {
                            assets.open(cp.sampleGoodAsset).use { BitmapFactory.decodeStream(it)!! }
                        }
                        setBusyState(true, "正在执行端侧 MiniCPM-V 4.7 1B 实测核验…")
                        val ev = withContext(Dispatchers.Default) {
                            engine.inspectBitmap(cp, bmp, "p30pro_real_sample", cp.sampleGoodAsset, requireRealModels = true)
                        }
                        setBusyState(false)
                        refreshAllUi()
                        marker.writeText(
                            JSONObject()
                                .put("scene", scene)
                                .put("verdict", ev.verdict)
                                .put("engine", ev.engineTag)
                                .put("latency_ms", ev.latencyMs)
                                .put("rss_mb", ev.rssMb)
                                .put("reason", ev.reason)
                                .toString(2),
                        )
                    }

                    "flame_blocked" -> {
                        selectedIndex = 0
                        val cp = engine.checkpoints[0]
                        val bmp = withContext(Dispatchers.IO) {
                            assets.open(cp.sampleBadAsset).use { BitmapFactory.decodeStream(it)!! }
                        }
                        val ev = withContext(Dispatchers.Default) {
                            engine.inspectBitmap(cp, bmp, "p30pro_hazard_sample", cp.sampleBadAsset)
                        }
                        refreshAllUi()
                        marker.writeText(
                            JSONObject()
                                .put("scene", scene)
                                .put("verdict", ev.verdict)
                                .put("engine", ev.engineTag)
                                .put("latency_ms", ev.latencyMs)
                                .put("reason", ev.reason)
                                .toString(2),
                        )
                    }

                    "sealed_5_of_5" -> {
                        val metrics = JSONArray()
                        for ((idx, cp) in engine.checkpoints.withIndex()) {
                            selectedIndex = idx
                            refreshAllUi()
                            val bmp = withContext(Dispatchers.IO) {
                                assets.open(cp.sampleGoodAsset).use { BitmapFactory.decodeStream(it)!! }
                            }
                            setBusyState(true, "正在核验 ${cp.shortTitle} ${cp.name}…")
                            val ev = withContext(Dispatchers.Default) {
                                engine.inspectBitmap(cp, bmp, "p30pro_full_loop", cp.sampleGoodAsset, requireRealModels = true)
                            }
                            setBusyState(false)
                            if (ev.verdict != "fail") {
                                engine.confirmHuman(cp.id, "值班店长现场复核签字")
                            }
                            metrics.put(
                                JSONObject()
                                    .put("checkpoint", cp.id)
                                    .put("verdict", ev.verdict)
                                    .put("reading", ev.meterReading ?: "")
                                    .put("engine", ev.engineTag)
                                    .put("latency_ms", ev.latencyMs)
                                    .put("rss_mb", ev.rssMb)
                                    .put("reason", ev.reason),
                            )
                        }
                        selectedIndex = 4 // Show the 5th checkpoint (OCR meter reading) + 5/5 sealed card!
                        val integrity = engine.sealSession()
                        val pdf = ClosingReportExporter.exportPdf(this@MainActivity, engine)
                        val csv = ClosingReportExporter.exportCsv(this@MainActivity, engine)
                        refreshAllUi()
                        binding.rootScroll.post { binding.rootScroll.fullScroll(View.FOCUS_DOWN) }
                        marker.writeText(
                            JSONObject()
                                .put("scene", scene)
                                .put("chain_valid", integrity.valid)
                                .put("head_chain_hash", integrity.headChainHash)
                                .put("pdf_path", pdf.absolutePath)
                                .put("pdf_bytes", pdf.length())
                                .put("csv_path", csv.absolutePath)
                                .put("checkpoints", metrics)
                                .toString(2),
                        )
                    }
                }
            }.onFailure { e ->
                Log.e(TAG, "Auto scene $scene failed", e)
                marker.writeText(JSONObject().put("scene", scene).put("error", e.toString()).toString(2))
            }
        }
    }

    companion object {
        private const val TAG = "ClosingGuardMain"
    }
}
