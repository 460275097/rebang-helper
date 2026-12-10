# -*- coding: utf-8 -*-
"""抓取 APK 本地小雅离线女声依赖（sherpa-onnx），仅首次构建需要联网。

产物（apk/_deps/tts/）：
    jars/sherpa-onnx-jvm.jar        已编译 Java API（JNI 符号与 Android so 一致）
    jni/<abi>/libonnxruntime.so     ONNX Runtime
    jni/<abi>/libsherpa-onnx-jni.so JNI 桥
    assets/*                        小雅 VITS 模型（从项目 tts_piper/model 复制）

用法：python fetch_sherpa_tts.py
"""
import os
import shutil
import sys
import tarfile
import zipfile
from urllib.request import urlopen, Request

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
OUT = os.path.join(BASE, "_deps", "tts")
VER = "2.0.4"
ABIS = ["arm64-v8a", "armeabi-v7a", "x86_64"]
MIRRORS = [
    "https://gh-proxy.com/https://github.com",
    "https://github.com",
]


def fetch(url, path, timeout=600):
    req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urlopen(req, timeout=timeout) as r, open(path, "wb") as f:
        shutil.copyfileobj(r, f)


def try_fetch(name, dst):
    last = None
    for m in MIRRORS:
        url = "%s/k2-fsa/sherpa-onnx/releases/download/v%s/%s" % (m, VER, name)
        try:
            print("  下载", url)
            fetch(url, dst)
            return True
        except Exception as e:
            last = e
            if os.path.exists(dst):
                os.remove(dst)
    print("  下载失败：", last)
    return False


def main():
    for d in ("jars", "jni", "assets"):
        os.makedirs(os.path.join(OUT, d), exist_ok=True)

    # 1) Java API jar
    jar = os.path.join(OUT, "jars", "sherpa-onnx-jvm.jar")
    if not os.path.exists(jar):
        if not try_fetch("sherpa-onnx-jvm-%s.jar" % VER, jar):
            raise SystemExit("无法获取 sherpa-onnx-jvm.jar")
        print("  + jar")

    # 2) JNI 原生库（整个 android 包 ~51MB）
    need = []
    for abi in ABIS:
        for so in ("libonnxruntime.so", "libsherpa-onnx-jni.so"):
            p = os.path.join(OUT, "jni", abi, so)
            if not os.path.exists(p):
                need.append((abi, so))
    if need:
        tmp = os.path.join(OUT, "_android.tar.bz2")
        if not os.path.exists(tmp):
            if not try_fetch("sherpa-onnx-v%s-android.tar.bz2" % VER, tmp):
                raise SystemExit("无法获取 sherpa-onnx android 原生库")
        with tarfile.open(tmp, "r:bz2") as tf:
            for abi, so in need:
                member = "jniLibs/%s/%s" % (abi, so)
                try:
                    data = tf.extractfile(member).read()
                except Exception:
                    print("  ! 包内缺", member)
                    continue
                dst = os.path.join(OUT, "jni", abi, so)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                open(dst, "wb").write(data)
                print("  +", member)
        os.remove(tmp)

    # 3) 小雅模型（从项目自带的 tts_piper/model 复制）
    src = os.path.join(ROOT, "tts_piper", "model")
    if os.path.isdir(src):
        for fn in ("zh_CN-xiao_ya-medium.onnx", "lexicon.txt", "tokens.txt",
                   "date.fst", "number.fst", "phone.fst"):
            s = os.path.join(src, fn)
            if os.path.exists(s):
                shutil.copy2(s, os.path.join(OUT, "assets", fn))
        print("  + 小雅模型")
    else:
        print("  ! 未找到 tts_piper/model，跳过模型复制")

    print("完成：", OUT)


if __name__ == "__main__":
    main()
