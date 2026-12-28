# -*- coding: utf-8 -*-
"""V8.4.0：Hugging Face 模型（huggingface.co/models）独立一级分类数据源。

按「GitHub 开源商店」的解析 / 分类 / 排行做法复刻：
- 只取 8 个主要任务分类，每分类前 30 条；
- 两个排行轴：按星标 likes / 按下载 downloads，均降序；
- 每条仅含标题（模型 id）+ 链接（huggingface.co/{id}）+ 简短中文介绍（由真实元数据生成），
  不取任何图片（头像 / 图标）；
- 每周统一提取一次，不参与常规高频刷新。
纯标准库实现，数据直接来自 https://huggingface.co/api/models。
"""
import json
import re
import urllib.parse
import urllib.request

BASE = "https://huggingface.co"
CAT = "huggingface"
AXIS_LIKES = "按星标"
AXIS_DOWNLOADS = "按下载"
WEEKLY_DAYS = 7
LIMIT = 30
TIMEOUT = 25
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# 8 个主要任务分类（pipeline_tag → 中文短名）
CATEGORIES = [
    ("text-generation", "文本生成"),
    ("image-text-to-text", "图文多模态"),
    ("text-to-image", "图像生成"),
    ("text-to-video", "视频生成"),
    ("image-to-image", "图像编辑"),
    ("automatic-speech-recognition", "语音识别"),
    ("text-to-speech", "语音合成"),
    ("translation", "机器翻译"),
]
CAT_ZH = dict(CATEGORIES)

# 两个排行轴（API sort 字段 → 轴名 → 热度前缀）
SORTS = [
    ("likes", AXIS_LIKES, "⭐"),
    ("downloads", AXIS_DOWNLOADS, "⬇"),
]

_LIB_ZH = {
    "transformers": "Transformers", "diffusers": "Diffusers",
    "sentence-transformers": "Sentence-Transformers", "peft": "PEFT",
    "coqui": "Coqui", "pyannote-audio": "pyannote", "keras": "Keras",
    "timm": "timm", "mlx": "MLX", "onnx": "ONNX",
}
_LANG_ZH = {
    "zh": "中文", "en": "英文", "ja": "日文", "ko": "韩文",
    "fr": "法文", "de": "德文", "es": "西班牙文", "ru": "俄文",
    "pt": "葡文", "it": "意文", "ar": "阿文", "multilingual": "多语言",
}


def fmt_stars(n):
    """大数字简写：2411003 → 241.1万，便于一行展示。"""
    try:
        n = int(n or 0)
    except Exception:
        return ""
    if n >= 10000:
        return ("%.1f万" % (n / 10000.0)).replace(".0万", "万")
    if n >= 1000:
        return ("%.1f千" % (n / 1000.0)).replace(".0千", "千")
    return str(n) if n else ""


def zh_desc(x, cat_zh=""):
    """用真实元数据拼一句简短中文介绍，不臆造模型能力。"""
    parts = [(cat_zh or "开源") + "模型"]
    lib = str(x.get("library_name") or "").strip().lower()
    if lib in _LIB_ZH:
        parts.append("基于 " + _LIB_ZH[lib])
    tags = [str(t).strip().lower() for t in (x.get("tags") or [])]
    langs = [_LANG_ZH[t] for t in tags if t in _LANG_ZH]
    if langs:
        seen, uniq = set(), []
        for l in langs:
            if l not in seen:
                seen.add(l)
                uniq.append(l)
        parts.append("支持" + "、".join(uniq[:3]))
    if "conversational" in tags:
        parts.append("对话式")
    for t in tags:
        if t.startswith("license:"):
            lic = t.split(":", 1)[1].upper().replace("OPENRAIL++", "OpenRAIL++")
            parts.append("许可 " + lic[:16])
            break
    if len(parts) == 1:
        parts.append("可在 Hugging Face 在线体验与下载")
    return " · ".join(parts)[:90]


def fetch_models(pipeline_tag, sort_key, limit=LIMIT):
    """调用 Hugging Face 官方 API 取指定任务分类的模型列表。"""
    q = urllib.parse.urlencode({
        "pipeline_tag": pipeline_tag, "sort": sort_key,
        "direction": "-1", "limit": limit,
    })
    url = BASE + "/api/models?" + q
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "application/json, text/plain, */*",
    })
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return data if isinstance(data, list) else []


def parse(url):
    """把源地址（/models?pipeline_tag=...&sort=...）解析成热榜助手条目。"""
    q = urllib.parse.parse_qs(urllib.parse.urlparse(str(url or "")).query)
    tag = (q.get("pipeline_tag") or [""])[0]
    sort_key = (q.get("sort") or ["likes"])[0]
    if sort_key not in ("likes", "downloads"):
        sort_key = "likes"
    cat_zh = CAT_ZH.get(tag, "开源")
    prefix = "⭐" if sort_key == "likes" else "⬇"
    rows = fetch_models(tag, sort_key, LIMIT)
    rows = [r for r in rows if isinstance(r, dict) and r.get("id")]
    rows.sort(key=lambda r: -(int(r.get(sort_key) or 0)))
    out, seen = [], set()
    for i, r in enumerate(rows):
        mid = str(r.get("id") or "").strip()
        rid = mid.lower()
        if rid in seen:
            continue
        seen.add(rid)
        likes = int(r.get("likes") or 0)
        downloads = int(r.get("downloads") or 0)
        heat = likes if sort_key == "likes" else downloads
        out.append({
            "rank": i + 1,
            "title": mid,
            "url": BASE + "/" + mid,
            "heat": heat,
            "img": "", "extra": "",
            "desc": zh_desc(r, cat_zh),
            "descZh": zh_desc(r, cat_zh),
            "heatText": prefix + fmt_stars(heat),
            "_rid": rid, "_hfstore": 1,
        })
    return out[:LIMIT]


def build_sources(src_fn):
    """生成 16 个内置源：8 个主要分类 × 2 个排行轴（按星标 / 按下载）。"""
    out = []
    for sort_key, axis, prefix in SORTS:
        for tag, cat_zh in CATEGORIES:
            sid = "hf_%s_%s" % ("like" if sort_key == "likes" else "dl", tag.replace("-", "_"))
            out.append(src_fn(
                sid, "%s·%s" % (axis, cat_zh),
                BASE + "/models?" + urllib.parse.urlencode(
                    {"pipeline_tag": tag, "sort": sort_key}),
                "hfstore",
                count=LIMIT,
                note="%s｜%s｜%s｜每周更新一次" % (CAT, axis, cat_zh),
                cat=CAT, ghaxis=axis, ghgroup=cat_zh,
            ))
    return out


def is_hfstore(src):
    """识别 huggingface 分类源（兼容旧配置与自定义改名）。"""
    if not isinstance(src, dict):
        return False
    if src.get("parser") == "hfstore" or src.get("_hfstore"):
        return True
    return str(src.get("cat") or "").strip() == CAT
