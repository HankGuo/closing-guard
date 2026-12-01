package com.closingguard.app

import android.Manifest
import android.annotation.SuppressLint
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Bundle
import android.webkit.PermissionRequest
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebSettings
import android.webkit.WebViewClient
import android.widget.EditText
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.content.ContextCompat
import com.closingguard.app.databinding.ActivityHubWebviewBinding

/**
 * Mode 2: Connects to a LAN / Edge-Box Store Hub (`FastAPI + MiniCPM-V 4.7 + OCR 1.0 + Jev 2B + Smart-Switch Webhook`).
 * Supports customizable LAN Hub URL (stored in SharedPreferences) so multi-camera chain stores can pair effortlessly.
 */
class HubWebViewActivity : AppCompatActivity() {

    private lateinit var binding: ActivityHubWebviewBinding
    private var fileUploadCallback: ValueCallback<Array<Uri>>? = null

    private val cameraPermission = registerForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { /* WebChromeClient handles live stream grant on page request */ }

    private val filePicker = registerForActivityResult(
        ActivityResultContracts.StartActivityForResult(),
    ) { result ->
        val uri = result.data?.data
        fileUploadCallback?.onReceiveValue(if (result.resultCode == RESULT_OK && uri != null) arrayOf(uri) else null)
        fileUploadCallback = null
    }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityHubWebviewBinding.inflate(layoutInflater)
        setContentView(binding.root)

        if (ContextCompat.checkSelfPermission(this, Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            cameraPermission.launch(Manifest.permission.CAMERA)
        }

        val prefs = getSharedPreferences("closing_guard_prefs", MODE_PRIVATE)
        val initialUrl = intent.getStringExtra("hub_url")
            ?: prefs.getString("hub_url", BuildConfig.HUB_URL)
            ?: BuildConfig.HUB_URL

        binding.tvHubUrl.text = initialUrl
        binding.btnBackStandalone.setOnClickListener { finish() }
        binding.btnEditHubUrl.setOnClickListener { showEditUrlDialog() }

        binding.hubWebView.setBackgroundColor(Color.parseColor("#07110F"))
        binding.hubWebView.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true
            mediaPlaybackRequiresUserGesture = false
            allowFileAccess = false
            cacheMode = WebSettings.LOAD_DEFAULT
        }
        binding.hubWebView.webViewClient = WebViewClient()
        binding.hubWebView.webChromeClient = object : WebChromeClient() {
            override fun onPermissionRequest(request: PermissionRequest) {
                runOnUiThread { request.grant(request.resources) }
            }

            override fun onShowFileChooser(
                view: android.webkit.WebView,
                filePathCallback: ValueCallback<Array<Uri>>,
                fileChooserParams: FileChooserParams,
            ): Boolean {
                fileUploadCallback?.onReceiveValue(null)
                fileUploadCallback = filePathCallback
                return try {
                    filePicker.launch(fileChooserParams.createIntent())
                    true
                } catch (_: Exception) {
                    fileUploadCallback = null
                    false
                }
            }
        }
        binding.hubWebView.loadUrl(initialUrl)

        onBackPressedDispatcher.addCallback(
            this,
            object : OnBackPressedCallback(true) {
                override fun handleOnBackPressed() {
                    if (binding.hubWebView.canGoBack()) {
                        binding.hubWebView.goBack()
                    } else {
                        finish()
                    }
                }
            },
        )
    }

    private fun showEditUrlDialog() {
        val prefs = getSharedPreferences("closing_guard_prefs", MODE_PRIVATE)
        val current = binding.tvHubUrl.text.toString()
        val input = EditText(this).apply {
            setText(current)
            hint = "例如 http://192.168.1.88:8000"
            setPadding(48, 32, 48, 32)
        }
        AlertDialog.Builder(this)
            .setTitle("配置店内边缘盒 Hub 地址")
            .setMessage("门店部署边缘主机（Mac mini / 工控盒）时填入局域网地址；通过 USB 调试演练时可保持 http://localhost:8000")
            .setView(input)
            .setPositiveButton("连接") { _, _ ->
                val url = input.text.toString().trim().ifBlank { BuildConfig.HUB_URL }
                prefs.edit().putString("hub_url", url).apply()
                binding.tvHubUrl.text = url
                binding.hubWebView.loadUrl(url)
            }
            .setNegativeButton("取消", null)
            .show()
    }
}
