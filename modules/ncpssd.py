# -*- coding: utf-8 -*-
"""V8.3.3：国家哲学社会科学文献中心（NCPSSD）国内文献检索与 14 字段解析器。

官方检索接口：POST https://www.ncpssd.cn/searchHandler/search
（www.ncpssd.org 与 www.ncpssd.cn 同站；实测 .cn 为现行入口）
返回 data.rows 中已包含题名/刊名/年/期/起止页/作者/关键词/摘要/DOI/ISSN/类型/机构/encryptedUrl。
所有字段忠实取自原文，缺项写「」由前端显示「待核」，不编造。
"""
import re
import ssl
import json
import time
import hashlib
import urllib.parse
import urllib.request

BASE = "https://www.ncpssd.cn"
SEARCH_URL = BASE + "/searchHandler/search"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
CTX = ssl._create_unverified_context()
TIMEOUT = 20

FIELDS = ["题名", "刊名", "年", "期", "起止页", "作者", "关键词", "摘要", "DOI", "ISSN", "类型", "机构", "原始网址"]
DIMS = (("title", "题名/关键词"), ("author", "作者"), ("journal", "刊名/ISSN"),
        ("institution", "机构"), ("doi", "DOI"))


def _clean(s):
    return re.sub(r"<[^>]+>", "", str(s or "")).strip()


def _expr(dim, q):
    """按官网 articlelist.js 的检索字段语法构造检索式；中文原文提交，不做二次 base64。"""
    q = str(q or "").strip().strip('"')
    if dim == "author":
        return '((CRTR=*%s* OR IKCE="%s") AND ik_creator:"%s"^20) OR (IKCRE="%s")' % (q, q, q, q)
    if dim == "journal":
        return 'ISSN=*%s*' % q if re.match(r"^[0-9Xx-]{6,}$", q) else 'cbw_name:"%s"' % q
    if dim == "institution":
        return 'institutions:"%s"' % q
    if dim == "doi":
        return 'DOI:"%s"' % q
    return '(IKTE="%s" OR IKPYTE="%s" OR IKST="%s" OR IKET="%s" OR IKSE="%s")' % (q, q, q, q, q)


def _orig_url(r):
    enc = _clean(r.get("encryptedUrl"))
    if enc:
        return (BASE + "/Literature/secure/articleinfo?params=" + urllib.parse.quote(enc)
                + "&pageUrl=" + urllib.parse.quote(BASE + "/Literature/articlelist?nav=0", safe=""))
    doi = _clean(r.get("doi"))
    if doi:
        return "https://doi.org/" + doi
    return ""


def parse_row(r):
    """把一条 NCPSSD 原始记录解析成 14 字段 + 内部元数据。"""
    r = r or {}
    title = _clean(r.get("title"))
    journal = _clean(r.get("cbw_name") or r.get("bookname"))
    year = _clean(r.get("years"))[:4]
    issue = _clean(r.get("num"))
    vol = _clean(r.get("vol")).lstrip("0")
    if vol and vol.isdigit() and len(vol) <= 3 and vol != year:
        issue = (issue + "（第" + vol + "卷）") if issue else ("第" + vol + "卷")
    sp, ep = _clean(r.get("beginpage")), _clean(r.get("endpage"))
    pages = (sp + "-" + ep) if (sp and ep) else (sp or ep)
    authors = _clean(r.get("creator") or r.get("creator_first"))
    keywords = _clean(r.get("subject") or r.get("subject_auto"))
    abstract = _clean(r.get("remark") or r.get("remark_en"))
    doi = _clean(r.get("doi"))
    issn = _clean(r.get("issn"))
    typ = _clean(r.get("type"))
    inst = _clean(r.get("institutions"))
    return {
        "题名": title, "刊名": journal, "年": year, "期": issue, "起止页": pages,
        "作者": authors, "关键词": keywords, "摘要": abstract, "DOI": doi,
        "ISSN": issn, "类型": typ, "机构": inst, "原始网址": _orig_url(r),
        "_id": _clean(r.get("id") or r.get("data_id")),
        "_doi": doi.lower().strip(),
        "_date": _clean(r.get("date"))[:10],
    }


def search(q, dim="title", page=1, size=20, doi_only=False, retries=2):
    """调用官方接口检索；返回统一 14 字段列表。"""
    q = str(q or "").strip()
    if not q:
        return {"ok": False, "error": "请输入检索词", "items": [], "total": 0}
    dim = dim if any(d == dim for d, _ in DIMS) else "title"
    try:
        page = max(1, int(page))
    except Exception:
        page = 1
    try:
        size = max(1, min(50, int(size)))
    except Exception:
        size = 20
    expr = _expr(dim, q)
    data = urllib.parse.urlencode({
        "search": expr, "pageNum": page, "pageSize": size,
        "sort": "date|DESC", "sType": 0,
    }).encode("utf-8")
    headers = {"User-Agent": UA, "Referer": BASE + "/Literature/articlelist?nav=0",
               "X-Requested-With": "XMLHttpRequest",
               "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
               "Accept": "application/json, text/javascript, */*; q=0.01"}
    last_err = ""
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(SEARCH_URL, data=data, headers=headers)
            raw = urllib.request.urlopen(req, timeout=TIMEOUT, context=CTX).read().decode("utf-8", "ignore")
            j = json.loads(raw)
            d = j.get("data") or {}
            rows = d.get("rows") or []
            items = [parse_row(r) for r in rows]
            if doi_only:
                items = [x for x in items if x["DOI"]]
            return {
                "ok": True, "source": "国家哲学社会科学文献中心（NCPSSD）",
                "dim": dim, "q": q, "expr": expr,
                "total": int(d.get("total") or 0), "page": page, "size": size,
                "pages": int(d.get("pages") or 0), "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "items": items,
            }
        except Exception as e:
            last_err = repr(e)
            if i < retries:
                time.sleep(0.8 * (i + 1))
    return {"ok": False, "error": "NCPSSD 检索失败：" + last_err[:150], "items": [], "total": 0}


def to_fields(x, cat="家庭金融与养老金融"):
    """把 14 字段映射到 radar_items 字段字典（显式列名，避免列序错位）。"""
    doi = str(x.get("DOI") or "").strip().lower()
    pages = str(x.get("起止页") or "").strip()
    sp, ep = (pages.split("-", 1) + [""])[:2]
    rid = hashlib.md5((doi or ("title:" + str(x.get("题名") or ""))).encode("utf-8")).hexdigest()[:16]
    return {
        "id": rid, "cat": cat, "jid": "ncpssd", "lang": "zh",
        "title": str(x.get("题名") or ""), "journal": str(x.get("刊名") or ""),
        "pub": str(x.get("年") or ""), "issue": str(x.get("期") or ""),
        "startpage": sp if sp.isdigit() else "", "endpage": ep if ep.isdigit() else "",
        "authors": str(x.get("作者") or ""), "keywords": str(x.get("关键词") or ""),
        "abstract": str(x.get("摘要") or ""), "doi": doi,
        "issn": str(x.get("ISSN") or ""), "type": str(x.get("类型") or ""),
        "institutions": str(x.get("机构") or ""),
        "url": str(x.get("原始网址") or "") or ("https://doi.org/" + doi if doi else ""),
        "themes": json.dumps([cat], ensure_ascii=False), "hits": "[]",
        "score": 6, "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


CAT_TO_TID = {
    "家庭金融与养老金融": "t1",
    "行为经济学与行为金融学": "t2",
    "养老金融、家庭养老储蓄": "t3",
    "住房财富、家庭跨期资产配置": "t4",
    "养老保障体系": "t5",
}
BASE_COLS = ("id", "cat", "jid", "journal", "tier", "lang", "title", "url", "doi",
             "pub", "score", "themes", "hits", "vpair", "evidence", "method",
             "context", "created", "vtype", "abs_cached", "abstract")
EXTRA_COLS = ("issue", "startpage", "endpage", "authors", "keywords", "issn", "type", "institutions")


def import_items(items, cat="家庭金融与养老金融", db_path=None):
    """把检索到的文献写入 lab.db（幂等，按 DOI 标题指纹去重），并挂到对应研究分类。"""
    import sqlite3
    if not db_path or not items:
        return {"ok": False, "added": 0, "updated": 0, "error": "无数据或缺少数据库"}
    conn = sqlite3.connect(db_path)
    try:
        have = {r[1] for r in conn.execute("PRAGMA table_info(radar_items)")}
        for col in EXTRA_COLS:
            if col not in have:
                conn.execute("ALTER TABLE radar_items ADD COLUMN %s TEXT DEFAULT ''" % col)
        extra = list(EXTRA_COLS)
        cols = BASE_COLS + tuple(extra)
        ph = ",".join("?" for _ in cols)
        n_add = n_upd = n_ev = 0
        tid = CAT_TO_TID.get(cat)
        for x in items:
            f = to_fields(x, cat)
            row = conn.execute("SELECT id FROM radar_items WHERE id=?", (f["id"],)).fetchone()
            vals = tuple(f.get(k, "") for k in cols)
            if row:
                set_cols = ("cat", "journal", "title", "url", "doi", "pub", "abstract") + tuple(extra)
                conn.execute("UPDATE radar_items SET " + ",".join(k + "=?" for k in set_cols) + " WHERE id=?",
                             tuple(f.get(k, "") for k in set_cols) + (f["id"],))
                n_upd += 1
            else:
                conn.execute("INSERT OR IGNORE INTO radar_items(%s) VALUES(%s)" % (",".join(cols), ph), vals)
                n_add += 1
            if tid:
                cur = conn.execute("INSERT OR IGNORE INTO topic_evidence "
                                   "(topic_id,source_table,source_id,relation,score,extract_text,created_at) "
                                   "VALUES(?,?,?,?,?,?,?)",
                                   (tid, "radar_items", f["id"], "supports", 1.0,
                                    (f["title"] or "")[:240], f["created"]))
                n_ev += cur.rowcount
        conn.commit()
        return {"ok": True, "added": n_add, "updated": n_upd, "evidence": n_ev, "cat": cat}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "added": 0, "updated": 0, "error": repr(e)[:200]}
    finally:
        conn.close()
