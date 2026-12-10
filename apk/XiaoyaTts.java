package com.qidu.rebang;

import android.content.Context;
import android.media.AudioFormat;
import android.media.AudioManager;
import android.media.AudioTrack;

import com.k2fsa.sherpa.onnx.GeneratedAudio;
import com.k2fsa.sherpa.onnx.OfflineTts;
import com.k2fsa.sherpa.onnx.OfflineTtsConfig;
import com.k2fsa.sherpa.onnx.OfflineTtsModelConfig;
import com.k2fsa.sherpa.onnx.OfflineTtsVitsModelConfig;

import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;

/**
 * 热榜助手 · APK 本地小雅离线女声（sherpa-onnx VITS，纯端侧合成，不联网）。
 *
 * 模型随包放在 assets/xiaoya/，首次启动拷到内部 files 目录（native 库读文件路径，
 * 无法直接读 assets）。Java API 来自 sherpa-onnx-jvm.jar，JNI 原生库为
 * libsherpa-onnx-jni.so + libonnxruntime.so（随 APK 按 ABI 打进 lib/）。
 *
 * 合成结果 samples 是归一化 float [-1,1]，转成 16bit PCM 用 AudioTrack 播放。
 */
public class XiaoyaTts {
    private static final String TAG = "XiaoyaTts";
    private static final String ASSET_DIR = "xiaoya";

    private final Context ctx;
    private OfflineTts tts;
    private volatile boolean ready = false;
    private volatile String err = "";
    private AudioTrack track;
    private volatile boolean muted = false;

    public XiaoyaTts(Context ctx) {
        this.ctx = ctx;
    }

    public boolean isReady() { return ready; }
    public String getErr() { return err; }

    /** 后台初始化：拷贝模型 + 建引擎。不要在主线程调用（onnxruntime 加载较重）。 */
    public void init() {
        try {
            String dir = ensureModels();
            if (dir == null) { err = "模型解压失败"; return; }

            OfflineTtsVitsModelConfig vits = new OfflineTtsVitsModelConfig.Builder()
                    .setModel(new File(dir, "zh_CN-xiao_ya-medium.onnx").getAbsolutePath())
                    .setLexicon(new File(dir, "lexicon.txt").getAbsolutePath())
                    .setTokens(new File(dir, "tokens.txt").getAbsolutePath())
                    .setDataDir("")
                    .setDictDir("")
                    .build();
            OfflineTtsModelConfig model = new OfflineTtsModelConfig.Builder()
                    .setVits(vits)
                    .setNumThreads(2)
                    .setDebug(false)
                    .setProvider("cpu")
                    .build();
            String ruleFsts = new File(dir, "date.fst").getAbsolutePath() + ","
                    + new File(dir, "number.fst").getAbsolutePath() + ","
                    + new File(dir, "phone.fst").getAbsolutePath();
            OfflineTtsConfig config = new OfflineTtsConfig.Builder()
                    .setModel(model)
                    .setRuleFsts(ruleFsts)
                    .setMaxNumSentences(1)
                    .build();
            tts = new OfflineTts(config);
            ready = true;
            err = "";
        } catch (Throwable t) {
            ready = false;
            err = t.getClass().getSimpleName() + (t.getMessage() == null ? "" : ": " + t.getMessage());
        }
    }

    /** 把 assets/xiaoya/* 拷到 filesDir/xiaoya/，已存在且大小一致则跳过。返回目录路径。 */
    private String ensureModels() {
        try {
            File dir = new File(ctx.getFilesDir(), ASSET_DIR);
            if (!dir.isDirectory() && !dir.mkdirs()) return null;
            String[] files = ctx.getAssets().list(ASSET_DIR);
            if (files == null || files.length == 0) return null;
            for (String name : files) {
                File out = new File(dir, name);
                InputStream in = ctx.getAssets().open(ASSET_DIR + "/" + name);
                int avail = in.available();
                if (out.exists() && out.length() == avail) { in.close(); continue; }
                OutputStream os = new FileOutputStream(out);
                byte[] buf = new byte[65536];
                int n;
                while ((n = in.read(buf)) > 0) os.write(buf, 0, n);
                os.close();
                in.close();
            }
            return dir.getAbsolutePath();
        } catch (Throwable t) {
            return null;
        }
    }

    /** 合成并播放。返回 true 表示已交给本地小雅；false 时页面应回退服务器合成。 */
    public synchronized boolean speak(String text, float rate) {
        if (!ready || tts == null || text == null || text.length() == 0) return false;
        stop();
        muted = false;
        try {
            float speed = rate <= 0 ? 1.0f : rate;
            GeneratedAudio audio = tts.generate(text, 0, speed);
            if (audio == null) return false;
            float[] samples = audio.getSamples();
            if (samples == null || samples.length == 0) return false;
            int sr = audio.getSampleRate() > 0 ? audio.getSampleRate() : 22050;
            int min = AudioTrack.getMinBufferSize(sr, AudioFormat.CHANNEL_OUT_MONO,
                    AudioFormat.ENCODING_PCM_16BIT);
            int size = Math.max(min, samples.length * 2);
            AudioTrack at = new AudioTrack(AudioManager.STREAM_MUSIC, sr,
                    AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT,
                    size, AudioTrack.MODE_STATIC);
            short[] pcm = new short[samples.length];
            for (int i = 0; i < samples.length; i++) {
                float v = samples[i];
                if (v > 1f) v = 1f; else if (v < -1f) v = -1f;
                pcm[i] = (short) (v * 32767);
            }
            at.write(pcm, 0, pcm.length);
            at.setNotificationMarkerPosition(pcm.length);
            at.setPlaybackPositionUpdateListener(new AudioTrack.OnPlaybackPositionUpdateListener() {
                public void onMarkerReached(AudioTrack t) {
                    if (!muted) notifyDone();
                }
                public void onPeriodicNotification(AudioTrack t) { }
            });
            at.play();
            track = at;
            return true;
        } catch (Throwable t) {
            err = t.getClass().getSimpleName();
            ready = false;
            return false;
        }
    }

    /** 由外部注入：读完后回调 window._ttsNext() */
    private Runnable onDone;
    public void setOnDone(Runnable cb) { this.onDone = cb; }
    private void notifyDone() {
        Runnable cb = onDone;
        if (cb != null) cb.run();
    }

    public void stop() {
        muted = true;
        try {
            if (track != null) {
                try { track.setPlaybackPositionUpdateListener(null); } catch (Throwable ignored) {}
                try { track.stop(); } catch (Throwable ignored) {}
                try { track.release(); } catch (Throwable ignored) {}
                track = null;
            }
        } catch (Throwable ignored) {}
    }

    public void destroy() {
        stop();
        try { if (tts != null) { tts.release(); tts = null; } } catch (Throwable ignored) {}
        ready = false;
    }
}
