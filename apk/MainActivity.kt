package com.qidu.rebang

import android.annotation.SuppressLint
import android.content.Intent
import android.os.Bundle
import android.webkit.JavascriptInterface
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.appcompat.app.AppCompatActivity
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context

/**
 * 热榜助手 安卓版 · WebView 壳
 * 页面本体在 assets/index.html（单文件内联 HTML+CSS+JS）。
 * JS 通过 window.RebangNative.* 调用原生能力（打开外部浏览器 / 系统分享 / 复制文本）。
 */
class MainActivity : AppCompatActivity() {
    private lateinit var web: WebView

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        web = WebView(this)
        setContentView(web)
        web.settings.apply {
            javaScriptEnabled = true
            domStorageEnabled = true          // localStorage：登录凭证与配置持久化
            useWideViewPort = true
            loadWithOverviewMode = true
        }
        web.webViewClient = WebViewClient()   // 页内跳转留在 WebView
        web.addJavascriptInterface(NativeBridge(), "RebangNative")
        web.loadUrl("file:///android_asset/index.html")
    }

    override fun onBackPressed() {
        if (web.canGoBack()) web.goBack() else super.onBackPressed()
    }

    inner class NativeBridge {
        /** 用系统浏览器打开新闻/网盘链接（JS: RebangNative.openUrl(url)） */
        @JavascriptInterface
        fun openUrl(url: String) {
            runOnUiThread {
                try {
                    startActivity(Intent(Intent.ACTION_VIEW, android.net.Uri.parse(url)))
                } catch (_: Exception) { }
            }
        }
        /** 调系统分享面板（JS: RebangNative.share(title, url)） */
        @JavascriptInterface
        fun share(title: String, url: String) {
            runOnUiThread {
                val i = Intent(Intent.ACTION_SEND).apply {
                    type = "text/plain"
                    putExtra(Intent.EXTRA_TEXT, "$title $url")
                }
                startActivity(Intent.createChooser(i, "分享到"))
            }
        }
        /** 复制文本到剪贴板（JS: RebangNative.copyText(text)，用于蓝奏云提取码） */
        @JavascriptInterface
        fun copyText(text: String) {
            runOnUiThread {
                val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                cm.setPrimaryClip(ClipData.newPlainText("rebang", text))
            }
        }
    }
}
