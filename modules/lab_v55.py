# -*- coding: utf-8 -*-
"""热榜助手 · AI 科研 V8.3.6「周期速览」= 本期新到文献的初筛值班表。

定位：只回答「这一期来了什么、哪些值得看」；不是文献库列表，也不是每周综述，
不生成三元组模板、不下文献真空/可写/分数结论（那些属于方向缺口页与每周综述）。

十条硬规则：
R1 时间基准只认入库时间 created（输出别名字段 harvested_at）；发表年只作副信息。
R2 只列本期新增，DOI 终身首次出现时上屏；0 新增明确写 0，绝不拿旧数据充数。
R3 归属按因变量所属域五类，页面只写中文名，不出现 rc_fam / rc_sec 内部码。
R4 去噪：期刊目录/征稿/启事/更正/书评/会议通知/编者按一律不进；只留研究性条目。
R5 三档 必读/可读/备查，按相关度排（X/Y 词、已登记 pair、实证设计、期刊层级），不按日期排。
R6 证据可点：DOI 可点、无 DOI 标「无 DOI·需人工核」、卡片底部「看原文 ↗」。
R7 摘要只做「原文引句 + 一句话中文转述（标『机译』）」，去 Abstract 前缀，截到句号。
R8 每类默认前 20 条 + 「展开其余 N 条」；全页每期上限 100 条。
R9 判定规则写成科研人员能读的话（页头 ? 图标），不放开发口径。
R10 抓取失败明说状态机（抓取中/成功/失败+重试），失败不得静默显示旧数据。
"""
import collections
import json
import os
import re
import sqlite3
import time

_BASE = os.path.dirname(os.path.abspath(__file__))
_DB = ""
_RES = ""
_LOG = print

CATS = ["家庭金融与养老金融", "行为经济学与行为金融学", "养老金融、家庭养老储蓄",
        "住房财富、家庭跨期资产配置", "养老保障体系"]
CAT_ALIAS = {
    "rc_fam": "家庭金融与养老金融", "rc_beh": "行为经济学与行为金融学",
    "rc_pen": "养老金融、家庭养老储蓄", "rc_hou": "住房财富、家庭跨期资产配置",
    "rc_sec": "养老保障体系", "家庭金融": "家庭金融与养老金融",
    "家庭养老金金融": "家庭金融与养老金融", "行为经济学 & 行为金融学": "行为经济学与行为金融学",
    "养老储蓄": "养老金融、家庭养老储蓄", "养老保障": "养老保障体系",
}
NOISE_RE = re.compile(
    r"(征稿|稿约|启事|更正|勘误|书评|会议通知|会议征文|编者按|目录|目次|卷首语|投稿须知|"
    r"\bcall for papers\b|\bcorrigendum\b|\berratum\b|\bbook review\b|\beditorial\b|"
    r"\btable of contents\b|\bfront matter\b|\bissue contents\b|\bannouncement\b)", re.I)
EMPIRICAL_RE = re.compile(
    r"(实证|双重差分|多期\s*did|\bdid\b|固定效应|事件研究|面板数据|回归|工具变量|断点回归|"
    r"\bempirical\b|\bdifference[- ]in[- ]differences\b|\bfixed effects?\b|"
    r"\bevent study\b|\bpanel data\b|\bregression\b|\binstrumental variable\b)", re.I)
TOP_TIER_RE = re.compile(r"^(Q1|1区|Q1\s*1区|顶级|权威|CSSCI|SSCI一区)", re.I)
DAY_RE = re.compile(r"20\d\d[-/年]\d{1,2}[-/月]\d{1,2}")


def init(db_path, research_dir, log_fn=None):
    global _DB, _RES, _LOG
    _DB, _RES = db_path, research_dir
    if log_fn:
        _LOG = log_fn
    try:
        c = _conn()
        try:
            c.execute("""CREATE TABLE IF NOT EXISTS digest_state(
                k TEXT PRIMARY KEY, v TEXT, updated_at TEXT)""")
            c.execute("""CREATE TABLE IF NOT EXISTS digest_seen(
                doi TEXT PRIMARY KEY, title TEXT, first_at TEXT, period TEXT)""")
            c.commit()
        finally:
            c.close()
    except Exception as e:
        log("digest tables 失败 %r" % e)
    return True


def log(msg):
    try:
        _LOG("[lab_v55] %s" % msg)
    except Exception:
        pass


def now_s():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _conn():
    c = sqlite3.connect(_DB, timeout=30)
    c.row_factory = sqlite3.Row
    return c


def _s(x):
    return str(x or "").strip()


def _have(c, t):
    try:
        return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone() is not None
    except Exception:
        return False


def _state_get(c, k, default=""):
    try:
        r = c.execute("SELECT v FROM digest_state WHERE k=?", (k,)).fetchone()
        return str(r["v"]) if r and r["v"] is not None else default
    except Exception:
        return default


def _state_set(c, k, v):
    c.execute("INSERT OR REPLACE INTO digest_state(k,v,updated_at) VALUES(?,?,?)", (k, str(v), now_s()))


def _norm_doi(s):
    d = _s(s).lower()
    d = re.sub(r"^https?://(dx\.)?doi\.org/", "", d)
    return d


def _norm_title(s):
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", _s(s)).lower()[:110]


def _cat_cn(raw):
    x = _s(raw)
    if x in CATS:
        return x
    if x in CAT_ALIAS:
        return CAT_ALIAS[x]
    for k, v in CAT_ALIAS.items():
        if k in x or x in k:
            return v
    for name in CATS:
        if name in x or x in name:
            return name
    return ""


def _clean_quote(abs_text, max_len=220):
    """R7：去 Abstract 前缀，截到句号/问号，绝不截在半个词上；截断加省略号。"""
    t = _s(abs_text)
    t = re.sub(r"^\s*Abstract\s*[:：\-–—]?\s*", "", t, flags=re.I)
    t = re.sub(r"\s+", " ", t)
    if not t:
        return ""
    # 优先取完整句子（中英文句号 / 问号 / 感叹号）
    m = re.search(r"^.{40,%d}[。！？.!?](?=\s|$)" % max_len, t)
    if m:
        return m.group(0)
    if len(t) <= max_len:
        return t
    cut = t[:max_len]
    # 回退到最近的句末标点，否则回退到最近空格/中文字符边界，绝不切半词
    p = max(cut.rfind("。"), cut.rfind("."), cut.rfind("！"), cut.rfind("?"), cut.rfind("？"))
    if p >= 40:
        return cut[:p + 1]
    sp = cut.rfind(" ")
    if sp >= 40:
        return cut[:sp] + "…"
    return cut + "…"


def _terms_and_pairs(c):
    """从五类词库 + 已登记 pair 取 X/Y 词，供 R5 相关度判定。"""
    cat_terms = collections.defaultdict(list)
    pair_terms = []
    try:
        if _have(c, "topics"):
            for r in c.execute("SELECT id,name,core,ext,x,y,cat,enabled FROM topics"):
                r = dict(r)
                if int(r.get("enabled") or 0) == 0:
                    continue
                cn = _cat_cn(r.get("cat")) or _cat_cn(r.get("name"))
                words = []
                for k in ("core", "ext"):
                    try:
                        words += [str(x).strip() for x in json.loads(r.get(k) or "[]") if str(x).strip()]
                    except Exception:
                        pass
                for k in ("x", "y"):
                    if len(_s(r.get(k))) >= 2:
                        words.append(_s(r.get(k)))
                if cn:
                    cat_terms[cn] += words
                if words and (len(_s(r.get("x"))) >= 2 and len(_s(r.get("y"))) >= 2):
                    pair_terms.append((_s(r["x"]) + " ↔ " + _s(r["y"]), [_s(r["x"]), _s(r["y"])]))
        if _have(c, "codex_pairs"):
            for r in c.execute("SELECT x,y,cat_primary,query_en FROM codex_pairs LIMIT 172"):
                r = dict(r)
                ws = [x for x in (_s(r.get("x")), _s(r.get("y"))) if len(x) >= 2]
                en = [z.strip().lower() for z in re.findall(r'"([^"]{3,})"', _s(r.get("query_en")))]
                cn = _cat_cn(r.get("cat_primary"))
                if ws:
                    pair_terms.append((ws[0] + " ↔ " + ws[-1], ws + en))
                if en:
                    pair_terms.append((ws[0] + " ↔ " + ws[-1] + "（英文）", en))
                if cn:
                    cat_terms[cn] += ws + en
    except Exception:
        pass
    out = {}
    for k, v in cat_terms.items():
        out[k] = list(dict.fromkeys(v))[:60]
    return out, pair_terms[:220]


def _score_item(x, cat_terms, pair_terms):
    """R5：V 词库命中 + D 已登记 pair + M 实证设计 + J 期刊层级 → 三档（不输出伪精度分数）。"""
    hay = (_s(x["title"]) + " " + _s(x["keywords"]) + " " + _s(x.get("abstract") or "")[:500]).lower()
    ct = cat_terms.get(_cat_cn(x["cat"]), [])
    hit = [w for w in ct if len(_s(w)) >= 2 and _s(w).lower() in hay][:6]
    pair_hit = []
    for label, ws in pair_terms:
        matched = [w for w in ws if len(_s(w)) >= 2 and _s(w).lower() in hay]
        if len(matched) >= 2 or (len(matched) == 1 and len(matched[0]) >= 12):
            pair_hit.append(label)
            if len(pair_hit) >= 2:
                break
    emp = bool(EMPIRICAL_RE.search(_s(x.get("method") or "") + " " + _s(x.get("abstract") or "")[:600]))
    topj = bool(TOP_TIER_RE.search(_s(x.get("tier") or ""))) or bool(TOP_TIER_RE.search(_s(x.get("journal") or "")))
    score = 0
    score += min(32, 10 * len(hit))
    score += 26 if pair_hit else 0
    score += 20 if emp else 0
    score += 16 if topj else 0
    score += 10 if _s(x.get("doi")) else 0
    score += 8 if _s(x.get("abstract")) else 0
    tier = "必读" if score >= 52 else ("可读" if score >= 40 else "备查")
    return tier, score, hit, pair_hit, emp, topj


def _card(x, tier, hit, pair_hit, emp, topj):
    doi = _norm_doi(x.get("doi"))
    pub_full = _s(x.get("pub"))
    pub_day = DAY_RE.search(pub_full)
    authors = _s(x.get("authors"))
    if authors and len(authors) > 120:
        authors = authors[:120] + " 等"
    url = _s(x.get("url"))
    if not url and doi:
        url = "https://doi.org/" + doi
    return {
        "id": x["id"], "tier": tier, "title": _s(x["title"]),
        "journal": _s(x["journal"]) or "刊名待核", "tier_j": _s(x.get("tier")),
        "pub": pub_day.group(0).replace("/", "-").replace("年", "-").replace("月", "-") if pub_day else (pub_full[:10] or "发表年待核"),
        "harvested_at": _s(x.get("created"))[:19],
        "volume_issue": " ".join(z for z in (_s(x.get("issue")),) if z),
        "pages": ("%s–%s" % (_s(x.get("startpage")), _s(x.get("endpage")))) if (x.get("startpage") or x.get("endpage")) else "",
        "authors": authors, "keywords": _s(x.get("keywords")),
        "doi": doi, "doi_url": ("https://doi.org/" + doi) if doi else "",
        "url": url, "cat": _cat_cn(x["cat"]),
        "hit_terms": hit, "pair": pair_hit[0] if pair_hit else "",
        "empirical": emp, "top_journal": topj,
        "quote": _clean_quote(x.get("abstract") or x.get("abstract_quote") or ""),
        "zh": "", "shturl": url,
    }


def _research_rows(c):
    """从 radar_items 取全量研究性候选（只看必要列，快）。"""
    if not _have(c, "radar_items"):
        return []
    try:
        return [dict(r) for r in c.execute(
            "SELECT id,cat,journal,tier,title,url,doi,pub,score,hits,vpair,created,"
            "issue,startpage,endpage,authors,keywords,abstract,method,issn,jid FROM radar_items "
            "ORDER BY created DESC")]
    except Exception:
        return []


def _is_research(x):
    """R4：去噪 + 研究性条目门槛（作者、卷期页或 DOI、摘要）。"""
    title = _s(x.get("title"))
    if not title or NOISE_RE.search(title):
        return False
    if len(title) < 8:
        return False
    has_author = bool(_s(x.get("authors")))
    has_ref = bool(_norm_doi(x.get("doi"))) or bool(_s(x.get("issue"))) or bool(_s(x.get("startpage")))
    has_abs = bool(_s(x.get("abstract")) or _s(x.get("abstract_quote")))
    return has_author and has_ref and has_abs


def _gap_notes(c, seen_dois, period_items, cat_terms, pair_terms, digest_cards):
    """底部「本期要点」3–5 条：只允许基于本期数据，不编造、不下真空结论。"""
    notes = []
    by_cat = collections.Counter(_cat_cn(x["cat"]) for x in period_items if _cat_cn(x["cat"]))
    if by_cat:
        top, n = by_cat.most_common(1)[0]
        notes.append("本期新增最多的方向：%s（%d 篇）" % (top, n))
    first_pairs = []
    for x in digest_cards:
        if x["pair"] and x["pair"] not in first_pairs:
            first_pairs.append(x["pair"])
        if len(first_pairs) >= 2:
            break
    notes.append("本期首次命中已登记 pair：%s" % ("、".join(first_pairs) if first_pairs else "0 个（需二次核实）"))
    # 本期仍为 0 篇的 pair：列前 5 个并提醒需二次核实（绝不宣称学术空白）
    zero_pairs = []
    hit_labels = {x["pair"] for x in digest_cards if x["pair"]}
    for label, _ in pair_terms:
        if label and label not in hit_labels and label not in zero_pairs:
            zero_pairs.append(label)
        if len(zero_pairs) >= 5:
            break
    if zero_pairs:
        notes.append("本期 0 篇的已登记 pair（需二次核实，非学术空白）：%s" % "；".join(zero_pairs))
    # 抓取缺口：本期未抓到的刊 + ISSN 缺失
    try:
        jids = set()
        if _have(c, "journal_issue"):
            for (j,) in c.execute("SELECT DISTINCT jid FROM journal_issue"):
                if j:
                    jids.add(str(j))
        got = {str(r["jid"]) for r in period_items if r.get("jid")}
        missed = sorted(jids - got)
        miss_issn = 0
        if _have(c, "radar_items"):
            miss_issn = c.execute("SELECT COUNT(DISTINCT jid) FROM radar_items WHERE COALESCE(issn,'')=''").fetchone()[0]
        if missed or miss_issn:
            notes.append("抓取缺口：本期 %d 本刊未抓到%s；ISSN 缺失 %d 刊" % (
                len(missed), ("（" + "、".join(missed[:5]) + "）") if missed else "", miss_issn))
    except Exception:
        pass
    return notes[:5]


def digest(force=False, cat=""):
    """R1–R10 完整实现；cat 非空时只返回该类展开用的最多 100 条（不推进水位）。"""
    c = _conn()
    try:
        init(_DB, _RES)
        rows = _research_rows(c)
        st = _state_get(c, "status", "idle")
        st_msg = _state_get(c, "status_msg", "")
        partial_error = (st_msg or "上次抓取中断") if st == "error" else ""
        if st == "running":
            return {"ok": True, "status": "running", "status_msg": st_msg or "抓取中…",
                    "at": now_s(), "cats": [], "total_new": 0, "notes": []}
        if not rows:
            return {"ok": True, "status": "empty", "error": "本地暂无可初筛的入库文献",
                    "at": now_s(), "cats": [], "total_new": 0, "notes": []}
        harvest_at = max(_s(r["created"])[:19] for r in rows if _s(r["created"]))
        last_harvest = _state_get(c, "last_harvest_at", "")
        last_data_at = _state_get(c, "last_data_at", harvest_at[:10])
        seen_dois = set()
        seen_titles = set()
        if _have(c, "digest_seen"):
            for r in c.execute("SELECT doi,title FROM digest_seen"):
                if r["doi"]:
                    seen_dois.add(str(r["doi"]).lower())
                if r["title"]:
                    seen_titles.add(str(r["title"]).lower())
        if not last_harvest:
            # 首次运行：把最近一次成功入库批次（最新 created 日期）作为本期，
            # 更早的 DOI 全部记为已见，绝不一上来把近十年全库当「本期新增」。
            last_day = harvest_at[:10]
            earlier = 0
            for r in rows:
                d = _s(r["created"])[:19]
                if d[:10] < last_day:
                    dk = _norm_doi(r["doi"]) or "title:" + _norm_title(r["title"])
                    if dk and dk not in seen_dois:
                        seen_dois.add(dk)
                        earlier += 1
            last_harvest = last_day + " 00:00:00"
            _state_set(c, "last_harvest_at", last_harvest)
            _state_set(c, "last_data_at", harvest_at[:10])
        # R8 展开「其余 N 条」：沿用本期起点，跳过已见去重（本期刚登记过），按相关度补齐
        low = _state_get(c, "period_start", last_harvest) if cat else last_harvest
        # R2：本期新增 = 入库时间 > 上次成功抓取 且 DOI 终身首次出现
        candidates = []
        for r in rows:
            d = _s(r["created"])[:19]
            if d <= low:
                continue
            if not cat:
                dk = _norm_doi(r["doi"])
                tk = _norm_title(r["title"])
                if (dk and dk in seen_dois) or (not dk and tk in seen_titles):
                    continue
            if not _is_research(r):
                continue
            candidates.append(r)
        # R4：剔除的单独计数（非研究条目）
        period_raw = [r for r in rows if _s(r["created"])[:19] > last_harvest]
        dropped_noise = len(period_raw) - len(candidates)
        cat_terms, pair_terms = _terms_and_pairs(c)
        scored = []
        for r in candidates:
            cn = _cat_cn(r["cat"])
            tier, score, hit, pair_hit, emp, topj = _score_item(r, cat_terms, pair_terms)
            scored.append((score, tier, hit, pair_hit, emp, topj, cn, r))
        scored.sort(key=lambda z: (-z[0], z[7]["created"]))
        # R8：每类先按相关度取前 20 条（保证五类都有代表、三档都能看见），
        # 余下名额按全库相关度补齐，全页每期硬上限 100 条。
        by_cat = collections.defaultdict(list)
        for row in scored:
            if row[6]:
                by_cat[row[6]].append(row)
        if cat:
            # R8「展开其余 N 条」：该类按相关度最多再给 100 条，不推进本期水位
            arr = [_card(row[7], row[1], row[2], row[3], row[4], row[5])
                   for row in by_cat.get(cat, [])[:100]]
            arr.sort(key=lambda z: ({"必读": 0, "可读": 1, "备查": 2}.get(z["tier"], 3), z["title"]))
            return {"ok": True, "status": "ok", "cat": cat, "items": arr,
                    "total": len(by_cat.get(cat, [])), "at": now_s()}
        chosen, used = [], set()
        for cn in CATS:
            for row in by_cat.get(cn, [])[:20]:
                chosen.append(row)
                used.add(id(row))
        for row in scored:
            if len(chosen) >= 100:
                break
            if id(row) not in used and row[6]:
                chosen.append(row)
                used.add(id(row))
        groups = collections.defaultdict(list)
        for score, tier, hit, pair_hit, emp, topj, cn, r in chosen:
            groups[cn].append(_card(r, tier, hit, pair_hit, emp, topj))
        cats_out = []
        for cn in CATS:
            arr = groups.get(cn, [])
            arr.sort(key=lambda z: ({"必读": 0, "可读": 1, "备查": 2}.get(z["tier"], 3), z["title"]))
            full = by_cat.get(cn, [])
            cnt = collections.Counter(row[1] for row in full)
            cats_out.append({"name": cn, "total": len(full),
                             "tiers": {"必读": cnt.get("必读", 0), "可读": cnt.get("可读", 0), "备查": cnt.get("备查", 0)},
                             "items": arr})
        # 本期要点基于本期真实新增（含未进前 100 的统计）
        period_items = [r for r in candidates]
        notes = _gap_notes(c, seen_dois, period_items, cat_terms, pair_terms,
                           [x for g in cats_out for x in g["items"]])
        by_cat_all = collections.Counter(_cat_cn(x["cat"]) for x in period_items if _cat_cn(x["cat"]))
        top_cat_name, top_cat_n = by_cat_all.most_common(1)[0] if by_cat_all else ("", 0)
        total_new = len(period_items)
        first_pairs = list(dict.fromkeys(x["pair"] for g in cats_out for x in g["items"] if x["pair"]))[:2]
        if total_new == 0:
            conclusion = "本期无新增，上次有数据 %s；同一 DOI 终身只在本期首次出现时上屏，不用旧数据充数。" % last_data_at
        else:
            conclusion = ("本期新增 %d 篇，%s类 %d 篇居首；%s" % (
                total_new, top_cat_name, top_cat_n,
                ("首次命中「%s」等已登记 pair。" % "、".join(first_pairs)) if first_pairs
                else "本期暂无首次命中的已登记 pair（需二次核实）。"))
        # 写入本期新见 DOI + 推进水位（仅成功返回后推进）
        if _have(c, "digest_seen") and candidates:
            c.executemany("INSERT OR IGNORE INTO digest_seen(doi,title,first_at,period) VALUES(?,?,?,?)",
                          [(_norm_doi(r["doi"]) or ("title:" + _norm_title(r["title"])),
                            _norm_title(r["title"]), now_s(), harvest_at[:10]) for r in candidates])
        _state_set(c, "last_harvest_at", harvest_at)
        _state_set(c, "period_start", last_harvest)
        _state_set(c, "last_data_at", harvest_at[:10])
        _state_set(c, "status", "idle")
        _state_set(c, "status_msg", "")
        c.commit()
        return {
            "ok": True, "status": "ok" if total_new else "empty",
            "period_from": last_harvest, "period_to": harvest_at,
            "harvested_at": harvest_at, "last_data_at": last_data_at,
            "total_new": total_new, "shown": sum(len(g["items"]) for g in cats_out),
            "dropped_noise": dropped_noise,
            "conclusion": conclusion, "notes": notes, "cats": cats_out,
            "rule_tip": "本页只列本期新入库的文献；每条都能点回原文；不在这里下缺口结论。",
            "partial_error": partial_error,
            "at": now_s(),
        }
    finally:
        c.close()


def set_status(status, msg=""):
    """抓取状态机入口：running / ok / error，由 app2 的抓取流程调用。"""
    try:
        c = _conn()
        try:
            init(_DB, _RES)
            _state_set(c, "status", str(status or "idle"))
            _state_set(c, "status_msg", str(msg or "")[:300])
            c.commit()
        finally:
            c.close()
    except Exception as e:
        log("set_status 失败 %r" % e)


def dispatch(path, query=None, body=None):
    query, body = query or {}, body or {}
    try:
        if path == "/api/labv55/digest":
            return digest(force=str(query.get("force") or "") in ("1", "true"),
                          cat=_s(query.get("cat") or body.get("cat")))
        if path == "/api/labv55/status":
            c = _conn()
            try:
                init(_DB, _RES)
                return {"ok": True, "status": _state_get(c, "status", "idle"),
                        "msg": _state_get(c, "status_msg", ""), "at": now_s()}
            finally:
                c.close()
        return {"ok": False, "error": "unknown path"}
    except Exception as e:
        log("dispatch %s 错误 %r" % (path, e))
        return {"ok": False, "error": str(e)[:300]}
