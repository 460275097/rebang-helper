package com.qidu.rebang;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.ActivityNotFoundException;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.Message;
import android.content.pm.PackageManager;
import android.provider.MediaStore;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.ProgressBar;
import android.widget.TextView;

import com.google.android.gms.tasks.OnFailureListener;
import com.google.android.gms.tasks.OnSuccessListener;
import com.google.mlkit.common.model.RemoteModelManager;
import com.google.mlkit.nl.translate.TranslateLanguage;
import com.google.mlkit.nl.translate.TranslateRemoteModel;
import com.google.mlkit.nl.translate.Translation;
import com.google.mlkit.nl.translate.Translator;
import com.google.mlkit.nl.translate.TranslatorOptions;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayDeque;
import java.util.Locale;

/**
 * 热榜助手 · 安卓版 V7.9（网页版外壳）
 *
 * 设计：不自己写一套手机 UI，而是直接加载「网页版」（与电脑端/exe 同一套页面与接口），
 * 因此三端外观、功能、数据完全一致；原生层只补 WebView 缺的三件事：
 *   1. 语音朗读（内置系统 TTS，中文）——网页里 🔊 按钮直接可用，锁屏/后台也继续
 *   2. Google ML Kit 英→中 端侧翻译——英文新闻/期刊标题离线翻译，模型下载后永久驻留本机
 *   3. 系统能力：外部浏览器打开、分享、复制、保存图片、文件选择
 *
 * 页面通过 window.RebangNative.* 调用原生（见 assets/shell.js）：
 *   speak(text, id, rate) -> true/false   false 时页面自动退回后端在线朗读
 *   stopSpeak() / pauseSpeak()
 *   mlTranslate(reqId, JSON数组) -> 完成后回调 window.__mlTrans(reqId, JSON结果)
 *   mlPrewarm() / mlStatus() / mlDelete()
 *   openUrl / share / copyText / saveImage / toast
 */
public class MainActivity extends Activity {

    /** 网页版入口（与电脑端同一套页面，服务端渲染数据）
     *  V8.1.21：主通道走 Cloudflare HTTPS 域名（国内手机直连美国 IP 常被干扰，不开代理会白屏）；
     *  主通道打不开时自动切 HTTP 直连 IP 兜底，两条通道都写死在此，无代理也能出内容。 */
    public static final String WEB_URL = "https://rebang.nvd.de5.net/?v=842";
    public static final String WEB_URL_FALLBACK = "http://198.44.11.254/?v=842";
    public static final String APP_VER = "8.4.2";

    private static final int REQ_FILE = 1001;

    private FrameLayout root;
    private WebView web;
    private ProgressBar bar;
    private TextView errBox;
    private ValueCallback<Uri[]> filePathCallback;
    private String lastMainFailUrl;   // V8.1.21：记录主通道失败后的 URL，避免 fallback 也失败时死循环

    /* ---------- TTS ---------- */
    private TextToSpeech tts;
    private volatile boolean ttsReady = false;   // 引擎初始化完成
    private volatile boolean ttsZh = false;      // 中文语音可用
    private volatile boolean ttsMute = false;    // 主动 stop/pause 后屏蔽回调，避免误触发下一条
    /* V8.1.30：APK 本地小雅离线女声（sherpa-onnx，端侧合成，不联网） */
    private XiaoyaTts xiaoya;

    /* ---------- ML Kit ---------- */
    private Translator translator;
    private boolean modelReady = false;
    private final ArrayDeque<String[]> mlQueue = new ArrayDeque<>();  // [reqId, json]
    private boolean mlBusy = false;

    /* ---------- V7.9.4：模型下载代理 ----------
       ML Kit 的语言包走 Google 服务器，国内直连基本不通；这里允许在「设置→离线翻译模型」
       里填 HTTP 代理（如 127.0.0.1:7890），进程内所有 HttpsURLConnection 都会走它。 */
    private java.net.ProxySelector origSelector;

    private void applyProxy(String hp) {
        try {
            if (origSelector == null) origSelector = java.net.ProxySelector.getDefault();
            String v = hp == null ? "" : hp.trim();
            if (v.isEmpty()) {
                System.clearProperty("http.proxyHost");
                System.clearProperty("http.proxyPort");
                System.clearProperty("https.proxyHost");
                System.clearProperty("https.proxyPort");
                if (origSelector != null) java.net.ProxySelector.setDefault(origSelector);
                return;
            }
            String host = v;
            int port = 8080;
            int c = v.lastIndexOf(':');
            if (c > 0) {
                host = v.substring(0, c).trim();
                try {
                    port = Integer.parseInt(v.substring(c + 1).trim());
                } catch (Exception e) {
                    port = 8080;
                }
            }
            if (host.isEmpty()) return;
            System.setProperty("http.proxyHost", host);
            System.setProperty("https.proxyHost", host);
            System.setProperty("http.proxyPort", String.valueOf(port));
            System.setProperty("https.proxyPort", String.valueOf(port));
            final java.net.Proxy px = new java.net.Proxy(java.net.Proxy.Type.HTTP,
                    new java.net.InetSocketAddress(host, port));
            java.net.ProxySelector.setDefault(new java.net.ProxySelector() {
                @Override
                public java.util.List<java.net.Proxy> select(java.net.URI uri) {
                    return java.util.Collections.singletonList(px);
                }

                @Override
                public void connectFailed(java.net.URI uri, java.net.SocketAddress sa, java.io.IOException e) {
                }
            });
        } catch (Throwable ignored) {
        }
    }

    private String proxyPref() {
        try {
            return getSharedPreferences("rb", MODE_PRIVATE).getString("proxy", "");
        } catch (Throwable t) {
            return "";
        }
    }

    /** 把异常压成一句人话，方便用户截图反馈 */
    private String shortErr(Throwable t) {
        if (t == null) return "未知错误";
        String m = t.getMessage();
        String cls = t.getClass().getSimpleName();
        String s = (cls + (m == null ? "" : "：" + m)).replace("\n", " ");
        if (s.length() > 180) s = s.substring(0, 180) + "…";
        return s;
    }

    private final Handler ui = new Handler(Looper.getMainLooper());

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        root = new FrameLayout(this);
        root.setBackgroundColor(Color.WHITE);

        web = new WebView(this);
        /* V8.3.5：关闭 WebView 原生橡胶回弹 / 过度滚动发光。
           之前下滑到底松手会「上滑显现」白边再回弹，属于 Android WebView 的 OVER_SCROLL 效果，
           CSS overscroll-behavior 对原生边缘效果无效，必须在原生层关掉。 */
        web.setOverScrollMode(View.OVER_SCROLL_NEVER);
        web.setHorizontalScrollBarEnabled(false);
        // 调试入口（不影响正常使用）：adb shell am start -n com.qidu.rebang/.MainActivity --es dbg 1
        // 带 dbg 启动时才开 WebView 远程调试，方便在电脑上直接看壳页面状态
        try {
            if (getIntent() != null && getIntent().hasExtra("dbg")) {
                WebView.setWebContentsDebuggingEnabled(true);
            }
        } catch (Throwable ignored) {
        }
        root.addView(web, new FrameLayout.LayoutParams(-1, -1));

        bar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        bar.setMax(100);
        bar.setProgress(0);
        FrameLayout.LayoutParams blp = new FrameLayout.LayoutParams(-1, dp(3));
        blp.gravity = Gravity.TOP;
        root.addView(bar, blp);

        errBox = new TextView(this);
        errBox.setVisibility(View.GONE);
        errBox.setGravity(Gravity.CENTER);
        errBox.setTextColor(Color.parseColor("#6d7683"));
        errBox.setTextSize(15);
        errBox.setPadding(dp(28), dp(28), dp(28), dp(28));
        errBox.setText("网络连接失败\n\n请检查手机网络后点这里重试");
        errBox.setOnClickListener(new View.OnClickListener() {
            public void onClick(View v) {
                errBox.setVisibility(View.GONE);
                bar.setVisibility(View.VISIBLE);
                /* V8.1.21：重试时先回主通道（CF 域名）；主通道失败已自动切过 fallback，来回交替试探 */
                web.loadUrl(WEB_URL.equals(web.getUrl()) ? WEB_URL_FALLBACK : WEB_URL);
            }
        });
        FrameLayout.LayoutParams elp = new FrameLayout.LayoutParams(-1, -1);
        elp.topMargin = dp(60);
        root.addView(errBox, elp);

        setContentView(root);

        applyProxy(proxyPref());   // V7.9.4：上次保存的下载代理，启动即生效
        /* V8.3.5：任何可选初始化异常都不能阻断网页载入（部分机型上通知权限/语音引擎会抛异常） */
        try { WeatherNotify.requestPermission(this); } catch (Throwable ignored) {}

        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setUseWideViewPort(true);
        s.setLoadWithOverviewMode(true);
        s.setSupportZoom(false);
        s.setBuiltInZoomControls(false);
        s.setTextZoom(100);
        s.setCacheMode(WebSettings.LOAD_DEFAULT);
        s.setMediaPlaybackRequiresUserGesture(false);   // 朗读连播需要
        s.setJavaScriptCanOpenWindowsAutomatically(true);
        if (Build.VERSION.SDK_INT >= 21) {
            s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        }
        web.setBackgroundColor(Color.WHITE);
        web.addJavascriptInterface(new NativeBridge(), "RebangNative");

        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, String url) {
                if (url == null) return false;
                if (url.startsWith("http://") || url.startsWith("https://")) {
                    if (url.contains("198.44.11.254")) return false;   // 站内：留在 WebView（自建服务器）
                    openExternal(url);                                                  // 新闻/外链：系统浏览器
                    return true;
                }
                if (url.startsWith("tel:") || url.startsWith("mailto:") || url.startsWith("weixin://")
                        || url.startsWith("alipays://") || url.startsWith("baiduyun://")) {
                    openExternal(url);
                    return true;
                }
                return false;
            }

            @Override
            public void onPageStarted(WebView v, String url, android.graphics.Bitmap fav) {
                bar.setVisibility(View.VISIBLE);
            }

            @Override
            public void onPageFinished(WebView v, String url) {
                bar.setVisibility(View.GONE);
                injectShell();
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest req, WebResourceError err) {
                if (Build.VERSION.SDK_INT >= 21 && req != null && req.isForMainFrame()) {
                    /* V8.1.21：主通道失败自动切 HTTP 直连兜底，不弹错误框 */
                    String fail = req.getUrl() != null ? req.getUrl().toString() : "";
                    if (!WEB_URL_FALLBACK.equals(fail) && !WEB_URL_FALLBACK.equals(lastMainFailUrl)) {
                        lastMainFailUrl = fail;
                        web.loadUrl(WEB_URL_FALLBACK);
                        return;
                    }
                    errBox.setVisibility(View.VISIBLE);
                    bar.setVisibility(View.GONE);
                }
            }

            @Override
            public void onReceivedError(WebView v, int code, String desc, String failingUrl) {
                if (failingUrl != null && failingUrl.equals(web.getUrl())) {
                    errBox.setText("打开失败（" + desc + "）\n\n点这里重试");
                    errBox.setVisibility(View.VISIBLE);
                }
            }
        });

        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onProgressChanged(WebView v, int p) {
                bar.setProgress(p);
                if (p >= 100) bar.setVisibility(View.GONE);
            }

            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb,
                                             FileChooserParams params) {
                filePathCallback = cb;
                try {
                    Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                    i.addCategory(Intent.CATEGORY_OPENABLE);
                    i.setType("*/*");
                    startActivityForResult(Intent.createChooser(i, "选择文件"), REQ_FILE);
                    return true;
                } catch (Exception e) {
                    filePathCallback = null;
                    return false;
                }
            }
        });

        try { initTts(); } catch (Throwable ignored) {}
        try { initXiaoya(); } catch (Throwable ignored) {}
        // V8.1.49：从科研线索简报通知点进来，直接深链到当天简报页（页内每条标题可点开原文）
        String startUrl = WEB_URL;
        try {
            if (getIntent() != null && getIntent().getBooleanExtra("briefJump", false)) {
                startUrl = WEB_URL + "#lab-brief";
            }
        } catch (Throwable ignored) {}
        web.loadUrl(startUrl);
        // V8.2.6：启动后真实检测设备上的模型下载状态——已下载就回报 ready，不再提示「未下载」
        checkModelReadyOnStart();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        // 应用已在后台时点通知：走 onNewIntent，直接让网页跳到简报页
        try {
            if (intent != null && intent.getBooleanExtra("briefJump", false)) {
                js("window.rbGotoBrief&&window.rbGotoBrief()");
            }
        } catch (Throwable ignored) {}
    }

    private int dp(int v) {
        return (int) (getResources().getDisplayMetrics().density * v + 0.5f);
    }

    /* ======================================================================
       语音朗读：系统 TTS（中文），WebView 本身没有 speechSynthesis
       ====================================================================== */
    private void initTts() {
        try {
            tts = new TextToSpeech(this, new TextToSpeech.OnInitListener() {
                public void onInit(int status) {
                    if (status != TextToSpeech.SUCCESS || tts == null) {
                        ttsReady = false;
                        js("window._nativeTtsState&&_nativeTtsState(false)");
                        return;
                    }
                    try {
                        int r = tts.setLanguage(Locale.SIMPLIFIED_CHINESE);
                        ttsZh = (r != TextToSpeech.LANG_MISSING_DATA && r != TextToSpeech.LANG_NOT_SUPPORTED);
                        tts.setSpeechRate(1.25f);
                        if (Build.VERSION.SDK_INT >= 21) {
                            tts.setAudioAttributes(new android.media.AudioAttributes.Builder()
                                    .setUsage(android.media.AudioAttributes.USAGE_MEDIA)
                                    .setContentType(android.media.AudioAttributes.CONTENT_TYPE_SPEECH)
                                    .build());
                        }
                        tts.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                            @Override
                            public void onStart(String id) { }

                            @Override
                            public void onDone(String id) {
                                if (ttsMute) return;
                                js("window._ttsNext&&_ttsNext()");
                            }

                            @Override
                            public void onError(String id) {
                                if (ttsMute) return;
                                js("window._ttsNext&&_ttsNext()");
                            }
                        });
                        ttsReady = true;
                        js("window._nativeTtsState&&_nativeTtsState(" + (ttsZh ? "true" : "false") + ")");
                    } catch (Throwable t) {
                        ttsReady = false;
                    }
                }
            });
        } catch (Throwable t) {
            ttsReady = false;
        }
    }

    /* ======================================================================
       V8.1.30：APK 本地小雅离线女声——后台加载 sherpa-onnx 引擎与随包模型，
       就绪后通知页面（页面据 xiaoyaStatus() 决定是否走本地合成）。
       ====================================================================== */
    private void initXiaoya() {
        try {
            xiaoya = new XiaoyaTts(this);
            xiaoya.setOnDone(new Runnable() {
                public void run() { js("window._ttsNext&&_ttsNext()"); }
            });
            new Thread(new Runnable() {
                public void run() {
                    xiaoya.init();
                    String e = xiaoya.getErr();
                    js("window._xiaoyaState&&_xiaoyaState(" + (xiaoya.isReady() ? "true" : "false")
                            + "," + JSONObject.quote(e == null ? "" : e) + ")");
                }
            }, "xiaoya-init").start();
        } catch (Throwable t) {
            xiaoya = null;
        }
    }

    /* ======================================================================
       注入页面脚本：ML Kit 翻译接管 + 手机端布局增强
       ====================================================================== */
    private void injectShell() {
        try {
            String css = readAsset("shell.css");
            String js = readAsset("shell.js");
            String code = "(function(){try{"
                    + "var st=document.getElementById('rbShellCss');"
                    + "if(!st){st=document.createElement('style');st.id='rbShellCss';document.head.appendChild(st);}"
                    + "var c=" + JSONObject.quote(css) + ";"
                    + "if(st.textContent!==c) st.textContent=c;"
                    + "}catch(e){}"
                    + "try{" + js + "\n}catch(e){console.log('shell.js err '+e);}})();";
            web.evaluateJavascript(code, null);
        } catch (Throwable ignored) {
        }
    }

    private String readAsset(String name) {
        try {
            InputStream is = getAssets().open(name);
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int n;
            while ((n = is.read(buf)) > 0) bo.write(buf, 0, n);
            is.close();
            return new String(bo.toByteArray(), "UTF-8");
        } catch (Exception e) {
            return "";
        }
    }

    private void js(final String code) {
        ui.post(new Runnable() {
            public void run() {
                try {
                    if (web != null) web.evaluateJavascript(code, null);
                } catch (Throwable ignored) {
                }
            }
        });
    }

    /* ======================================================================
       返回键：先关弹层/侧栏，再退出
       ====================================================================== */
    @Override
    public void onBackPressed() {
        try {
            web.evaluateJavascript("window.__rbBack&&__rbBack()", new ValueCallback<String>() {
                @Override
                public void onReceiveValue(String v) {
                    if (!"true".equals(v)) {
                        if (web.canGoBack()) web.goBack();
                        else {
                            moveTaskToBack(true);
                        }
                    }
                }
            });
        } catch (Throwable t) {
            super.onBackPressed();
        }
    }

    @Override
    protected void onDestroy() {
        try {
            if (tts != null) {
                tts.stop();
                tts.shutdown();
                tts = null;
            }
            if (xiaoya != null) { xiaoya.destroy(); xiaoya = null; }
        } catch (Throwable ignored) {
        }
        try {
            if (translator != null) translator.close();
        } catch (Throwable ignored) {
        }
        try {
            if (web != null) {
                web.removeJavascriptInterface("RebangNative");
                web.destroy();
                web = null;
            }
        } catch (Throwable ignored) {
        }
        super.onDestroy();
    }

    private void openExternal(String url) {
        try {
            Intent i = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            startActivity(i);
        } catch (ActivityNotFoundException ignored) {
        } catch (Exception ignored) {
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        if (requestCode == REQ_FILE) {
            if (filePathCallback != null) {
                Uri[] out = null;
                if (resultCode == RESULT_OK && data != null) {
                    if (data.getData() != null) out = new Uri[]{data.getData()};
                    else if (data.getClipData() != null) {
                        ClipData c = data.getClipData();
                        out = new Uri[c.getItemCount()];
                        for (int i = 0; i < c.getItemCount(); i++) out[i] = c.getItemAt(i).getUri();
                    }
                }
                filePathCallback.onReceiveValue(out);
                filePathCallback = null;
            }
            return;
        }
        super.onActivityResult(requestCode, resultCode, data);
    }

    /* ======================================================================
       原生桥
       ====================================================================== */

    /* ---------- V8.1.0 科研简报通知 ---------- */
    private static final String CH_LAB = "lab_brief";

    private void ensureLabChannel() {
        try {
            if (Build.VERSION.SDK_INT >= 26) {
                NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
                if (nm != null && nm.getNotificationChannel(CH_LAB) == null) {
                    NotificationChannel ch = new NotificationChannel(CH_LAB, "科研线索简报",
                            NotificationManager.IMPORTANCE_DEFAULT);
                    ch.setDescription("每日科研简报生成提醒（AI 研究台）");
                    nm.createNotificationChannel(ch);
                }
            }
        } catch (Exception ignored) {}
    }

    @SuppressWarnings("deprecation")
    private void showBriefNotification(String title, String text) {
        try {
            ensureLabChannel();
            if (Build.VERSION.SDK_INT >= 33 &&
                    checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                            != PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 2001);
                return;
            }
            // V8.1.49：点击通知深链到当天科研简报页（#lab-brief），进入后每条标题可点开原文
            Intent it = new Intent(this, MainActivity.class);
            it.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            it.putExtra("briefJump", true);
            PendingIntent pi = PendingIntent.getActivity(this, 8101, it,
                    PendingIntent.FLAG_UPDATE_CURRENT |
                            (Build.VERSION.SDK_INT >= 23 ? PendingIntent.FLAG_IMMUTABLE : 0));
            Notification.Builder b = (Build.VERSION.SDK_INT >= 26)
                    ? new Notification.Builder(this, CH_LAB) : new Notification.Builder(this);
            String t = (title == null || title.length() == 0) ? "科研线索简报" : title;
            String c = (text == null) ? "" : text;
            // BigTextStyle 原生支持展开后上下滑动查看全部标题/分类/重点/期刊
            b.setSmallIcon(android.R.drawable.ic_dialog_info)
                    .setContentTitle(t)
                    .setContentText(c)
                    .setStyle(new Notification.BigTextStyle().bigText(c))
                    .setAutoCancel(true)
                    .setContentIntent(pi);
            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);
            if (nm != null) nm.notify(8101, b.build());
        } catch (Exception ignored) {}
    }

    public class NativeBridge {

        @JavascriptInterface
        public String appVer() {
            return APP_VER;
        }

        /** 网页把设置里的省份写入原生，供天气通知在无法定位时兜底。 */
        @JavascriptInterface
        public void setRegion(final String region) {
            try { getSharedPreferences("rb", MODE_PRIVATE).edit().putString("region", region == null ? "" : region).apply(); }
            catch (Throwable ignored) {}
        }

        /** 外部浏览器打开新闻 / 网盘链接 */
        @JavascriptInterface
        public void openUrl(final String url) {
            if (url == null || url.length() == 0) return;
            ui.post(new Runnable() {
                public void run() { openExternal(url); }
            });
        }

        /** V8.1.0：科研线索简报系统通知（安卓端优先，低打扰）
         *  页面在简报生成后调用；Android 13+ 首次会弹一次通知权限申请。 */
        @JavascriptInterface
        public void notifyBrief(final String title, final String text) {
            ui.post(new Runnable() {
                public void run() { showBriefNotification(title, text); }
            });
        }

        /** 主动申请通知权限（用户打开 AI 研究台时调用一次，不强制） */
        @JavascriptInterface
        public void ensureNotifyPermission() {
            ui.post(new Runnable() {
                public void run() {
                    try {
                        if (Build.VERSION.SDK_INT >= 33 &&
                                checkSelfPermission("android.permission.POST_NOTIFICATIONS")
                                        != PackageManager.PERMISSION_GRANTED) {
                            requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 2001);
                        }
                    } catch (Exception ignored) {}
                }
            });
        }

        /** 系统分享面板 */
        @JavascriptInterface
        public void share(final String title, final String url) {
            ui.post(new Runnable() {
                public void run() {
                    try {
                        Intent i = new Intent(Intent.ACTION_SEND);
                        i.setType("text/plain");
                        i.putExtra(Intent.EXTRA_TEXT, (title == null ? "" : title) + " " + (url == null ? "" : url));
                        startActivity(Intent.createChooser(i, "分享到"));
                    } catch (Exception ignored) {
                    }
                }
            });
        }

        @JavascriptInterface
        public void copyText(final String text) {
            ui.post(new Runnable() {
                public void run() {
                    try {
                        ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
                        if (cm != null) cm.setPrimaryClip(ClipData.newPlainText("rebang", text == null ? "" : text));
                    } catch (Exception ignored) {
                    }
                }
            });
        }

        @JavascriptInterface
        public void toast(final String msg) {
            ui.post(new Runnable() {
                public void run() {
                    try {
                        android.widget.Toast.makeText(MainActivity.this, msg == null ? "" : msg,
                                android.widget.Toast.LENGTH_SHORT).show();
                    } catch (Exception ignored) {
                    }
                }
            });
        }

        /* ---------------- 语音朗读 ---------------- */

        /** 返回 true 表示已交给系统 TTS 朗读；false 时页面自动退回后端在线朗读 */
        @JavascriptInterface
        public boolean speak(String text, String idx, float rate) {
            if (text == null || text.length() == 0) return true;
            if (!ttsReady || !ttsZh || tts == null) return false;
            try {
                ttsMute = false;
                tts.setSpeechRate(rate <= 0 ? 1.25f : rate);
                String uttId = "rb" + (idx == null ? "0" : idx) + "_" + System.currentTimeMillis();
                int r = tts.speak(text, TextToSpeech.QUEUE_FLUSH, null, uttId);
                return r == TextToSpeech.SUCCESS;
            } catch (Throwable t) {
                return false;
            }
        }

        /** V8.1.30：小雅离线女声是否就绪。页面据此优先走本地合成。 */
        @JavascriptInterface
        public boolean xiaoyaReady() {
            return xiaoya != null && xiaoya.isReady();
        }

        /** V8.1.30：用本地小雅合成并朗读。返回 true=已接管；false=页面回退服务器合成。 */
        @JavascriptInterface
        public boolean speakXiaoya(String text, float rate) {
            if (xiaoya == null || !xiaoya.isReady()) return false;
            try {
                ttsMute = true;              // 屏蔽系统 TTS 回调，避免两条链混读
                if (tts != null) tts.stop();
                return xiaoya.speak(text, rate);
            } catch (Throwable t) {
                return false;
            }
        }

        @JavascriptInterface
        public void stopSpeak() {
            try {
                ttsMute = true;
                if (tts != null) tts.stop();
                if (xiaoya != null) xiaoya.stop();
            } catch (Throwable ignored) {
            }
        }

        @JavascriptInterface
        public void pauseSpeak() {
            try {
                ttsMute = true;
                if (tts != null) tts.stop();   // 系统 TTS 无暂停，页面会从当前条重读
                if (xiaoya != null) xiaoya.stop();
            } catch (Throwable ignored) {
            }
        }

        /* ---------------- ML Kit 英→中（端侧离线） ---------------- */

        @JavascriptInterface
        public String mlStatus() {
            JSONObject o = new JSONObject();
            try {
                o.put("ready", modelReady);
                o.put("available", true);
                o.put("engine", "Google ML Kit 英→中");
            } catch (Exception ignored) {
            }
            return o.toString();
        }

        /** 预下载语言包（约 35MB），只需一次，之后完全离线。
         *  V8.1.22：JS 桥接跑在 WebView 的 JavaBridge 线程（无 Looper），直接在这里调 ML Kit
         *  会因 native 层 Handler 缺失导致整个 APP 闪退（catch 不住）。改投递到 UI 主线程执行。
         *  V8.2.6：部分国产 ROM 无 Google Play 服务，Translation.getClient()/downloadModelIfNeeded()
         *  会在 native 层直接崩溃（Java catch 不住）→ 先用反射检查 GoogleApiAvailability，
         *  不可用就回调 unavailable 并立即返回，绝不触碰 ML Kit native，彻底消除闪退。 */
        @JavascriptInterface
        public void mlPrewarm() {
            ui.post(new Runnable() {
                public void run() {
                    try {
                        if (!googlePlayAvailable()) {
                            jsStatus("unavailable", "本机无 Google Play 服务，无法下载端侧模型");
                            return;
                        }
                        ensureTranslator();
                        if (modelReady) { jsStatus("ready", ""); return; }
                        jsStatus("downloading", "");
                        translator.downloadModelIfNeeded()
                                .addOnSuccessListener(new OnSuccessListener<Void>() {
                                    public void onSuccess(Void v) {
                                        modelReady = true;
                                        jsStatus("ready", "");
                                    }
                                })
                                .addOnFailureListener(new OnFailureListener() {
                                    public void onFailure(Exception e) {
                                        jsStatus("error", shortErr(e));
                                    }
                                });
                    } catch (Throwable t) {
                        jsStatus("error", "语言包启动失败：" + shortErr(t));
                    }
                }
            });
        }

        /** V8.2.6：反射检测 Google Play 服务是否可用（返回 SUCCESS=0）。
         *  不直接 import 类，避免个别精简 ROM 缺类导致 NoClassDefFoundError。 */
        private boolean googlePlayAvailable() {
            try {
                Class<?> c = Class.forName("com.google.android.gms.common.GoogleApiAvailability");
                Object inst = c.getMethod("getInstance").invoke(null);
                Object r = c.getMethod("isGooglePlayServicesAvailable", android.content.Context.class).invoke(inst, MainActivity.this);
                return r instanceof Integer && ((Integer) r) == 0;
            } catch (Throwable t) {
                return false;
            }
        }

        /** 保存/清除下载代理：hp 形如 127.0.0.1:7890，空字符串=直连 */
        @JavascriptInterface
        public void setProxy(String hp) {
            String v = hp == null ? "" : hp.trim();
            try {
                getSharedPreferences("rb", MODE_PRIVATE).edit().putString("proxy", v).apply();
            } catch (Throwable ignored) {
            }
            applyProxy(v);
        }

        @JavascriptInterface
        public String getProxy() {
            return proxyPref();
        }

        /** 网络自检：Google 模型服务是否可达（区分「被墙」和「SDK 坏了」），结果回调页面 */
        @JavascriptInterface
        public void mlProbe(final String reqId) {
            new Thread(new Runnable() {
                public void run() {
                    JSONArray arr = new JSONArray();
                    String[] urls = new String[]{
                            "https://www.google.com/generate_204",
                            "https://firebaseml.googleapis.com/",
                            "https://www.baidu.com"
                    };
                    String[] names = new String[]{"Google", "ML Kit 模型服务", "国内站点(基准)"};
                    for (int i = 0; i < urls.length; i++) {
                        JSONObject o = new JSONObject();
                        long t0 = System.currentTimeMillis();
                        try {
                            o.put("name", names[i]);
                            java.net.HttpURLConnection c =
                                    (java.net.HttpURLConnection) new java.net.URL(urls[i]).openConnection();
                            c.setConnectTimeout(6000);
                            c.setReadTimeout(6000);
                            c.setInstanceFollowRedirects(false);
                            c.setRequestProperty("User-Agent", "Rebang/1.0");
                            int code = c.getResponseCode();
                            o.put("ok", code > 0);
                            o.put("code", code);
                        } catch (Throwable e) {
                            try {
                                o.put("name", names[i]);
                                o.put("ok", false);
                                o.put("err", shortErr(e));
                            } catch (Exception ignored) {
                            }
                        }
                        try {
                            o.put("ms", System.currentTimeMillis() - t0);
                        } catch (Exception ignored) {
                        }
                        arr.put(o);
                    }
                    try {
                        JSONObject res = new JSONObject();
                        res.put("items", arr);
                        res.put("proxy", proxyPref());
                        js("window.__mlProbe&&__mlProbe(" + JSONObject.quote(reqId) + ","
                                + JSONObject.quote(res.toString()) + ")");
                    } catch (Exception ignored) {
                    }
                }
            }).start();
        }

        /** 批量翻译英文标题：结果按入参顺序回传 window.__mlTrans(reqId, JSON数组) */
        @JavascriptInterface
        public void mlTranslate(final String reqId, final String titlesJson) {
            String key;
            try {
                JSONArray tmp = new JSONArray(titlesJson == null ? "[]" : titlesJson);
                key = tmp.toString();
            } catch (Exception e) {
                ui.post(new Runnable() { public void run() { cbTrans(reqId, new JSONArray()); } });
                return;
            }
            synchronized (mlQueue) {
                mlQueue.add(new String[]{reqId, key});
            }
            // V8.1.23：pump 里会调 ML Kit native（getClient/download/translate），
            // JavaBridge 线程无 Looper 会 native 崩溃（catch 不住）→ 必须投递主线程。
            ui.post(new Runnable() { public void run() { pump(); } });
        }

        /** 删除已下载的语言包（ML Kit native 调用，投递主线程） */
        @JavascriptInterface
        public void mlDelete() {
            ui.post(new Runnable() { public void run() {
                try {
                    if (translator != null) {
                        translator.close();
                        translator = null;
                    }
                    modelReady = false;
                    TranslateRemoteModel model = new TranslateRemoteModel.Builder(TranslateLanguage.CHINESE).build();
                    RemoteModelManager.getInstance().deleteDownloadedModel(model)
                            .addOnSuccessListener(new OnSuccessListener<Void>() {
                                public void onSuccess(Void v) {
                                    jsStatus("idle", "");
                                }
                            })
                            .addOnFailureListener(new OnFailureListener() {
                                public void onFailure(Exception e) {
                                    jsStatus("idle", String.valueOf(e.getMessage()));
                                }
                            });
                } catch (Throwable t) {
                    jsStatus("idle", String.valueOf(t.getMessage()));
                }
            }});
        }

        /** 保存图片（打赏二维码等 base64 PNG）到相册 */
        @JavascriptInterface
        public void saveImage(String base64, String name) {
            try {
                String b = base64 == null ? "" : base64;
                int p = b.indexOf(',');
                if (p > 0) b = b.substring(p + 1);
                byte[] data = Base64.decode(b, Base64.DEFAULT);
                Bitmap bmp = BitmapFactory.decodeByteArray(data, 0, data.length);
                if (bmp == null) return;
                String title = (name == null || name.length() == 0) ? "rebang" : name;
                ContentValues cv = new ContentValues();
                cv.put(MediaStore.Images.Media.DISPLAY_NAME, title.endsWith(".png") ? title : title + ".png");
                cv.put(MediaStore.Images.Media.MIME_TYPE, "image/png");
                if (Build.VERSION.SDK_INT >= 29) {
                    cv.put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/热榜助手");
                    Uri uri = getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, cv);
                    if (uri != null) {
                        OutputStream os = getContentResolver().openOutputStream(uri);
                        bmp.compress(Bitmap.CompressFormat.PNG, 100, os);
                        if (os != null) os.close();
                        uiToast("已保存到相册");
                    }
                } else {
                    MediaStore.Images.Media.insertImage(getContentResolver(), bmp, title, "热榜助手");
                    uiToast("已保存到相册");
                }
            } catch (Throwable t) {
                uiToast("保存失败：" + t.getMessage());
            }
        }

        /** 原生 HTTP（保留给特殊场景，正常页面请求走同源 fetch） */
        @JavascriptInterface
        public String http(String method, String url, String body, String token, String prefer) {
            HttpURLConnection c = null;
            try {
                c = (HttpURLConnection) new URL(url).openConnection();
                c.setRequestMethod(method == null ? "GET" : method.toUpperCase());
                c.setConnectTimeout(15000);
                c.setReadTimeout(25000);
                c.setRequestProperty("Content-Type", "application/json");
                c.setRequestProperty("Accept", "application/json");
                if (token != null && token.length() > 0) c.setRequestProperty("Authorization", "Bearer " + token);
                if (prefer != null && prefer.length() > 0) c.setRequestProperty("Prefer", prefer);
                if (body != null && body.length() > 0 && !"GET".equalsIgnoreCase(method)) {
                    c.setDoOutput(true);
                    OutputStream os = c.getOutputStream();
                    os.write(body.getBytes("UTF-8"));
                    os.flush();
                    os.close();
                }
                int code = c.getResponseCode();
                InputStream is = code >= 400 ? c.getErrorStream() : c.getInputStream();
                String txt = readAll(is);
                JSONObject out = new JSONObject();
                out.put("status", code);
                out.put("body", txt == null ? "" : txt);
                return out.toString();
            } catch (Exception e) {
                try {
                    JSONObject out = new JSONObject();
                    out.put("status", 0);
                    out.put("body", String.valueOf(e.getMessage()));
                    return out.toString();
                } catch (Exception ignored) {
                    return "{\"status\":0,\"body\":\"network error\"}";
                }
            } finally {
                if (c != null) c.disconnect();
            }
        }
    }

    private void uiToast(final String msg) {
        ui.post(new Runnable() {
            public void run() {
                try {
                    android.widget.Toast.makeText(MainActivity.this, msg, android.widget.Toast.LENGTH_SHORT).show();
                } catch (Exception ignored) {
                }
            }
        });
    }

    /* ---------------- ML Kit 内部：串行队列 ---------------- */
    private void ensureTranslator() {
        if (translator != null) return;
        TranslatorOptions options = new TranslatorOptions.Builder()
                .setSourceLanguage(TranslateLanguage.ENGLISH)
                .setTargetLanguage(TranslateLanguage.CHINESE)
                .build();
        translator = Translation.getClient(options);
    }

    private void pump() {
        String[] task;
        synchronized (mlQueue) {
            if (mlBusy) return;
            task = mlQueue.poll();
            if (task == null) return;
            mlBusy = true;
        }
        final String reqId = task[0];
        JSONArray in;
        try {
            in = new JSONArray(task[1]);
        } catch (Exception e) {
            in = new JSONArray();
        }
        translateTask(reqId, in);
    }

    private void translateTask(final String reqId, final JSONArray in) {
        // V8.1.23：双保险——任何入口进来若不在主线程，先切主线程再跑，
        // 杜绝 ML Kit native 在无 Looper 的 JavaBridge 线程崩溃。
        if (Looper.myLooper() != Looper.getMainLooper()) {
            ui.post(new Runnable() { public void run() { translateTask(reqId, in); } });
            return;
        }
        if (in.length() == 0) {
            cbTrans(reqId, new JSONArray());
            doneTask();
            return;
        }
        try {
            ensureTranslator();
        } catch (Throwable t) {
            fallbackTranslate(reqId, in);
            return;
        }
        if (!modelReady) jsStatus("downloading", "");
        translator.downloadModelIfNeeded()
                .addOnSuccessListener(new OnSuccessListener<Void>() {
                    public void onSuccess(Void v) {
                        if (!modelReady) {
                            modelReady = true;
                            jsStatus("ready", "");
                        }
                        translateSeq(reqId, in, new JSONArray(), 0);
                    }
                })
                .addOnFailureListener(new OnFailureListener() {
                    public void onFailure(Exception e) {
                        jsStatus("error", shortErr(e));
                        fallbackTranslate(reqId, in);
                    }
                });
    }

    private void doneTask() {
        synchronized (mlQueue) {
            mlBusy = false;
        }
        pump();
    }

    /** 语言包下载失败 / 无 ML Kit 环境 → 返回空数组，页面自动走服务端在线翻译 */
    private void fallbackTranslate(final String reqId, final JSONArray in) {
        JSONArray out = new JSONArray();
        for (int i = 0; i < in.length(); i++) {
            try {
                out.put("");
            } catch (Exception ignored) {
            }
        }
        cbTrans(reqId, out);
        doneTask();
    }

    private void translateSeq(final String reqId, final JSONArray in, final JSONArray out, final int i) {
        if (Looper.myLooper() != Looper.getMainLooper()) {
            ui.post(new Runnable() { public void run() { translateSeq(reqId, in, out, i); } });
            return;
        }
        if (translator == null) { fallbackTranslate(reqId, in); return; }
        if (i >= in.length()) {
            cbTrans(reqId, out);
            doneTask();
            return;
        }
        final String text = in.optString(i, "");
        if (text == null || text.length() == 0) {
            try {
                out.put("");
            } catch (Exception ignored) {
            }
            translateSeq(reqId, in, out, i + 1);
            return;
        }
        translator.translate(text)
                .addOnSuccessListener(new OnSuccessListener<String>() {
                    public void onSuccess(String zh) {
                        try {
                            out.put(zh == null ? "" : zh);
                        } catch (Exception ignored) {
                        }
                        translateSeq(reqId, in, out, i + 1);
                    }
                })
                .addOnFailureListener(new OnFailureListener() {
                    public void onFailure(Exception e) {
                        try {
                            out.put("");
                        } catch (Exception ignored) {
                        }
                        translateSeq(reqId, in, out, i + 1);
                    }
                });
    }

    private void cbTrans(final String reqId, final JSONArray arr) {
        js("window.__mlTrans&&__mlTrans(" + JSONObject.quote(reqId) + "," + JSONObject.quote(arr.toString()) + ")");
    }

    private void jsStatus(final String st, final String msg) {
        js("window.__mlStatus&&__mlStatus(" + JSONObject.quote(st) + "," + JSONObject.quote(msg == null ? "" : msg) + ")");
    }

    /** V8.2.6：启动时真实检测设备上是否已下载端侧模型（RemoteModelManager 查询，非下载、不碰 native 危险路径）。
     *  解决「其实早就下载过、但 modelReady 只是内存变量，App 重启后归 false → 一直提示未下载」的问题。 */
    private void checkModelReadyOnStart() {
        ui.post(new Runnable() {
            public void run() {
                try {
                    if (!googlePlayAvailableNative()) return;
                    TranslateRemoteModel model = new TranslateRemoteModel.Builder(TranslateLanguage.CHINESE).build();
                    RemoteModelManager.getInstance().isModelDownloaded(model)
                            .addOnSuccessListener(new OnSuccessListener<Boolean>() {
                                public void onSuccess(Boolean downloaded) {
                                    if (Boolean.TRUE.equals(downloaded)) {
                                        modelReady = true;
                                        jsStatus("ready", "");
                                    }
                                }
                            })
                            .addOnFailureListener(new OnFailureListener() {
                                public void onFailure(Exception e) {
                                    /* 查询失败就保持 idle，不影响在线翻译 */
                                }
                            });
                } catch (Throwable ignored) {
                }
            }
        });
    }

    /** 与 NativeBridge.googlePlayAvailable() 同逻辑，供 MainActivity 自身调用 */
    private boolean googlePlayAvailableNative() {
        try {
            Class<?> c = Class.forName("com.google.android.gms.common.GoogleApiAvailability");
            Object inst = c.getMethod("getInstance").invoke(null);
            Object r = c.getMethod("isGooglePlayServicesAvailable", android.content.Context.class).invoke(inst, this);
            return r instanceof Integer && ((Integer) r) == 0;
        } catch (Throwable t) {
            return false;
        }
    }

    private String readAll(InputStream is) {
        if (is == null) return "";
        try {
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            int n;
            while ((n = is.read(buf)) > 0) bo.write(buf, 0, n);
            is.close();
            return new String(bo.toByteArray(), "UTF-8");
        } catch (Exception e) {
            return "";
        }
    }
}
