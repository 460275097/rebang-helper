# -*- coding: utf-8 -*-
"""国家自然科学基金委大数据知识管理服务门户（kd.nsfc.cn）检索接入。

V8.1.37：AI 科研板块新增 NSFC 数据源。
- 纯 Python DES-ECB 解密（站点前端用 key=IFROMC86 加密响应），零第三方依赖，EXE/APK/网页版通用。
- urllib 带合法 header 调用匿名检索接口 /api/baseQuery/search。
- 用「我的研究分类」五个置顶分类的衍生词检索，提取到的基金 / 论文 / 成果写入科研库的
  nsfc_items 表，供缺口方向（gap-detail）与文献流分析判断。
- 底线：全部字段来自站点真实返回，缺项写「待核」，绝不编造基金 / 论文 / DOI / 刊名。
  每个条目保存检索词、来源网址、详情页 URL、获取日期，来源可追溯。
"""
import re
import os
import io
import json
import time
import base64
import socket
import sqlite3
import threading
import urllib.request
import urllib.parse

# ---------------------------------------------------------------- DES-ECB 解密（站点加密响应）
_IP  = [58,50,42,34,26,18,10,2,60,52,44,36,28,20,12,4,62,54,46,38,30,22,14,6,64,56,48,40,32,24,16,8,
        57,49,41,33,25,17,9,1,59,51,43,35,27,19,11,3,61,53,45,37,29,21,13,5,63,55,47,39,31,23,15,7]
_FP  = [40,8,48,16,56,24,64,32,39,7,47,15,55,23,63,31,38,6,46,14,54,22,62,30,37,5,45,13,53,21,61,29,
        36,4,44,12,52,20,60,28,35,3,43,11,51,19,59,27,34,2,42,10,50,18,58,26,33,1,41,9,49,17,57,25]
_E   = [32,1,2,3,4,5,4,5,6,7,8,9,8,9,10,11,12,13,12,13,14,15,16,17,16,17,18,19,20,21,20,21,22,23,24,25,
        24,25,26,27,28,29,28,29,30,31,32,1]
_P   = [16,7,20,21,29,12,28,17,1,15,23,26,5,18,31,10,2,8,24,14,32,27,3,9,19,13,30,6,22,11,4,25]
_PC1 = [57,49,41,33,25,17,9,1,58,50,42,34,26,18,10,2,59,51,43,35,27,19,11,3,60,52,44,36,63,55,47,39,
        31,23,15,7,62,54,46,38,30,22,14,6,61,53,45,37,29,21,13,5,28,20,12,4]
_PC2 = [14,17,11,24,1,5,3,28,15,6,21,10,23,19,12,4,26,8,16,7,27,20,13,2,41,52,31,37,47,55,30,40,
        51,45,33,48,44,49,39,56,34,53,46,42,50,36,29,32]
_SH  = [1,1,2,2,2,2,2,2,1,2,2,2,2,2,2,1]
_S = [
[14,4,13,1,2,15,11,8,3,10,6,12,5,9,0,7,0,15,7,4,14,2,13,1,10,6,12,11,9,5,3,8,4,1,14,8,13,6,2,11,15,12,9,7,3,10,5,0,15,12,8,2,4,9,1,7,5,11,3,14,10,0,6,13],
[15,1,8,14,6,11,3,4,9,7,2,13,12,0,5,10,3,13,4,7,15,2,8,14,12,0,1,10,6,9,11,5,0,14,7,11,10,4,13,1,5,8,12,6,9,3,2,15,13,8,10,1,3,15,4,2,11,6,7,12,0,5,14,9],
[10,0,9,14,6,3,15,5,1,13,12,7,11,4,2,8,13,7,0,9,3,4,6,10,2,8,5,14,12,11,15,1,13,6,4,9,8,15,3,0,11,1,2,12,5,10,14,7,1,10,13,0,6,9,8,7,4,15,14,3,11,5,2,12],
[7,13,14,3,0,6,9,10,1,2,8,5,11,12,4,15,13,8,11,5,6,15,0,3,4,7,2,12,1,10,14,9,10,6,9,0,12,11,7,13,15,1,3,14,5,2,8,4,3,15,0,6,10,1,13,8,9,4,5,11,12,7,2,14],
[2,12,4,1,7,10,11,6,8,5,3,15,13,0,14,9,14,11,2,12,4,7,13,1,5,0,15,10,3,9,8,6,4,2,1,11,10,13,7,8,15,9,12,5,6,3,0,14,11,8,12,7,1,14,2,13,6,15,0,9,10,4,5,3],
[12,1,10,15,9,2,6,8,0,13,3,4,14,7,5,11,10,15,4,2,7,12,9,5,6,1,13,14,0,11,3,8,9,14,15,5,2,8,12,3,7,0,4,10,1,13,11,6,4,3,2,12,9,5,15,10,11,14,1,7,6,0,8,13],
[4,11,2,14,15,0,8,13,3,12,9,7,5,10,6,1,13,0,11,7,4,9,1,10,14,3,5,12,2,15,8,6,1,4,11,13,12,3,7,14,10,15,6,8,0,5,9,2,6,11,13,8,1,4,10,7,9,5,0,15,14,2,3,12],
[13,2,8,4,6,15,11,1,10,9,3,14,5,0,12,7,1,15,13,8,10,3,7,4,12,5,6,11,0,14,9,2,7,11,4,1,9,12,14,2,0,6,10,13,15,3,5,8,2,1,14,7,4,10,8,13,15,12,9,0,3,5,6,11],
]
def _perm(b, t): return [b[i - 1] for i in t]
def _tobits(data):
    out = []
    for ch in data:
        v = ch if isinstance(ch, int) else ord(ch)
        for i in range(7, -1, -1):
            out.append((v >> i) & 1)
    return out
def _tobytes(bits):
    return bytes(int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8))
def _subkeys(key):
    k = _perm(_tobits(key), _PC1); c, d = k[:28], k[28:]
    ks = []
    for sh in _SH:
        c = c[sh:] + c[:sh]; d = d[sh:] + d[:sh]
        ks.append(_perm(c + d, _PC2))
    return ks
def _crypt_block(block, ks, decrypt=True):
    b = _perm(_tobits(block), _IP); L, R = b[:32], b[32:]
    order = range(15, -1, -1) if decrypt else range(16)
    for i in order:
        rp = _perm(R, _E); x = [a ^ b for a, b in zip(rp, ks[i])]
        out = []
        for j in range(8):
            six = x[j * 6:j * 6 + 6]; row = six[0] * 2 + six[5]; col = six[1] * 8 + six[2] * 4 + six[3] * 2 + six[4]
            v = _S[j][row * 16 + col]
            for k in range(3, -1, -1):
                out.append((v >> k) & 1)
        f = _perm(out, _P)
        L, R = R, [a ^ b for a, b in zip(L, f)]
    return _tobytes(_perm(R + L, _FP))
def des_ecb_decrypt(cipher_b64, key=b"IFROMC86"):
    try:
        data = base64.b64decode(cipher_b64)
        ks = _subkeys(key)
        out = b"".join(_crypt_block(data[i:i + 8], ks, True) for i in range(0, len(data), 8))
        pad = out[-1] if out else 0
        return out[:-pad] if 1 <= pad <= 8 else out
    except Exception:
        return b""

# ---------------------------------------------------------------- 配置
_NSFC_HOST = "kd.nsfc.cn"
_NSFC_BASE = "https://" + _NSFC_HOST
_SEARCH_URL = _NSFC_BASE + "/api/baseQuery/search"
# 内置 IP 兜底：部分海外/公网服务器 DNS（如 8.8.8.8）解析不了该国内域名，
# 但直连 IP 正常。DNS 失败时按这些 IP 直连，SNI/Host 仍用域名，证书校验不变。
_NSFC_IPS = ["159.226.244.41", "42.247.12.102"]
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
_DB = ""
_RES = ""
_LOG = print
_LOCK = threading.RLock()
_LAST = {}          # 每个关键词上次抓取时间（礼貌间隔）
_MIN_GAP = 1.2      # 秒
_CRAWL = {"running": False, "started": "", "done": "", "result": None, "error": ""}

# 五个置顶研究分类的衍生检索词（与 UI 侧栏置顶分类一致；可在 research_dir/nsfc_terms.json 覆盖）
DEFAULT_CATEGORIES = {
    "行为经济学 & 行为金融学": ["风险偏好", "行为金融", "行为经济学", "前景理论", "过度自信", "金融素养"],
    "养老保障体系": ["养老保险", "社会保障", "养老金改革", "长期护理保险", "退休年龄", "养老保障"],
    "养老金融、家庭养老储蓄": ["养老金融", "个人养老金", "养老储蓄", "养老资产", "退休储蓄", "养老缴费"],
    "家庭金融与养老金融": ["家庭金融", "家庭资产配置", "居民资产", "家庭储蓄", "居民储蓄", "家庭财富"],
    "住房财富、家庭跨期资产配置": ["住房财富", "房价", "家庭资产配置", "家庭跨期资产", "房产占比", "住房资产"],
}

def init(db_path, research_dir, log_fn=None):
    global _DB, _RES, _LOG
    _DB, _RES = db_path, research_dir
    if log_fn:
        _LOG = log_fn
    try:
        c = _conn()
        c.execute("""CREATE TABLE IF NOT EXISTS nsfc_items(
            id TEXT PRIMARY KEY,
            category TEXT, keyword TEXT, product TEXT,
            title TEXT, authors TEXT, journal TEXT, pub_year TEXT,
            doi TEXT, fund_title TEXT, fund_no TEXT, fund_grant TEXT, fund_org TEXT,
            detail_url TEXT, fund_detail_url TEXT, src TEXT, fetched_at TEXT
        )""")
        try:
            c.execute("ALTER TABLE nsfc_items ADD COLUMN fund_detail_url TEXT")
        except Exception:
            pass
        try:
            c.execute("CREATE INDEX IF NOT EXISTS idx_nsfc_cat ON nsfc_items(category)")
            c.execute("CREATE INDEX IF NOT EXISTS idx_nsfc_title ON nsfc_items(title)")
        except Exception:
            pass
        c.commit(); c.close()
    except Exception as e:
        log("init nsfc_items 失败 %r" % e)
    return True

def log(msg):
    try:
        _LOG("[nsfc] %s" % msg)
    except Exception:
        pass

def now_s():
    return time.strftime("%Y-%m-%d %H:%M:%S")

def _conn():
    c = sqlite3.connect(_DB, timeout=30)
    c.row_factory = sqlite3.Row
    return c

# ---------------------------------------------------------------- 检索
_SEARCH_BASE = {
    "authors": "", "baseSearchSign": "", "issuedBy": "", "journalName": "", "length": 10,
    "orderBy": "", "orderType": "desc", "keywords": "", "patentNo": "", "patentType": "",
    "prjZhTitle": "", "proceedingName": "", "productType": "", "publishYear": "",
    "publisher": "", "grantCode": "", "subjectCode1": "", "orgName": "", "startPoint": 0,
    "zhTitle": "", "hasFullText": "", "brid": "", "issuedByScreening": "",
    "journalNameScreening": "", "keywordsScreening": "", "patentTypeScreening": "",
    "proceedingNameScreening": "", "productTypeScreening": "", "publishYearScreening": "",
    "publisherScreening": "", "tryCode": "",
}


def _fetch(keyword, page=1, size=12, by_project=False):
    """by_project=True 时按基金项目名检索（prjZhTitle），否则按成果主题检索（fuzzyKeyword）。"""
    body = dict(_SEARCH_BASE)
    body["length"] = int(size)
    body["startPoint"] = max(0, int(page) - 1)
    if by_project:
        body["prjZhTitle"] = keyword
    else:
        body["fuzzyKeyword"] = keyword
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json", "Origin": _NSFC_BASE,
               "Referer": _NSFC_BASE + "/", "User-Agent": _UA,
               "Host": _NSFC_HOST}
    raw = None
    last_err = None
    # 先按正常域名请求；DNS 失败时按内置 IP 直连
    try:
        req = urllib.request.Request(_SEARCH_URL, data=payload, method="POST")
        for k, v in headers.items():
            if k.lower() != "host":
                req.add_header(k, v)
        with urllib.request.urlopen(req, timeout=22) as r:
            raw = r.read().decode("utf-8", "replace").strip()
    except Exception as e:
        last_err = e
    if raw is None:
        import http.client, ssl
        class _SNIConn(http.client.HTTPSConnection):
            def connect(self):
                sock = socket.create_connection((self.host, self.port), self.timeout,
                                                getattr(self, "source_address", None))
                if self._tunnel_host:
                    self.sock = sock
                    self._tunnel()
                self.sock = self._context.wrap_socket(sock, server_hostname=_NSFC_HOST)
        for ip in _NSFC_IPS:
            try:
                ctx = ssl.create_default_context()
                conn = _SNIConn(ip, 443, timeout=22, context=ctx)
                conn.request("POST", "/api/baseQuery/search", body=payload,
                             headers={k: v for k, v in headers.items()})
                resp = conn.getresponse()
                raw = resp.read().decode("utf-8", "replace").strip()
                conn.close()
                break
            except Exception as e2:
                last_err = e2
                raw = None
    if raw is None:
        raise last_err if last_err else Exception("NSFC 请求失败")
    dec = des_ecb_decrypt(raw)
    txt = dec.decode("utf-8", "replace")
    obj = json.loads(txt)
    return obj.get("data") or {}

def _throttle(keyword):
    last = _LAST.get(keyword, 0)
    gap = time.time() - last
    if gap < _MIN_GAP:
        time.sleep(_MIN_GAP - gap)
    _LAST[keyword] = time.time()

def _clean(s, limit=300):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s[:limit]

def categories():
    """返回五个分类及其衍生词；允许 research_dir/nsfc_terms.json 覆盖。"""
    custom = {}
    try:
        p = os.path.join(_RES, "nsfc_terms.json")
        if os.path.exists(p):
            custom = json.load(open(p, encoding="utf-8")) or {}
    except Exception:
        pass
    base = dict(DEFAULT_CATEGORIES)
    base.update(custom)
    return [{"name": k, "terms": v} for k, v in base.items()]

_PTYPE = {"1": "奖励", "3": "会议论文", "4": "期刊论文", "5": "专利", "51": "专著"}


def search(keyword, category="", page=1, size=12, save=True, by_project=False):
    """检索一个关键词，解密并标准化结果；save=True 时写入 nsfc_items。
    by_project=True 按基金项目名检索，否则按成果主题检索。"""
    keyword = _clean(keyword, 60)
    if not keyword:
        return {"ok": False, "error": "关键词为空"}
    _throttle(keyword)
    try:
        data = _fetch(keyword, page, size, by_project=by_project)
    except Exception as e:
        log("search %s 失败 %r" % (keyword, e))
        return {"ok": False, "error": str(e)}
    ach = data.get("all_achievement") or []
    total = int(data.get("itotalRecords") or 0)
    now = now_s()
    items = []
    for a in ach:
        title = _clean(a.get("zhTitle") or a.get("enTitle"), 240)
        if not title:
            continue
        ptype = str(a.get("productType") or "")
        ptype_name = _PTYPE.get(ptype, "成果")
        journal = _clean(a.get("journalName"), 120) or _clean(a.get("proceedingName"), 120)
        authors = _clean(a.get("authors"), 200)
        pub_year = _clean(a.get("publishYear"), 30)
        aid = _clean(a.get("id"), 120)
        detail = _NSFC_BASE + "/resultDetails?id=" + urllib.parse.quote(aid) if aid else ""
        fund_title = fund_no = fund_grant = fund_org = ""
        fund_detail = ""
        projects = a.get("projectInfo") or []
        if projects and isinstance(projects, list):
            pj = projects[0] or {}
            fund_title = _clean(pj.get("prj_zh_title"), 240)
            fund_no = _clean(pj.get("prj_no"), 80)
            fund_grant = _clean(pj.get("prj_grant_name"), 60)
            fund_org = _clean(pj.get("prj_org_name"), 120)
            fno = _clean(pj.get("prj_no"), 120)
            if fno:
                fund_detail = _NSFC_BASE + "/finalDetails?id=" + urllib.parse.quote(fno)
        # 项目名检索命中但成果未挂 projectInfo 时：成果题名即获批项目题名，标为基金待核
        if by_project and not fund_title:
            fund_title = title
            fund_grant = fund_grant or "基金题名（资助类别待核）"
        item = {
            "id": aid or ("nsfc-" + str(abs(hash(title + keyword)))[:16]),
            "category": category, "keyword": keyword, "product": ptype_name,
            "title": title, "authors": authors, "journal": journal, "pub_year": pub_year,
            "doi": "", "fund_title": fund_title, "fund_no": fund_no,
            "fund_grant": fund_grant, "fund_org": fund_org,
            "detail_url": detail, "fund_detail_url": fund_detail,
            "src": "国家自然科学基金委 kd.nsfc.cn", "fetched_at": now,
        }
        items.append(item)
    if save and items:
        _save(items)
    return {"ok": True, "keyword": keyword, "category": category, "by_project": by_project,
            "total": total, "count": len(items), "items": items, "at": now,
            "note": "数据来自 kd.nsfc.cn 匿名成果检索接口，字段按站点原始返回入库；缺项写空，不编造。"}

def _sync_radar_rows(c, rows):
    """把国自然题录同步进「资料库 / 文献流」的 radar_items（幂等，不覆盖人工编辑）。"""
    added = 0
    try:
        cols = {r[1] for r in c.execute("PRAGMA table_info(radar_items)")}
        if not cols:
            return 0
        for r in rows:
            rid = "nsfc:" + str(r.get("id") or "")
            exists = c.execute("SELECT 1 FROM radar_items WHERE id=?", (rid,)).fetchone()
            if exists:
                continue
            ev = json.dumps({
                "authors": r.get("authors") or "", "product": r.get("product") or "",
                "fund_title": r.get("fund_title") or "", "fund_no": r.get("fund_no") or "",
                "fund_grant": r.get("fund_grant") or "", "fund_org": r.get("fund_org") or "",
                "detail_url": r.get("detail_url") or "", "fund_detail_url": r.get("fund_detail_url") or "",
                "src": r.get("src") or "国家自然科学基金委 kd.nsfc.cn",
                "note": "国自然原始题录；摘要接口未提供，待核",
            }, ensure_ascii=False)
            vals = {"id": rid, "cat": r.get("category") or "国自然基金", "jid": "nsfc",
                    "journal": r.get("journal") or "", "tier": "国自然", "lang": "zh",
                    "title": r.get("title") or "", "url": r.get("detail_url") or "",
                    "doi": r.get("doi") or "", "pub": r.get("pub_year") or "", "score": 6,
                    "themes": json.dumps([r.get("category") or "国自然基金"], ensure_ascii=False),
                    "hits": json.dumps(([str(r.get("keyword"))] if r.get("keyword") else []), ensure_ascii=False),
                    "vpair": r.get("fund_title") or "", "evidence": ev, "method": "",
                    "context": "", "created": r.get("fetched_at") or now_s(),
                    "vtype": "nsfc", "abs_cached": "", "abstract": ""}
            keys = [k for k in vals if k in cols]
            sql = "INSERT OR IGNORE INTO radar_items(%s) VALUES(%s)" % (
                ",".join(keys), ",".join("?" for _ in keys))
            c.execute(sql, [vals[k] for k in keys])
            added += 1
    except Exception as e:
        log("同步资料库失败 %r" % e)
    return added


def sync_library(category=""):
    """把已入库的 nsfc_items 一次性补进资料库；返回新增条数。"""
    try:
        c = _conn()
        where, args = "", []
        if category:
            where, args = " WHERE category=?", [category]
        rows = [dict(r) for r in c.execute("SELECT * FROM nsfc_items" + where, args)]
        n = _sync_radar_rows(c, rows)
        c.commit(); c.close()
        return {"ok": True, "synced": n, "total": len(rows), "at": now_s()}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _save(items):
    try:
        c = _conn()
        for it in items:
            c.execute("""INSERT OR IGNORE INTO nsfc_items
                (id,category,keyword,product,title,authors,journal,pub_year,doi,
                 fund_title,fund_no,fund_grant,fund_org,detail_url,fund_detail_url,src,fetched_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                it.get("id"), it.get("category"), it.get("keyword"), it.get("product"),
                it.get("title"), it.get("authors"), it.get("journal"), it.get("pub_year"),
                it.get("doi", ""), it.get("fund_title", ""),
                it.get("fund_no", ""), it.get("fund_grant", ""), it.get("fund_org", ""),
                it.get("detail_url", ""), it.get("fund_detail_url", ""),
                it.get("src", ""), it.get("fetched_at", ""),
            ))
        # V8.1.38：检出的基金/论文同时进入资料库（radar_items），缺口分析的题录数随之增加。
        n = _sync_radar_rows(c, items)
        c.commit(); c.close()
        log("同步资料库新增 %d 条" % n)
    except Exception as e:
        log("_save 失败 %r" % e)

def crawl_categories(cats=None, per_term=8, max_terms=3):
    """按五个研究分类的衍生词批量检索入库。"""
    cats = cats or [c["name"] for c in categories()]
    catmap = {c["name"]: c["terms"] for c in categories()}
    results = []
    for cat in cats:
        terms = catmap.get(cat, [])[:max_terms]
        got = 0
        for kw in terms:
            # 成果主题检索 + 基金项目名检索（同一词各跑一次，覆盖论文与基金两条线）
            for byp in (False, True):
                r = search(kw, cat, 1, per_term, True, by_project=byp)
                got += int(r.get("count") or 0)
                results.append({"category": cat, "keyword": kw, "by_project": byp,
                                "ok": r.get("ok"), "count": r.get("count") or 0,
                                "error": r.get("error") or ""})
        log("分类 %s 入库 %d 条" % (cat, got))
    sync = sync_library()
    return {"ok": True, "results": results, "library_sync": sync, "at": now_s()}

def list_items(category="", keyword="", limit=200, offset=0):
    try:
        c = _conn()
        where, args = [], []
        if category:
            where.append("category=?"); args.append(category)
        if keyword:
            where.append("(title LIKE ? OR keyword LIKE ? OR fund_title LIKE ?)")
            k = "%" + keyword + "%"; args += [k, k, k]
        w = (" WHERE " + " AND ".join(where)) if where else ""
        total = c.execute("SELECT COUNT(*) FROM nsfc_items" + w, args).fetchone()[0]
        rows = c.execute("SELECT * FROM nsfc_items" + w + " ORDER BY fetched_at DESC LIMIT ? OFFSET ?",
                         args + [limit, offset]).fetchall()
        c.close()
        return {"ok": True, "total": total, "items": [dict(r) for r in rows]}
    except Exception as e:
        return {"ok": False, "error": str(e), "items": []}

def status():
    try:
        c = _conn()
        total = c.execute("SELECT COUNT(*) FROM nsfc_items").fetchone()[0]
        bycat = []
        for row in c.execute("SELECT category, COUNT(*) n FROM nsfc_items GROUP BY category ORDER BY n DESC"):
            d = dict(row)
            d["titles"] = [dict(x) for x in c.execute(
                "SELECT title, journal, pub_year, fund_grant, fund_no, detail_url, fetched_at "
                "FROM nsfc_items WHERE category IS ? ORDER BY fetched_at DESC LIMIT 8", (d.get("category"),))]
            bycat.append(d)
        sample = [dict(r) for r in c.execute("SELECT title, journal, pub_year, fund_grant, fetched_at FROM nsfc_items ORDER BY fetched_at DESC LIMIT 3")]
        c.close()
        return {"ok": True, "total": total, "by_category": bycat, "sample": sample,
                "categories": categories(), "updated": _LAST}
    except Exception as e:
        return {"ok": False, "error": str(e)}

def dispatch(path, query=None, body=None):
    query = query or {}; body = body or {}
    q = lambda k, d="": query.get(k, body.get(k, d)) or d
    if path == "/api/nsfc/health":
        return {"ok": True, "db": bool(_DB), "at": now_s()}
    if path == "/api/nsfc/categories":
        return {"ok": True, "categories": categories()}
    if path == "/api/nsfc/status":
        return status()
    if path == "/api/nsfc/search":
        return search(q("keyword"), q("category"), int(q("page", "1") or 1),
                      int(q("size", "12") or 12), save=q("save", "1") != "0",
                      by_project=q("by_project", "0") in ("1", "true", "True"))
    if path == "/api/nsfc/crawl":
        # GET 时后台线程执行，立即返回，避免长请求阻塞单线程服务器 / 前端等待超时
        if q("bg", "1") in ("1", "true", "True"):
            if _CRAWL.get("running"):
                return {"ok": True, "started": True, "note": "批量检索正在进行中", "at": _CRAWL.get("started", "")}
            per = int(q("per_term", "8") or 8)
            def _run():
                _CRAWL["running"] = True; _CRAWL["started"] = now_s(); _CRAWL["error"] = ""
                try:
                    _CRAWL["result"] = crawl_categories(per_term=per)
                except Exception as e:
                    _CRAWL["error"] = str(e); log("后台 crawl 失败 %r" % e)
                finally:
                    _CRAWL["running"] = False; _CRAWL["done"] = now_s()
            threading.Thread(target=_run, daemon=True).start()
            return {"ok": True, "started": True, "note": "已在后台开始按五个分类检索，预计 30–60 秒；稍后点「查看入库统计」", "at": now_s()}
        per = int(q("per_term", "8") or 8)
        return crawl_categories(per_term=per)
    if path == "/api/nsfc/crawl-status":
        return {"ok": True, "running": _CRAWL.get("running"), "started": _CRAWL.get("started"),
                "done": _CRAWL.get("done"), "error": _CRAWL.get("error"),
                "result_summary": ({"requests": len(_CRAWL["result"].get("results", [])),
                                    "items": sum(x.get("count", 0) for x in _CRAWL["result"].get("results", []))}
                                   if _CRAWL.get("result") else None)}
    if path == "/api/nsfc/items":
        return list_items(q("category"), q("keyword"), int(q("limit", "200") or 200),
                          int(q("offset", "0") or 0))
    if path in ("/api/nsfc/sync-library", "/api/nsfc/sync"):
        return sync_library(q("category"))
    return {"ok": False, "error": "unknown path " + path}
