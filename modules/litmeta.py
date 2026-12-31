# -*- coding: utf-8 -*-
"""国外学术实体元数据（V8.1.38）

数据源：Crossref（DOI / 期刊 works）+ OpenAlex（works / authors / sources /
institutions / publishers / funders / topics）。只记录接口真实返回的字段，
缺项写「待核」，不编造作者、期刊、DOI、引用或摘要。
"""
import json
import os
import sqlite3
import time
import traceback
import urllib.parse
import urllib.request

_DB = ""
_LOG = print
_FETCH = None
_READY = False

ENTITY_DOCS = [
    {"key": "works", "name": "works · 成果", "what": "一篇论文 / 预印本 / 会议论文 / 报告。",
     "use": "确定题名、发表年份、期刊、DOI、摘要、被引与开放获取地址；是文献卡的主记录。",
     "source": "Crossref / OpenAlex works"},
    {"key": "authors", "name": "authors · 作者", "what": "论文创作者，可关联 ORCID 与所属机构。",
     "use": "看研究团队、合作网络和作者长期方向；不等于论文真实性证明。",
     "source": "Crossref author + OpenAlex authors"},
    {"key": "sources", "name": "sources · 来源 / 期刊", "what": "发表载体：期刊、会议论文集、预印本平台。",
     "use": "核对刊名、ISSN、出版商、收录范围与是否为 OA 来源。",
     "source": "OpenAlex sources / Crossref journals"},
    {"key": "institutions", "name": "institutions · 机构", "what": "作者所属高校、研究所、医院、企业等。",
     "use": "判断研究力量地域分布与机构合作，不用于推断全文可得性。",
     "source": "OpenAlex institutions / authorships"},
    {"key": "publishers", "name": "publishers · 出版商", "what": "出版主体，如 Elsevier、Wiley、Springer、Taylor & Francis。",
     "use": "判断出版渠道与开放获取政策；不代表已取得全文。",
     "source": "Crossref publisher + OpenAlex host_organization"},
    {"key": "funders", "name": "funders · 资助方", "what": "基金 / 项目资助机构与资助号。",
     "use": "追溯项目来源与资助关系；资助号来自原始记录，不反推全文。",
     "source": "Crossref funder + OpenAlex grants"},
    {"key": "topics", "name": "topics · 主题", "what": "学科主题层级：topic → subfield → field → domain，另含关键词。",
     "use": "解释论文属于什么研究领域，比单个关键词更稳定。",
     "source": "OpenAlex topics / keywords"},
]

OA = "https://api.openalex.org/"


def init(db_path, log_fn=None, fetch_work_fn=None):
    global _DB, _LOG, _FETCH, _READY
    _DB = db_path or ""
    _LOG = log_fn or print
    _FETCH = fetch_work_fn
    _READY = False
    return True


def log(msg):
    try:
        _LOG("[litmeta] %s" % msg)
    except Exception:
        pass


def _conn():
    c = sqlite3.connect(_DB or ":memory:", timeout=20)
    c.row_factory = sqlite3.Row
    try:
        c.execute("PRAGMA journal_mode=WAL")
    except Exception:
        pass
    return c


def _j(s, default=None):
    try:
        return json.loads(s or "") if s else (default if default is not None else {})
    except Exception:
        return default if default is not None else {}


def _uniq(items, key="name", limit=30):
    out, seen = [], set()
    for x in items or []:
        if not isinstance(x, dict):
            continue
        k = str(x.get(key) or "").strip()
        if not k or k.lower() in seen:
            continue
        seen.add(k.lower())
        out.append(x)
        if len(out) >= limit:
            break
    return out


def _entity_from_work(work):
    """把 fetch_work 返回的 out 规整成七类实体（缺项为空数组）。"""
    w = work or {}
    ents = w.get("entities") or {}
    if isinstance(ents, str):
        ents = _j(ents, {})
    if ents:
        return ents
    # 兼容老缓存：从 works.raw / 基本字段里尽量还原，不新增任何编造字段。
    authors = []
    for a in (w.get("authors") or []):
        if isinstance(a, dict):
            authors.append({"name": " ".join([str(a.get("given") or ""), str(a.get("family") or "")]).strip() or "待核",
                            "orcid": a.get("orcid") or a.get("ORCID") or "", "institutions": []})
    return {
        "works": [{"title": w.get("title") or "待核", "doi": w.get("doi") or "",
                   "year": str(w.get("pub") or w.get("year") or "")[:10],
                   "journal": w.get("journal") or "待核", "cited": w.get("cited") if w.get("cited") is not None else "—"}],
        "authors": authors,
        "sources": [{"name": w.get("journal") or "待核", "issn": "", "publisher": ""}],
        "institutions": [],
        "publishers": [{"name": w.get("publisher") or "待核"}],
        "funders": [],
        "topics": [{"name": t} for t in (w.get("topics") or []) if t],
    }


def work(doi="", refresh=False):
    doi = str(doi or "").strip().lower()
    if doi.startswith("https://doi.org/"):
        doi = doi[len("https://doi.org/"):]
    if not doi:
        return {"ok": False, "error": "缺 DOI"}
    cached = None
    try:
        c = _conn()
        cols = {r[1] for r in c.execute("PRAGMA table_info(works)")}
        r = c.execute("SELECT * FROM works WHERE doi=?", (doi,)).fetchone()
        if r:
            cached = dict(r)
            if not refresh and "entities" in cols and cached.get("entities"):
                ents = _j(cached.get("entities"), {})
                if ents:
                    c.close()
                    return {"ok": True, "doi": doi, "cached": True, "entities": ents,
                            "fields": [d["name"] for d in ENTITY_DOCS], "at": time.strftime("%Y-%m-%d %H:%M:%S")}
        c.close()
    except Exception as e:
        log("读缓存失败 %r" % e)
    if not _FETCH:
        return {"ok": False, "error": "元数据抓取函数未就绪", "entities": _entity_from_work(cached or {})}
    fresh = _FETCH(doi, bool(refresh))
    ents = _entity_from_work(fresh)
    return {"ok": bool(fresh.get("ok")), "doi": doi, "cached": False, "entities": ents,
            "error": fresh.get("error") or "", "err": fresh.get("err") or [],
            "fields": [d["name"] for d in ENTITY_DOCS], "at": time.strftime("%Y-%m-%d %H:%M:%S")}


def search(kind="works", q="", limit=12):
    kind = str(kind or "works").strip().lower()
    if kind not in {d["key"] for d in ENTITY_DOCS}:
        return {"ok": False, "error": "未知实体类型 " + kind}
    q = str(q or "").strip()
    if not q:
        return {"ok": False, "error": "请输入检索词"}
    url = OA + kind + "?" + urllib.parse.urlencode({
        "search": q, "per-page": max(1, min(25, int(limit or 12))), "mailto": "rebang-helper@example.com"})
    req = urllib.request.Request(url, headers={"User-Agent": "RebangHelper/8.1.38 (academic metadata)"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        return {"ok": False, "error": "OpenAlex 检索失败：%s" % str(e)[:120], "kind": kind, "q": q}
    out = []
    for x in (data.get("results") or []):
        rec = {"id": x.get("id") or "", "name": x.get("display_name") or "待核",
               "works_count": x.get("works_count"), "cited_by_count": x.get("cited_by_count"),
               "url": x.get("id") or ""}
        if kind == "works":
            rec = {"doi": x.get("doi") or "", "name": x.get("title") or "待核",
                   "year": x.get("publication_year"), "cited_by_count": x.get("cited_by_count"),
                   "type": x.get("type") or "", "url": x.get("doi") or x.get("id") or ""}
        if kind == "topics":
            rec["field"] = ((x.get("field") or {}).get("display_name") or "")
            rec["subfield"] = ((x.get("subfield") or {}).get("display_name") or "")
            rec["domain"] = ((x.get("domain") or {}).get("display_name") or "")
        if kind == "sources":
            rec["issn_l"] = x.get("issn_l") or ""
            rec["publisher"] = ((x.get("host_organization") or {}).get("display_name") or "")
        out.append(rec)
    return {"ok": True, "kind": kind, "q": q, "total": (data.get("meta") or {}).get("count"),
            "items": out, "source": "OpenAlex", "at": time.strftime("%Y-%m-%d %H:%M:%S")}


def descriptor():
    return {"ok": True, "providers": ["Crossref", "OpenAlex"], "entities": ENTITY_DOCS,
            "domestic": "知网 / 万方 / 维普需合法授权与机构访问；公开 API 不能取得全文，系统不假设可得。",
            "rule": "只记录接口真实返回的字段，缺项写待核，不编造作者 / 期刊 / DOI / 引用。",
            "at": time.strftime("%Y-%m-%d %H:%M:%S")}


def dispatch(path, query=None, body=None):
    query, body = query or {}, body or {}
    q = lambda k, d="": str(query.get(k) if query.get(k) not in (None, "") else body.get(k, d) or d)
    try:
        if path == "/api/litmeta/dict":
            return descriptor()
        if path == "/api/litmeta/work":
            return work(q("doi"), q("refresh", "0") in ("1", "true", "True"))
        if path == "/api/litmeta/search":
            return search(q("type", "works"), q("q"), int(q("limit", "12") or 12))
        return {"ok": False, "error": "unknown path"}
    except Exception as e:
        log("dispatch %s 错误\n%s" % (path, traceback.format_exc()[:4000]))
        return {"ok": False, "error": str(e)[:200]}
