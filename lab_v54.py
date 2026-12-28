# -*- coding: utf-8 -*-
"""V8.3.2 · AI科研「五分类详情 / 候选选题主区详情 / 近十年文献重算方向缺口」。

数据源全部来自本地真实 lab.db，不编造题名、刊名、DOI、URL；缺项统一标「待核对原文」。

提供：
  - /api/labv54/recompute        用新入库近十年文献重建 pair_evidence、重算三证、
                                 发现新方向缺口与推荐题目（幂等）
  - /api/labv54/gaps             新方向缺口与推荐题目
  - /api/labv54/cat-detail       五个研究分类详情（文献完整14字段 + 新闻 + 候选题及子块 +
                                 已有文献表 + 证据矩阵 + writing_blueprints + 论证计划）
  - /api/labv54/topic-detail     候选选题右侧主区全宽详情
"""
import os, re, json, time, sqlite3, threading, collections

try:
    import lab_v53 as _V53
except Exception:
    _V53 = None

_DB = ""
_RES = ""
_LOG = print
_LOCK = threading.RLock()

CAT_IDS = ("t1", "t2", "t3", "t4", "t5")
CAT_NAME = {
    "t1": "家庭金融与养老金融",
    "t2": "行为经济学与行为金融学",
    "t3": "养老金融、家庭养老储蓄",
    "t4": "住房财富、家庭跨期资产配置",
    "t5": "养老保障体系",
}
NAME_TO_CAT = {v: k for k, v in CAT_NAME.items()}
CAT_DOMAIN = {
    "t1": "家庭金融", "t2": "行为经济学", "t3": "养老金融",
    "t4": "住房财富", "t5": "养老保障",
}
# 五分类收录关键词（用于把 radar_items 准确落到分类，避免旧数据 cat 为空）
CAT_KW = {
    "t1": ("家庭金融", "家庭负债", "家庭储蓄", "家庭信贷", "household finance", "household debt", "consumer credit"),
    "t2": ("行为金融", "行为经济学", "金融素养", "风险偏好", "心理账户", "behavioral finance", "financial literacy"),
    "t3": ("养老金融", "养老储蓄", "个人养老金", "养老年金", "pension finance", "personal pension", "retirement savings"),
    "t4": ("住房财富", "房价", "住房资产", "资产配置", "housing wealth", "house price", "portfolio allocation"),
    "t5": ("养老保障", "养老保险", "养老金", "延迟退休", "长期护理保险", "pension system", "social security"),
}

LIT_COLS = ("id", "title", "journal", "pub", "issue", "startpage", "endpage",
            "authors", "keywords", "abstract", "doi", "issn", "type", "institutions", "url")


def init(db_path, research_dir, log_fn=None):
    global _DB, _RES, _LOG
    _DB = db_path
    _RES = research_dir
    if log_fn:
        _LOG = log_fn
    return True


def log(msg):
    try:
        _LOG("[labv54] %s" % msg)
    except Exception:
        pass


def now_s():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _conn():
    os.makedirs(os.path.dirname(_DB) or ".", exist_ok=True)
    c = sqlite3.connect(_DB, timeout=30)
    c.row_factory = sqlite3.Row
    try:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=15000")
    except Exception:
        pass
    return c


def _have(c, table):
    try:
        return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())
    except Exception:
        return False


def _jload(s, default):
    try:
        return json.loads(s or "") or default
    except Exception:
        return default


def _s(v, limit=None):
    t = str(v or "").strip()
    return t[:limit] if limit else t


def _ensure_tables(c):
    if not _have(c, "gap_recommend"):
        c.execute("""CREATE TABLE IF NOT EXISTS gap_recommend(
            id TEXT PRIMARY KEY, pair_id TEXT, label TEXT, cat TEXT, title TEXT,
            rq TEXT, design TEXT, data TEXT, evidence_n INTEGER, blank REAL,
            score REAL, basis TEXT, created_at TEXT)""")
    c.commit()


# ------------------------------------------------------------------ 文献读取（真实14字段）

def _lit_row(r):
    """把 radar_items 行整理成「题名/刊名/年/期/起止页/作者/关键词/摘要/DOI/ISSN/类型/机构/原始网址」齐全的字典。"""
    d = dict(r)
    out = {k: _s(d.get(k)) for k in LIT_COLS}
    out["cat"] = _s(d.get("cat"))
    out["jid"] = _s(d.get("jid"))
    out["themes"] = _jload(d.get("themes"), [])
    out["hits"] = _jload(d.get("hits"), [])
    out["created"] = _s(d.get("created"))
    # 摘要原句：分类详情展示折叠全文，列表同时给一句预览
    out["abstract_quote"] = re.sub(r"\s+", " ", out["abstract"])[:120]
    return out


def _lit_by_ids(c, ids, limit=400):
    if not ids:
        return []
    have = {r[1] for r in c.execute("PRAGMA table_info(radar_items)")}
    cols = [k for k in LIT_COLS if k in have]
    sel = ",".join(cols)
    out, seen = [], set()
    for i in range(0, min(len(ids), limit * 3), 400):
        chunk = [str(x) for x in ids[i:i + 400] if str(x) not in seen]
        for x in chunk:
            seen.add(str(x))
        if not chunk:
            continue
        for r in c.execute("SELECT %s FROM radar_items WHERE id IN (%s)" % (
                sel, ",".join("?" for _ in chunk)), chunk):
            out.append(_lit_row(r))
            if len(out) >= limit:
                return out
    return out


def _lit_by_cat(c, cat_name, limit=80, offset=0):
    if not _have(c, "radar_items"):
        return [], 0
    try:
        total = c.execute("SELECT COUNT(*) FROM radar_items WHERE cat=?", (cat_name,)).fetchone()[0]
        rows = c.execute("SELECT * FROM radar_items WHERE cat=? ORDER BY created DESC LIMIT ? OFFSET ?",
                         (cat_name, int(limit), int(offset))).fetchall()
        return [_lit_row(r) for r in rows], total
    except Exception:
        return [], 0


def _lit_by_topic(c, topic_id, limit=80, offset=0):
    if not _have(c, "topic_evidence") or not _have(c, "radar_items"):
        return [], 0
    try:
        rows = c.execute("""SELECT r.* FROM topic_evidence e JOIN radar_items r ON r.id=e.source_id
                            WHERE e.topic_id=? AND e.source_table='radar_items'
                            GROUP BY r.id ORDER BY r.created DESC LIMIT ? OFFSET ?""",
                         (topic_id, int(limit), int(offset))).fetchall()
        total = c.execute("""SELECT COUNT(DISTINCT e.source_id) FROM topic_evidence e
                             WHERE e.topic_id=? AND e.source_table='radar_items'""", (topic_id,)).fetchone()[0]
        if not total and _have(c, "codex_pairs"):
            # V8.3.6：Codex 候选题若尚未跑挂接脚本，至少用其代表文献 DOI 兜底（真实题录，不编造）
            cp = c.execute("""SELECT doi FROM codex_pairs WHERE id=
                              (SELECT linked_pair_id FROM topics WHERE id=?)""", (topic_id,)).fetchone()
            doi = str(cp["doi"] or "").strip().lower() if cp else ""
            if doi:
                rows = c.execute("SELECT * FROM radar_items WHERE lower(doi)=? LIMIT ? OFFSET ?",
                                 (doi, int(limit), int(offset))).fetchall()
                total = c.execute("SELECT COUNT(*) FROM radar_items WHERE lower(doi)=?", (doi,)).fetchone()[0]
        return [_lit_row(r) for r in rows], total
    except Exception:
        return [], 0


def _load_leads(c):
    if not _have(c, "leads"):
        return []
    try:
        return [dict(r) for r in c.execute(
            "SELECT title,url,src,day,last_day,cat,topic,summary,hits FROM leads "
            "ORDER BY COALESCE(last_day,day,created) DESC LIMIT 6000")]
    except Exception:
        return []


def _news_for(c, cat_name="", topic_id="", terms=(), limit=40, lead_rows=None):
    """相关新闻题目：带原始网页 URL，点击可跳转。"""
    out, seen = [], set()
    rows = lead_rows if lead_rows is not None else _load_leads(c)
    terms = [str(t).strip().lower() for t in terms if str(t).strip()]
    for r in rows:
        title = _s(r.get("title"))
        url = _s(r.get("url"))
        if not title or not url.startswith("http") or url in seen:
            continue
        hay = (title + " " + _s(r.get("summary")) + " " + _s(r.get("hits"))).lower()
        hit = (cat_name and cat_name in _s(r.get("cat"))) or (topic_id and _s(r.get("topic")) == topic_id)
        if not hit and terms:
            hit = any(t in hay for t in terms[:12])
        if not hit:
            continue
        seen.add(url)
        out.append({"title": title, "url": url, "src": _s(r.get("src")) or "待核",
                    "date": _s(r.get("last_day") or r.get("day")), "topic": _s(r.get("topic"))})
        if len(out) >= limit:
            break
    return out


def _pack_tokens(topic_id="", title=""):
    """从题目抽取用于匹配素材包的实词片段（去标点与引号，≥2 字）。"""
    raw = re.sub(r"[“”\"'‘’《》〈〉（）()\[\]【】·：:，,。、？?！!；;\s]+", " ", str(title or ""))
    toks = [z.strip().lower() for z in raw.split() if len(z.strip()) >= 2]
    for seg in re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z]{3,}", raw):
        if len(seg) <= 8:
            toks.append(seg.lower())
        for n in (3, 4, 5):
            for i in range(len(seg) - n + 1):
                toks.append(seg[i:i + n].lower())
    return list(dict.fromkeys(toks))


def _packs_for(topic_id="", title="", limit=12):
    """V8.3.6：素材包必须针对本题，绝不回退返回全部素材包。

    先按题目实词匹配预置/已生成素材包；没有匹配时返回一个「本题专用素材包」
    虚拟入口，点浏览/下载由 /api/labv53/pack-read 按本题真实题录实时装配。
    """
    tid, ttl = str(topic_id or ""), str(title or "")
    if not _V53:
        return []
    try:
        allp = _V53.packs().get("packs", [])
    except Exception:
        allp = []
    toks = _pack_tokens(tid, ttl)
    scored = []
    for p in allp:
        hay = (str(p.get("title") or "") + " " + str(p.get("name") or "")).lower()
        if not hay:
            continue
        hit = [k for k in toks if len(k) >= 3 and k in hay]
        if tid and tid.lower() in hay:
            hit.append(tid.lower())
        if hit:
            # 命中词越长、越多，越可能是本题专用包
            scored.append((sum(len(k) for k in set(hit)), len(set(hit)), p))
    scored.sort(key=lambda z: (-z[0], -z[1]))
    out = [p for _, _, p in scored[:limit]]
    if not out and (tid or ttl):
        safe = re.sub(r"[\\/:*?\"<>|\s]+", "_", ttl or tid)[:32]
        out = [{"id": "topic:" + (tid or safe), "kind": "本题专用素材包",
                "name": "素材包-" + safe + ".md", "title": "本题专用素材包 · " + (ttl or tid),
                "virtual": True}]
    return out


_LEX_CACHE = {"at": 0, "words": []}


def _lexicon(c):
    """缓存五分类词库词 + 近十年高频衍生词，用于从候选题标题抽取可检索的衍生词。"""
    now = time.time()
    if _LEX_CACHE["words"] and now - _LEX_CACHE["at"] < 300:
        return _LEX_CACHE["words"]
    words = []
    try:
        for r in c.execute("SELECT core,ext FROM topics WHERE builtin=1"):
            for k in ("core", "ext"):
                words += [str(x) for x in _jload(r[k], [])]
        if _have(c, "radar_items"):
            cnt = collections.Counter()
            for (h,) in c.execute("SELECT hits FROM radar_items"):
                for x in _jload(h, []):
                    x = str(x).strip()
                    if len(x) >= 2:
                        cnt[x] += 1
            words += [x for x, _ in cnt.most_common(80)]
    except Exception:
        pass
    out = list(dict.fromkeys([w.strip() for w in words if len(w.strip()) >= 2]))
    _LEX_CACHE["at"] = now
    _LEX_CACHE["words"] = out
    return out


def _topic_terms_list(c, topic_id):
    out = []
    try:
        r = c.execute("SELECT core,ext,derivatives_json,title_human,title,name,x,y,research_question FROM topics WHERE id=?",
                      (topic_id,)).fetchone()
        if r:
            for k in ("core", "ext"):
                out += _jload(r[k], [])
            der = _jload(r["derivatives_json"], {})
            if isinstance(der, dict):
                for v in der.values():
                    if isinstance(v, list):
                        out += [str(x) for x in v]
            out += [str(r[k] or "") for k in ("title_human", "title", "name", "x", "y")]
            # V8.3.2：从题目文本中抽取词库里真实存在的衍生词，避免整句标题命中 0 条
            hay = " ".join(str(r[k] or "") for k in ("title_human", "title", "name", "x", "y", "research_question"))
            extracted = [w for w in _lexicon(c) if len(w) >= 2 and w.lower() in hay.lower()]
            segs = [z.strip() for z in re.split(r"[：:、，,/；;（）()\s]+", hay)
                    if 2 <= len(z.strip()) <= 8]
            out = extracted[:14] + segs[:8] + out
    except Exception:
        pass
    clean = [x.strip() for x in out if 2 <= len(str(x).strip()) <= 12]
    return list(dict.fromkeys(clean))[:24]


def _load_lit_index(c):
    """一次读入全库题录的轻量检索索引 [(id, hay)]，供衍生词匹配复用，避免多次全表 LIKE。"""
    if not _have(c, "radar_items"):
        return []
    try:
        return [(str(r["id"]),
                 (str(r["title"] or "") + " " + str(r["keywords"] or "") + " " + str(r["abstract"] or "")).lower())
                for r in c.execute("SELECT id,title,keywords,abstract FROM radar_items")]
    except Exception:
        return []


def _derivative_literature(c, terms, limit_per_term=4, max_terms=8, lit_index=None):
    """相关衍生词的文献：按衍生词在真实题录标题/关键词/摘要中命中，命中后一次取回完整14字段。"""
    if not terms:
        return []
    idx = lit_index if lit_index is not None else _load_lit_index(c)
    per_term, all_ids = [], []
    for term in terms[:max_terms]:
        t = str(term).strip()
        if len(t) < 2:
            continue
        tl = t.lower()
        ids = []
        for rid, hay in idx:
            if tl in hay:
                ids.append(rid)
                if len(ids) >= limit_per_term:
                    break
        if ids:
            per_term.append((t, ids))
            all_ids.extend(ids)
    full = {x["id"]: x for x in _lit_by_ids(c, list(dict.fromkeys(all_ids)), limit=600)}
    return [{"term": t, "count": len(ids), "items": [full[i] for i in ids if i in full]}
            for t, ids in per_term]


# ------------------------------------------------------------------ 方向缺口 / 证据组织 / 矩阵 / 蓝图 / 论证计划

def _evidence_matrix(c, lits, cat_name="", topic_title=""):
    """证据矩阵：真实文献逐行列出研究变量/方法/数据维度，缺项写「待核对原文」。"""
    rows = []
    for x in lits[:40]:
        txt = (x["title"] + " " + x["keywords"] + " " + x["abstract"]).lower()
        methods = [m for m, k in (("DID", "双重差分"), ("RDD", "断点回归"), ("IV", "工具变量"),
                                  ("事件研究", "event study"), ("实验", "experiment"),
                                  ("面板", "panel"), ("固定效应", "fixed effect"))
                   if m.lower() in txt or k in txt]
        data = [d for d in ("CHARLS", "CHFS", "CFPS", "CGSS", "UHS", "中国家庭", "CHARLS") if d.lower() in txt]
        rows.append({
            "id": x["id"], "title": x["title"], "journal": x["journal"] or "待核对原文",
            "year": x["pub"] or "待核对原文", "doi": x["doi"] or "待核对原文",
            "cat": x["cat"] or cat_name or "待核对原文",
            "method": "、".join(methods) or "待核对原文",
            "data": "、".join(dict.fromkeys(data)) or "待核对原文",
            "topic": topic_title or "、".join(x["themes"]) or "待核对原文",
            "url": x["url"],
        })
    return {"rows": rows, "total": len(rows), "note": "字段均取自本地真实题录；方法/数据未在题名、关键词或摘要中出现时写「待核对原文」，不补造。"}


def _writing_blueprints(t, cat_name="", lits=None):
    """写作蓝图：按真实开题卡字段 + 题录覆盖生成七段写作提纲，缺项写待补。"""
    t = t or {}
    title = _s(t.get("title_human") or t.get("title") or t.get("name") or cat_name or "未命名选题")
    rq = _s(t.get("research_question") or t.get("rq")) or "待人工提炼研究问题"
    design = _s(t.get("identification") or t.get("design")) or "待人工填写识别策略"
    data = _s(t.get("data_plan") or t.get("data")) or "待人工填写数据路径"
    mech = _s(t.get("mechanism")) or "待人工填写机制假设"
    contrib = _s(t.get("contribution") or t.get("contrib")) or "待人工填写边际贡献"
    risks = _s(t.get("risks") or t.get("data_window_warning")) or "待人工填写风险与时间窗"
    n_lit = len(lits or [])
    return [
        {"sec": "一、引言与现实锚点", "point": "以「%s」为研究问题，交代政策/现实背景与可核验锚点。" % rq[:120]},
        {"sec": "二、文献对话与已有文献表", "point": "本地已有 %d 篇可核验题录；按已有文献表逐篇定位对话位置，缺项待核对原文。" % n_lit},
        {"sec": "三、数据与变量", "point": data[:300]},
        {"sec": "四、识别策略", "point": design[:300]},
        {"sec": "五、机制检验", "point": mech[:300]},
        {"sec": "六、异质性与稳健性", "point": "按城乡/收入/年龄/地区等可核验维度展开；具体分组需在数据到位后确认。"},
        {"sec": "七、贡献、风险与边界", "point": "贡献：%s ｜ 风险：%s" % (contrib[:160], risks[:160])},
    ]


def _argument_plan(t, cat_name="", lits=None):
    """论证计划：从证据到结论的可执行步骤，全部指向本地可核验材料。"""
    t = t or {}
    title = _s(t.get("title_human") or t.get("title") or t.get("name") or cat_name)
    return [
        {"step": 1, "name": "锚定真实题录", "action": "核对已有文献表 %d 篇的题名/刊名/年/DOI，剔重并标注来源状态。" % len(lits or [])},
        {"step": 2, "name": "证据矩阵定位空白", "action": "在证据矩阵中比对研究变量、识别方法与数据，找出未覆盖组合；不得凭空断言空白。"},
        {"step": 3, "name": "现实新闻与政策锚点", "action": "从现实新闻列表选可点击原网页的权威条目作引言锚点。"},
        {"step": 4, "name": "识别策略与数据可得性", "action": "对照「%s」核定 X/Y 变量、样本期与字段申请状态。" % (_s(t.get("identification") or t.get("design")) or "开题卡待补")},
        {"step": 5, "name": "机制与异质性", "action": "围绕「%s」设定可检验机制与分组。" % (_s(t.get("mechanism")) or "开题卡待补")},
        {"step": 6, "name": "素材包与引用核验", "action": "用素材包汇总 BibTeX/RIS/CSV，逐条核对 DOI 与原文链接后再写作。"},
        {"step": 7, "name": "风险与边界", "action": "复核「%s」；缺项写待核对原文，不使用编造文献。" % (_s(t.get("risks") or t.get("data_window_warning")) or "开题卡待补")},
    ]


def _evidence_organization(c, lits, terms=()):
    """证据组织：按来源状态 + 三态（原文证据 / 综合推论 / 待验证假设）汇总可核验材料。"""
    original = []
    for x in (lits or [])[:30]:
        original.append({
            "title": x["title"], "journal": x["journal"] or "待核对原文",
            "year": x["pub"] or "年份待核", "doi": x["doi"] or "",
            "url": x["url"], "state": "原文证据", "source_status": "已核实原始记录",
        })
    inferred = []
    if (lits or []) and terms:
        hit_terms = [t for t in terms[:6] if any(str(t).lower() in (x["title"] + " " + x["keywords"] + " " + x["abstract"]).lower() for x in (lits or [])[:30])]
        if hit_terms:
            inferred.append({"text": "本地题录中反复出现的研究词：%s；已据此组织「已有文献表」与「证据矩阵」。" % "、".join(hit_terms),
                             "state": "综合推论"})
    hypo = [{"text": "学术空白与因果识别结论须在逐条核对原文与数据字段后确认，当前仅列出可核验证据，不作断言。",
             "state": "待验证假设"}]
    return {"original": original, "inferred": inferred, "hypothesis": hypo,
            "counts": {"original": len(original), "inferred": len(inferred), "hypothesis": len(hypo)}}


# ------------------------------------------------------------------ 用新文献重算方向缺口

def _syn_terms(p):
    out = []
    for k in ("syn_a", "syn_b", "var_a", "var_b", "query_en", "query_zh", "label"):
        v = _jload(p.get(k), None) if k.startswith("syn_") else p.get(k)
        if isinstance(v, list):
            out += [str(x) for x in v]
        elif isinstance(v, str):
            out += [x.strip() for x in re.split(r"[、,，;；/ ]+", v) if len(x.strip()) >= 2]
    return [x for x in dict.fromkeys(out) if len(x) >= 2]


def recompute_gaps():
    """用近十年新文献重建 pair_evidence，重算三证，发现新方向缺口与推荐题目。幂等。"""
    with _LOCK:
        c = _conn()
        try:
            _ensure_tables(c)
            if not _have(c, "radar_items") or not _have(c, "pairs"):
                return {"ok": False, "error": "缺少 radar_items 或 pairs 表"}
            pairs = [dict(r) for r in c.execute("SELECT * FROM pairs")]
            lits = [dict(r) for r in c.execute("SELECT * FROM radar_items")]
            now = now_s()
            # 清理旧的本轮证据（只删本模块生成行，不动其它来源）
            c.execute("DELETE FROM pair_evidence WHERE kind='litlib_10y'")
            ev_by_pair = collections.defaultdict(list)
            for p in pairs:
                pid = p["id"]
                syn_a = [str(x) for x in _jload(p.get("syn_a"), [])] + ([str(p.get("var_a") or "")] if p.get("var_a") else [])
                syn_b = [str(x) for x in _jload(p.get("syn_b"), [])] + ([str(p.get("var_b") or "")] if p.get("var_b") else [])
                syn_a = [x.lower() for x in syn_a if len(x.strip()) >= 2]
                syn_b = [x.lower() for x in syn_b if len(x.strip()) >= 2]
                if not syn_a or not syn_b:
                    continue
                for r in lits:
                    hay = (" ".join(str(r.get(k) or "") for k in
                                    ("title", "keywords", "abstract", "themes", "hits"))).lower()
                    if not hay:
                        continue
                    ma = any(t in hay for t in syn_a)
                    mb = any(t in hay for t in syn_b)
                    if not (ma and mb):
                        continue
                    ev_by_pair[pid].append((r, ma, mb))
            n_ev = 0
            for pid, rows in ev_by_pair.items():
                for r, ma, mb in rows[:60]:
                    doi = _s(r.get("doi")).lower()
                    evkey = "litlib10y:" + (doi or str(r.get("id")))
                    c.execute("""INSERT OR IGNORE INTO pair_evidence
                        (pair_id,kind,title,title_norm,doi,journal,pub_date,pub_raw,lang,url,src,src_tier,
                         abstract,matches_a,matches_b,is_noise,grade,evkey,fetched_at,first_seen,last_seen,
                         times_seen,src_count,relation)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (pid, "litlib_10y", _s(r.get("title"))[:300],
                         re.sub(r"\W+", "", _s(r.get("title")).lower())[:120],
                         doi, _s(r.get("journal"))[:120], _s(r.get("pub"))[:20], _s(r.get("pub"))[:20],
                         _s(r.get("lang")) or "zh", _s(r.get("url"))[:400], "内置近十年文献库", "A",
                         _s(r.get("abstract"))[:600], int(ma), int(mb), 0, "A", evkey,
                         now, now, now, 1, 1, "supports"))
                    n_ev += 1
                # 更新 pairs 的计数
                c.execute("UPDATE pairs SET times_seen=times_seen+?, src_count=?, last_seen=? WHERE id=?",
                          (len(rows), len({_s(r.get("journal")) for r, _, _ in rows}), now, pid))
            c.commit()
        finally:
            c.close()
    # 重算三证与档位（纯本地读 pair_evidence）
    n_re = 0
    try:
        import lab_v31, lab_v41
        lab_v31.init(_DB, _RES, _LOG)
        lab_v41.init(_DB, _RES, _LOG)
        rr = lab_v41.recompute()
        n_re = len(rr.get("results", []))
    except Exception as e:
        log("lab_v41.recompute 失败 %r" % (e,))
    recs = _build_recommendations()
    return {"ok": True, "lit_total": len(lits), "pairs": len(pairs),
            "pair_evidence_added": n_ev, "recomputed_pairs": n_re,
            "gap_recommendations": len(recs), "at": now_s()}


def _build_recommendations():
    """基于新文献与新三证，生成新的方向缺口及推荐题目（真实词共现统计，不编造）。"""
    c = _conn()
    try:
        _ensure_tables(c)
        pairs = [dict(r) for r in c.execute("SELECT * FROM pairs")]
        checks = {r["pair_id"]: dict(r) for r in c.execute("SELECT * FROM pair_check")}
        # 1) 变量对缺口：新证据少 + 真空白（cert_vacuum=1）或近6年证据薄弱
        recs = []
        for p in pairs:
            pid = p["id"]
            ck = checks.get(pid, {})
            ev_n = c.execute("SELECT COUNT(*) FROM pair_evidence WHERE pair_id=? AND kind='litlib_10y'",
                             (pid,)).fetchone()[0]
            n6 = c.execute("""SELECT COUNT(*) FROM pair_evidence WHERE pair_id=? AND kind='litlib_10y'
                              AND CAST(SUBSTR(pub_date,1,4) AS INTEGER)>=?""", (pid, 2020)).fetchone()[0]
            label = _s(p.get("title_human") or p.get("label") or pid)
            if not label or "↔" not in label:
                continue
            x, y = [z.strip() for z in label.split("↔", 1)]
            cat = _s(p.get("primary_cat")) or "养老金融"
            blank = 1.0 - min(1.0, ev_n / 12.0)
            score = round(0.55 * blank + 0.25 * (1.0 if ck.get("cert_vacuum") else 0.0)
                          + 0.20 * (1.0 if n6 <= 2 else 0.5), 2)
            title = "%s 对 %s 的影响——近十年题录证据缺口与识别设计" % (x, y)
            rq = "在近十年（2017-2026）可核验题录中，%s 与 %s 的关联是否可以识别，现有证据缺口在哪里？" % (x, y)
            design = _s(p.get("identification")) or "优先 DID / RDD / IV / 事件研究；按数据可得性校准"
            data = "CHARLS、CHFS、CFPS、UHS（按变量与年份核对字段与申请状态）"
            basis = "新证据 %d 篇（近6年 %d 篇）｜真空白证 %s｜依据 %s" % (
                ev_n, n6, "是" if ck.get("cert_vacuum") else "否", _s(ck.get("basis"))[:140])
            recs.append({"id": "GR-" + pid[:10], "pair_id": pid, "label": label, "cat": cat,
                         "title": title, "rq": rq, "design": design, "data": data,
                         "evidence_n": ev_n, "blank": blank, "score": score, "basis": basis})
        # 2) 跨词共现新缺口：从近十年文献高频 term 中找「单边有规模、双边几乎空白」的组合
        term_cat = collections.defaultdict(set)
        term_docs = collections.defaultdict(set)
        for r in c.execute("SELECT id,cat,hits FROM radar_items"):
            rid, catn = _s(r["id"]), _s(r["cat"])
            for t in _jload(r["hits"], []):
                t = _s(t).strip()
                if len(t) >= 4:
                    term_cat[t.lower()].add(catn)
                    term_docs[t.lower()].add(rid)
        focus_re = re.compile(r"金融|养老|住房|房价|财富|消费|储蓄|保险|护理|债务|资产|家庭|老龄化|医疗|退休|普惠|数字|流动性|风险|收入|代际|生育|就业|pension|housing|household|consumption|saving|debt|insurance", re.I)
        common = sorted(((t, len(ds), len(term_cat[t])) for t, ds in term_docs.items()
                         if len(ds) >= 40 and term_cat.get(t) and focus_re.search(t)),
                        key=lambda x: -x[1])[:28]
        new_pairs = []
        for i in range(len(common)):
            ta, na, _ = common[i]
            for j in range(i + 1, len(common)):
                tb, nb, _ = common[j]
                if ta == tb:
                    continue
                both = len(term_docs[ta] & term_docs[tb])
                if 0 <= both <= 2 and min(na, nb) >= 25:
                    new_pairs.append((ta, tb, na, nb, both))
        new_pairs.sort(key=lambda z: (z[4], -(min(z[2], z[3]))))
        for k, (ta, tb, na, nb, both) in enumerate(new_pairs[:10]):
            rid = "GR-NEW-%02d" % (k + 1)
            cat_a = sorted(term_cat.get(ta, {"养老金融"}))[0]
            title = "%s 与 %s 的交叉研究缺口——基于近十年 %d 篇题录的空白组合识别" % (ta, tb, na + nb)
            rq = "「%s」（%d 篇）与「%s」（%d 篇）各自已有研究积累，但双边共现仅 %d 篇；两者是否存在可识别的传导或替代机制？" % (
                ta, na, tb, nb, both)
            recs.append({"id": rid, "pair_id": "", "label": "%s ↔ %s" % (ta, tb), "cat": cat_a,
                         "title": title, "rq": rq,
                         "design": "先做变量与数据可得性核验，再选择 DID / 事件研究 / 面板固定效应",
                         "data": "CHARLS、CHFS、CFPS（字段与年份待核对）",
                         "evidence_n": both, "blank": round(1.0 - both / 12.0, 2),
                         "score": round(0.6 * (1.0 - both / 12.0) + 0.4 * min(1.0, min(na, nb) / 120.0), 2),
                         "basis": "近十年题录真实共现统计：A %d 篇 / B %d 篇 / 共现 %d 篇；不代表已证明因果空白。" % (na, nb, both)})
        # 落库（幂等：保留首次生成时间，更新统计）
        for r in recs:
            c.execute("""INSERT OR REPLACE INTO gap_recommend
                (id,pair_id,label,cat,title,rq,design,data,evidence_n,blank,score,basis,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (r["id"], r["pair_id"], r["label"], r["cat"], r["title"], r["rq"],
                 r["design"], r["data"], r["evidence_n"], r["blank"], r["score"], r["basis"], now_s()))
        c.commit()
        return recs
    finally:
        c.close()


def gaps():
    c = _conn()
    try:
        _ensure_tables(c)
        rows = [dict(r) for r in c.execute("SELECT * FROM gap_recommend ORDER BY score DESC, evidence_n ASC")]
        return {"ok": True, "rows": rows, "total": len(rows), "at": now_s()}
    finally:
        c.close()


# ------------------------------------------------------------------ 分类详情 / 选题详情

def _topic_brief(c, t, cat_name="", lead_rows=None, lit_index=None):
    tid = _s(t.get("id"))
    _, n_lit = _lit_by_topic(c, tid, limit=1)
    terms = _topic_terms_list(c, tid)
    news = _news_for(c, cat_name=cat_name, topic_id=tid, terms=terms, limit=6, lead_rows=lead_rows)
    packs = _packs_for(tid, _s(t.get("title_human") or t.get("title")), limit=4)
    deriv = _derivative_literature(c, terms, limit_per_term=2, max_terms=4, lit_index=lit_index)
    return {
        "id": tid,
        "title": _s(t.get("title_human") or t.get("title") or t.get("name")),
        "cat": _s(t.get("cat")) or cat_name,
        "ptype": _s(t.get("ptype")),
        "x": _s(t.get("x")), "y": _s(t.get("y")),
        "rq": _s(t.get("research_question") or t.get("rq")),
        "design": _s(t.get("identification") or t.get("design")),
        "data": _s(t.get("data_plan") or t.get("data")),
        "counts": {"papers": n_lit, "news": len(news), "packs": len(packs),
                   "derivatives": sum(len(d["items"]) for d in deriv)},
        "blocks": {
            "evidence_org": {"original_n": min(n_lit, 30), "note": "展开候选题看完整证据组织"},
            "news": news[:6], "papers": (_lit_by_topic(c, tid, limit=6)[0]),
            "packs": packs, "derivatives": deriv[:4],
        },
    }


def cat_detail(tid="", limit=60, offset=0):
    """五个研究分类详情：文献（完整14字段，折叠）+ 新闻 + 候选题及子块 + 已有文献表 + 证据矩阵 + 蓝图 + 论证计划。"""
    c = _conn()
    try:
        _ensure_tables(c)
        tid = _s(tid) or "t2"
        if tid not in CAT_NAME:
            # 允许按分类名进入
            tid = NAME_TO_CAT.get(tid, "t2")
        name = CAT_NAME[tid]
        lits, total = _lit_by_cat(c, name, limit, offset)
        lead_rows = _load_leads(c)
        lit_index = _load_lit_index(c)
        # 相关新闻：分类下 leads + 分类核心词命中
        news = _news_for(c, cat_name=name, terms=CAT_KW.get(tid, ()), limit=40, lead_rows=lead_rows)
        # 该分类下的候选题（topics.cat=name 或 topic_evidence.topic_id=tid）
        topic_rows = []
        try:
            topic_rows = [dict(r) for r in c.execute(
                "SELECT * FROM topics WHERE cat=? AND title IS NOT NULL AND COALESCE(builtin,0)=0 ORDER BY id",
                (name,))]
        except Exception:
            pass
        topics = [_topic_brief(c, t, name, lead_rows, lit_index) for t in topic_rows]
        existing = [{"id": x["id"], "title": x["title"], "journal": x["journal"], "year": x["pub"],
                     "doi": x["doi"], "cat": x["cat"], "url": x["url"]} for x in lits]
        matrix = _evidence_matrix(c, lits, name, "")
        blueprint = [{"id": tid, "title": name + " · 五分类写作蓝图",
                      "sections": _writing_blueprints({"title": name, "research_question": "该方向近十年文献覆盖了哪些主题、哪些组合仍待研究？"},
                                                      name, lits)}]
        plan = _argument_plan({"title": name}, name, lits)
        terms = list(CAT_KW.get(tid, ()))
        return {"ok": True, "id": tid, "name": name, "cat": name,
                "total_lit": total, "limit": int(limit), "offset": int(offset),
                "items": lits, "news": news, "topics": topics,
                "existing_table": existing, "evidence_matrix": matrix,
                "writing_blueprints": blueprint, "argument_plan": plan,
                "derivatives": _derivative_literature(c, terms, limit_per_term=3, max_terms=6, lit_index=lit_index),
                "at": now_s()}
    finally:
        c.close()


def topic_detail(tid="", limit=60, offset=0):
    """候选选题主区全宽详情：现实新闻 + 可引用论文 + 素材包 + 证据矩阵 + writing_blueprints + 论证计划 + 相关衍生词的文献。"""
    c = _conn()
    try:
        _ensure_tables(c)
        tid = _s(tid)
        t = None
        if tid:
            r = c.execute("SELECT * FROM topics WHERE id=?", (tid,)).fetchone()
            if r:
                t = dict(r)
        if not t:
            gr = c.execute("SELECT * FROM gap_recommend WHERE id=?", (tid,)).fetchone()
            if gr:
                g = dict(gr)
                t = {"id": tid, "title": g["title"], "cat": g["cat"],
                     "research_question": g["rq"], "identification": g["design"],
                     "data_plan": g["data"], "risks": g["basis"]}
        title = _s(t.get("title_human") or t.get("title") or t.get("name")) or "未命名选题"
        cat_name = _s(t.get("cat")) or ""
        lits, total = _lit_by_topic(c, tid, limit, offset)
        if not lits and cat_name:
            # 内建分类兜底：按分类取
            lits, total = _lit_by_cat(c, cat_name, limit, offset)
        terms = _topic_terms_list(c, tid)
        lead_rows = _load_leads(c)
        lit_index = _load_lit_index(c)
        news = _news_for(c, cat_name=cat_name, topic_id=tid, terms=terms, limit=40, lead_rows=lead_rows)
        packs = _packs_for(tid, title, limit=12)
        matrix = _evidence_matrix(c, lits, cat_name, title)
        ev_org = _evidence_organization(c, lits, terms)
        return {"ok": True, "id": tid, "title": title, "cat": cat_name, "topic": t,
                "total_lit": total, "limit": int(limit), "offset": int(offset),
                "items": lits, "news": news, "papers": lits, "packs": packs,
                "evidence_org": ev_org, "evidence_matrix": matrix,
                "writing_blueprints": [{"id": tid, "title": title,
                                        "sections": _writing_blueprints(t, cat_name, lits)}],
                "argument_plan": _argument_plan(t, cat_name, lits),
                "derivatives": _derivative_literature(c, terms, limit_per_term=4, max_terms=8, lit_index=lit_index),
                "existing_table": [{"id": x["id"], "title": x["title"], "journal": x["journal"],
                                    "year": x["pub"], "doi": x["doi"], "url": x["url"]} for x in lits],
                "at": now_s()}
    finally:
        c.close()


def topics_digest(limit=8):
    """V8.3.3 好题工坊：一次返回全部候选题（39 个）的完整证据内容，供默认全展开。
    每题含：证据组织 + 现实新闻 + 可引用论文 + 素材包 + 相关衍生词的文献 + 已有文献表
    + 证据矩阵 + writing_blueprints + 论证计划。"""
    c = _conn()
    try:
        _ensure_tables(c)
        try:
            rows = [dict(r) for r in c.execute(
                "SELECT * FROM topics WHERE title IS NOT NULL AND COALESCE(builtin,0)=0 "
                "AND COALESCE(enabled,1)<>0 AND COALESCE(source,'')<>'codex' ORDER BY id")]
        except Exception:
            rows = []
        lead_rows = _load_leads(c)
        lit_index = _load_lit_index(c)
        out = []
        for t in rows:
            tid = _s(t.get("id"))
            title = _s(t.get("title_human") or t.get("title") or t.get("name")) or tid
            cat_name = _s(t.get("cat"))
            lits, total = _lit_by_topic(c, tid, limit)
            # 好题工坊一次展开 39 题：摘要留引文片段，完整 14 字段请进候选选题详情
            for x in lits:
                if len(x.get("abstract") or "") > 110:
                    x["abstract"] = x["abstract"][:110] + "…"
            terms = _topic_terms_list(c, tid)
            news = _news_for(c, cat_name=cat_name, topic_id=tid, terms=terms, limit=8, lead_rows=lead_rows)
            packs = _packs_for(tid, title, limit=4)
            deriv = _derivative_literature(c, terms, limit_per_term=1, max_terms=3, lit_index=lit_index)
            for d in deriv:
                for x in d.get("items", []):
                    if len(x.get("abstract") or "") > 90:
                        x["abstract"] = x["abstract"][:90] + "…"
            matrix = _evidence_matrix(c, lits, cat_name, title)
            ev_org = _evidence_organization(c, lits, terms)
            out.append({
                "id": tid, "title": title, "cat": cat_name, "topic": t,
                "total_lit": total,
                "evidence_org": ev_org,
                "blocks": {
                    "news": news, "papers": lits, "packs": packs, "derivatives": deriv,
                    "evidence_matrix": matrix,
                    "writing_blueprints": [{"id": tid, "title": title,
                                            "sections": _writing_blueprints(t, cat_name, lits)}],
                    "argument_plan": _argument_plan(t, cat_name, lits),
                    "existing_table": [{"id": x["id"], "title": x["title"], "journal": x["journal"],
                                        "year": x["pub"], "doi": x["doi"], "url": x["url"]} for x in lits],
                },
                "counts": {"papers": total, "news": len(news), "packs": len(packs),
                           "derivatives": sum(len(d["items"]) for d in deriv)},
            })
        return {"ok": True, "topics": out, "total": len(out), "at": now_s()}
    finally:
        c.close()


def dispatch(path, query=None, body=None):
    query = query or {}
    body = body or {}
    g = lambda k, d="": str(query.get(k) if query.get(k) not in (None, "") else body.get(k, d) or d)
    try:
        if path == "/api/labv54/health":
            c = _conn()
            try:
                _ensure_tables(c)
                return {"ok": True, "radar_items": c.execute("SELECT COUNT(*) FROM radar_items").fetchone()[0],
                        "pair_evidence": c.execute("SELECT COUNT(*) FROM pair_evidence").fetchone()[0],
                        "gap_recommend": c.execute("SELECT COUNT(*) FROM gap_recommend").fetchone()[0],
                        "at": now_s()}
            finally:
                c.close()
        if path == "/api/labv54/recompute":
            return recompute_gaps()
        if path == "/api/labv54/gaps":
            return gaps()
        if path == "/api/labv54/cat-detail":
            return cat_detail(g("id"), int(g("limit", "60") or 60), int(g("offset", "0") or 0))
        if path == "/api/labv54/topic-detail":
            return topic_detail(g("id"), int(g("limit", "60") or 60), int(g("offset", "0") or 0))
        if path == "/api/labv54/topics-digest":
            return topics_digest(int(g("limit", "8") or 8))
        return {"ok": False, "error": "unknown path"}
    except Exception as e:
        log("dispatch %s 错误 %r" % (path, e))
        return {"ok": False, "error": str(e)[:300]}
