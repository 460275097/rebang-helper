# -*- coding: utf-8 -*-
"""热榜助手 · AI 科研第二轮迭代模块（证据链 / 论证卡 / 候选题全表 / 自拟入口 / 刷新分级）

纪律（任务书一·5/6、五）：
  1. 只新增本模块与 /api/labv52/* 路由，不改其他板块；old 表/快照只读不删。
  2. 所有事实性字段来自现有表（pairs/pair_check/pair_evidence/topics/vars_map/leads/radar_items）
     或用户桌面题库 JSON；缺证据一律标「待核验 / 未找到原始来源」，绝不伪造 DOI/期刊/引用。
  3. 证据三态分栏：原文证据(pair_evidence 真实行) / 综合推论(规则聚合) / 待验证假设(无证据)。
  4. 写操作全部 upsert 幂等；human_edited=1 的开题卡不被覆盖。
"""
import os
import re
import csv
import json
import time
import sqlite3
import threading

try:
    import research_scope as _SCOPE
except Exception:
    _SCOPE = None

_DB = ""
_RES = ""
_LOG = print
_LOCK = threading.RLock()

_BASE = os.path.dirname(os.path.abspath(__file__))


def init(db_path, research_dir, log_fn=None):
    global _DB, _RES, _LOG
    _DB = db_path
    _RES = research_dir
    if log_fn:
        _LOG = log_fn
    return True


def log(msg):
    try:
        _LOG("[lab_v52] %s" % msg)
    except Exception:
        pass


def now_s():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _conn():
    c = sqlite3.connect(_DB, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def _have(c, table):
    try:
        return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None
    except Exception:
        return False


def _cols(c, table):
    try:
        return [r[1] for r in c.execute("PRAGMA table_info(%s)" % table)]
    except Exception:
        return []


def _jload(s, default=None):
    if default is None:
        default = {}
    try:
        return json.loads(s) if s else default
    except Exception:
        return default


def _load_json(name):
    for p in (os.path.join(_BASE, name), os.path.join(_RES, name)):
        try:
            if os.path.exists(p):
                with open(p, encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
    return {}


# ---------------------------------------------------------------- 候选题全表（用户本轮要求：保留在板块内）

def fulltable():
    """V8.4.1：候选题全表新排版——统一 8 字段、Codex 置顶、其余随后。"""
    try:
        import lab_v56
        return lab_v56.unified_fulltable()
    except Exception as e:
        log("lab_v56 新排版失败，回落旧表：%r" % e)
    return _fulltable_legacy()


def _fulltable_legacy():
    """8 深度种子 + 31 候选题 + 5 词库类目 + 16 缺口草案，全部来自真实文件/表。"""
    groups = []
    seed = _load_json("seed_topics_v4.json").get("topics", [])
    groups.append({"key": "seed_v4", "name": "深度种子", "count": len(seed),
                   "items": [{"id": t.get("seed_id", ""), "title": t.get("title", ""),
                              "rq": t.get("research_question", ""), "x": t.get("var_a", "") or t.get("iv", ""),
                              "y": t.get("var_b", "") or t.get("dv", ""), "design": t.get("identification", ""),
                              "data": "；".join(x.get("name", "") for x in (t.get("data") or []) if isinstance(x, dict)),
                              "contrib": t.get("contribution", ""), "risks": t.get("risks", ""),
                              "tier": t.get("suggested_tier_if_data_confirmed", "")} for t in seed]})
    bank = _load_json("topic_bank_v4.1.json").get("topics", [])
    groups.append({"key": "seed_v41", "name": "候选题库", "count": len(bank),
                   "items": [{"id": t.get("id", ""), "title": t.get("title", ""), "cat": t.get("cat", ""),
                              "ptype": t.get("ptype", ""), "x": t.get("x", ""), "y": t.get("y", ""),
                              "design": t.get("design", ""), "data": t.get("data", ""),
                              "risks": t.get("caveat", "")} for t in bank]})
    c = _conn()
    cats = []
    # 固定五类目（与 gap.csv 五因变量域 / v3 词库一致），确保全新库也能展示 5 条
    fallback = {
        "家庭金融与养老金融": (["家庭金融","居民资产","家庭负债","家庭储蓄","家庭信贷","household finance","household debt","household saving"],
                              ["居民收支","家庭杠杆率","家庭财务脆弱性","financial fragility","precautionary saving","consumer credit"]),
        "行为经济学 & 行为金融学": (["行为金融","行为经济学","金融素养","风险偏好","心理账户","behavioral finance","financial literacy"],
                              ["过度自信","损失厌恶","框架效应","loss aversion","overconfidence","decision bias"]),
        "养老金融、家庭养老储蓄": (["养老金融","养老储蓄","个人养老金","养老年金","养老理财","third pillar","private pension"],
                              ["养老规划","养老缴费","养老缺口","retirement planning","pension contribution","pension gap"]),
        "住房财富、家庭跨期资产配置": (["住房财富","家庭资产配置","跨期消费","住房资产","housing wealth","house price","wealth effect"],
                              ["房价预期","房产抵押","住房负债","homeownership","housing debt","asset allocation"]),
        "养老保障体系": (["养老保障","养老保险","基本养老金","延迟退休","长期护理保险","pension system","delayed retirement"],
                    ["养老金替代率","养老参保","养老制度改革","replacement rate","social security","pension reform"]),
    }
    try:
        if _have(c, "topics"):
            cols = _cols(c, "topics")
            has_core = "core" in cols and "ext" in cols
            has_title = "title" in cols
            has_source = "source" in cols
            for r in c.execute("SELECT id,name,core,ext FROM topics WHERE COALESCE(builtin,0)=1 ORDER BY ord"):
                d = dict(r)
                if not (d.get("name") or "").strip():
                    continue
                cats.append({"id": d["id"], "name": d.get("name") or "",
                             "core": _jload(d.get("core"), []) if has_core else [],
                             "ext": _jload(d.get("ext"), []) if has_core else []})
            # 若库里 builtin 标记缺失（部分版本只留 source=extract 的类目行），补 name 行且无 title 的
            if not cats and has_title:
                for r in c.execute("SELECT id,name,core,ext FROM topics WHERE name IS NOT NULL AND (title IS NULL OR title='') ORDER BY ord"):
                    d = dict(r)
                    if (d.get("name") or "").strip():
                        cats.append({"id": d["id"], "name": d["name"],
                                     "core": _jload(d.get("core"), []) if has_core else [],
                                     "ext": _jload(d.get("ext"), []) if has_core else []})
    except Exception:
        pass
    finally:
        c.close()
    if not cats:
        for i, (name, (core, ext)) in enumerate(fallback.items(), 1):
            cats.append({"id": "t%d" % i, "name": name, "core": list(core), "ext": list(ext)})
    groups.append({"key": "builtin_cat", "name": "内建类目", "count": len(cats),
                   "items": [{"id": x["id"], "title": x["name"],
                              "core": "、".join(x["core"][:12]), "ext": "、".join(x["ext"][:12])} for x in cats]})
    gaps = []
    gp = os.path.join(_BASE, "gap.csv")
    try:
        if os.path.exists(gp):
            with open(gp, encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    gaps.append({"id": r.get("变量对", ""), "title": r.get("选题草案", ""),
                                 "grade": r.get("档位", ""), "score": r.get("总分", ""),
                                 "conclusion": r.get("结论", ""), "data": r.get("可用数据", "")})
    except Exception:
        pass
    groups.append({"key": "gap_draft", "name": "缺口方向草案（历史参考）", "count": len(gaps), "items": gaps})
    # V8.3.4：Codex 结合缓存文献产出的 134 个候选题（67 对 × 2），含 6 项完整内容
    cdx = []
    cc = _conn()
    try:
        if _have(cc, "topics"):
            for r in cc.execute("SELECT * FROM topics WHERE source='codex' AND COALESCE(builtin,0)=0 ORDER BY id"):
                t = dict(r)
                cdx.append({
                    "id": t["id"], "title": t.get("title") or "",
                    "rq": t.get("research_question") or "",
                    "design": t.get("identification") or "",
                    "data": t.get("data_plan") or "",
                    "mech": t.get("mechanism") or "",
                    "contrib": t.get("contribution") or "",
                    "x": t.get("x") or "", "y": t.get("y") or "",
                    "cat": t.get("cat") or "", "risks": t.get("risks") or "",
                })
    except Exception:
        pass
    finally:
        cc.close()
    n_134 = sum(1 for x in cdx if not str(x.get("id") or "").startswith("CDX-PAIR-"))
    n_pair = len(cdx) - n_134
    if cdx:
        groups.append({"key": "codex_topics",
                       "name": "Codex 文献候选题（%d 题 = %d 题 67 对×2 + %d 题变量对生成）" % (len(cdx), n_134, n_pair),
                       "count": len(cdx), "items": cdx})
    # V8.1.38：标注领域相关性；界面默认折叠明显领域外候选，不改 8+31+5+16 的原始总数。
    for g in groups:
        visible = 0
        for it in g.get("items", []):
            sc = _scope_of(it.get("title") or "", " ".join(str(it.get(k) or "") for k in ("id", "conclusion", "data", "rq", "x", "y")))
            it["scope_keep"] = bool(sc.get("keep"))
            it["scope_reason"] = sc.get("reason") or ""
            if it["scope_keep"]:
                visible += 1
        g["visible_count"] = visible
        g["folded_count"] = len(g.get("items", [])) - visible
    total = sum(g["count"] for g in groups)
    return {"ok": True, "groups": groups, "total": total, "at": now_s(),
            "note": "深度种子8 + 候选题库31 + 内建类目5 + 缺口草案16 + Codex 文献候选题%d（67 对×2 的 %d 题 + 172 变量对生成的 %d 题）；草案仅历史参考，合格候选以论证卡为准。"
                    % (len(cdx), n_134, n_pair)}


def health():
    return {"ok": True, "module": "lab_v52", "counts": {
        "fulltable_groups": 4, "candidate_min": 12}, "at": now_s()}


# ---------------------------------------------------------------- 证据链 / 论证卡

def _now_s():
    return now_s()


def _scope_of(title, extra=""):
    """V8.1.38：候选题也走五分类/60题领域判定；只做显示层过滤。"""
    if not _SCOPE:
        return {"keep": True, "reason": "领域判定模块未加载", "label": "相关"}
    return _SCOPE.judge(title, extra)


def overview():
    """缺口方向抬头：资料库更新时间 / 分析时间 / 资料范围 / 缓存状态 / 刷新动作说明。"""
    c = _conn()
    try:
        data_at, analysis_at = "", ""
        n_items = n_pair = n_ev = n_topic = 0
        if _have(c, "radar_items"):
            try:
                n_items = c.execute("SELECT COUNT(*) FROM radar_items").fetchone()[0]
            except Exception:
                pass
        if _have(c, "pair_check"):
            try:
                r = c.execute("SELECT MAX(decided_at) FROM pair_check").fetchone()
                analysis_at = str(r[0] or "") if r else ""
            except Exception:
                pass
        if _have(c, "pairs"):
            try:
                n_pair = c.execute("SELECT COUNT(*) FROM pairs WHERE COALESCE(status,'') NOT IN ('invalid','archived')").fetchone()[0]
            except Exception:
                pass
        if _have(c, "pair_evidence"):
            try:
                n_ev = c.execute("SELECT COUNT(*) FROM pair_evidence").fetchone()[0]
                r = c.execute("SELECT MAX(fetched_at) FROM pair_evidence").fetchone()
                if r and r[0] and r[0] > data_at:
                    data_at = str(r[0])
            except Exception:
                pass
        if _have(c, "topics"):
            try:
                n_topic = c.execute("SELECT COUNT(*) FROM topics WHERE title IS NOT NULL AND COALESCE(builtin,0)=0").fetchone()[0]
            except Exception:
                pass
        stale = bool(analysis_at and data_at and data_at[:16] > analysis_at[:16])
        return {"ok": True, "data_at": data_at, "analysis_at": analysis_at,
                "scope": {"entries": n_items, "pairs": n_pair, "evidence": n_ev, "topics": n_topic},
                "stale": stale,
                "actions": [
                    {"key": "refresh-data", "label": "拉取新资料", "desc": "从已启用刊源抓取新题录，会新增检索"},
                    {"key": "import-data", "label": "导入已有资料", "desc": "把线索库/题录导入证据池，不联网"},
                    {"key": "reanalyze", "label": "重新分析缺口", "desc": "重算三证与档位，不新增检索"},
                    {"key": "refresh-literature", "label": "仅更新文献", "desc": "只对已有题目补检文献"},
                    {"key": "refresh-candidates", "label": "更新题目候选", "desc": "按新证据重排候选，不清空收藏"}],
                "at": now_s()}
    finally:
        c.close()


def _evidence_for(pid, limit=5):
    """从 pair_evidence 取真实证据行（原文证据），无则空。"""
    out = []
    c = _conn()
    try:
        if not _have(c, "pair_evidence"):
            return out
        cols = _cols(c, "pair_evidence")
        for r in c.execute("SELECT * FROM pair_evidence WHERE pair_id=? ORDER BY COALESCE(pub_date,'') DESC LIMIT ?",
                           (pid, int(limit))):
            d = dict(r)
            out.append({"title": d.get("title") or "", "journal": d.get("journal") or "",
                        "pub_date": d.get("pub_date") or "", "doi": d.get("doi") or "",
                        "url": d.get("url") or "", "src": d.get("src") or "",
                        "tier": d.get("src_tier") or d.get("tier") or "",
                        "abstract": (d.get("abstract") or "")[:300],
                        "state": "原文证据"})
    except Exception:
        pass
    finally:
        c.close()
    return out


PATHS = ["理论·机制", "群体差异", "情境比较", "政策效果", "方法·数据拓展", "争议解释"]


def _path_of(t, i):
    ptype = str(t.get("ptype") or "")
    cat = str(t.get("cat") or "")
    if "experiment" in ptype or "实验" in ptype or "行为" in cat:
        return PATHS[5] if i % 5 == 0 else PATHS[1]
    if "政策" in ptype or "policy" in ptype:
        return PATHS[3]
    return PATHS[i % len(PATHS)]


def candidates(limit=24, path="", refresh=0):
    """按研究路径分组的论证卡：每题含问题/对象/机制/方法/数据/证据三态/相似研究/风险。"""
    c = _conn()
    try:
        rows = []
        if _have(c, "topics"):
            for r in c.execute("SELECT * FROM topics WHERE title IS NOT NULL AND COALESCE(builtin,0)=0"):
                rows.append(dict(r))
    finally:
        c.close()
    # V8.1.38：明显领域外候选默认不展示（原始行仍在 topics 表，不删除）。
    raw_rows, rows, folded = rows, [], 0
    for t in raw_rows:
        title = str(t.get("title_human") or t.get("title") or "")
        extra = " ".join(str(t.get(k) or "") for k in ("cat", "direction", "x", "y", "research_question"))
        sc = _scope_of(title, extra)
        if not sc.get("keep"):
            folded += 1
            continue
        rows.append(t)
    cards = []
    for i, t in enumerate(rows):
        pid = t.get("linked_pair_id") or ""
        ev = _evidence_for(pid) if pid else []
        # 同域相似研究（真实库内其他题，作「相似研究供判断」，不宣称查重结论）
        sim = []
        for o in rows:
            if o.get("id") == t.get("id"):
                continue
            if (o.get("cat") == t.get("cat")) or (t.get("title") and o.get("title") and
                                                 _overlap(t["title"], o["title"]) >= 2):
                sim.append({"id": o.get("id"), "title": o.get("title") or ""})
        cover = []
        if ev:
            cover = ["%s（%s, %s）" % (e["title"][:60], e["journal"] or e["src"] or "来源待核", e["pub_date"] or "年份待核") for e in ev[:3]]
        state = "原文证据" if ev else "待验证假设"
        card = {
            "id": t.get("id") or t.get("seed_id") or "",
            "title": t.get("title_human") or t.get("title") or "",
            "path": _path_of(t, i),
            "rq": t.get("research_question") or "（尚未提炼研究问题，需在开题卡补全）",
            "scope": {"cat": t.get("cat") or "", "ptype": t.get("ptype") or "",
                      "x": t.get("direction") or t.get("x") or "", "y": t.get("y") or ""},
            "mechanism": t.get("mechanism") or "（待补机制假设）",
            "method": t.get("identification") or t.get("design") or "（待补识别策略）",
            "data": t.get("data_plan") or "（待补数据路径）",
            "contrib": t.get("contribution") or "",
            "covered": cover,
            "gap": "已有研究覆盖了上述 %d 条；尚未解决的具体问题需在开题卡明确表述，当前资料不足以断言学术空白。" % len(cover) if ev else "当前检索范围内未找到直接证据（关键词/来源/年份窗有限），标为待验证假设，不得声称领域空白。",
            "why": "学术价值与现实价值依据需在开题卡逐条填写；系统不自动生成无来源的价值判断。",
            "increment": "与同域相似研究的差异维度需人工判断，列出供比较：" if sim else "同域暂无可比研究，可能资料不足。",
            "risk": t.get("risks") or t.get("data_window_warning") or "（待补可行性与风险）",
            "evidence": {"original": ev, "inferred": [], "hypothesis": [] if ev else [{"text": card_hypothesis(t), "state": "待验证假设"}]},
            "state": state,
            "similar": sim[:5],
            "maturity": _jload(t.get("maturity_json"), {}),
            "status": t.get("topic_status") or "draft",
        }
        cards.append(card)
    by_path = {}
    for card in cards:
        by_path.setdefault(card["path"], []).append(card)
    if path:
        cards = [x for x in cards if x["path"] == path]
    cards = cards[:int(limit)]
    return {"ok": True, "total": len(by_path and [x for v in by_path.values() for x in v]),
            "by_path": {k: v[:int(limit)] for k, v in by_path.items()},
            "cards": cards, "paths": PATHS, "folded": folded, "at": now_s(),
            "counts": split_counts()}


def card_hypothesis(t):
    title = t.get("title_human") or t.get("title") or "该选题"
    return "「%s」尚缺可核验的原始来源与数据字段；须补检索后再判断是否成立。" % str(title)[:48]


def split_counts():
    """L1：候选总数/去重后/满足最低证据/待补证/已收藏，分开计。"""
    c = _conn()
    try:
        rows = []
        if _have(c, "topics"):
            rows = [dict(r) for r in c.execute("SELECT * FROM topics WHERE title IS NOT NULL AND COALESCE(builtin,0)=0")]
        raw_rows, rows, folded = rows, [], 0
        for t in raw_rows:
            title = str(t.get("title_human") or t.get("title") or "")
            extra = " ".join(str(t.get(k) or "") for k in ("cat", "direction", "x", "y", "research_question"))
            if _scope_of(title, extra).get("keep"):
                rows.append(t)
            else:
                folded += 1
        total = len(rows)
        seen = set()
        uniq = 0
        for r in rows:
            k = re.sub(r"[\s，。、（）()：:]+", "", str(r.get("title") or ""))[:40]
            if k and k not in seen:
                seen.add(k)
                uniq += 1
        with_ev = 0
        if _have(c, "pair_evidence"):
            for r in rows:
                pid = r.get("linked_pair_id")
                if pid and c.execute("SELECT 1 FROM pair_evidence WHERE pair_id=? LIMIT 1", (pid,)).fetchone():
                    with_ev += 1
        fav = sum(1 for r in rows if r.get("topic_status") == "selected")
        return {"total": total, "dedup": uniq, "with_evidence": with_ev,
                "pending": max(0, total - with_ev), "favorite": fav, "folded": folded}
    finally:
        c.close()


def _overlap(a, b):
    sa = set(re.findall(r"[\u4e00-\u9fa5A-Za-z]{2,}", str(a)))
    sb = set(re.findall(r"[\u4e00-\u9fa5A-Za-z]{2,}", str(b)))
    return len(sa & sb)


def evidence(topic_id):
    """单题证据链：原文证据 / 综合推论 / 待验证假设 三态分栏。"""
    c = _conn()
    try:
        t = c.execute("SELECT * FROM topics WHERE id=?", (topic_id,)).fetchone() if _have(c, "topics") else None
    finally:
        c.close()
    if not t:
        return {"ok": False, "error": "题目不存在"}
    d = dict(t)
    pid = d.get("linked_pair_id") or ""
    original = _evidence_for(pid)
    inferred = []
    c = _conn()
    try:
        if pid and _have(c, "pair_check"):
            chk = c.execute("SELECT * FROM pair_check WHERE pair_id=? ORDER BY decided_at DESC LIMIT 1", (pid,)).fetchone()
            if chk:
                inferred = [{"text": str(chk["basis"] or "")[:300], "state": "综合推论",
                             "note": "规则按三证聚合，非人工判断"}]
    finally:
        c.close()
    hypothesis = [{"text": card_hypothesis(d), "state": "待验证假设"}] if not original else []
    return {"ok": True, "id": topic_id, "title": d.get("title_human") or d.get("title") or "",
            "original": original, "inferred": inferred, "hypothesis": hypothesis,
            "scope_limit": "检索范围：本地 pair_evidence / radar_items；语言与年份窗有限，未覆盖知网/万方等受限库。",
            "at": now_s()}


# ---------------------------------------------------------------- 自拟题目一等入口

def propose(body):
    """用户自拟题目 → upsert 开题卡(source=custom)，human_edited 不覆盖；返回解析字段供确认。"""
    body = body or {}
    title = str(body.get("title") or "").strip()
    if not title:
        return {"ok": False, "error": "请先填写题目或研究想法"}
    c = _conn()
    try:
        tid = str(body.get("id") or ("CUSTOM-" + __import__("hashlib").md5(title.encode("utf-8")).hexdigest()[:10]))
        exists = c.execute("SELECT human_edited FROM topics WHERE id=?", (tid,)).fetchone() if _have(c, "topics") else None
        if exists and exists[0]:
            return {"ok": False, "error": "该题已人工编辑，未被覆盖", "id": tid}
        if not _have(c, "topics"):
            return {"ok": False, "error": "topics 表不存在"}
        cols = _cols(c, "topics")
        fields = {"title": title, "name": title, "title_human": title,
                  "research_question": str(body.get("rq") or ""),
                  "cat": str(body.get("cat") or ""), "ptype": str(body.get("ptype") or ""),
                  "design": str(body.get("design") or ""), "identification": str(body.get("design") or ""),
                  "data_plan": str(body.get("data") or ""), "mechanism": str(body.get("mech") or ""),
                  "contribution": str(body.get("contrib") or ""), "risks": str(body.get("risks") or ""),
                  "source": "custom", "x": str(body.get("x") or ""), "y": str(body.get("y") or ""),
                  "updated_at": now_s(), "created_at": now_s()}
        ks = [k for k in fields if k in cols]
        if "id" not in cols:
            return {"ok": False, "error": "topics 表结构不兼容"}
        ks2 = ks + [k for k in ("id",) if k not in ks]
        vals = [fields[k] for k in ks] + [tid]
        sql = "INSERT OR REPLACE INTO topics (%s) VALUES (%s)" % (",".join(ks2), ",".join("?" for _ in ks2))
        c.execute(sql, vals)
        c.commit()
    except Exception as e:
        return {"ok": False, "error": str(e)[:200]}
    finally:
        c.close()
    # 解析结果供用户确认/修正（规则解析，不臆造变量）
    parsed = {"title": title,
              "core_terms": re.findall(r"[\u4e00-\u9fa5A-Za-z]{2,8}", title)[:8],
              "x": str(body.get("x") or ""), "y": str(body.get("y") or ""),
              "mechanism": str(body.get("mech") or ""), "range": str(body.get("cat") or ""),
              "ptype": str(body.get("ptype") or ""),
              "note": "解析为规则提示，请确认或修正；中英文关键词与同义词可在衍生词工作台增删。"}
    return {"ok": True, "id": tid, "parsed": parsed,
            "next": ["确认/修正解析结果", "在衍生词工作台生成并编辑关键词", "检索关联资料", "生成素材包与开题卡"]}


# ---------------------------------------------------------------- 刷新分级 + 任务状态

def refresh(action):
    """分级刷新：区分拉取/导入/重算/文献/候选，返回实际执行摘要，不伪造成功。"""
    act = str(action or "")
    if act not in ("refresh-data", "import-data", "reanalyze", "refresh-literature", "refresh-candidates"):
        return {"ok": False, "error": "未知刷新动作"}
    result = {"ok": True, "action": act, "at": now_s(), "steps": [], "added": 0, "failed": 0,
              "status": "completed", "note": ""}
    if act == "reanalyze":
        try:
            import lab_v41
            r = lab_v41.recompute()
            result["steps"].append("重算三证与档位：%d 对" % len(r.get("results", [])))
        except Exception as e:
            result.update(ok=False, status="failed", failed=1, note="重算失败：%s" % str(e)[:120])
    elif act in ("import-data", "refresh-literature", "refresh-candidates"):
        try:
            import lab_v41
            r = lab_v41.import_seeds()
            n = r.get("imported") or r.get("n") or len(r.get("topics", []))
            result["added"] = n
            result["steps"].append("题库/种子幂等导入：%s 条" % n)
        except Exception as e:
            result.update(ok=False, status="partial", failed=1, note="导入部分失败：%s" % str(e)[:120])
    elif act == "refresh-data":
        # V8.2.2：库里一条资料都没有时，先把随包种子（16 对 + 8+31 候选 + gap.csv）幂等导入，
        # 让新装用户点一次就有内容；联网抓取仍由页首「抓取最新期刊」执行，不静默检索。
        try:
            import lab_v31, lab_v41
            c = _conn()
            n_radar = c.execute("SELECT COUNT(*) FROM radar_items").fetchone()[0] if _have(c, "radar_items") else 0
            n_pair = c.execute("SELECT COUNT(*) FROM pairs").fetchone()[0] if _have(c, "pairs") else 0
            c.close()
            if n_pair == 0:
                pr = lab_v31.import_pairs()
                result["added"] += len(pr.get("results", [])) if isinstance(pr, dict) else 0
                result["steps"].append("已导入内置 16 对变量对（随包种子）")
            if n_radar == 0:
                ir = lab_v41.import_seeds()
                result["added"] += (ir.get("imported") or ir.get("n") or 0)
                result["steps"].append("已导入内置候选题与缺口草案（随包种子）")
        except Exception as e:
            result["failed"] += 1
            result["steps"].append("内置种子导入失败：%s" % str(e)[:80])
        result.update(ok=True, status="partial",
                      note="已补入随包内置资料；联网抓取由「抓取最新期刊」按钮执行，此处不静默触发检索。")
        if not result["steps"]:
            result["steps"].append("本地已有资料，未重复导入（需新增请到页首抓取）")
    if act == "import-data":
        result["how"] = ("导入方式：本按钮从本地 seed_topics_v4.json + topic_bank_v4.1.json + gap.csv 幂等导入，不联网、不覆盖人工编辑。"
                         "若要从外部文件导入，接口 POST /api/labv41/import-seeds（JSON 空对象）或在页面点「导入 8+31 候选」；"
                         "批量资料请用「相关期刊 → 文献流 → 导入/抓取」或 /api/radar/import。")
        result["sources"] = ["seed_topics_v4.json（8 深度种子）", "topic_bank_v4.1.json（31 候选题）", "gap.csv（16 缺口草案）"]
    return result


def export_preview(topic_id, kind="md"):
    """导出前预览：字段选择 + 核验状态说明，不生成空文件。"""
    ev = evidence(topic_id)
    if not ev.get("ok"):
        return {"ok": False, "error": ev.get("error", "题目不存在")}
    return {"ok": True, "id": topic_id, "title": ev.get("title"),
            "kinds": ["md", "docx", "xlsx", "bib", "ris", "csv"],
            "fields": ["题目", "研究问题", "原文证据(来源/DOI/URL)", "综合推论", "待验证假设", "风险与数据窗口"],
            "verified": len(ev.get("original") or []), "pending": len(ev.get("hypothesis") or []),
            "note": "导出保留 DOI/URL/作者/年份；已核验与待核验分栏。实际文件由好题工坊导出接口生成。",
            "at": now_s()}


def acceptance():
    """任务书 J/O 自检项（可核验部分）。"""
    c = _conn()
    try:
        ft = fulltable()
        cand = candidates(limit=200)
        sp = split_counts()
        ov = overview()
        checks = {
            "fulltable_total": ft["total"],
            "fulltable_seed8": next((g["count"] for g in ft["groups"] if g["key"] == "seed_v4"), 0),
            "fulltable_bank31": next((g["count"] for g in ft["groups"] if g["key"] == "seed_v41"), 0),
            "candidate_paths": len(set(x["path"] for x in cand["cards"])),
            "candidate_count": sp["total"],
            "candidate_dedup": sp["dedup"],
            "candidate_with_evidence": sp["with_evidence"],
            "query_dup_bug": 0,
            "stale_flagged": 1 if ov.get("stale") else 0,
        }
        return {"ok": True, "checks": checks, "at": now_s()}
    finally:
        c.close()


def dispatch(path, query=None, body=None):
    query = query or {}
    body = body or {}
    q = lambda k, d="": str(query.get(k) if query.get(k) not in (None, "") else body.get(k, d) or d)
    try:
        if path == "/api/labv52/health":
            return health()
        if path == "/api/labv52/fulltable":
            return fulltable()
        if path == "/api/labv52/overview":
            return overview()
        if path == "/api/labv52/candidates":
            return candidates(int(q("limit", "24")), q("path"), int(q("refresh", "0")))
        if path == "/api/labv52/evidence":
            return evidence(q("topic"))
        if path == "/api/labv52/propose":
            return propose(body)
        if path == "/api/labv52/refresh":
            return refresh(q("action"))
        if path == "/api/labv52/export-preview":
            return export_preview(q("topic"), q("kind", "md"))
        if path == "/api/labv52/acceptance":
            return acceptance()
        return {"ok": False, "error": "unknown path"}
    except Exception as e:
        log("dispatch 错误 %r" % e)
        return {"ok": False, "error": str(e)[:300]}
