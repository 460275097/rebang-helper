# -*- coding: utf-8 -*-
"""热榜助手 · AI 科研 V5.3：素材包回归 / 来源状态 / 比较矩阵 / 分类计数

设计纪律：
1. 只读现有 lab.db / seed JSON / 用户素材包目录，不删改历史数据；唯一新增表是 literature_status。
2. 绝不生成论文、作者、期刊、DOI、引用。所有字段来自真实行；缺字段写「待核对原文」。
3. OpenAlex/Crossref 只复用既有真实元数据缓存与 DOI 链接；知网/万方/维普明确标注需合法授权。
4. 素材包按七段自动归类，并保留网址/DOI/发布时间/获取日期，便于追溯。
"""
import csv
import hashlib
import json
import os
import re
import sqlite3
import threading
import time
import urllib.parse

_BASE = os.path.dirname(os.path.abspath(__file__))
_DB = ""
_RES = ""
_LOG = print
_LOCK = threading.RLock()

SOURCE_STATES = [
    "已核实原始记录", "已核实 DOI", "已取得摘要", "已读取全文", "仅找到搜索结果", "无法核实",
]

_STOP = set("""研究 分析 影响 基于 证据 机制 效应 关系 中国 家庭 政策 问题 方法 数据 优化 发展
是否 如何 能否 什么 一个 进行 通过 以及 或者 比较 综述 框架 视角 实证 检验 探讨
养老 保险 资产 金融 储蓄 消费 住房 房价 医疗 青年 女性 缴费 投资 配置 保障 服务 参与
风险 冲击 负担 预期 制度 管理 的影响 与养老""".split())


def init(db_path, research_dir, log_fn=None):
    global _DB, _RES, _LOG
    _DB, _RES = db_path, research_dir
    if log_fn:
        _LOG = log_fn
    try:
        c = _conn()
        try:
            c.execute("""CREATE TABLE IF NOT EXISTS literature_status(
                lit_key TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                note TEXT DEFAULT '',
                updated_at TEXT
            )""")
            c.commit()
        finally:
            c.close()
    except Exception as e:
        log("init literature_status 失败 %r" % e)
    return True


def log(msg):
    try:
        _LOG("[lab_v53] %s" % msg)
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
        default = []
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


def _norm(s):
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", str(s or "")).lower()


def _lit_key(row):
    doi = str(row.get("doi") or "").strip().lower()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
    if doi:
        return "doi:" + doi
    t = _norm(row.get("title") or row.get("title_human") or row.get("name") or "")[:90]
    return "title:" + (t or hashlib.md5(str(row).encode("utf-8", "ignore")).hexdigest()[:10])


def _status_map():
    out = {}
    c = _conn()
    try:
        if _have(c, "literature_status"):
            for r in c.execute("SELECT lit_key,status,note,updated_at FROM literature_status"):
                out[r["lit_key"]] = dict(r)
    except Exception:
        pass
    finally:
        c.close()
    return out


def _default_status(row):
    src = str(row.get("src") or row.get("source") or "").lower()
    doi = str(row.get("doi") or "")
    abstract = str(row.get("abstract") or row.get("abstract_quote") or "")
    url = str(row.get("url") or "")
    if not str(row.get("title") or "").strip():
        return "无法核实"
    if doi and ("crossref" in src or "openalex" in src):
        return "已核实 DOI"
    if abstract.strip():
        return "已取得摘要"
    if url:
        return "仅找到搜索结果"
    return "无法核实"


def _with_status(row, smap=None):
    d = dict(row)
    d["lit_key"] = _lit_key(d)
    manual = (smap or {}).get(d["lit_key"])
    d["source_status"] = manual["status"] if manual else _default_status(d)
    d["status_note"] = manual["note"] if manual else "默认按本地字段推断，未做人工核验"
    d["status_manual"] = bool(manual)
    return d


def _safe_text(v, limit=500):
    return re.sub(r"\s+", " ", str(v or "")).strip()[:limit]


def _clean_doi(v):
    """把 DOI 字段规整成裸 DOI（去掉 https://doi.org/ 前缀），用于拼可点击链接。"""
    s = _safe_text(v, 200)
    s = re.sub(r"^https?://(dx\.)?doi\.org/", "", s, flags=re.I).strip()
    return s


def _lit_url(row):
    """文献题名的可点击跳转目标：原文 url > DOI 解析页 > Crossref 检索页（绝不编造 DOI）。"""
    url = _safe_text(row.get("url") or row.get("oa_url"), 400)
    if url.lower().startswith(("http://", "https://")):
        return url, ("原文链接" if "doi.org" not in url.lower() else "DOI 解析页")
    doi = _clean_doi(row.get("doi"))
    if doi:
        return "https://doi.org/" + doi, "DOI 解析页"
    title = _safe_text(row.get("title") or row.get("title_human"), 180)
    if title:
        # 没有 url 也没有 DOI：给一个真实的 Crossref 题名检索入口，不伪造 DOI / 原文
        return ("https://api.crossref.org/works?query.bibliographic="
                + urllib.parse.quote(title) + "&rows=5"), "题名检索（未提供 DOI / 原文）"
    return "", "无可用链接"


def _trace_fields(row):
    """来源可追溯的 8 个字段：题名/刊名/年/摘要原句/DOI/发布时间/原文/引用位置/获取日期。
       缺失一律写「待核」，绝不由 AI 编造；字段全部来自本地真实记录。"""
    r = row
    doi = _clean_doi(r.get("doi"))
    url, url_kind = _lit_url(r)
    abstract = _safe_text(r.get("abstract") or r.get("abstract_quote")
                          or r.get("abs_cached"), 500) or "待核（本地未存摘要原句）"
    return {
        "title": _safe_text(r.get("title") or r.get("title_human"), 300) or "题名待核",
        "journal": _safe_text(r.get("journal") or r.get("container_title") or r.get("src"), 160) or "刊名待核",
        "journal_no": _safe_text(r.get("issn") or r.get("journal_id") or r.get("volume_issue"), 80) or "待核",
        "year": _safe_text(r.get("pub_date") or r.get("pub") or r.get("year"), 40) or "年份待核",
        "abstract_quote": abstract,
        "doi": doi or "待核（本地未记录 DOI）",
        "pub_time": _safe_text(r.get("pub_date") or r.get("pub") or r.get("published"), 40) or "待核",
        "url": url, "url_kind": url_kind,
        "citation_loc": _safe_text(r.get("citation_location") or r.get("loc") or r.get("page"), 80) or "待核（页码/段落未从原文提取）",
        "fetched_at": _safe_text(r.get("created") or r.get("fetched_at") or r.get("fetched"), 40) or "待核",
    }


# ---------------------------------------------------------------- 研究分类计数与置顶

def _base_terms(t):
    """词库/开题卡里显式写出的词，优先使用，最可信。"""
    out = []
    for k in ("core", "ext"):
        for x in _jload(t.get(k), []):
            if isinstance(x, str) and len(x.strip()) >= 2:
                out.append(x.strip())
    for k in ("x", "y", "direction", "var_a", "var_b", "mechanism"):
        v = str(t.get(k) or "").strip()
        if len(v) >= 2:
            out.append(v)
    return out


def _candidate_terms(t):
    title = " ".join(str(t.get(k) or "") for k in
                     ("name", "title_human", "title", "research_question", "rq",
                      "design", "identification", "data_plan", "data"))
    out = []
    for run in re.findall(r"[\u4e00-\u9fff]{2,}|[A-Za-z]{4,}", title):
        for n in range(2, 7):
            for i in range(len(run) - n + 1):
                g = run[i:i + n]
                if g not in _STOP and not g.endswith(("的", "与", "和", "对", "在", "中", "是")):
                    out.append(g)
    return list(dict.fromkeys(out))


def _topic_terms(t, docs=None):
    """从显式词 + 标题候选中挑出真实资料里出现过的词，避免整句标题导致 0 命中。"""
    base = _base_terms(t)
    if not docs:
        seen, clean = set(), []
        for x in base + _candidate_terms(t):
            k = _norm(x)
            if k and k not in seen and len(k) >= 2:
                seen.add(k)
                clean.append(x)
            if len(clean) >= 12:
                break
        return clean
    texts = [_norm(" ".join(str(d.get(k) or "") for k in
                            ("title", "title_human", "summary", "abstract", "hits", "inds"))) for d in docs]
    n = max(1, len(texts))
    explicit = {_norm(x) for x in base}
    scored = []
    for x in dict.fromkeys(base + _candidate_terms(t)):
        k = _norm(x)
        if len(k) < 2:
            continue
        df = sum(1 for tx in texts if k in tx)
        if not df:
            continue
        if k not in explicit:
            # 自动候选必须够具体：>=3 字、命中不超过三成资料，防止「养老」把整库都算进去
            if len(k) < 3 or df > max(4, n * 0.30):
                continue
        scored.append((df * (1 + 0.35 * min(len(k), 8)), x))
    scored.sort(key=lambda z: (-z[0], -len(z[1])))
    chosen = []
    for _, x in scored:
        k = _norm(x)
        if any(k in _norm(c) for c in chosen):
            continue
        chosen.append(x)
        if len(chosen) >= 10:
            break
    return chosen or base[:10]


def _load_rows(c, table, limit=4000):
    if not _have(c, table):
        return []
    try:
        return [dict(r) for r in c.execute("SELECT * FROM %s LIMIT %d" % (table, limit))]
    except Exception:
        return []


def _hit_text(row, terms):
    text = " ".join(str(row.get(k) or "") for k in
                    ("title", "title_human", "name", "summary", "abstract", "abstract_quote", "inds", "hits"))
    n = _norm(text)
    return any(_norm(term) and _norm(term) in n for term in terms)


def _preset_pack_texts():
    root = os.path.join(_BASE, "material_packs")
    out = []
    if not os.path.isdir(root):
        return out
    for fn in os.listdir(root):
        if not fn.lower().endswith(".md"):
            continue
        try:
            txt = open(os.path.join(root, fn), encoding="utf-8", errors="ignore").read()[:12000]
            out.append({"title": fn, "summary": txt})
        except Exception:
            pass
    return out


_SIDE_CACHE = {"key": None, "data": None}


def _lead_gram_index(texts):
    """V8.3.6：给线索正文建 2–5 字字符 n-gram 倒排索引，让 178 个题目的
    词频/命中统计从 O(题目×候选词×线索) 降到 O(索引构建 + 集合并)，
    根治 /api/labv53/side 耗时 27 秒被代理 502 导致侧栏五分类置顶丢失的问题。"""
    idx = {}
    for i, tx in enumerate(texts):
        n = len(tx)
        if n < 2:
            continue
        seen = set()
        for k in range(2, 6):
            for p in range(n - k + 1):
                g = tx[p:p + k]
                if g in seen:
                    continue
                seen.add(g)
                s = idx.get(g)
                if s is None:
                    idx[g] = {i}
                else:
                    s.add(i)
    return idx


def side():
    """侧栏：五类目永远置顶（行为经济学第一），候选题按历史资料命中数排序。

    V8.3.2：文献数改为 SQL 精确统计（五分类按 radar_items.cat，候选题按
    topic_evidence 真实挂接），不再用 `_load_rows(..., 6000)` 截断后做关键词
    模糊命中——上万条内置文献曾被 6000 上限截断，导致侧栏数字与文献流不符。
    V8.3.6：倒排索引提速 + 结果短缓存，保证外网不 502、五分类永远置顶。
    """
    try:
        stamp = "%s:%s" % (round(os.path.getmtime(_DB), 2) if os.path.exists(_DB) else "0",
                           len(_preset_pack_texts()))
    except Exception:
        stamp = "0"
    if _SIDE_CACHE["key"] == stamp and _SIDE_CACHE["data"] is not None:
        return _SIDE_CACHE["data"]
    c = _conn()
    try:
        topics = []
        if _have(c, "topics"):
            topics = [dict(r) for r in c.execute("SELECT * FROM topics")]
        leads = _load_rows(c, "leads", 6000)
        cat_lit, te_lit = {}, {}
        if _have(c, "radar_items"):
            for r in c.execute("SELECT cat, COUNT(*) n FROM radar_items GROUP BY cat"):
                cat_lit[str(r[0] or "")] = int(r[1] or 0)
        if _have(c, "topic_evidence"):
            for r in c.execute("SELECT topic_id, COUNT(*) n FROM topic_evidence "
                               "WHERE source_table='radar_items' GROUP BY topic_id"):
                te_lit[str(r[0] or "")] = int(r[1] or 0)
    finally:
        c.close()
    pack_texts = _preset_pack_texts()
    lead_norm = [_norm(" ".join(str(r.get(k) or "") for k in
                                ("title", "title_human", "name", "summary", "abstract", "abstract_quote", "inds", "hits"))[:260])
                 for r in leads]
    pack_norm = [_norm(str(r.get("title") or "") + " " + str(r.get("summary") or "")[:12000])
                 for r in pack_texts]
    gram_idx = _lead_gram_index(lead_norm)
    n_leads = max(1, len(lead_norm))
    direct_idx, pending_idx = {}, {}
    for i, r in enumerate(leads):
        tid = str(r.get("topic") or "")
        direct_idx.setdefault(tid, set()).add(i)
        if not str(r.get("pool") or ""):
            pending_idx.setdefault(tid, set()).add(i)

    out = []
    for t in topics:
        tid = str(t.get("id") or "")
        builtin = int(t.get("builtin") or 0) == 1
        name = str(t.get("name") or t.get("title_human") or t.get("title") or tid)
        if builtin:
            # 与文献流五分类筛选口径完全一致
            name = {"t1": "家庭金融与养老金融", "t2": "行为经济学与行为金融学",
                    "t3": "养老金融、家庭养老储蓄", "t4": "住房财富、家庭跨期资产配置",
                    "t5": "养老保障体系"}.get(tid, name)
        if not name or name == tid:
            continue
        explicit = {_norm(x) for x in _base_terms(t)}
        scored = []
        for x in dict.fromkeys(_base_terms(t) + _candidate_terms(t)):
            k = _norm(x)
            if len(k) < 2:
                continue
            df = len(gram_idx.get(k, ()))
            if not df:
                # 显式词保留可追溯；自动词必须真实出现过
                if k not in explicit:
                    continue
            elif k not in explicit and (len(k) < 3 or df > max(4, n_leads * 0.30)):
                continue
            scored.append((df * (1 + 0.35 * min(len(k), 8)), x))
        scored.sort(key=lambda z: (-z[0], -len(z[1])))
        terms, term_keys = [], []
        for _, x in scored:
            k = _norm(x)
            if any(k in ck for ck in term_keys):
                continue
            terms.append(x)
            term_keys.append(k)
            if len(terms) >= 10:
                break
        if not terms:
            terms = _topic_terms(t, None)
            term_keys = [_norm(x) for x in terms]
        # 直接归入 + 历史关键词命中（同一条不重复），用倒排集合并
        dset = direct_idx.get(tid, set())
        hit = set()
        for k in term_keys:
            if not k:
                continue
            hit |= gram_idx.get(k, set())
        kw = len(hit - dset)
        kw_pending = len((hit - dset) - pending_idx.get(tid, set()))
        d = len(dset)
        lit = cat_lit.get(name, 0) if builtin else te_lit.get(tid, 0)
        pack_hit = sum(1 for tx in pack_norm if any(k and k in tx for k in term_keys))
        extra = d + kw + pack_hit     # 线索侧命中（正文小字 +N，不混进文献数）
        out.append({
            "id": tid, "name": name, "builtin": builtin, "pinned": builtin,
            "count": lit, "direct": d, "keyword": extra,
            "literature": lit, "pack_hit": pack_hit,
            "pending": len(pending_idx.get(tid, set())) + kw_pending,
            "countSource": "文献 %d 篇 · 直接归入线索 %d · 历史关键词命中 %d · 素材包命中 %d" % (lit, d, kw, pack_hit),
            "terms": terms[:8],
        })
    # 行为经济学置顶；其余内建类目随后；候选题按（线索+文献）降序
    out.sort(key=lambda x: (0 if "行为经济学" in x["name"] else (1 if x["pinned"] else 2),
                            -(x["count"] + min(x["literature"], 99)), x["name"]))
    weekly = sorted(out, key=lambda x: (-x["pending"], -x["count"]))[:14]
    res = {"ok": True, "topics": out, "weekly": weekly,
           "note": "五分类文献数按 radar_items.cat 精确统计，候选题按 topic_evidence 真实挂接统计；线索命中另计。",
           "at": now_s()}
    _SIDE_CACHE["key"], _SIDE_CACHE["data"] = stamp, res
    return res


# ---------------------------------------------------------------- 预置 / 生成素材包

def _pack_roots():
    return [
        (os.path.join(_BASE, "material_packs"), "预置素材包"),
        (os.path.join(_RES, "素材包"), "本地生成"),
    ]


def _pack_id(path):
    return hashlib.md5(os.path.abspath(path).encode("utf-8")).hexdigest()[:12]


def packs():
    out = []
    for root, kind in _pack_roots():
        if not os.path.isdir(root):
            continue
        for fn in os.listdir(root):
            if not fn.lower().endswith(".md"):
                continue
            p = os.path.join(root, fn)
            try:
                txt = open(p, encoding="utf-8", errors="ignore").read()
            except Exception:
                txt = ""
            title = ""
            for line in txt.splitlines()[:4]:
                if line.startswith("# "):
                    title = line[2:].strip().replace("素材包｜", "")
                    break
            out.append({"id": _pack_id(p), "kind": kind, "name": fn,
                        "title": title or fn[:-3], "size": os.path.getsize(p),
                        "created": time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(p)))})
    out.sort(key=lambda x: (x["kind"] != "预置素材包", x["name"]))
    return {"ok": True, "packs": out, "at": now_s()}


def pack_read(pid):
    pid = str(pid or "")
    # V8.3.6：按题目实时装配的专用素材包（候选选题详情 ③ 素材包入口）
    if pid.startswith("topic:"):
        tid = pid[6:]
        title = ""
        try:
            c = _conn()
            try:
                r = c.execute("SELECT title_human,title,name FROM topics WHERE id=?", (tid,)).fetchone()
                if r:
                    title = str(r["title_human"] or r["title"] or r["name"] or "")
            finally:
                c.close()
        except Exception:
            pass
        if not title:
            return {"ok": False, "error": "未找到该候选题的题名，无法装配专用素材包"}
        safe = re.sub(r"[^\w\u4e00-\u9fff-]", "", title)[:28] or "选题"
        base = os.path.join(_RES, "素材包")
        # 同一题目复用最近一次已落盘的专用包，避免重复生成
        if os.path.isdir(base):
            hits = sorted((f for f in os.listdir(base)
                           if f.startswith("素材包-" + safe + "-") and f.lower().endswith(".md")), reverse=True)
            if hits:
                p = os.path.join(base, hits[0])
                try:
                    md = open(p, encoding="utf-8", errors="ignore").read()
                    return {"ok": True, "id": pid, "kind": "本题专用素材包", "name": hits[0],
                            "title": title, "path": p, "md": md, "at": now_s()}
                except Exception:
                    pass
        j = pack_generate({"id": tid, "title": title})
        if not j.get("ok"):
            return {"ok": False, "error": j.get("error") or "装配失败"}
        return {"ok": True, "id": pid, "kind": "本题专用素材包",
                "name": os.path.basename(j.get("path") or ("素材包-" + safe + ".md")),
                "title": title, "path": j.get("path"), "md": j.get("md"), "at": now_s()}
    for root, kind in _pack_roots():
        if not os.path.isdir(root):
            continue
        for fn in os.listdir(root):
            p = os.path.join(root, fn)
            if os.path.isfile(p) and _pack_id(p) == pid:
                try:
                    md = open(p, encoding="utf-8", errors="ignore").read()
                except Exception as e:
                    return {"ok": False, "error": str(e)[:160]}
                return {"ok": True, "id": pid, "kind": kind, "name": fn, "md": md, "at": now_s()}
    return {"ok": False, "error": "素材包不存在"}


def _resolve_topic(topic_id, title=""):
    tid, ttl = str(topic_id or ""), str(title or "")
    for name in ("seed_topics_v4.json", "topic_bank_v4.1.json"):
        for t in _load_json(name).get("topics", []):
            if tid and str(t.get("seed_id") or t.get("id")) == tid:
                return dict(t)
            if ttl and str(t.get("title") or "") == ttl:
                return dict(t)
    c = _conn()
    try:
        if _have(c, "topics"):
            if tid:
                r = c.execute("SELECT * FROM topics WHERE id=?", (tid,)).fetchone()
                if r:
                    return dict(r)
            if ttl:
                r = c.execute("SELECT * FROM topics WHERE title=? OR title_human=? OR name=?", (ttl, ttl, ttl)).fetchone()
                if r:
                    return dict(r)
    except Exception:
        pass
    finally:
        c.close()
    gp = os.path.join(_BASE, "gap.csv")
    try:
        with open(gp, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if tid and r.get("变量对") == tid:
                    return {"title": r.get("选题草案", ""), "id": tid, "risks": r.get("结论", ""), "source": "gap"}
                if ttl and r.get("选题草案") == ttl:
                    return {"title": ttl, "id": r.get("变量对", ""), "risks": r.get("结论", ""), "source": "gap"}
    except Exception:
        pass
    return {"title": ttl or tid or "未命名选题", "id": tid, "source": "adhoc"}


def _bib_and_ris(rows):
    bib, ris = [], []
    for i, r in enumerate(rows[:60], 1):
        title = _safe_text(r.get("title"), 160)
        if not title:
            continue
        journal = _safe_text(r.get("journal") or r.get("src"), 90)
        year = _safe_text(r.get("pub_date") or r.get("pub") or r.get("year"), 20)
        doi = _safe_text(r.get("doi"), 120)
        url = _safe_text(r.get("url"), 240)
        key = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]", "", (title or str(i)))[:18] or ("ref%d" % i)
        bib.append("@article{%s,\n  title = {%s},\n  journal = {%s},\n  year = {%s},\n  doi = {%s},\n  url = {%s}\n}"
                   % (key, title, journal or "待核对原文", year or "待核对原文", doi, url))
        ris.append("TY  - JOUR\nTI  - %s\nJO  - %s\nPY  - %s\nDO  - %s\nUR  - %s\nER  - " %
                   (title, journal or "待核对原文", year or "待核对原文", doi, url))
    return "\n\n".join(bib), "\n".join(ris)


def pack_generate(body):
    body = body or {}
    t = _resolve_topic(body.get("id"), body.get("title"))
    title = str(t.get("title_human") or t.get("title") or t.get("name") or body.get("title") or "未命名选题")
    c = _conn()
    smap = _status_map()
    S = {"01 政策与制度文件": [], "02 国内外核心文献": [], "03 新闻与现实素材": [],
         "04 统计数据与图表": [], "05 理论与机制": [], "06 创新点与研究空白": [], "07 研究方案与开题草稿": []}
    try:
        leads = _load_rows(c, "leads", 4000)
        papers = _load_rows(c, "pair_evidence", 4000)
        if _have(c, "radar_items"):
            papers += _load_rows(c, "radar_items", 30000)
        vars_rows = _load_rows(c, "vars_map", 1000)
        terms = _topic_terms(t, leads + papers + vars_rows)
        for r in leads:
            if not _hit_text(r, terms):
                continue
            is_policy = str(r.get("kind") or "") == "policy" or "gov.cn" in str(r.get("url") or "")
            row = {"title": _safe_text(r.get("title"), 160), "src": _safe_text(r.get("src"), 80),
                   "date": _safe_text(r.get("day") or r.get("last_day"), 20),
                   "url": _safe_text(r.get("url"), 300), "id": r.get("id", ""),
                   "support": "现实背景 / 政策锚点"}
            S["01 政策与制度文件" if is_policy else "03 新闻与现实素材"].append(row)
        for r in papers:
            if not _hit_text(r, terms):
                continue
            S["02 国内外核心文献"].append({
                "title": _safe_text(r.get("title"), 180), "journal": _safe_text(r.get("journal") or r.get("src"), 100),
                "journal_no": _safe_text(r.get("issn") or r.get("journal_id") or r.get("src"), 60),
                "date": _safe_text(r.get("pub_date") or r.get("pub"), 30),
                "doi": _safe_text(r.get("doi"), 120), "url": _safe_text(r.get("url"), 300),
                "quote": _safe_text(r.get("abstract") or r.get("abstract_quote"), 260),
                "status": _with_status(r, smap)["source_status"],
                "support": "文献对话 / 研究问题 · 引用位置：国内外核心文献"})
        for r in vars_rows:
            if _hit_text(r, terms):
                S["04 统计数据与图表"].append({
                    "title": _safe_text(r.get("variable_cn") or r.get("field_or_question") or r.get("var"), 120),
                    "dataset": _safe_text(r.get("dataset") or r.get("source"), 80),
                    "wave": _safe_text(r.get("wave_years") or r.get("wave"), 40),
                    "url": _safe_text(r.get("apply_url"), 240), "support": "数据字段 / 识别策略"})
        for key, val in (("理论基础", t.get("mechanism") or t.get("theory")),
                         ("研究贡献", t.get("contribution") or t.get("contrib")),
                         ("研究风险", t.get("risks") or t.get("data_window_warning"))):
            S["05 理论与机制" if key == "理论基础" else "06 创新点与研究空白"].append(
                {"title": key, "text": _safe_text(val, 400) if val else "待核对原文 / 未在开题卡中填写"})
        S["07 研究方案与开题草稿"] = [{
            "title": title,
            "rq": _safe_text(t.get("research_question") or t.get("rq"), 500) or "待人工提炼研究问题",
            "design": _safe_text(t.get("design") or t.get("identification"), 300) or "待人工填写识别策略",
            "data": _safe_text(t.get("data_plan") or t.get("data"), 500) or "待人工填写数据路径",
        }]
    finally:
        c.close()

    for k in S:
        S[k] = S[k][:45]
    lines = ["# 科研素材包 · %s" % title, "",
             "> 生成时间：%s ｜ 自动归类 / 自动关联 / 来源可追溯" % now_s(),
             "> 来源状态：已核实原始记录 / 已核实 DOI / 已取得摘要 / 已读取全文 / 仅找到搜索结果 / 无法核实",
             "> 禁止编造：论文、作者、期刊、DOI、引用一律取自本地真实记录；缺项写「待核对原文」。",
             "> 国内知网/万方/维普需合法授权，本包不假设公开 API 可取全文。", ""]
    for sec, rows in S.items():
        lines.append("## %s（%s）" % (sec, len(rows)))
        if not rows:
            lines.append("- 暂无可核验条目（不补造资料）")
        elif sec == "07 研究方案与开题草稿":
            r = rows[0]
            lines += ["- 题目：%s" % r["title"], "- 研究问题：%s" % r["rq"],
                      "- 识别策略：%s" % r["design"], "- 数据路径：%s" % r["data"]]
        else:
            for r in rows:
                bits = []
                for k in ("journal", "journal_no", "date", "doi", "dataset", "wave", "status", "support"):
                    if r.get(k):
                        bits.append("%s %s" % (k, r[k]))
                text = r.get("text") or r.get("rq") or r.get("quote") or ""
                lines.append("- %s%s%s%s" % (
                    r.get("title", ""),
                    ("｜" + " · ".join(bits)) if bits else "",
                    ("｜" + text) if text else "",
                    ("｜原文 " + r["url"]) if r.get("url") else ""))
                lines.append("  获取日期：%s" % time.strftime("%Y-%m-%d"))
        lines.append("")
    md = "\n".join(lines)
    base = os.path.join(_RES, "素材包")
    os.makedirs(base, exist_ok=True)
    safe = re.sub(r"[^\w\u4e00-\u9fff-]", "", title)[:28] or "选题"
    path = os.path.join(base, "素材包-%s-%s.md" % (safe, time.strftime("%Y%m%d-%H%M%S")))
    with open(path, "w", encoding="utf-8") as f:
        f.write(md)
    bib, ris = _bib_and_ris(S["02 国内外核心文献"])
    csv_lines = ["类型,题目,刊名/来源,刊号/编号,日期,DOI,来源状态,URL"]
    for sec, rows in S.items():
        for r in rows:
            csv_lines.append(",".join('"%s"' % str(r.get(k) or "").replace('"', '""') for k in
                                      ("title", "journal", "journal_no", "date", "doi", "status", "url")))
    return {"ok": True, "title": title, "id": t.get("id", body.get("id", "")), "path": path, "md": md,
            "pack_id": _pack_id(path), "sections": {k: len(v) for k, v in S.items()},
            "exports": {"md": md, "bib": bib, "ris": ris, "csv": "\n".join(csv_lines)},
            "at": now_s()}


# ---------------------------------------------------------------- 缺口详情

def gap_detail(topic_id, title=""):
    t = _resolve_topic(topic_id, title)
    c = _conn()
    smap = _status_map()
    news, papers = [], []
    try:
        leads = _load_rows(c, "leads", 4000)
        raw = _load_rows(c, "pair_evidence", 4000)
        if _have(c, "radar_items"):
            raw += _load_rows(c, "radar_items", 4000)
        terms = _topic_terms(t, leads + raw)
        for r in leads:
            if _hit_text(r, terms):
                news.append({"title": _safe_text(r.get("title"), 160),
                             "src": _safe_text(r.get("src"), 80),
                             "date": _safe_text(r.get("day") or r.get("last_day"), 20),
                             "url": _safe_text(r.get("url"), 300)})
        for r in raw:
            if not _hit_text(r, terms):
                continue
            sr = _with_status(r, smap)
            tr = _trace_fields(r)
            u, ukind = _lit_url(r)
            papers.append({"title": tr["title"],
                           "journal": tr["journal"],
                           "journal_no": tr["journal_no"],
                           "date": tr["year"],
                           "doi": tr["doi"],
                           "abstract": tr["abstract_quote"],
                           "url": tr["url"], "link": u, "link_kind": ukind,
                           "pub_time": tr["pub_time"], "citation_loc": tr["citation_loc"],
                           "fetched_at": tr["fetched_at"],
                           "source_status": sr["source_status"],
                           "lit_key": sr["lit_key"]})
    finally:
        c.close()
    # V8.1.37：合并国家自然科学基金委（kd.nsfc.cn）检索引入的基金/论文，供缺口方向分析判断
    nsfc_count = 0
    try:
        cn = _conn()
        try:
            if _have(cn, "nsfc_items"):
                cat_name = t.get("title_human") or t.get("title") or t.get("name") or ""
                nrows = cn.execute("SELECT * FROM nsfc_items WHERE category=? LIMIT 60", (cat_name,)).fetchall()
                if not nrows:
                    nrows = cn.execute("SELECT * FROM nsfc_items ORDER BY fetched_at DESC LIMIT 60").fetchall()
                for r in nrows:
                    link = str(r["detail_url"] or r["fund_detail_url"] or "")
                    papers.append({
                        "title": str(r["title"] or ""), "journal": str(r["journal"] or "刊名待核"),
                        "journal_no": str(r["fund_grant"] or "刊号待核"),
                        "date": str(r["pub_year"] or "年份待核"),
                        "doi": str(r["doi"] or ""),
                        "abstract": "", "url": link,
                        "link": link, "link_kind": "国家自然科学基金委",
                        "pub_time": str(r["pub_year"] or "待核"),
                        "citation_loc": "题名/刊名/基金资助类别来自 kd.nsfc.cn，原文页码待核",
                        "fetched_at": str(r["fetched_at"] or ""),
                        "source_status": "已核实原始记录",
                        "lit_key": "nsfc:" + str(r["id"] or ""),
                        "fund_title": str(r["fund_title"] or ""), "fund_grant": str(r["fund_grant"] or ""),
                        "fund_no": str(r["fund_no"] or ""),
                        "fund_detail_url": str(r["fund_detail_url"] or ""),
                    })
                    nsfc_count += 1
        finally:
            cn.close()
    except Exception as e:
        log("gap_detail 合并 nsfc 失败 %r" % e)
    papers = sorted(papers, key=lambda x: x["date"], reverse=True)
    matched = packs()["packs"]
    return {"ok": True, "id": str(topic_id or ""), "title": t.get("title_human") or t.get("title") or str(title or ""),
            "news": news[:20], "papers": papers[:30], "frontier": papers[:8],
            "packs": matched[:12], "nsfc_count": nsfc_count,
            "note": "现实素材来自线索库；论文含本地真实题录与国家自然科学基金委 kd.nsfc.cn 检索结果，刊号/页码缺项写待核。",
            "at": now_s()}


# ---------------------------------------------------------------- 来源状态 / 文献元数据

def status_map():
    return {"ok": True, "states": SOURCE_STATES, "map": _status_map(), "at": now_s()}


def status_set(body):
    body = body or {}
    key = str(body.get("key") or "").strip()
    status = str(body.get("status") or "").strip()
    if not key or status not in SOURCE_STATES:
        return {"ok": False, "error": "状态参数不合法"}
    c = _conn()
    try:
        c.execute("""INSERT INTO literature_status(lit_key,status,note,updated_at) VALUES(?,?,?,?)
                     ON CONFLICT(lit_key) DO UPDATE SET status=excluded.status,note=excluded.note,updated_at=excluded.updated_at""",
                  (key, status, _safe_text(body.get("note"), 240), now_s()))
        c.commit()
    except Exception as e:
        return {"ok": False, "error": str(e)[:180]}
    finally:
        c.close()
    return {"ok": True, "lit_key": key, "status": status, "at": now_s()}


def literature(kind="papers", limit=200):
    c = _conn()
    smap = _status_map()
    out = []
    try:
        if kind in ("papers", "all", "contrast"):
            out += [_with_status(r, smap) for r in _load_rows(c, "pair_evidence", 3000)]
            if _have(c, "radar_items"):
                out += [_with_status(r, smap) for r in _load_rows(c, "radar_items", 3000)]
        if kind in ("news", "all"):
            out += [_with_status(r, smap) for r in _load_rows(c, "leads", 3000)]
    finally:
        c.close()
    seen, uniq = set(), []
    for r in out:
        k = r.get("lit_key")
        if k in seen:
            continue
        seen.add(k)
        uniq.append(r)
    return {"ok": True, "items": uniq[:int(limit)], "total": len(uniq), "states": SOURCE_STATES, "at": now_s()}


def contrast(topic=""):
    """自动生成研究比较矩阵：字段全部来自真实题录，缺项写待核对原文。"""
    rows = literature("papers", 3000)["items"]
    if topic:
        terms = _topic_terms(_resolve_topic("", topic))
        rows = [r for r in rows if _hit_text(r, terms)]
    matrix = []
    for r in rows:
        trace = _trace_fields(r)
        u, ukind = _lit_url(r)
        matrix.append({
            "title": trace["title"],
            "authors": _safe_text(r.get("authors") or r.get("author"), 180) or "待核对原文",
            "journal": trace["journal"],
            "journal_no": trace["journal_no"],
            "year": trace["year"],
            "theory": _safe_text(r.get("theory") or r.get("mechanism"), 200) or "待核对原文",
            "data": _safe_text(r.get("data") or r.get("dataset"), 200) or "待核对原文",
            "method": _safe_text(r.get("method") or r.get("identification"), 200) or "待核对原文",
            "conclusion": trace["abstract_quote"] if trace["abstract_quote"].startswith("待核") is False else "待核对原文",
            "limit": _safe_text(r.get("limitations") or r.get("limit") or r.get("risks"), 200) or "待核对原文",
            "source_status": r.get("source_status") or "仅找到搜索结果",
            "lit_key": r.get("lit_key", ""),
            "doi": trace["doi"],
            "url": trace["url"],
            "link": u, "link_kind": ukind,
            "pub_time": trace["pub_time"], "citation_loc": trace["citation_loc"],
            "fetched_at": trace["fetched_at"], "abstract_quote": trace["abstract_quote"],
        })
    return {"ok": True, "rows": matrix[:120], "total": len(matrix), "states": SOURCE_STATES,
            "note": "矩阵由本地真实题录自动排列；理论/数据/方法/结论/局限未从原文提取前一律写待核对原文，不由 AI 补全。题名可点击跳转，来源字段可追溯。",
            "at": now_s()}


def reading_card(key):
    rows = literature("all", 6000)["items"]
    hit = next((r for r in rows if r.get("lit_key") == key), None)
    if not hit:
        return {"ok": False, "error": "文献不存在"}
    def field(*names, blank="待核对原文"):
        for n in names:
            v = _safe_text(hit.get(n), 600)
            if v:
                return v
        return blank
    trace = _trace_fields(hit)
    u, ukind = _lit_url(hit)
    return {"ok": True, "lit_key": key, "title": trace["title"],
            "journal": field("journal"), "journal_no": field("issn", "journal_id", "src"),
            "year": field("pub_date", "pub", "year"), "doi": trace["doi"],
            "url": trace["url"], "link": u, "link_kind": ukind,
            "research_question": field("research_question", "rq", "title"),
            "theory": field("theory", "mechanism"), "data": field("data", "dataset"),
            "method": field("method", "identification"),
            "conclusion": field("conclusion", "abstract", blank="待根据原文提取，不能由 AI 自行补全"),
            "limit": field("limitations", "limit", "risks", blank="待核对作者原文中的局限性"),
            "inspiration": "需由研究者填写；系统不替你判断对新选题的启发。",
            "source_status": hit.get("source_status") or "仅找到搜索结果",
            "citation_loc": trace["citation_loc"],
            "pub_time": trace["pub_time"], "fetched_at": trace["fetched_at"],
            "abstract_quote": trace["abstract_quote"],
            "authors": field("authors", "author", blank="作者待核"),
            "trace": trace,
            "states": SOURCE_STATES,
            "note": "来源可追溯：题名/刊名/年/摘要原句/DOI/发布时间/原文/引用位置/获取日期全部来自本地真实记录，缺失写待核、绝不编造。OpenAlex/Crossref 可核验元数据与 DOI；知网/万方/维普需合法授权，不自动取全文。",
            "at": now_s()}


def verify(key=""):
    """联网核验入口：读取 app2 的 works 缓存（Crossref + OpenAlex 真实元数据）。
       只返回缓存里已有的真实字段，不在本请求里发外网；未缓存则提示去文献卡触发抓取。
       绝不编造 DOI / 作者 / 期刊。"""
    key = str(key or "").strip()
    if not key:
        return {"ok": False, "error": "缺文献标识"}
    doi = _clean_doi(key[4:] if key.lower().startswith("doi:") else "")
    out = {"ok": True, "key": key, "doi": doi, "providers": ["Crossref", "OpenAlex"],
           "domestic": "知网 / 万方 / 维普需合法授权与机构访问，公开 API 无法取得全文，系统不自动抓取。",
           "cached": False, "at": now_s()}
    c = _conn()
    try:
        if doi and _have(c, "works"):
            r = c.execute("SELECT * FROM works WHERE doi=?", (doi,)).fetchone()
            if r:
                d = dict(r)
                out["cached"] = True
                out["title"] = _safe_text(d.get("title"), 300)
                out["journal"] = _safe_text(d.get("journal"), 160)
                out["authors"] = _safe_text(d.get("authors"), 300)
                out["abstract"] = _safe_text(d.get("abstract"), 800)
                out["abs_src"] = d.get("abs_src") or ""
                out["cited"] = d.get("cited") if d.get("cited") is not None else "—"
                out["fetched_at"] = _safe_text(d.get("fetched_at"), 40)
                out["url"] = "https://doi.org/" + doi
        return out
    finally:
        c.close()


def acceptance():
    return {"ok": True, "checks": {"source_states": len(SOURCE_STATES),
            "preset_packs": len(packs()["packs"]),
            "status_rows": len(_status_map()),
            "literature_rows": literature("papers", 6000)["total"]}, "at": now_s()}


def dispatch(path, query=None, body=None):
    query, body = query or {}, body or {}
    q = lambda k, d="": str(query.get(k) if query.get(k) not in (None, "") else body.get(k, d) or d)
    try:
        if path == "/api/labv53/health":
            return {"ok": True, "module": "lab_v53", "states": SOURCE_STATES, "at": now_s()}
        if path == "/api/labv53/side":
            return side()
        if path == "/api/labv53/packs":
            return packs()
        if path == "/api/labv53/pack-read":
            return pack_read(q("id"))
        if path == "/api/labv53/pack-generate":
            return pack_generate(body if body else {"id": q("id"), "title": q("title")})
        if path == "/api/labv53/gap-detail":
            return gap_detail(q("id"), q("title"))
        if path == "/api/labv53/status-map":
            return status_map()
        if path == "/api/labv53/status-set":
            return status_set(body)
        if path == "/api/labv53/literature":
            return literature(q("kind", "papers"), int(q("limit", "200")))
        if path == "/api/labv53/contrast":
            return contrast(q("topic"))
        if path == "/api/labv53/reading-card":
            return reading_card(q("key"))
        if path == "/api/labv53/verify":
            return verify(q("key"))
        if path == "/api/labv53/acceptance":
            return acceptance()
        return {"ok": False, "error": "unknown path"}
    except Exception as e:
        log("dispatch %s 错误 %r" % (path, e))
        return {"ok": False, "error": str(e)[:300]}
