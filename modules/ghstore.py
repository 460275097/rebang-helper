# -*- coding: utf-8 -*-
"""V8.3.9：GitHub 商店（git.hiwiki.org）独立一级分类数据源。

规格依据：E:/GitHub开源商店/热榜助手-GitHub商店功能移植分析.md 第九节（精简版定稿）
- 分类层级：github商店 → 轴A·细分榜单（7 大组 / 100 个 rank/{slug}）、
  轴B·系统/用途（系统 8 + 用途 8，全量列表无 24 条上限）
- 每条仅 4 个公开字段：title（repo 名）/ url（GitHub 原仓库）/ desc（中文简介）/ stars（星标）
- 不取任何图片、语言、版本、SHA256、README 等元数据；按 stars 降序
- 站点是 Nuxt 3 纯静态预渲染，直接读 {页面}/_payload.json（devalue 扁平数组），
  不加载任何广告脚本；纯标准库实现。
"""
import json
import re
import urllib.request

BASE = "https://git.hiwiki.org"
CAT = "github商店"
AXIS_A = "细分"
AXIS_B = "系统/用途"
WEEKLY_DAYS = 7
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
TIMEOUT = 25

# 轴A 的 7 大组（与轴B「用途」同名但属不同导航路径）
GROUPS = [
    ("ai", "AI"), ("media", "媒体"), ("network", "网络"), ("tools", "工具"),
    ("development", "开发"), ("productivity", "效率"), ("game", "游戏"),
]
GROUP_ZH = dict(GROUPS)

# 轴B·系统（8）与用途（8）
PLATFORMS = [
    ("windows", "Windows"), ("mac", "macOS"), ("linux", "Linux"),
    ("android", "Android"), ("ios", "iOS"), ("harmony", "鸿蒙"),
    ("extension", "浏览器扩展"), ("other", "其他"),
]
USES = [
    ("ai", "AI"), ("media", "媒体"), ("network", "网络"), ("tools", "工具"),
    ("productivity", "效率"), ("development", "开发"), ("game", "游戏"), ("other", "其他"),
]

# 100 个细分榜单（2026-12-28 线上 /zh-CN/rank/_payload.json 实测，按星标降序、每榜 ≤24 条）
BOARDS = [
    ("note", "笔记工具", "productivity"),
    ("proxy-client", "代理/VPN客户端", "network"),
    ("code-editor", "代码编辑器", "development"),
    ("danmaku", "弹幕/直播工具", "tools"),
    ("ebook-reader", "电子书阅读器", "tools"),
    ("backend-tool", "后端开发工具", "development"),
    ("screenshot", "截图工具", "tools"),
    ("dev-lib", "开发库/框架", "development"),
    ("browser", "浏览器", "tools"),
    ("browser-extension", "浏览器扩展", "tools"),
    ("comic-reader", "漫画阅读器", "tools"),
    ("cli-tool", "命令行工具", "tools"),
    ("screen-recorder", "屏幕录制工具", "tools"),
    ("video-player", "视频播放器", "media"),
    ("video-download", "视频下载工具", "tools"),
    ("db-admin", "数据库管理工具", "tools"),
    ("phone-link", "投屏/手机连接工具", "tools"),
    ("file-transfer", "文件传输工具", "tools"),
    ("file-manager", "文件管理器", "tools"),
    ("system-monitor", "系统监控工具", "tools"),
    ("system-tweak", "系统增强工具", "tools"),
    ("download-manager", "下载管理器", "tools"),
    ("novel-reader", "小说阅读器", "tools"),
    ("music-player", "音乐播放器", "media"),
    ("film-drama", "影视/追剧应用", "media"),
    ("game", "游戏", "game"),
    ("game-assist", "游戏辅助工具", "game"),
    ("emulator", "游戏模拟器", "game"),
    ("game-launcher", "游戏启动器", "game"),
    ("voice-stt", "语音转文字工具", "tools"),
    ("remote-tool", "远程桌面/控制工具", "tools"),
    ("terminal-emulator", "终端模拟器", "tools"),
    ("ai-agent", "AI Agent框架", "ai"),
    ("ai-coding", "AI编程助手", "ai"),
    ("ai-chat", "AI聊天客户端/助手", "ai"),
    ("bili-client", "B站客户端", "media"),
    ("iptv", "IPTV/电视直播", "media"),
    ("minecraft-tool", "Minecraft启动器/工具", "game"),
    ("media-server", "媒体库/流媒体服务器", "media"),
    ("ml-llm", "LLM推理/微调工具", "ai"),
    ("task-mgmt", "任务/待办管理", "productivity"),
    ("wallpaper", "壁纸工具", "tools"),
    ("system-cleaner", "系统清理工具", "tools"),
    ("input-method", "输入法", "tools"),
    ("msg-client", "即时通讯软件", "network"),
    ("network-monitor", "网络监控/抓包工具", "network"),
    ("image-editor", "图像处理工具", "tools"),
    ("browser-translate", "网页翻译工具", "tools"),
    ("launcher", "效率启动器", "tools"),
    ("automation", "自动化工具", "tools"),
    ("code-quality", "代码质量工具", "development"),
    ("video-transcode", "视频转码工具", "tools"),
    ("cloud-sync", "云存储同步工具", "tools"),
    ("ai-memory", "AI第二大脑/知识库", "ai"),
    ("pdf-tool", "PDF工具", "tools"),
    ("network-tunnel", "网络隧道工具", "network"),
    ("audio-editor", "音频编辑工具", "tools"),
    ("game-engine", "游戏引擎", "game"),
    ("programming-language", "编程语言", "development"),
    ("frp", "内网穿透工具", "network"),
    ("archive-tool", "压缩解压工具", "tools"),
    ("music-server", "音乐流媒体服务", "media"),
    ("markdown-editor", "Markdown编辑器", "development"),
    ("book-keeping", "记账/财务管理", "productivity"),
    ("password-manager", "密码管理工具", "tools"),
    ("res-grab", "资源抓取工具", "tools"),
    ("ml-framework", "机器学习框架", "development"),
    ("clipboard", "剪贴板管理", "tools"),
    ("crossplat-ui", "跨平台应用框架", "development"),
    ("reverse-tool", "逆向工程工具", "development"),
    ("database", "数据库系统", "development"),
    ("image-viewer", "图片查看器", "tools"),
    ("crawler", "网络爬虫工具", "network"),
    ("ai-video", "AI音视频工具", "ai"),
    ("ai-speech", "AI语音工具", "ai"),
    ("pomodoro", "番茄钟/专注工具", "tools"),
    ("video-editor", "视频编辑工具", "tools"),
    ("bookmark", "书签工具", "tools"),
    ("virtualization", "虚拟机/容器工具", "tools"),
    ("game-server", "游戏服务器工具", "game"),
    ("subtitle", "字幕工具", "tools"),
    ("ai-image", "AI图像工具", "ai"),
    ("package-manager", "包管理器", "development"),
    ("podcast-radio", "电台/播客/有声", "media"),
    ("debug-tool", "调试/分析工具", "tools"),
    ("calendar", "日历工具", "productivity"),
    ("voice-tts", "文本转语音工具", "tools"),
    ("cicd", "CI/CD工具", "development"),
    ("window-mgmt", "窗口管理器", "tools"),
    ("build-tool", "构建工具", "development"),
    ("adblock", "广告拦截工具", "tools"),
    ("time-tracker", "时间追踪工具", "productivity"),
    ("doc-tool", "文档工具", "tools"),
    ("language-toolchain", "语言工具链", "development"),
    ("knowledge-base", "知识库工具", "productivity"),
    ("api-tool", "API开发工具", "development"),
    ("docker-tool", "Docker工具", "tools"),
    ("k8s-tool", "Kubernetes工具", "development"),
    ("ai-mcp", "MCP连接器/工具", "ai"),
    ("canvas", "CAD/3D建模工具", "development"),
]

# ---------------------------------------------------------------- Nuxt payload 解码
_NEG = {-1: None, -3: float("nan"), -4: float("inf"), -5: float("-inf"), -6: -0.0}
_UNWRAP = {"ShallowReactive", "Reactive", "Ref", "ShallowRef",
           "EmptyRef", "EmptyShallowRef", "NuxtError"}


def revive(flat):
    """把 Nuxt _payload.json 的 devalue 扁平数组还原成普通 Python 对象。"""
    cache = {}

    def resolve(i):
        if isinstance(i, int) and i < 0:
            return _NEG.get(i)
        if i in cache:
            return cache[i]
        v = flat[i]
        if not isinstance(v, (dict, list)):
            cache[i] = v
            return v
        if isinstance(v, list):
            if v and isinstance(v[0], str):
                tag = v[0]
                if tag in _UNWRAP:
                    out = resolve(v[1])
                    cache[i] = out
                    return out
                if tag in ("Date", "RegExp", "URL", "URLSearchParams"):
                    cache[i] = v[1]
                    return v[1]
                if tag == "Set":
                    out = [resolve(x) for x in v[1:]]
                    cache[i] = out
                    return out
                if tag == "Map":
                    out = {}
                    for k in range(1, len(v), 2):
                        out[str(resolve(v[k]))] = resolve(v[k + 1])
                    cache[i] = out
                    return out
                if tag == "BigInt":
                    out = int(v[1])
                    cache[i] = out
                    return out
                if tag == "null":
                    out = {}
                    for k in range(1, len(v), 2):
                        out[v[k]] = resolve(v[k + 1])
                    cache[i] = out
                    return out
                out = resolve(v[1]) if len(v) > 1 else None
                cache[i] = out
                return out
            if v and v[0] == -7:  # 稀疏数组
                out = [None] * v[1]
                cache[i] = out
                for k in range(2, len(v), 2):
                    out[v[k]] = resolve(v[k + 1])
                return out
            out = []
            cache[i] = out
            for x in v:
                out.append(None if x == -2 else resolve(x))
            return out
        out = {}
        cache[i] = out
        for k, idx in v.items():
            out[k] = resolve(idx)
        return out

    return resolve(0)


def fetch_payload(page_path):
    """取 /zh-CN{page_path}/_payload.json 并解码，返回 data 字典。"""
    url = BASE + "/zh-CN" + page_path.rstrip("/") + "/_payload.json"
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        root = revive(json.loads(resp.read().decode("utf-8")))
    return root.get("data") or {}


def _rows(data):
    """从 payload 的 data 中取出 rows（榜单在 rank- 块，列表在 slice: 块）。"""
    if not isinstance(data, dict):
        return []
    if isinstance(data.get("rows"), list):
        return data["rows"]
    for k, v in data.items():
        if isinstance(v, dict) and isinstance(v.get("rows"), list):
            return v["rows"]
    return []


def extract_minimal(rows, limit=300):
    """精简提取：仅 4 个公开字段 title/url/desc/stars，按 stars 降序。"""
    out, seen = [], set()
    for r in (rows or []):
        if not isinstance(r, dict):
            continue
        owner = str(r.get("owner") or "").strip()
        repo = str(r.get("repo") or "").strip()
        if not owner or not repo:
            continue
        rid = str(r.get("repoId") or (owner + "/" + repo).lower())
        if rid in seen:
            continue
        seen.add(rid)
        try:
            stars = int(r.get("starCount") or 0)
        except Exception:
            stars = 0
        desc = re.sub(r"\s+", " ", str(r.get("description") or "")).strip()
        out.append({
            "title": repo,
            "url": "https://github.com/%s/%s" % (owner, repo),
            "desc": desc,
            "stars": stars,
            "_rid": rid,
        })
    out.sort(key=lambda x: -x["stars"])
    return out[:limit]


def fmt_stars(n):
    """星标简写：236548 → 23.7万，便于卡片一行展示。"""
    try:
        n = int(n or 0)
    except Exception:
        return ""
    if n >= 10000:
        return ("%.1f万" % (n / 10000.0)).replace(".0万", "万")
    return str(n) if n else ""


def parse(url):
    """把源地址（/rank/{slug} | /platform/{p} | /category/{c}）解析成热榜助手条目。"""
    path = re.sub(r"^https?://[^/]+", "", str(url or "")).split("?")[0]
    path = re.sub(r"^/zh-CN", "", path).strip("/")
    data = fetch_payload("/" + path)
    rows = _rows(data)
    minimal = extract_minimal(rows)
    items = []
    for i, x in enumerate(minimal):
        desc = x["desc"]
        items.append({
            "rank": i + 1,   # 修复列表视图 rank 徽标显示 undefined
            "title": x["title"], "url": x["url"], "heat": x["stars"],
            "img": "", "extra": "",
            "desc": desc[:150], "descZh": desc[:150],
            "heatText": "⭐" + fmt_stars(x["stars"]),
            "_rid": x["_rid"], "_ghstore": 1,
        })
    return items


def build_sources(src_fn):
    """生成 116 个内置源：轴A 100 + 轴B 16。src_fn 为 app2.S。"""
    out = []
    # 轴A：100 个细分榜单，按 7 大组归位
    order = {c: i for i, (c, _) in enumerate(GROUPS)}
    for slug, label, cat in sorted(BOARDS, key=lambda b: (order.get(b[2], 9), b[1])):
        grp = GROUP_ZH.get(cat, "其他")
        out.append(src_fn(
            "gs_rank_%s" % slug, "%s·%s" % (grp, label),
            "%s/zh-CN/rank/%s" % (BASE, slug), "ghstore",
            count=24, note="%s｜%s｜%s｜每周更新一次" % (CAT, AXIS_A, grp),
            search="https://github.com/search?q={q}", cat=CAT,
            ghaxis=AXIS_A, ghgroup=grp,
        ))
    # 轴B·系统（8）
    for slug, label in PLATFORMS:
        out.append(src_fn(
            "gs_plat_%s" % slug, "系统·%s" % label,
            "%s/zh-CN/platform/%s" % (BASE, slug), "ghstore",
            count=50, note="%s｜%s｜系统｜每周更新一次" % (CAT, AXIS_B),
            search="https://github.com/search?q={q}", cat=CAT,
            ghaxis=AXIS_B, ghgroup="系统",
        ))
    # 轴B·用途（8）
    for slug, label in USES:
        out.append(src_fn(
            "gs_use_%s" % slug, "用途·%s" % label,
            "%s/zh-CN/category/%s" % (BASE, slug), "ghstore",
            count=50, note="%s｜%s｜用途｜每周更新一次" % (CAT, AXIS_B),
            search="https://github.com/search?q={q}", cat=CAT,
            ghaxis=AXIS_B, ghgroup="用途",
        ))
    return out


def is_ghstore(src):
    """判断源是否属于 GitHub商店分类（含用户手改分类的兼容判据）。"""
    if not isinstance(src, dict):
        return False
    return (src.get("parser") == "ghstore"
            or str(src.get("id") or "").startswith("gs_")
            or CAT in str(src.get("cat") or ""))
