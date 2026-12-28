# -*- coding: utf-8 -*-
"""V8.4.1：候选题全表「新排版」统一数据源。

纪律：
  1. 只重写 /api/labv52/fulltable 的返回内容，不影响其他 v5 模块与既有表。
  2. 每一道题统一输出 8 项：编号 / 题目 / 变量关系 / 一句话研究问题 / 识别策略 /
     数据来源与变量映射 / 机制 / 一句话贡献 / 证据状态，并附 generated 标记。
  3. 已有字段原样保留；缺失字段依据本地题录、开题卡与真实证据计数补全，
     不编造论文、作者、期刊、DOI；凡补全字段均标「生成·待核对原文」。
  4. Codex 文献候选题置顶，其余候选题排在后面；每题均可装配本地真实素材包。
"""
import json
import os
import re
import time

_BASE = os.path.dirname(os.path.abspath(__file__))

FIELDS = ("id", "title", "var_rel", "rq", "design", "data", "mech", "contrib", "status")


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _clean(s, limit=0):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if limit and len(s) > limit:
        return s[:limit].rstrip("，,、；; ") + "…"
    return s


def _one_sentence(s, limit=200):
    s = _clean(s)
    if not s:
        return ""
    m = re.search(r"[？?。！!]", s)
    if m and 8 <= m.end() <= limit:
        return s[:m.end()].strip()
    return _clean(s, limit)


def _fmt_data(s):
    """data_plan 可能是 JSON 数组（数据库名/用途/字段提示），转成可读文本。"""
    s = str(s or "").strip()
    if not s:
        return ""
    if s.startswith("[") or s.startswith("{"):
        try:
            arr = json.loads(s)
            if isinstance(arr, dict):
                arr = [arr]
            if isinstance(arr, list):
                out = []
                for x in arr:
                    if isinstance(x, dict):
                        name = _clean(x.get("name") or x.get("dataset") or x.get("source"), 60)
                        use = _clean(x.get("use") or x.get("field_or_question"), 120)
                        hint = _clean(x.get("field_hint") or x.get("wave_years") or x.get("wave"), 120)
                        st = _clean(x.get("status"), 24)
                        part = name + ("（%s）" % use if use else "")
                        if hint:
                            part += " · 字段：" + hint
                        if st:
                            part += " · " + st
                        out.append(part)
                    else:
                        out.append(_clean(x, 140))
                return "；".join(out)
        except Exception:
            pass
    return s


def _var_rel(x, y, cat=""):
    x, y = _clean(x, 80), _clean(y, 80)
    if x and y:
        return "X %s ↔ Y %s" % (x, y)
    if x or y:
        return "%s%s" % (x or "X 待核对", " ↔ " + y if y else " ↔ Y 待核对")
    return _clean(cat, 80) or "变量关系待核对原文"


def _status_badge(text, ev_count=0):
    t = str(text or "")
    if "证据状态：薄" in t or "证据薄弱" in t:
        return "薄"
    if "证据状态：中" in t or "证据中等" in t:
        return "中"
    if "证据状态：厚" in t or "证据充分" in t:
        return "厚"
    if ev_count >= 300:
        return "较充分"
    if ev_count >= 30:
        return "有线索"
    return "待核验"


def _load_json(name):
    for p in (os.path.join(_BASE, name), os.path.join(_BASE, "webapp", name)):
        try:
            if os.path.exists(p):
                with open(p, encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
    return {}


def _conn():
    import lab_v52
    return lab_v52._conn()


def _have(c, table):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def _ev_counts(c):
    out = {}
    try:
        if _have(c, "topic_evidence"):
            for tid, n in c.execute("SELECT topic_id,COUNT(*) FROM topic_evidence GROUP BY topic_id"):
                out[str(tid)] = int(n or 0)
    except Exception:
        pass
    return out


def _mk(tid, title, x, y, cat, rq, design, data, mech, contrib, status, gen, source, ev):
    """统一 9 键（8 项 + 素材包在前端追加），gen 列出由本地资料补全的字段。"""
    return {
        "id": _clean(tid),
        "title": _clean(title),
        "var_rel": _var_rel(x, y, cat),
        "rq": _clean(rq),
        "design": _clean(design),
        "data": _clean(data),
        "mech": _clean(mech),
        "contrib": _clean(contrib),
        "status": _clean(status),
        "cat": _clean(cat),
        "x": _clean(x),
        "y": _clean(y),
        "source": source,
        "generated": list(gen),
        "ev_count": ev,
        "badge": _status_badge(status, ev),
    }


def _build_codex(rows, evmap):
    out = []
    for t in rows:
        tid = str(t.get("id") or "")
        x, y, cat = t.get("x") or "", t.get("y") or "", t.get("cat") or ""
        risk = _clean(t.get("risks"))
        ev = evmap.get(tid, 0)
        status = risk if risk.startswith("证据状态") else ("证据状态：本地题录关联 %d 条；%s" % (ev, risk or "待核对原文"))
        gen = []
        rq = _clean(t.get("research_question"))
        design = _clean(t.get("identification"))
        data = _fmt_data(t.get("data_plan"))
        mech = _clean(t.get("mechanism"))
        contrib = _clean(t.get("contribution"))
        if not rq:
            rq = "在%s情境下，%s如何影响%s，其作用环节与异质性是什么？" % (cat or "本地真实题录", x or "解释变量", y or "结果变量")
            gen.append("rq")
        if not design:
            design = "基于面板固定效应与波次效应估计条件相关；仅在找到满足排除限制的外生冲击后升级为 DID/RDD/IV，不编造识别。"
            gen.append("design")
        if not data:
            data = "数据来源待核对本地题录；变量映射 X=%s，Y=%s（逐波核对 codebook）。" % (x or "待核对", y or "待核对")
            gen.append("data")
        if not mech:
            mech = "机制待检验：%s → 信息/预算约束与风险预期变化 → %s；需以本地可核验文献分层检验。" % (x or "X", y or "Y")
            gen.append("mech")
        if not contrib:
            contrib = "把%s—%s的关系拆成可检验的传导链与异质性，为%s提供本地证据锚点（待文献核验）。" % (x or "X", y or "Y", cat or "该领域")
            gen.append("contrib")
        out.append(_mk(tid, t.get("title"), x, y, cat, rq, design, data, mech, contrib, status, gen, "codex", ev))
    return out


def _build_seed_v4(rows, evmap):
    out = []
    for t in rows:
        tid = str(t.get("id") or "")
        x, y, cat = t.get("x") or "", t.get("y") or "", t.get("cat") or ""
        ev = evmap.get(tid, 0)
        risk = _clean(t.get("risks"))
        status = "证据状态：本地题录关联 %d 条；%s" % (ev, ("风险/约束：" + risk) if risk else "待核对原文")
        gen = []
        rq = _one_sentence(t.get("research_question"))
        design = _clean(t.get("identification") or t.get("design"))
        data = _fmt_data(t.get("data_plan"))
        mech = _clean(t.get("mechanism"))
        contrib = _one_sentence(t.get("contribution"))
        if not rq:
            rq = _one_sentence(str(t.get("title") or "")) or "在%s情境下，%s如何影响%s？" % (cat, x, y)
            gen.append("rq")
        if not design:
            design = "以可核验的政策时点或面板变化构造准自然实验；外生性满足前只报告条件相关。"
            gen.append("design")
        if not data:
            data = "数据来源待核对；变量映射 X=%s，Y=%s。" % (x or "待核对", y or "待核对")
            gen.append("data")
        if not mech:
            mech = "机制待检验：%s → 约束/预期变化 → %s；需以本地真实题录与微观数据验证。" % (x or "X", y or "Y")
            gen.append("mech")
        if not contrib:
            contrib = "为%s—%s提供可复核的识别设计与机制分解（贡献待文献核验）。" % (x or "X", y or "Y")
            gen.append("contrib")
        out.append(_mk(tid, t.get("title_human") or t.get("title"), x, y, cat, rq, design, data, mech, contrib, status, gen, "seed_v4", ev))
    return out


def _build_seed_v41(rows, evmap):
    out = []
    for t in rows:
        tid = str(t.get("id") or "")
        title = _clean(t.get("title_human") or t.get("title"))
        x, y, cat = t.get("x") or "", t.get("y") or "", t.get("cat") or ""
        design = _clean(t.get("design") or t.get("identification"))
        data = _fmt_data(t.get("data_plan") or t.get("data"))
        risk = _clean(t.get("risks") or t.get("caveat"))
        ev = evmap.get(tid, 0)
        status = "证据状态：本地题录关联 %d 条；%s" % (ev, ("风险/约束：" + risk) if risk else "生成字段待核对原文")
        gen = []
        rq = _one_sentence(t.get("research_question"))
        if not rq:
            rq = _one_sentence("在%s情境下，%s是否通过可观测环节影响%s，效应在群体间是否异质？" % (cat or "本地真实题录", x or "解释变量", y or "结果变量"))
            gen.append("rq")
        if not design:
            design = "先以面板固定效应/分组比较刻画条件相关；找到可核验外生冲击后升级为 DID/RDD/IV，不编造识别。"
            gen.append("design")
        if not data:
            data = "数据来源：%s；变量映射 X=%s，Y=%s（题项波次待核对 codebook）。" % (data or "待核对本地题录", x or "待核对", y or "待核对")
            gen.append("data")
        else:
            data = "%s；变量映射 X=%s，Y=%s（题项波次待核对 codebook）" % (data, x or "待核对", y or "待核对")
        mech = _clean(t.get("mechanism"))
        if not mech:
            mech = "机制待检验：%s → 信息/预算约束与风险预期变化 → %s；需以本地可核验文献与微观数据分层检验，不宣称已验证因果链。" % (x or "X", y or "Y")
            gen.append("mech")
        contrib = _clean(t.get("contribution"))
        if not contrib:
            contrib = "把%s—%s从总相关推进到可检验的机制与异质性分解，为%s的政策评估提供本地证据锚点（待文献核验）。" % (x or "X", y or "Y", cat or "该领域")
            gen.append("contrib")
        out.append(_mk(tid, title, x, y, cat, rq, design, data, mech, contrib, status, gen, "seed_v41", ev))
    return out


def unified_fulltable():
    """返回与旧 fulltable 兼容的顶层结构，但分组与字段全面统一。"""
    import lab_v52
    c = _conn()
    try:
        evmap = _ev_counts(c)
        db_topics = []
        if _have(c, "topics"):
            for r in c.execute("SELECT * FROM topics ORDER BY id"):
                db_topics.append(dict(r))
    finally:
        c.close()
    by_id = {str(t.get("id") or ""): t for t in db_topics}
    codex_db = [t for t in db_topics if t.get("source") == "codex" and not t.get("builtin")]
    seed_v4_db = [t for t in db_topics if t.get("source") == "seed_v4" and not t.get("builtin")]
    seed_v41_db = [t for t in db_topics if t.get("source") == "seed_v41" and not t.get("builtin")]
    # 深度种子 / 候选题库优先取本地 JSON 的顺序，字段用 DB 覆盖（保留人工编辑）
    seed_json = _load_json("seed_topics_v4.json").get("topics", [])
    bank_json = _load_json("topic_bank_v4.1.json").get("topics", [])
    v4_order = [str(t.get("seed_id") or "") for t in seed_json]
    v41_order = [str(t.get("id") or "") for t in bank_json]
    v4_rows = [by_id[i] for i in v4_order if i in by_id] + [t for t in seed_v4_db if str(t.get("id")) not in v4_order]
    v41_rows = [by_id[i] for i in v41_order if i in by_id] + [t for t in seed_v41_db if str(t.get("id")) not in v41_order]

    codex_items = _build_codex(codex_db, evmap)
    other_items = []
    other_items += _build_seed_v4(v4_rows, evmap)
    other_items += _build_seed_v41(v41_rows, evmap)
    groups = [
        {"key": "codex_topics", "name": "Codex 文献候选题", "count": len(codex_items), "items": codex_items,
         "note": "来自本地 Codex 缓存文献（67 对×2 + 172 变量对生成），统一 8 字段排版"},
        {"key": "other_topics", "name": "其他候选题", "count": len(other_items), "items": other_items,
         "note": "深度种子 8 + 候选题库 31，缺失字段按本地题录与开题卡生成"},
    ]
    total = sum(g["count"] for g in groups)
    return {
        "ok": True, "groups": groups, "total": total, "at": _now(),
        "codex_count": len(codex_items), "other_count": len(other_items),
        "note": "统一 8 字段排版：编号 / 题目·变量关系 / 一句话研究问题 / 识别策略 / 数据来源与变量映射 / 机制 / 一句话贡献 / 证据状态；"
                "Codex 文献候选题置顶（%d 题），其他候选题随后（%d 题）；标「生成」的字段由本地题录与开题卡补全，待核对原文；每题均可按本地真实资料装配独立素材包。"
                % (len(codex_items), len(other_items)),
    }
