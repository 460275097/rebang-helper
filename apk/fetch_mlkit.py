# -*- coding: utf-8 -*-
"""抓取 ML Kit 翻译所需的 AAR/JAR 依赖（离线打包用，仅执行一次）

用法：python fetch_mlkit.py
产物：apk/_deps/
    jars/*.jar          所有依赖的 classes.jar（javac / d8 用）
    jni/<abi>/*.so      各 AAR 里的原生库（打进 APK lib/）
    manifests/*.xml     各 AAR 的 AndroidManifest（用于合并 provider/service）
    res/<pkg>/...       各 AAR 的资源目录（暂不参与 aapt2，保持简单）
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from urllib.request import urlopen

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "_deps")
ROOTS = [
    ("com.google.mlkit", "translate", "17.0.3"),
]
# 个别 POM 版本号用变量或缺失，这里兜底固定（Google Maven 常见写法）
PIN = {
    ("androidx.annotation", "annotation"): "1.3.0",
    ("androidx.annotation", "annotation-experimental"): "1.3.0",
    ("androidx.collection", "collection"): "1.1.0",
    ("androidx.lifecycle", "lifecycle-common"): "2.5.1",
    ("androidx.lifecycle", "lifecycle-runtime"): "2.5.1",
    ("androidx.lifecycle", "lifecycle-viewmodel"): "2.5.1",
    ("androidx.lifecycle", "lifecycle-livedata"): "2.5.1",
    ("androidx.lifecycle", "lifecycle-livedata-core"): "2.5.1",
    ("androidx.versionedparcelable", "versionedparcelable"): "1.1.1",
    ("androidx.core", "core"): "1.9.0",
    ("androidx.fragment", "fragment"): "1.5.7",
    ("androidx.activity", "activity"): "1.6.0",
    ("androidx.savedstate", "savedstate"): "1.2.0",
    ("androidx.loader", "loader"): "1.1.0",
    ("androidx.viewpager", "viewpager"): "1.0.0",
    ("androidx.customview", "customview"): "1.0.0",
    ("androidx.core", "core-ktx"): "1.9.0",
}
REPOS = [
    "https://dl.google.com/dl/android/maven2",
    "https://repo1.maven.org/maven2",
]
UA = {"User-Agent": "Mozilla/5.0"}


def get(url):
    with urlopen(url, timeout=60) as r:
        return r.read()


def find_artifact(group, art, ver):
    g = group.replace(".", "/")
    for repo in REPOS:
        base = "%s/%s/%s/%s" % (repo, g, art, ver)
        for ext in ("aar", "jar"):
            try:
                data = get("%s/%s-%s.%s" % (base, art, ver, ext))
                if data[:2] == b"PK":
                    return ext, data
            except Exception:
                pass
    return None, None


def parse_pom(group, art, ver):
    g = group.replace(".", "/")
    for repo in REPOS:
        try:
            xml = get("%s/%s/%s/%s/%s-%s.pom" % (repo, g, art, ver, art, ver)).decode("utf-8", "ignore")
            break
        except Exception:
            xml = None
    if not xml:
        return []
    deps = []
    # 只取 dependencies 段，避免匹配到 plugin/dependencyManagement 之外的噪音
    m = re.search(r"<dependencies>(.*?)</dependencies>", xml, re.S)
    if not m:
        return []
    for dm in re.finditer(r"<dependency>(.*?)</dependency>", m.group(1), re.S):
        blk = dm.group(1)

        def tag(t):
            mm = re.search(r"<%s>([^<]+)</%s>" % (t, t), blk)
            return mm.group(1).strip() if mm else ""
        scope = tag("scope") or "compile"
        typ = tag("type") or "jar"
        if scope in ("test", "provided", "system"):
            continue
        gg, aa, vv = tag("groupId"), tag("artifactId"), tag("version")
        if not gg or not aa:
            continue
        if not vv:
            vv = PIN.get((gg, aa), "")
        if not vv:
            continue
        deps.append((gg, aa, vv, typ))
    return deps


def main():
    for d in ("jars", "jni", "manifests", "res", "aar"):
        os.makedirs(os.path.join(OUT, d), exist_ok=True)
    queue = list(ROOTS)
    seen = set()
    count = 0
    while queue:
        group, art, ver = queue.pop(0)
        key = (group, art)
        if key in seen:
            continue
        seen.add(key)
        ext, data = find_artifact(group, art, ver)
        if not data:
            print("  ! 缺失 %s:%s:%s" % (group, art, ver))
            continue
        name = "%s-%s" % (art, ver)
        count += 1
        if ext == "jar":
            with open(os.path.join(OUT, "jars", name + ".jar"), "wb") as f:
                f.write(data)
            print("  + jar  %s" % name)
        else:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = z.namelist()
                if "classes.jar" in names:
                    with open(os.path.join(OUT, "jars", name + ".jar"), "wb") as f:
                        f.write(z.read("classes.jar"))
                for n in names:
                    if n.startswith("jni/") and n.endswith(".so"):
                        abi = n.split("/")[1]
                        dst = os.path.join(OUT, "jni", abi)
                        os.makedirs(dst, exist_ok=True)
                        with open(os.path.join(dst, os.path.basename(n)), "wb") as f:
                            f.write(z.read(n))
                    elif n == "AndroidManifest.xml":
                        pkg = "%s-%s.xml" % (art, ver)
                        with open(os.path.join(OUT, "manifests", pkg), "wb") as f:
                            f.write(z.read(n))
                with open(os.path.join(OUT, "aar", name + ".aar"), "wb") as f:
                    f.write(data)
            print("  + aar  %s" % name)
        for dep in parse_pom(group, art, ver):
            if (dep[0], dep[1]) not in seen:
                queue.append((dep[0], dep[1], dep[2]))
    print("完成：%d 个构件 → %s" % (count, OUT))


if __name__ == "__main__":
    main()
