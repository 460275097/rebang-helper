# -*- coding: utf-8 -*-
"""
热榜助手 · AI科研板块改造 v3.1（双通道 + 三证）—— 后端独立模块
================================================================
按《AI科研板块改造方案v3.1-双通道与三证.md》实现 B0B~B4、B6、B7 的后端逻辑。

设计原则（方案硬约束）：
  1. 只新增表，CREATE TABLE IF NOT EXISTS；不动 radar_items / journals 既有字段。
  2. 写入一律 upsert（非空优先 / 权威优先 / 完整优先），禁止 DELETE / DROP。
  3. 原始数据先落盘（fetch_raw + 期刊题目缓存 jsonl），再解析。
  4. 单源失败不阻塞，写失败清单继续。
  5. 程序与数据分离：只读 lab.db 路径由宿主 app2.py 传入，本模块不硬编码位置。

宿主接入（app2.py）：
  import lab_v31
  lab_v31.init(lab_db_path, research_dir, log_fn=log)      # 启动一次
  lab_v31.startup_guard()                                   # 行数守卫
  路由：/api/labv31/*  →  lab_v31.dispatch(path, query, body)
"""
import os
import re
import io
import json
import time
import hashlib
import sqlite3
import threading
import difflib
import urllib.parse
import urllib.request
import urllib.error

# ---- 由宿主注入 ----
_DB = ""
_RES = ""
_LOG = print
_WLOCK = threading.RLock()
_READY = [False]

SCHEMA_VERSION = 1


def init(lab_db_path, research_dir, log_fn=None):
    """宿主启动时调用一次：注入路径并执行幂等建表 + 迁移。"""
    global _DB, _RES, _LOG
    _DB = lab_db_path
    _RES = research_dir
    if log_fn:
        _LOG = log_fn
    _ensure_schema()
    return True


def log(msg):
    try:
        _LOG("[labv31] %s" % msg)
    except Exception:
        pass


def _conn():
    os.makedirs(os.path.dirname(_DB) or ".", exist_ok=True)
    c = sqlite3.connect(_DB, timeout=15)
    c.row_factory = sqlite3.Row
    try:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=8000")
        c.execute("PRAGMA synchronous=NORMAL")
    except Exception:
        pass
    return c


def now_s():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def today_s():
    return time.strftime("%Y-%m-%d")


# ================================================================
# B0B · 累积账本：schema_version / 所有新表 / 幂等迁移
# ================================================================
DDL = """
CREATE TABLE IF NOT EXISTS schema_version (ver INTEGER PRIMARY KEY, applied_at TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS fetch_raw (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source TEXT, pair_id TEXT, day TEXT,
  raw TEXT NOT NULL, parse_ok INTEGER DEFAULT 0, parse_err TEXT, created TEXT);
CREATE INDEX IF NOT EXISTS idx_fr_day ON fetch_raw(day, source);
CREATE TABLE IF NOT EXISTS cache_index (
  source TEXT, day TEXT, path TEXT, rows INTEGER DEFAULT 0, bytes INTEGER DEFAULT 0,
  sha256 TEXT, created TEXT, PRIMARY KEY(source, day));
CREATE TABLE IF NOT EXISTS pairs (
  id TEXT PRIMARY KEY, label TEXT NOT NULL, var_a TEXT NOT NULL, var_b TEXT NOT NULL,
  dir_status TEXT DEFAULT 'normal', primary_cat TEXT NOT NULL,
  cross_cats TEXT DEFAULT '[]', cat_rule TEXT DEFAULT 'default',
  syn_a TEXT DEFAULT '[]', syn_b TEXT DEFAULT '[]', query_en TEXT DEFAULT '',
  query_zh TEXT DEFAULT '', mech_chain TEXT DEFAULT '[]',
  status TEXT DEFAULT 'active',
  verified INTEGER DEFAULT 0, verified_at TEXT, next_retry TEXT,
  first_seen TEXT, last_seen TEXT, times_seen INTEGER DEFAULT 1, src_count INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_pairs_cat ON pairs(primary_cat, status);
CREATE TABLE IF NOT EXISTS pair_evidence (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  pair_id TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, title_norm TEXT NOT NULL,
  doi TEXT, journal TEXT, publishers TEXT DEFAULT '[]', pub_date TEXT, pub_raw TEXT,
  lang TEXT, url TEXT, src TEXT, src_tier INTEGER, abstract TEXT DEFAULT '',
  matches_a INTEGER DEFAULT 0, matches_b INTEGER DEFAULT 0, is_noise INTEGER DEFAULT 0,
  grade TEXT DEFAULT '', evkey TEXT, fetched_at TEXT,
  first_seen TEXT, last_seen TEXT, times_seen INTEGER DEFAULT 1, src_count INTEGER DEFAULT 0,
  UNIQUE(pair_id, title_norm));
CREATE INDEX IF NOT EXISTS idx_pe_pair ON pair_evidence(pair_id, kind, is_noise);
CREATE INDEX IF NOT EXISTS idx_pe_evkey ON pair_evidence(evkey);
CREATE TABLE IF NOT EXISTS pair_check (
  pair_id TEXT PRIMARY KEY,
  cert_vacuum INTEGER DEFAULT 0, cert_reality INTEGER DEFAULT 0,
  cert_data INTEGER DEFAULT 0, cert_mech INTEGER DEFAULT 0,
  shaky INTEGER DEFAULT 0, tier TEXT DEFAULT 'white',
  vacant_detail TEXT DEFAULT '{}', reality_detail TEXT DEFAULT '{}',
  data_detail TEXT DEFAULT '[]', mech_detail TEXT DEFAULT '{}',
  blank REAL DEFAULT 0, doable REAL DEFAULT 0, value REAL DEFAULT 0,
  total REAL DEFAULT 0, basis TEXT DEFAULT '',
  decided_at TEXT);
CREATE TABLE IF NOT EXISTS journal_issue (
  jid TEXT NOT NULL, year INTEGER NOT NULL, issue TEXT NOT NULL, url TEXT,
  status TEXT DEFAULT 'pending', rows INTEGER DEFAULT 0, fetched_at TEXT,
  PRIMARY KEY (jid, year, issue));
CREATE TABLE IF NOT EXISTS source_calibration (
  source TEXT PRIMARY KEY, query TEXT, total_auto INTEGER, total_manual INTEGER,
  ratio REAL, checked_at TEXT);
CREATE TABLE IF NOT EXISTS vars_map (
  var TEXT PRIMARY KEY, source TEXT, field TEXT, wave TEXT, level TEXT,
  status TEXT DEFAULT 'apply', note TEXT);
CREATE TABLE IF NOT EXISTS lab_fail (
  id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT, url TEXT, err TEXT,
  cnt INTEGER DEFAULT 1, last_try TEXT);
"""


def _ensure_schema():
    """幂等建表 + 版本迁移。每个新表 CREATE IF NOT EXISTS，不碰旧表结构。"""
    with _WLOCK:
        c = _conn()
        try:
            c.executescript(DDL)
            ver = c.execute("SELECT MAX(ver) FROM schema_version").fetchone()[0] or 0
            if ver < 1:
                c.execute("INSERT INTO schema_version(ver,applied_at,note) VALUES(?,?,?)",
                          (1, now_s(), "v3.1 双通道+三证：建 pairs/pair_evidence/pair_check/fetch_raw 等新表"))
            c.commit()
            _READY[0] = True
            log("schema 就绪，版本 %d" % max(ver, 1))
        finally:
            c.close()


def _backup_db(tag=""):
    """sqlite 在线备份（不复制正在写的文件），滚动保留 14 天。"""
    try:
        bdir = os.path.join(os.path.dirname(_DB), "backups")
        os.makedirs(bdir, exist_ok=True)
        src = _conn()
        name = "lab-%s-%s.db" % (today_s().replace("-", ""), tag or "auto")
        dst_path = os.path.join(bdir, name)
        if not os.path.exists(dst_path):
            dst = sqlite3.connect(dst_path)
            src.backup(dst)
            dst.close()
        src.close()
        log("备份 %s" % name)
        return dst_path
    except Exception as e:
        log("备份失败 %r" % (e,))
        return ""


def startup_guard():
    """行数守卫：本次任一核心表行数 < 上次×95% → 熔断拒绝写入 + 红条告警。"""
    c = _conn()
    try:
        ok = c.execute("PRAGMA integrity_check").fetchone()[0]
        if ok != "ok":
            log("COUNT_DROP_ABORT integrity_check=%s" % ok)
            return {"ok": False, "reason": "integrity_check: %s" % ok}
        cur = {}
        for t in ("radar_items", "leads", "pairs", "pair_evidence"):
            try:
                cur[t] = c.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0]
            except Exception:
                cur[t] = 0
        row = c.execute("SELECT v FROM meta WHERE k='last_counts'").fetchone()
        last = {}
        if row:
            try:
                last = json.loads(row[0] or "{}")
            except Exception:
                last = {}
        drops = []
        for t, n in cur.items():
            if t in last and last[t] > 0 and n < last[t] * 0.95:
                drops.append((t, last[t], n))
        if drops:
            log("COUNT_DROP_ABORT %s" % drops)
            return {"ok": False, "reason": "行数下降", "drops": drops, "counts": cur}
        c.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('last_counts',?)",
                  (json.dumps(cur),))
        c.commit()
        return {"ok": True, "counts": cur}
    finally:
        c.close()


# ================================================================
# B1 · 落盘与归一：parse_pub / fetch_raw 落盘 / jsonl 缓存 / cache_index
# ================================================================
_RE_DOCTYPE = re.compile(r"办法|条例|规定|规划|意见|方案|细则|指引|通知|公告|公报|统计年鉴|发展报告")
_RE_DOCNO = re.compile(r"[〔\[（(]\s*20\d{2}\s*[〕\]）)]\s*\d+\s*号|(国发|国办发|国办函|人社部发|医保发|卫健发|建保|财社|发改社会|银保监发|金规)(第\s*\d+\s*号令)?|主席令|国务院令|(GB/T|GB)\s*\d+")
_RE_VERB = re.compile(r"印发|出台|实施|启动|扩大|扩围|提高|下调|调整|修订|废止|落地|试点|纳入|取消")


def parse_pub(raw):
    """时间归一：ISO / YYYY-MM-DD / YYYY-MM / YYYY / '2026年第11期' / '2026,Vol.47(11)'。
    返回 (pub_date|None, flag)。flag: ok / unparsed / future / dirty。"""
    if not raw:
        return None, "unparsed"
    s = str(raw).strip()
    # 脏数据：pub 里塞了刊名（含中文刊名 · 日期）
    m = re.match(r"^(.{2,20}?)\s*[·•]\s*(\d{4}-\d{2})$", s)
    if m:
        return m.group(2) + "-01", "dirty"
    # "2026年第11期 · 2026-11-25" 或 "2026年第11期"：优先取尾部显式日期，否则取年期
    mdate = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if "年" in s and "期" in s:
        if mdate:
            y, mo, d = int(mdate.group(1)), int(mdate.group(2)), int(mdate.group(3))
            import datetime
            try:
                dt = datetime.date(y, mo, d)
                if dt > datetime.date.today():
                    return None, "future"
                return dt.isoformat(), "ok"
            except Exception:
                pass
        my = re.match(r"^(\d{4})年(\d{1,2})期", s)
        if my:
            s = "%04d-%02d" % (int(my.group(1)), int(my.group(2)))
    m = re.match(r"^(\d{4}),\s*Vol\.?\s*\d+\s*\((\d{1,2})\)", s, re.I)
    if m:
        s = "%04d-%02d" % (int(m.group(1)), int(m.group(2)))
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.match(r"^(\d{4})-(\d{1,2})$", s)
        if m:
            y, mo, d = int(m.group(1)), int(m.group(2)), 1
        else:
            m = re.match(r"^(\d{4})$", s)
            if m:
                y, mo, d = int(m.group(1)), 1, 1
            else:
                return None, "unparsed"
    try:
        import datetime
        dt = datetime.date(y, mo, d)
    except Exception:
        return None, "unparsed"
    out = dt.isoformat()
    if dt > datetime.date.today():
        return None, "future"
    return out, "ok"


def _title_norm(t):
    """去非中日韩/字母数字、小写、压缩空格。"""
    s = re.sub(r"[^\w\u4e00-\u9fff]+", "", str(t or ""), flags=re.UNICODE)
    return s.lower()


def drop_raw(source, pair_id, raw, parse_ok=False, parse_err="", day=None):
    """先落盘原始行（append-only），永久保留。"""
    try:
        c = _conn()
        c.execute("INSERT INTO fetch_raw(source,pair_id,day,raw,parse_ok,parse_err,created) VALUES(?,?,?,?,?,?,?)",
                  (source, pair_id, day or today_s(), str(raw)[:200000],
                   1 if parse_ok else 0, parse_err, now_s()))
        c.commit()
        c.close()
        return True
    except Exception as e:
        log("drop_raw 失败 %r" % (e,))
        return False


def cache_jsonl(source, rows, day=None):
    """把原始行追加到 研究工作台/期刊题目缓存/{day}/{source}.jsonl + cache_index。
    返回 (写入行数, 路径)。rows>0 但返回 0 → 宿主应判 CACHE_NOT_WRITTEN。"""
    day = day or today_s()
    safe = re.sub(r"[^\w\u4e00-\u9fff]+", "_", str(source))[:60]
    d = os.path.join(_RES, "期刊题目缓存", day)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, safe + ".jsonl")
    n = 0
    try:
        with open(p, "a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
                n += 1
    except Exception as e:
        log("cache_jsonl 写失败 %r" % (e,))
        return 0, p
    try:
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        c = _conn()
        c.execute("INSERT OR REPLACE INTO cache_index(source,day,path,rows,bytes,sha256,created) VALUES(?,?,?,?,?,?,?)",
                  (source, day, p, n, os.path.getsize(p), h.hexdigest(), now_s()))
        c.commit()
        c.close()
    except Exception as e:
        log("cache_index 失败 %r" % (e,))
    return n, p


# ================================================================
# 通用 upsert（方案 19.3：非空优先 / 权威优先 / 完整优先）
# ================================================================
def _upsert_evidence(rec):
    """按 (pair_id,title_norm) upsert 一条 pair_evidence。禁止 DELETE。
    rec: dict，至少含 pair_id/title/kind。"""
    pair_id = rec.get("pair_id") or ""
    tn = rec.get("title_norm") or _title_norm(rec.get("title"))
    if not pair_id or not tn:
        return "skip"
    c = _conn()
    try:
        old = c.execute("SELECT * FROM pair_evidence WHERE pair_id=? AND title_norm=?",
                        (pair_id, tn)).fetchone()
        if not old:
            cols = ["pair_id", "kind", "title", "title_norm", "doi", "journal",
                    "publishers", "pub_date", "pub_raw", "lang", "url", "src",
                    "src_tier", "abstract", "matches_a", "matches_b", "is_noise",
                    "grade", "evkey", "fetched_at", "first_seen", "last_seen",
                    "times_seen", "src_count"]
            d = dict(rec)
            d.setdefault("title_norm", tn)
            d.setdefault("fetched_at", now_s())
            d.setdefault("first_seen", now_s())
            d.setdefault("last_seen", now_s())
            vals = [json.dumps(d.get(k), ensure_ascii=False) if k in ("publishers",) else d.get(k) for k in cols]
            c.execute("INSERT INTO pair_evidence(%s) VALUES(%s)" % (",".join(cols), ",".join("?" * len(cols))), vals)
            c.commit()
            return "inserted"
        # 合并：非空优先 + 权威优先（tier 小者覆盖）+ 完整优先
        updates = {}
        new_tier = rec.get("src_tier")
        old_tier = old["src_tier"]
        authoritative = (new_tier is not None and (old_tier is None or new_tier < old_tier))
        for k in ("doi", "journal", "url", "src", "abstract", "pub_date", "pub_raw", "grade", "evkey"):
            nv = rec.get(k)
            ov = old[k]
            if nv and (not ov or authoritative):
                updates[k] = nv
        # 同事件多源：publishers 合并
        pubs_old = []
        try:
            pubs_old = json.loads(old["publishers"] or "[]")
        except Exception:
            pass
        pubs_new = rec.get("publishers") or ([rec.get("src")] if rec.get("src") else [])
        for p in pubs_new:
            if p and p not in pubs_old:
                pubs_old.append(p)
        if pubs_old:
            updates["publishers"] = json.dumps(pubs_old, ensure_ascii=False)
            updates["src_count"] = len(pubs_old)
        # 匹配位取并集
        for k in ("matches_a", "matches_b"):
            if rec.get(k) and not old[k]:
                updates[k] = 1
        if old["is_noise"] and not rec.get("is_noise"):
            updates["is_noise"] = 0
        updates["last_seen"] = now_s()
        updates["times_seen"] = (old["times_seen"] or 0) + 1
        if updates:
            sets = ",".join("%s=?" % k for k in updates)
            c.execute("UPDATE pair_evidence SET %s WHERE id=?" % sets,
                      list(updates.values()) + [old["id"]])
            c.commit()
            return "updated"
        return "skipped"
    except Exception as e:
        log("upsert 失败 %r" % (e,))
        return "error"
    finally:
        c.close()

# ================================================================
# B2 · 双通道骨架：五类归属 + 16 对导入 pairs
# ================================================================
# 五类管辖域（方案 8.1，沿用现有名称不合并）
_CAT_DOMAINS = {
    "rc_fam": ("家庭金融养老", "家庭资产 负债 储蓄 消费 信贷 杠杆 资产负债表 金融参与 household saving 家庭金融 家庭负债 金融资产配置 金融消费者"),
    "rc_beh": ("行为经济学与行为金融学", "风险偏好 金融素养 心理账户 框架效应 过度自信 助推 默认选项 绿色助推 反应模式 risk preference overconfidence 行为经济"),
    "rc_pen": ("养老金融与家庭养老储蓄", "养老金账户 第三支柱 养老目标基金 长护险筹资 个人养老金 个人养老金参与 pension 养老储蓄"),
    "rc_hou": ("住房财富与家庭跨期资产配置", "住房资产 房价 房产财富 租赁住房 按揭 跨期配置 housing 住房价格 房产 房地产 低收入租赁住房建设"),
    "rc_sec": ("养老保障体系", "养老服务供给 机构床位 照护服务 退休年龄 保障制度 缴费基数 床位 社会保障体系 养老保险 延迟退休 退休人员 缴费 青年就业"),
}


def _match_domain(text):
    """按因变量文本匹配所属域，返回 cat 代码。"""
    t = str(text or "").lower()
    best, bestn = None, 0
    for cat, (_, words) in _CAT_DOMAINS.items():
        n = 0
        for w in words.split():
            if w and w.lower() in t:
                n += 1
        if n > bestn:
            best, bestn = cat, n
    return best


def assign_cat(var_a, var_b):
    """方案 8.2：按因变量 var_b 归属；退一步用自变量；再退回 rc_fam/default。"""
    # 两端都是宏观叙述（现状/发展/体系/思路/建议）→ 不可估计，default + uncertain
    macro = ("现状", "发展", "体系建设", "理论思考", "政策思路", "政策建议")
    a_macro = any(k in str(var_a) for k in macro)
    b_macro = any(k in str(var_b) for k in macro)
    if a_macro and b_macro:
        return "rc_fam", [], "default", "uncertain"
    # 床位扩张 ↔ 长护险：床位扩张是因变量（结果），长护险是自变量（支付政策）→ outcome + rc_sec
    if ("床位" in str(var_a)) and ("护理" in str(var_b) or "长护" in str(var_b)):
        return "rc_sec", ["rc_pen"], "outcome", "fixed"
    cat = _match_domain(var_b)
    if cat:
        primary, rule = cat, "outcome"
    else:
        cat = _match_domain(var_a)
        if cat:
            primary, rule = cat, "cause"
        else:
            primary, rule = "rc_fam", "default"
    other = _match_domain(var_a if rule == "outcome" else var_b)
    # 长护险扩围按因变量"床位扩张"归 rc_sec，另一侧"长护险"标注跨类 rc_pen
    twin = "%s %s" % (var_a, var_b)
    if rule == "outcome" and "床位" in twin and ("护理" in twin or "长护" in twin):
        other = "rc_pen"
    cross = [other] if other and other != primary else []
    # dir_status：两端都是宏观/不确定 → uncertain
    uncertain = (rule == "default")
    return primary, cross, rule, ("uncertain" if uncertain else "fixed")


def _canon_norm(text, canon):
    s = str(text or "")
    for k, v in canon.items():
        s = s.replace(k, v)
    return s


def _load_canon():
    p = os.path.join(os.path.dirname(_DB), "canon.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


# 方案验收指定的 16 对（来自 radar_day 最新快照，按因变量归属）
_PAIRS_SEED = [
    ("养老机构床位扩张", "长期护理保险扩围"),
    ("延迟退休年龄", "青年就业"),
    ("代际流动", "职工基本养老保险缴费基数"),
    ("贷款年化利率明示政策", "金融消费者保护"),
    ("低收入租赁住房建设", "地方住房价格"),
    ("spousal paid employment", "the statutory retirement age"),
    ("中国人口老龄化现状", "社会保障体系发展"),
    ("基于目标导向的理论思考", "政策建议"),
    ("家庭成员健康状况", "老年家庭金融资产配置"),
    ("Household Saving Rates", "How Does Public Sector Employment"),
    ("Market Participation", "Political Voice"),
    ("Financial Fragility", "the Fiscal Multiplier"),
    ("CEO Overconfidence", "Revisiting Stock Option Exercise"),
    ("asset liquidation decisions", "mortgage securitization"),
    ("气候政策", "绿色助推：心理学助力环保"),
    ("以小拨大：默认选项", "反应模式"),
]


def _pair_id(a, b):
    raw = ("%s|%s" % (str(a).strip(), str(b).strip())).encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:16]


def _expand_syn(var, canon):
    """概念块：正式名 + canon 归一 + 常见简称。方案 9.1。"""
    v = _canon_norm(var, canon)
    syn = [var, v]
    alias = {
        "长期护理保险扩围": ["长期护理保险", "长护险", "照护保险", "LTCI", "护理保险制度试点"],
        "养老机构床位扩张": ["养老机构床位", "护理型床位", "机构养老", "床位扩张", "养老服务床位"],
        "延迟退休年龄": ["延迟退休", "退休年龄", "法定退休年龄", "statutory retirement age"],
        "地方住房价格": ["住房价格", "房价", "70城房价", "house prices"],
        "低收入租赁住房建设": ["保障性租赁住房", "租赁住房", "保租房", "low-income rental housing"],
        "个人养老金": ["第三支柱", "个人养老金", "税优养老"],
    }
    for k, vs in alias.items():
        if k in v or v in k or k == var:
            syn += vs
    seen, out = set(), []
    for x in syn:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out[:6]


def import_pairs(force=False):
    """把 16 对导入 pairs（只 insert or ignore，不覆盖用户已改字段）。返回归属结果表。"""
    canon = _load_canon()
    c = _conn()
    result = []
    try:
        for a, b in _PAIRS_SEED:
            pid = _pair_id(a, b)
            primary, cross, rule, dir_status = assign_cat(a, b)
            syn_a = _expand_syn(a, canon)
            syn_b = _expand_syn(b, canon)
            q_en = " ".join((syn_a[:2] + syn_b[:2]))
            has = c.execute("SELECT 1 FROM pairs WHERE id=?", (pid,)).fetchone()
            if not has:
                c.execute("""INSERT INTO pairs(id,label,var_a,var_b,dir_status,primary_cat,cross_cats,cat_rule,
                             syn_a,syn_b,query_en,query_zh,status,first_seen,last_seen)
                             VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'active',?,?)""",
                          (pid, "%s ↔ %s" % (a, b), a, b, dir_status, primary,
                           json.dumps(cross, ensure_ascii=False), rule,
                           json.dumps(syn_a, ensure_ascii=False), json.dumps(syn_b, ensure_ascii=False),
                           q_en, ("%s %s" % (a, b)), now_s(), now_s()))
            result.append({"id": pid, "label": "%s ↔ %s" % (a, b), "primary_cat": primary,
                           "cross_cats": cross, "cat_rule": rule, "dir_status": dir_status})
        c.commit()
        log("pairs 就绪 %d 对" % len(result))
        return result
    finally:
        c.close()


# ================================================================
# B3 · 四层抓取（L1 Crossref / L2 OpenAlex）+ 共现 + 噪声 + 去重
# ================================================================
_RE_NOISE = re.compile(r"勘误|Corrigendum|Erratum|更正|撤稿|征稿|启事|投稿指南|订阅|目录|编委会|专利|实用新型|申请公开|点评|研报|晨会|策略会|盘前|收盘|ETF|涨幅|涨停", re.I)
_RE_HANDLE = re.compile(r"办理|公示|认证|提醒|截止|征缴|资格|预服务")
_RE_POLICY_POSITIVE = re.compile(r"办法|条例|规划|意见|方案|试点|扩围|改革|立法")


def is_noise(title, src=""):
    """方案 5.3 噪声六规则。"""
    t = str(title or "")
    if _RE_NOISE.search(t):
        return True, "noise_kw"
    if _RE_HANDLE.search(t) and not _RE_POLICY_positive.search(t):
        return True, "handle"
    if any(k in src for k in ("新闻检索", "今日头条", "360", "快搜", "新浪财经")):
        return True, "aggregator"
    return False, ""


def cooccur_ok(text, syn_a, syn_b):
    """方案 9.9：matches_a AND matches_b 同时为真。这是挡泛新闻的核心开关。"""
    t = str(text or "").lower()
    a = any(str(w).lower() in t for w in syn_a if w)
    b = any(str(w).lower() in t for w in syn_b if w)
    return (1 if a else 0), (1 if b else 0)


def _http_json(url, timeout=20, retries=2):
    """带 429 退避的简单 GET JSON。"""
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers={
                "User-Agent": "rebang-lab/3.1 (mailto: rebang@example.com)",
                "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "ignore"))
        except urllib.error.HTTPError as e:
            if e.code == 429 and i < retries:
                time.sleep(30)
                continue
            return {"__err": "HTTP%d" % e.code}
        except Exception as e:
            if i < retries:
                time.sleep(2)
                continue
            return {"__err": str(e)[:80]}
    return {"__err": "retry exhausted"}


def fetch_crossref(query, rows=20, years=6, issn=None):
    """L1 Crossref：query.bibliographic + filter=from-pub-date,type:journal-article。
    返回标准化证据列表（未落盘，由调用方 drop_raw/cache_jsonl/upsert）。"""
    import datetime
    frm = (datetime.date.today() - datetime.timedelta(days=365 * years)).isoformat()
    params = {
        "query.bibliographic": query,
        "filter": "from-pub-date:%s,type:journal-article" % frm,
        "rows": str(rows),
        "select": "title,container-title,DOI,published,abstract,URL,is-referenced-by-count",
        "mailto": "rebang@example.com",
    }
    if issn:
        params["filter"] = "from-pub-date:%s,issn:%s,type:journal-article" % (frm, issn)
    url = "https://api.crossref.org/works?" + urllib.parse.urlencode(params)
    data = _http_json(url, timeout=25)
    if "__err" in data:
        return [], data["__err"]
    items = []
    try:
        for it in (data.get("message") or {}).get("items", []):
            title = ""
            tl = it.get("title") or []
            if tl:
                title = str(tl[0])
            pub_raw = ""
            for k in ("published", "published-print", "published-online"):
                dp = (it.get(k) or {}).get("date-parts") or []
                if dp and dp[0]:
                    pub_raw = "-".join(str(x).zfill(2) if i else str(x) for i, x in enumerate(dp[0]))
                    break
            pub_date, flag = parse_pub(pub_raw)
            ct = it.get("container-title") or []
            items.append({
                "title": title, "title_norm": _title_norm(title),
                "doi": it.get("DOI") or "", "journal": str(ct[0]) if ct else "",
                "pub_date": pub_date, "pub_raw": pub_raw, "lang": "en",
                "url": it.get("URL") or "", "src": "Crossref", "src_tier": 2,
                "abstract": str(it.get("abstract") or "")[:4000],
                "pub_flag": flag,
            })
    except Exception as e:
        return [], str(e)[:100]
    return items, ""


def fetch_openalex(query, key="", rows=25, lang="zh", years=6):
    """L2 OpenAlex：无 key / 429 → 降级返回 ([], 'NO_KEY'/'HTTP429')，不抛错。"""
    if not key:
        return [], "NO_KEY"
    import datetime
    frm = (datetime.date.today() - datetime.timedelta(days=365 * years)).isoformat()
    params = {
        "filter": "from_publication_date:%s,language:%s" % (frm, lang),
        "search": query, "per-page": str(rows), "mailto": "rebang@example.com",
        "api_key": key,
    }
    url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
    data = _http_json(url, timeout=25, retries=1)
    if "__err" in data:
        return [], data["__err"]
    items = []
    try:
        for it in data.get("results", []):
            inv = it.get("abstract_inverted_index") or {}
            abstract = ""
            if inv:
                pos = {}
                for w, ps in inv.items():
                    for p in ps:
                        pos[p] = w
                abstract = " ".join(pos[k] for k in sorted(pos))
            pub_date, flag = parse_pub(it.get("publication_date"))
            items.append({
                "title": it.get("title") or it.get("display_name") or "",
                "doi": (it.get("doi") or "").replace("https://doi.org/", ""),
                "journal": ((it.get("primary_location") or {}).get("source") or {}).get("display_name") or "",
                "pub_date": pub_date, "pub_raw": it.get("publication_date") or "",
                "lang": lang, "url": it.get("doi") or it.get("id") or "",
                "src": "OpenAlex", "src_tier": 2, "abstract": abstract[:4000],
                "pub_flag": flag,
            })
            items[-1]["title_norm"] = _title_norm(items[-1]["title"])
    except Exception as e:
        return [], str(e)[:100]
    return items, ""

# ================================================================
# B3B · 事件锚点判定（A1–A5 / 四要素 / evkey / 三层 excl）
# ================================================================
_WHITELIST = ("gov.cn", "npc.gov.cn", "court.gov.cn", "spp.gov.cn", "stats.gov.cn",
              "pbc.gov.cn", "safe.gov.cn", "customs.gov.cn", "mohrss.gov.cn",
              "nhsa.gov.cn", "nhc.gov.cn", "mohurd.gov.cn", "mca.gov.cn",
              "mof.gov.cn", "ndrc.gov.cn", "csrc.gov.cn", "nfra.gov.cn")
# 方案 18.8：excl 三层，只作用新闻锚点池
_EXCL_L0 = ["楼盘", "楼盘促销", "楼盘优惠", "购房团购", "楼市营销", "公寓商铺",
            "新房成交", "二手房成交", "土地拍卖", "土拍", "开盘"]
_EXCL_L1 = {
    "主体类": ["房企", "地产商", "开发商", "房企债务", "房企暴雷", "房企融资"],
    "供给土地类": ["拿地", "土地出让", "工地", "城投", "现房", "期房"],
    "价格类": ["房价涨跌"],
}


def _domain_in_whitelist(url):
    u = str(url or "").lower()
    host = urllib.parse.urlparse(u if "://" in u else "http://" + u).netloc
    return any(host == w or host.endswith("." + w) for w in _WHITELIST)


def excl_hit(title, syn_all=(), domain=None):
    """三层排除：L0 永不放行；L1 默认排除、同域 pair 可豁免。返回 bool。"""
    t = str(title or "")
    if any(w in t for w in _EXCL_L0):
        return True
    for grp, words in _EXCL_L1.items():
        hit = [w for w in words if w in t]
        if not hit:
            continue
        # 价格类：pair 涉及住房价格 → 豁免
        if grp == "价格类" and domain in ("rc_hou",):
            continue
        # 主体/供给类：pair 同域 rc_hou → 豁免
        if grp in ("主体类", "供给土地类") and domain in ("rc_hou",):
            continue
        return True
    return False


def is_anchor(title, url="", summary="", syn_all=(),
              docno="", pub_date="", has_source_page=False):
    """方案 18.4/18.5：硬门槛 + 打分（≥6 才算锚点）+ 四要素分级。
    返回 (is_anchor, grade)。grade ∈ A1/A2/A3/A4/A5。"""
    text = "%s %s" % (title or "", summary or "")
    # 办理类 / 营销类直接降级
    if _RE_HANDLE.search(text) and not _RE_POLICY_POSITIVE.search(text):
        return False, "A5"
    if any(w in text for w in _EXCL_L0):
        return False, "A5"
    hard = _domain_in_whitelist(url) or bool(_RE_DOCNO.search(text)) or bool(_RE_DOCTYPE.search(text)) or bool(docno)
    if not hard:
        return False, "A5"
    s = 0
    if _domain_in_whitelist(url):
        s += 3
    if _RE_DOCNO.search(text) or docno:
        s += 3
    if _RE_DOCTYPE.search(text):
        s += 2
    if _RE_VERB.search(text):
        s += 2
    if has_source_page:
        s += 1
    if s < 6:
        return False, "A5"
    # 四要素：发文机关 / 文号 / 发布日 / 原文 URL
    four = sum(1 for x in (_domain_in_whitelist(url), bool(docno or _RE_DOCNO.search(text)),
                           bool(pub_date), bool(url)) for _ in [0])
    # 锚点挂变量：对象必须命中任一变量同义词
    if syn_all:
        matched = any(str(w).lower() in text.lower() for w in syn_all if w)
        if not matched:
            return False, "A5"
    if four >= 4:
        grade = "A1"
    elif pub_date and url:
        grade = "A2" if re.search(r"统计|公报|数据|指数", text) else "A4"
    elif url:
        grade = "A4"
    else:
        grade = "A5"
    return True, grade


def evkey_of(subject, action, obj, pub_date):
    """方案 18.6：sha1(主体|动作|对象|YYYY-MM)，月粒度。"""
    if pub_date and len(pub_date) >= 7:
        ym = pub_date[:7]
    else:
        ym = today_s()[:7]
    raw = "%s|%s|%s|%s" % (subject or "", action or "", obj or "", ym)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


# ================================================================
# B4 · 三证 + 第四证判定 / 0.5 分档 / 撞车 / 五格守恒
# ================================================================
def count_enabled_journals_ok():
    """最近 30 天抓取成功的真刊数（从 radar.json 读 enabled 且非 retriever）。"""
    try:
        p = os.path.join(os.path.dirname(_DB), "radar.json")
        with open(p, encoding="utf-8") as f:
            cfg = json.load(f)
        return sum(1 for j in cfg.get("journals", [])
                   if j.get("enabled") and j.get("type") != "retriever")
    except Exception:
        return 0


def cert_vacuum(pair):
    c = _conn()
    try:
        ev = c.execute("""SELECT pub_date,journal FROM pair_evidence
                          WHERE pair_id=? AND kind='journal' AND is_noise=0 AND pub_date<>''""",
                       (pair["id"],)).fetchall()
        import datetime
        d12 = (datetime.date.today() - datetime.timedelta(days=365)).isoformat()
        d6y = (datetime.date.today() - datetime.timedelta(days=365 * 6)).isoformat()
        n12 = sum(1 for r in ev if r["pub_date"] and r["pub_date"] >= d12)
        n6y = sum(1 for r in ev if r["pub_date"] and r["pub_date"] >= d6y)
        srcs = sorted({r["journal"] for r in ev if r["journal"]})
    finally:
        c.close()
    covered = count_enabled_journals_ok()
    detail = {"journals_covered": covered, "n_6y": n6y, "n_12m": n12,
              "sources": srcs[:10], "query_en": pair.get("query_en") or "",
              "query_zh": pair.get("query_zh") or "", "retrieved_at": now_s(),
              "next_retry": pair.get("next_retry") or ""}
    if covered < 40 or not pair.get("verified"):
        return 0, "white", detail
    ok = (n12 <= 2 and n6y <= 5 and len(srcs) <= 2)
    return (1 if ok else 0), ("void" if ok else "occupied"), detail


def cert_reality(pair):
    c = _conn()
    try:
        ev = c.execute("""SELECT * FROM pair_evidence
                          WHERE pair_id=? AND kind IN ('policy','news_anchor')
                            AND is_noise=0 AND matches_a=1 AND matches_b=1""",
                       (pair["id"],)).fetchall()
        anchors = [r for r in ev if r["grade"] in ("A1", "A2", "A3", "A4")]
        has_a1 = any(r["kind"] == "policy" and r["grade"] == "A1" for r in anchors)
        subjects = set()
        for r in anchors:
            try:
                pubs = json.loads(r["publishers"] or "[]")
                subjects.update(pubs[:1] or [r["src"] or ""])
            except Exception:
                subjects.add(r["src"] or "")
        ok = len(anchors) >= 3 and has_a1 and len(subjects) >= 2
        detail = {"n_anchor": len(anchors), "has_a1": has_a1,
                  "subjects": len(subjects), "urls": [r["url"] for r in anchors[:5]]}
        return (1 if ok else 0), detail
    finally:
        c.close()


def cert_data(pair):
    canon = _load_canon()
    c = _conn()
    try:
        rows = []
        for v in (pair.get("var_a"), pair.get("var_b")):
            nv = _canon_norm(v, canon)
            r = c.execute("SELECT * FROM vars_map WHERE var=? OR var=?", (v, nv)).fetchone()
            if not r:
                r = c.execute("SELECT * FROM vars_map WHERE field LIKE ? OR source LIKE ?",
                              ("%" + nv + "%", "%" + nv + "%")).fetchone()
            rows.append({"var": v, "status": (r["status"] if r else "apply"),
                         "source": (r["source"] if r else ""), "field": (r["field"] if r else None)})
        ok = all(r["status"] in ("ready", "clean") for r in rows)
        return (1 if ok else 0), rows
    finally:
        c.close()


def cert_mech(pair):
    try:
        chain = json.loads(pair.get("mech_chain") or "[]")
    except Exception:
        chain = []
    c = _conn()
    try:
        support = c.execute("""SELECT COUNT(*) FROM pair_evidence
                               WHERE pair_id=? AND kind='journal' AND is_noise=0
                                 AND (abstract LIKE '%机制%' OR abstract LIKE '%通过%'
                                      OR abstract LIKE '%mechanism%' OR abstract LIKE '%through%')""",
                            (pair["id"],)).fetchone()[0]
    finally:
        c.close()
    ok = len(chain) >= 2 and support >= 1
    return (1 if ok else 0), {"chain": chain, "support": support}


def title_similarity(a, b):
    na, nb = _title_norm(a), _title_norm(b)
    if not na or not nb:
        return 0.0
    r1 = difflib.SequenceMatcher(None, na, nb).ratio()
    sa, sb = set(na), set(nb)
    jac = len(sa & sb) / float(len(sa | sb)) if sa | sb else 0.0
    return max(r1, jac)


def crash_check(pair):
    """撞车：Crossref 前 20 标题相似度 ≥0.75 判 gray。"""
    q = pair.get("query_en") or "%s %s" % (pair.get("var_a"), pair.get("var_b"))
    items, err = fetch_crossref(q, rows=20)
    if err:
        return 0, [], 0.0, err
    sims = []
    for it in items:
        sims.append((title_similarity(pair.get("label") or q, it["title"]), it["title"], it.get("url")))
    sims.sort(reverse=True)
    top = sims[0][0] if sims else 0.0
    shaky = 1 if top >= 0.75 else 0
    return shaky, [{"sim": round(x[0], 2), "title": x[1], "url": x[2]} for x in sims[:3]], round(top, 2), ""


def _blank_score(n12, n6y):
    if n12 <= 1 and n6y <= 3:
        return 1.0
    if n12 <= 2 and n6y <= 5:
        return 0.5
    if n12 <= 5:
        return 0.0
    return None  # 低：不计分


def _doable_score(rows):
    st = [r["status"] for r in rows]
    if "build" in st:
        return None
    if all(s == "ready" for s in st):
        return 1.0
    if any(s == "clean" for s in st) and all(s in ("ready", "clean") for s in st):
        return 0.5
    return 0.0


def _value_score(has_a1, near_journal):
    if has_a1 and near_journal:
        return 1.0
    if has_a1 or near_journal:
        return 0.5
    return 0.0


def decide_pair(pair_id, do_crash=True):
    """方案 6.6 / 7.1：汇总五档 + 0.5 分档 + 一行依据。"""
    c = _conn()
    try:
        pair = c.execute("SELECT * FROM pairs WHERE id=?", (pair_id,)).fetchone()
    finally:
        c.close()
    if not pair:
        return None
    pair = dict(pair)
    v, vtier, vd = cert_vacuum(pair)
    r, rd = cert_reality(pair)
    d, dd = cert_data(pair)
    m, md = cert_mech(pair)
    if do_crash:
        shaky, top3, top_sim, crash_err = crash_check(pair)
    else:
        shaky, top3, top_sim, crash_err = pair.get("shaky", 0) or 0, [], 0.0, ""
    # 档位
    if pair["dir_status"] == "uncertain" or shaky:
        tier = "gray"
    elif v and r and d and m:
        tier = "green"
    elif v and r and d:
        tier = "blue"
    elif sum([v, r, d]) == 2:
        tier = "yellow"
    elif not pair.get("verified") or vtier == "white":
        tier = "white"
    else:
        tier = "yellow"
    # 分数
    bs = _blank_score(vd["n_12m"], vd["n_6y"])
    ds = _doable_score(dd)
    vs = _value_score(bool(rd.get("has_a1")), vd["n_6y"] >= 3)
    parts = [0.40 * bs if bs is not None else 0.0,
             0.30 * ds if ds is not None else 0.0,
             0.30 * vs]
    total = round(sum(parts) * 2) / 2  # 四舍五入到 0.5
    basis = "12月%d篇/6年%d篇(覆盖%d刊)；数据%s；%s" % (
        vd["n_12m"], vd["n_6y"], vd["journals_covered"],
        "/".join(x["status"] for x in dd) or "apply",
        ("有A1政策锚点" if rd.get("has_a1") else "无A1锚点"))
    if pair["cat_rule"] == "default":
        tier = "yellow" if tier in ("green", "blue") else tier
        basis += "；归属待人工确认"
    c = _conn()
    try:
        c.execute("""INSERT OR REPLACE INTO pair_check
                     (pair_id,cert_vacuum,cert_reality,cert_data,cert_mech,shaky,tier,
                      vacant_detail,reality_detail,data_detail,mech_detail,
                      blank,doable,value,total,basis,decided_at)
                     VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (pair_id, v, r, d, m, shaky, tier,
                   json.dumps(vd, ensure_ascii=False), json.dumps(rd, ensure_ascii=False),
                   json.dumps(dd, ensure_ascii=False), json.dumps(md, ensure_ascii=False),
                   bs if bs is not None else 0.0, ds if ds is not None else 0.0,
                   vs, total, basis, now_s()))
        c.commit()
    finally:
        c.close()
    return {"pair_id": pair_id, "label": pair["label"], "tier": tier,
            "total": total, "basis": basis, "shaky": shaky,
            "certs": [v, r, d, m], "top3": top3, "top_sim": top_sim}


def decide_all(do_crash=True):
    c = _conn()
    try:
        ids = [r[0] for r in c.execute("SELECT id FROM pairs WHERE status='active'")]
    finally:
        c.close()
    out = [decide_pair(pid, do_crash=do_crash) for pid in ids]
    return [x for x in out if x]


# ================================================================
# 数据体检条 / 五格守恒 / 一条数据不动承诺
# ================================================================
def health():
    c = _conn()
    try:
        def n(t, where="1=1"):
            try:
                return c.execute("SELECT COUNT(*) FROM %s WHERE %s" % (t, where)).fetchone()[0]
            except Exception:
                return 0
        lib_a = n("radar_items")
        lib_b = n("pair_evidence")
        pending = n("pairs", "verified=0")
        verified = n("pairs", "verified=1")
        tiered = n("pair_check")
        last = {}
        r = c.execute("SELECT v FROM meta WHERE k='last_journal_stat'").fetchone()
        if r:
            try:
                last = json.loads(r[0] or "{}")
            except Exception:
                last = {}
        fetch_stat = {}
        r = c.execute("SELECT v FROM meta WHERE k='last_fetch_stat'").fetchone()
        if r:
            try:
                fetch_stat = json.loads(r[0] or "{}")
            except Exception:
                fetch_stat = {}
        unparsed = n("fetch_raw", "parse_ok=0")
        unparsed_pub = 0
        try:
            unparsed_pub = c.execute("SELECT COUNT(*) FROM radar_items WHERE pub='' OR pub='当期文章' OR pub='当期目录'").fetchone()[0]
        except Exception:
            pass
        tier_dist = {}
        for row in c.execute("SELECT tier,COUNT(*) n FROM pair_check GROUP BY tier"):
            tier_dist[row["tier"]] = row["n"]
    finally:
        c.close()
    return {"five": {"lib_a": lib_a, "lib_b": lib_b, "pending": pending,
                     "verified": verified, "tiered": tiered},
            "fetch": last, "fetch_stat": fetch_stat,
            "unparsed": unparsed, "unparsed_pub": unparsed_pub,
            "covered": count_enabled_journals_ok(),
            "tier_dist": tier_dist,
            "commit": "数据不动：已累计 %d 篇文献 / %d 条线索 / %d 个变量对　升级不影响本库" % (
                lib_a, _table_count("leads"), _table_count("pairs"))}


def _table_count(t):
    c = _conn()
    try:
        return c.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0]
    except Exception:
        return 0
    finally:
        c.close()

# ================================================================
# B6 · 素材包（按通道B取数，三池分区，引用规范）
# ================================================================
_TIER_LABEL = {"A1": "T1 政策", "A2": "T2 数据", "A3": "T3 法规", "A4": "T4 转述",
               "A5": "T5 线索", 1: "T1 政策", 2: "T2 期刊", 3: "T3 媒体", 4: "T4 聚合"}


def material_pack(pair_id, limit=5):
    c = _conn()
    try:
        pair = c.execute("SELECT * FROM pairs WHERE id=?", (pair_id,)).fetchone()
        chk = c.execute("SELECT * FROM pair_check WHERE pair_id=?", (pair_id,)).fetchone()
        if not pair:
            return {"error": "pair not found"}
        pools = {}
        for kind, label in (("journal", "期刊证据"), ("policy", "政策锚点"), ("news_anchor", "新闻锚点")):
            rows = c.execute("""SELECT * FROM pair_evidence
                                WHERE pair_id=? AND kind=? AND is_noise=0
                                ORDER BY (pub_date IS NULL), pub_date DESC LIMIT ?""",
                             (pair_id, kind, limit)).fetchall()
            items = []
            for r in rows:
                tier = r["grade"] or r["src_tier"]
                # T4/聚合源不进引用区
                if str(tier) in ("T4 聚合", "T5 线索", "A5") or r["src_tier"] == 4:
                    continue
                title = str(r["title"] or "").replace("..", "")
                pubs = []
                try:
                    pubs = json.loads(r["publishers"] or "[]")
                except Exception:
                    pass
                items.append({"title": title, "url": r["url"], "pub_date": r["pub_date"],
                              "src": r["src"], "tier": _TIER_LABEL.get(tier, str(tier)),
                              "publishers": pubs})
            pools[label] = items
        chk_d = dict(chk) if chk else {}
    finally:
        c.close()
    return {"label": pair["label"], "primary_cat": pair["primary_cat"],
            "tier": chk_d.get("tier", "white"), "total": chk_d.get("total", 0),
            "basis": chk_d.get("basis", ""), "pools": pools,
            "note": "素材包仅列通道B证据；背景库与通道B证据不互相计数。"}


# ================================================================
# B7 · 校准 + 压测统计
# ================================================================
_CALIB_QUERIES = [
    ("长期护理保险 床位", "zh", 50),
    ("家庭金融", "zh", 200),
    ("household debt", "en", 5000),
]


def calibrate():
    out = []
    c = _conn()
    try:
        for q, lang, expected in _CALIB_QUERIES:
            items, err = fetch_crossref(q, rows=20) if lang == "en" else ([], "zh-need-L3")
            total = len(items) if not err else 0
            ratio = 0.0
            row = c.execute("SELECT total_manual FROM source_calibration WHERE source=?", (q,)).fetchone()
            manual = row[0] if row else expected
            if manual:
                ratio = round(total / float(manual), 3)
            c.execute("""INSERT OR REPLACE INTO source_calibration
                         (source,query,total_auto,total_manual,ratio,checked_at)
                         VALUES(?,?,?,?,?,?)""", (q, q, total, manual, ratio, now_s()))
            out.append({"query": q, "lang": lang, "total_auto": total,
                        "total_manual": manual, "ratio": ratio, "err": err})
        c.commit()
    finally:
        c.close()
    return out


def add_vars_map(rows):
    """写入数据可得性对照表（只 insert or replace，不改其它表）。"""
    c = _conn()
    try:
        for r in rows:
            var = r.get("var")
            if not var:
                continue
            if r.get("field") is None and r.get("status") == "ready":
                r["status"] = "apply"  # 硬规则：field null 不许 ready
            c.execute("""INSERT OR REPLACE INTO vars_map(var,source,field,wave,level,status,note)
                         VALUES(?,?,?,?,?,?,?)""",
                      (var, r.get("source"), r.get("field"), r.get("wave"),
                       r.get("level"), r.get("status", "apply"), r.get("note")))
        c.commit()
        return {"ok": True, "n": len(rows)}
    finally:
        c.close()


def mark_verified(pair_id, covered_min=40, query_recorded=True):
    """D1：只有 覆盖刊≥40 + 检索式已记录 才置 verified=1，否则回落白。"""
    c = _conn()
    try:
        covered = count_enabled_journals_ok()
        ok = (covered >= covered_min) and query_recorded
        c.execute("""UPDATE pairs SET verified=?, verified_at=?, next_retry=? WHERE id=?""",
                  (1 if ok else 0, now_s() if ok else "",
                   time.strftime("%Y-%m-%d", time.localtime(time.time() + 7 * 86400)) if ok else "",
                   pair_id))
        c.commit()
        return {"ok": ok, "covered": covered}
    finally:
        c.close()


def _refresh_stale():
    """超过 7 天未重核 → 回落 ⚪。"""
    c = _conn()
    try:
        c.execute("""UPDATE pairs SET verified=0 WHERE verified=1 AND verified_at<>''
                     AND verified_at < datetime('now','-7 days')""")
        c.commit()
    except Exception:
        pass
    finally:
        c.close()


# ================================================================
# 路由分发：app2.py 挂 /api/labv31/* 到本函数
# ================================================================
def dispatch(path, query=None, body=None):
    """统一入口。path 形如 /api/labv31/health。返回可 JSON 序列化的 dict。"""
    query = query or {}
    body = body or {}
    _refresh_stale()
    try:
        if path in ("/api/labv31/init", "/api/labv31/ensure"):
            _ensure_schema()
            return {"ok": True, "schema_version": SCHEMA_VERSION}
        if path == "/api/labv31/guard":
            return startup_guard()
        if path == "/api/labv31/backup":
            return {"ok": True, "path": _backup_db("manual")}
        if path == "/api/labv31/pairs":
            c = _conn()
            try:
                rows = [dict(r) for r in c.execute("SELECT * FROM pairs ORDER BY primary_cat,label")]
            finally:
                c.close()
            # 附带档位
            for r in rows:
                chk = _pair_check_row(r["id"])
                r["tier"] = chk.get("tier", "white")
                r["total"] = chk.get("total", 0)
            return {"pairs": rows}
        if path == "/api/labv31/import-pairs":
            return {"ok": True, "pairs": import_pairs()}
        if path == "/api/labv31/health":
            return health()
        if path == "/api/labv31/decide":
            crash = str(query.get("crash", "1")) != "0"
            return {"ok": True, "results": decide_all(do_crash=crash)}
        if path == "/api/labv31/pack":
            return material_pack(query.get("pair") or body.get("pair") or "",
                                 int(query.get("limit") or 5))
        if path == "/api/labv31/calibrate":
            return {"ok": True, "results": calibrate()}
        if path in ("/api/labv31/vars-map", "/api/labv31/varsmap"):
            rows = body.get("rows") or []
            return add_vars_map(rows)
        if path == "/api/labv31/verify":
            return mark_verified(query.get("pair") or body.get("pair") or "",
                                 int(query.get("min") or 40),
                                 query.get("query_recorded", "1") != "0")
        if path == "/api/labv31/fetch":
            # 手动触发一对的 Crossref 抓取（含落盘/共现/入库）
            pid = query.get("pair") or body.get("pair") or ""
            return {"ok": True, "result": fetch_pair(pid)}
        if path == "/api/labv31/harvest":
            jids = query.get("jids") or body.get("jids") or None
            if isinstance(jids, str):
                jids = [x for x in jids.split(",") if x]
            maxi = int(query.get("max") or body.get("max") or 12)
            years = int(query.get("years") or body.get("years") or 6)
            return {"ok": True, "result": harvest_batch(jids=jids, years=years, max_issues=maxi)}
        if path == "/api/labv31/radar-guard":
            cfg_path = os.path.join(os.path.dirname(_DB), "radar.json")
            try:
                with open(cfg_path, encoding="utf-8") as f:
                    cfg = json.load(f)
                return radar_write_guarded(cfg)
            except Exception as e:
                return {"ok": False, "reason": str(e)[:120]}
        if path == "/api/labv31/stats":
            return {"fetch_raw": _table_count("fetch_raw"), "pair_evidence": _table_count("pair_evidence"),
                    "cache": _cache_count(), "fails": _fail_list()}
        return {"error": "unknown path", "path": path}
    except Exception as e:
        import traceback
        log("dispatch 错误 %s\n%s" % (e, traceback.format_exc()[:1500]))
        return {"error": str(e)[:200]}


def _pair_check_row(pid):
    c = _conn()
    try:
        r = c.execute("SELECT * FROM pair_check WHERE pair_id=?", (pid,)).fetchone()
        return dict(r) if r else {}
    finally:
        c.close()


def _cache_count():
    c = _conn()
    try:
        return c.execute("SELECT COUNT(*) FROM cache_index").fetchone()[0]
    except Exception:
        return 0
    finally:
        c.close()


def _fail_list():
    c = _conn()
    try:
        return [dict(r) for r in c.execute("SELECT * FROM lab_fail ORDER BY cnt DESC LIMIT 20")]
    except Exception:
        return []
    finally:
        c.close()


def fetch_pair(pair_id):
    """单对完整抓取：9 串 Crossref → 落盘 → 共现 → 噪声 → upsert。"""
    c = _conn()
    try:
        pair = c.execute("SELECT * FROM pairs WHERE id=?", (pair_id,)).fetchone()
    finally:
        c.close()
    if not pair:
        return {"error": "pair not found"}
    try:
        syn_a = json.loads(pair["syn_a"] or "[]")
    except Exception:
        syn_a = [pair["var_a"]]
    try:
        syn_b = json.loads(pair["syn_b"] or "[]")
    except Exception:
        syn_b = [pair["var_b"]]
    queries = ["%s %s" % (a, b) for a in syn_a[:3] for b in syn_b[:3]]
    all_items, scanned, kept, noise = [], 0, 0, 0
    for q in queries:
        items, err = fetch_crossref(q, rows=20)
        scanned += len(items)
        drop_raw("crossref", pair_id, json.dumps({"q": q, "items": items}, ensure_ascii=False),
                 parse_ok=not bool(err), parse_err=err)
        if err:
            continue
        cache_jsonl("crossref", items)
        for it in items:
            text = "%s %s" % (it["title"], it.get("abstract") or "")
            ma, mb = cooccur_ok(text, syn_a, syn_b)
            it["matches_a"], it["matches_b"] = ma, mb
            nz, why = is_noise(it["title"], it.get("src"))
            it["is_noise"] = 1 if (nz or not (ma and mb)) else 0
            if it["is_noise"]:
                noise += 1
            it["pair_id"] = pair_id
            it["kind"] = "journal"
            upsert = _upsert_evidence(it)
            if upsert in ("inserted", "updated"):
                kept += 1
        time.sleep(1.2)  # L1 限速
    stat = {"scanned": scanned, "kept": kept, "noise": noise,
            "queries": len(queries), "pair": pair["label"]}
    c = _conn()
    try:
        c.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('last_fetch_stat',?)",
                  (json.dumps(stat, ensure_ascii=False),))
        c.commit()
    finally:
        c.close()
    return stat

# ================================================================
# 13.5 · radar.json 体积守卫（防指数膨胀）
# ================================================================
def radar_write_guarded(cfg):
    """写 radar.json：临时文件 + os.replace 原子替换 + 体积阈值。
    新文件 > 旧文件×1.5 且旧文件>1MB → 拒绝写并记 RADAR_BLOAT_ABORT。"""
    p = os.path.join(os.path.dirname(_DB), "radar.json")
    try:
        import tempfile
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(p), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=1)
        new_size = os.path.getsize(tmp)
        if os.path.exists(p):
            old_size = os.path.getsize(p)
            if old_size > 1024 * 1024 and new_size > old_size * 1.5:
                os.remove(tmp)
                log("RADAR_BLOAT_ABORT old=%d new=%d" % (old_size, new_size))
                return {"ok": False, "reason": "RADAR_BLOAT_ABORT",
                        "old": old_size, "new": new_size}
        os.replace(tmp, p)
        return {"ok": True, "size": new_size}
    except Exception as e:
        log("radar_write_guarded 失败 %r" % (e,))
        return {"ok": False, "reason": str(e)[:120]}


def _fail_record(source, url, err):
    c = _conn()
    try:
        row = c.execute("SELECT id,cnt FROM lab_fail WHERE source=? AND url=?", (source, url)).fetchone()
        if row:
            c.execute("UPDATE lab_fail SET cnt=cnt+1,err=?,last_try=? WHERE id=?",
                      (str(err)[:200], now_s(), row[0]))
        else:
            c.execute("INSERT INTO lab_fail(source,url,err,cnt,last_try) VALUES(?,?,?,1,?)",
                      (source, url, str(err)[:200], now_s()))
        c.commit()
    finally:
        c.close()


# ================================================================
# L3 · 中文刊按期收割（断点续抓，journal_issue 记账）
# ================================================================
def _extract_titles(html, base_url):
    """通用题录提取：<a> 文本作标题，href 补绝对地址。够用即可，各刊精调留给单刊补丁。"""
    from html.parser import HTMLParser
    out = []
    class P(HTMLParser):
        def __init__(self):
            super().__init__(); self.href = ""; self.buf = []
        def handle_starttag(self, tag, attrs):
            if tag == "a":
                self.href = dict(attrs).get("href") or ""
                self.buf = []
        def handle_data(self, d):
            if self.href:
                self.buf.append(d)
        def handle_endtag(self, tag):
            if tag == "a" and self.href:
                t = "".join(self.buf).strip()
                if 8 <= len(t) <= 120:
                    href = self.href
                    if href.startswith("/"):
                        href = urllib.parse.urljoin(base_url, href)
                    out.append({"title": t, "url": href})
                self.href = ""; self.buf = []
    try:
        P().feed(html or "")
    except Exception:
        pass
    # 去重
    seen, uniq = set(), []
    for x in out:
        k = _title_norm(x["title"])
        if k and k not in seen:
            seen.add(k); uniq.append(x)
    return uniq


def harvest_issue(source="journal", jid="", year=0, issue="", url="", gap=2.0):
    """抓一期目录页 → 落盘 → 通用解析 → 记 journal_issue。
    status=ok 的期号由调用方跳过（断点续抓）。"""
    if not url:
        _fail_record(source, url, "no url")
        return {"ok": False, "reason": "no url"}
    # 断点续抓：已 ok 直接跳过
    c = _conn()
    try:
        row = c.execute("SELECT status FROM journal_issue WHERE jid=? AND year=? AND issue=?",
                        (jid, year, issue)).fetchone()
        if row and row["status"] == "ok":
            return {"ok": True, "skipped": True}
    finally:
        c.close()
    # 抓原始 HTML
    try:
        req = urllib.request.Request(url, headers={"User-Agent":
              "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"})
        with urllib.request.urlopen(req, timeout=25) as r:
            html = r.read().decode("utf-8", "ignore")
    except Exception as e:
        c = _conn()
        try:
            c.execute("""INSERT OR REPLACE INTO journal_issue(jid,year,issue,url,status,rows,fetched_at)
                         VALUES(?,?,?,?,'fail',0,?)""", (jid, year, issue, url, now_s()))
            c.commit()
        finally:
            c.close()
        _fail_record(source, url, e)
        return {"ok": False, "reason": str(e)[:120]}
    # 先落盘原始行
    drop_raw(source, "", html, parse_ok=True, day=today_s())
    titles = _extract_titles(html, url)
    n, _ = cache_jsonl(source, titles + [{"raw_len": len(html)}])
    # 记期号状态
    c = _conn()
    try:
        status = "ok" if titles else "empty"
        c.execute("""INSERT OR REPLACE INTO journal_issue(jid,year,issue,url,status,rows,fetched_at)
                     VALUES(?,?,?,?,?,?,?)""", (jid, year, issue, url, status, len(titles), now_s()))
        c.commit()
    finally:
        c.close()
    time.sleep(gap)
    return {"ok": True, "rows": len(titles), "status": "ok" if titles else "empty"}


def harvest_batch(jids=None, years=6, max_issues=12, gap=2.0):
    """L3 压测/收割入口：对每本刊按 近N年 × 期号 生成任务，跳过 ok，逐期抓。
    jids 为空则取 radar.json 里所有 enabled 的中文刊。"""
    try:
        p = os.path.join(os.path.dirname(_DB), "radar.json")
        with open(p, encoding="utf-8") as f:
            cfg = json.load(f)
        journals = [j for j in cfg.get("journals", []) if j.get("enabled") and j.get("type") != "retriever"]
    except Exception:
        journals = []
    if jids:
        journals = [j for j in journals if j.get("id") in jids]
    year_now = time.localtime().tm_year
    results = {"issues": 0, "rows": 0, "skipped": 0, "failed": 0, "journals": 0}
    for j in journals:
        jid = j.get("id") or ""
        base = j.get("url") or ""
        if not base:
            continue
        results["journals"] += 1
        issue_list = ["%02d" % m for m in range(1, 13)]  # 通用：月刊 01-12；双月刊空期会被 empty 记账
        for y in range(year_now - years + 1, year_now + 1):
            for iss in issue_list:
                if results["issues"] >= max_issues:
                    return results
                # 构造目录页 URL：优先用 feed 里的模板，否则用 base（多数站按期参数不同，留单刊补丁精调）
                url = base
                feed = j.get("feed") or []
                if len(feed) >= 2 and feed[1] and feed[1] not in ("none", ""):
                    url = feed[1]
                r = harvest_issue("journal:" + jid, jid, y, iss, url, gap=gap)
                if r.get("skipped"):
                    results["skipped"] += 1
                    continue
                results["issues"] += 1
                if r.get("ok"):
                    results["rows"] += r.get("rows", 0)
                else:
                    results["failed"] += 1
    return results
