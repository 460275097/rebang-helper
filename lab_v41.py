# -*- coding: utf-8 -*-
"""热榜助手 · AI科研板块 v4.1 增量模块
只在 lab_v31 之上新增能力，不替换原有表与路由：
  - 单一数据源：pairs/pair_check/pair_evidence/vars_map/job_queue
  - job_queue 增量队列与抓取终态
  - 三证新规则：V 必需 + D 字段级 + R/M 二选一，五档矩阵
  - 查询词去重构造器与单测
  - seed_topics_v4 / topic_bank_v4.1 一键导入
  - 自定义开题卡、通用 topic_evidence、本地素材包
  - 衍生词六轴、检索会话、规则聚类、六种导出
"""
import os
import re
import io
import json
import time
import hashlib
import sqlite3
import threading
import urllib.parse
import urllib.request

_DB = ""
_RES = ""
_LOG = print
_LOCK = threading.RLock()
SCHEMA_VERSION = 2

DDL = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS job_queue(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_type TEXT NOT NULL, ref_id TEXT, payload TEXT,
  status TEXT DEFAULT 'queued', attempts INTEGER DEFAULT 0,
  max_attempts INTEGER DEFAULT 3, run_after TEXT,
  last_err TEXT, created_at TEXT, started_at TEXT, finished_at TEXT);
CREATE INDEX IF NOT EXISTS idx_job_status ON job_queue(status, run_after);
CREATE TABLE IF NOT EXISTS topics(
  id TEXT PRIMARY KEY, source TEXT DEFAULT 'extract', seed_id TEXT,
  title TEXT, title_human TEXT, research_question TEXT,
  ptype TEXT, design TEXT, identification TEXT, data_plan TEXT,
  mechanism TEXT, contribution TEXT, risks TEXT, data_window_warning TEXT,
  derivatives_json TEXT, maturity_json TEXT, linked_pair_id TEXT,
  topic_status TEXT DEFAULT 'draft', human_edited INTEGER DEFAULT 0,
  cat TEXT, x TEXT, y TEXT, direction TEXT,
  created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS topic_evidence(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  topic_id TEXT NOT NULL, source_table TEXT NOT NULL, source_id TEXT NOT NULL,
  relation TEXT, score REAL, extract_text TEXT, created_at TEXT,
  UNIQUE(topic_id, source_table, source_id));
CREATE TABLE IF NOT EXISTS topic_members(
  topic_id TEXT NOT NULL, ref_type TEXT NOT NULL, ref_id TEXT NOT NULL,
  created_at TEXT, PRIMARY KEY(topic_id, ref_type, ref_id));
CREATE TABLE IF NOT EXISTS query_expansion(
  id INTEGER PRIMARY KEY AUTOINCREMENT, owner_type TEXT, owner_id TEXT,
  axis TEXT, term TEXT, lang TEXT DEFAULT 'zh', selected INTEGER DEFAULT 1,
  source TEXT, hit_local INTEGER, version INTEGER DEFAULT 1, created_at TEXT);
CREATE TABLE IF NOT EXISTS search_session(
  id INTEGER PRIMARY KEY AUTOINCREMENT, owner_type TEXT, owner_id TEXT,
  query_json TEXT, query_zh TEXT, query_en TEXT,
  n_local INTEGER, n_remote INTEGER, n_dedup INTEGER, n_noise INTEGER,
  status TEXT, err TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS session_evidence(
  session_id INTEGER NOT NULL, evidence_id TEXT NOT NULL,
  cluster_axis TEXT, cluster_label TEXT, relation TEXT, note TEXT,
  PRIMARY KEY(session_id, evidence_id));
CREATE TABLE IF NOT EXISTS lit_cluster(
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER, axis TEXT,
  label TEXT, n INTEGER, created_at TEXT);
CREATE TABLE IF NOT EXISTS review_export(
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id INTEGER, kind TEXT,
  path TEXT, n_rows INTEGER, status TEXT DEFAULT 'ok', created_at TEXT);
"""

COLUMNS = {
    "topics": [
        ("source", "TEXT DEFAULT 'extract'"), ("seed_id", "TEXT"),
        ("name", "TEXT"), ("builtin", "INTEGER DEFAULT 0"),
        ("title", "TEXT"), ("title_human", "TEXT"), ("research_question", "TEXT"),
        ("ptype", "TEXT"), ("design", "TEXT"), ("identification", "TEXT"),
        ("data_plan", "TEXT"), ("mechanism", "TEXT"), ("contribution", "TEXT"),
        ("risks", "TEXT"), ("data_window_warning", "TEXT"),
        ("derivatives_json", "TEXT"), ("maturity_json", "TEXT"),
        ("linked_pair_id", "TEXT"), ("topic_status", "TEXT DEFAULT 'draft'"),
        ("human_edited", "INTEGER DEFAULT 0"), ("cat", "TEXT"),
        ("x", "TEXT"), ("y", "TEXT"), ("direction", "TEXT"),
        ("created_at", "TEXT"), ("updated_at", "TEXT"),
    ],
    "pairs": [
        ("source", "TEXT DEFAULT 'extract'"), ("seed_id", "TEXT"),
        ("title_human", "TEXT"), ("research_question", "TEXT"),
        ("identification", "TEXT"), ("mechanism_hint", "TEXT"),
        ("risks", "TEXT"), ("data_window_warning", "TEXT"),
        ("human_edited", "INTEGER DEFAULT 0"), ("derivatives_json", "TEXT"),
        ("query_builder_ver", "INTEGER DEFAULT 2"), ("invalid_reason", "TEXT"),
        ("next_action", "TEXT"), ("maturity_json", "TEXT"),
    ],
    "review_export": [("status", "TEXT DEFAULT 'ok'")],
    "pair_evidence": [
        ("session_id", "TEXT"), ("cluster_axis", "TEXT"),
        ("cluster_label", "TEXT"), ("relation", "TEXT"),
        ("extract_json", "TEXT"), ("user_grade", "TEXT"), ("review_note", "TEXT"),
    ],
    "vars_map": [
        ("dataset", "TEXT"), ("variable_cn", "TEXT"), ("module", "TEXT"),
        ("field_or_question", "TEXT"), ("wave_years", "TEXT"),
        ("sample_note", "TEXT"), ("apply_url", "TEXT"),
        ("access_status", "TEXT"), ("verified_at", "TEXT"), ("verify_note", "TEXT"),
    ],
}

CAT_MAP = {
    "rc_fam": "家庭金融与养老金融",
    "rc_beh": "行为经济学与行为金融学",
    "rc_pen": "养老金融、家庭养老储蓄",
    "rc_hou": "住房财富、家庭跨期资产配置",
    "rc_sec": "养老保障体系",
}

VARS_SEED = [
    ("CHARLS", "ADL/IADL", "健康与养老模块", "ADL/IADL 日常活动能力", "2011-2020", "申请", "https://charls.pku.edu.cn/", "apply", "题号以申请到的当年问卷为准"),
    ("CHARLS", "养老金/退休状态", "就业与退休模块", "退休状态、养老金领取", "2011-2020", "申请", "https://charls.pku.edu.cn/", "apply", "题号以申请到的当年问卷为准"),
    ("CHARLS", "家庭金融资产", "家庭资产模块", "金融资产、住房资产", "2011-2020", "申请", "https://charls.pku.edu.cn/", "apply", "题号以申请到的当年问卷为准"),
    ("CHARLS", "劳动供给", "就业模块", "就业状态、工作时间", "2011-2020", "申请", "https://charls.pku.edu.cn/", "apply", "题号以申请到的当年问卷为准"),
    ("CHFS", "住房财富", "住房与负债模块", "住房套数、市值、房贷余额/利率/月供", "2011-2021", "申请", "https://chfs.swufe.edu.cn/", "apply", "题号以申请到的当年问卷为准"),
    ("CHFS", "金融资产", "金融资产模块", "存款/股票/基金/理财/保险", "2011-2021", "申请", "https://chfs.swufe.edu.cn/", "apply", "题号以申请到的当年问卷为准"),
    ("CHFS", "消费与收入", "收入与消费模块", "消费分项、收入分项", "2011-2021", "申请", "https://chfs.swufe.edu.cn/", "apply", "题号以申请到的当年问卷为准"),
    ("CHFS", "社保缴费", "社会保障模块", "养老保险缴费与参保状态", "2011-2021", "申请", "https://chfs.swufe.edu.cn/", "apply", "题号以申请到的当年问卷为准"),
    ("CFPS", "就业与退休", "成人问卷", "就业状态、退休", "2010-2022", "公开", "https://www.isr.cnu.edu.cn/", "public", "题号以当年问卷为准"),
    ("CFPS", "代际转移", "家庭问卷", "代际经济往来、教育", "2010-2022", "公开", "https://www.isr.cnu.edu.cn/", "public", "题号以当年问卷为准"),
]


def init(db_path, research_dir, log_fn=None):
    global _DB, _RES, _LOG
    _DB = db_path
    _RES = research_dir
    if log_fn:
        _LOG = log_fn
    _ensure_schema()
    return True


def log(msg):
    try:
        _LOG("[labv41] %s" % msg)
    except Exception:
        pass


def now_s():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _conn():
    os.makedirs(os.path.dirname(_DB) or ".", exist_ok=True)
    c = sqlite3.connect(_DB, timeout=20)
    c.row_factory = sqlite3.Row
    try:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=10000")
    except Exception:
        pass
    return c


def _cols(c, table):
    try:
        return {r[1] for r in c.execute("PRAGMA table_info(%s)" % table)}
    except Exception:
        return set()


def _ensure_schema():
    with _LOCK:
        c = _conn()
        try:
            c.executescript(DDL)
            for table, cols in COLUMNS.items():
                have = _cols(c, table)
                if not have:
                    continue
                for name, ddl in cols:
                    if name not in have:
                        try:
                            c.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, name, ddl))
                            log("加列 %s.%s" % (table, name))
                        except Exception as e:
                            log("加列失败 %s.%s %r" % (table, name, e))
            # 旧 topics 表来自 v3 词库，cat 列是补的，索引必须在补列之后建
            if "cat" in _cols(c, "topics"):
                try:
                    c.execute("CREATE INDEX IF NOT EXISTS idx_topics_cat ON topics(cat, topic_status)")
                except Exception:
                    pass
            # 幂等迁移标记
            try:
                c.execute("INSERT OR REPLACE INTO meta(k,v) VALUES('v4_schema',?)", (str(SCHEMA_VERSION),))
            except Exception:
                pass
            try:
                c.execute("PRAGMA user_version = %d" % SCHEMA_VERSION)
            except Exception:
                pass
            c.commit()
            log("v4 schema 就绪 user_version=%d" % SCHEMA_VERSION)
        finally:
            c.close()


# ---------------------------------------------------------------- 查询词去重

def canon_norm(text, canon):
    """规范词归一，避免「延迟退休年龄→退休年龄年龄」这类词内重复。"""
    s = str(text or "")
    for k, v in (canon or {}).items():
        if not k or not v or k == v:
            continue
        if s == k:
            s = v
        elif s.startswith(k):
            rest = s[len(k):]
            # 规范词已包含剩余部分时，直接取规范词，不再拼接
            s = v if (rest and (v.endswith(rest) or rest in v)) else (v + rest)
        else:
            s = s.replace(k, v)
    return s


def build_query(a, b, canon=None, extra=None):
    """概念块 OR、块间 AND；别名先去重，严禁把 canonical 再拼到词尾。"""
    canon = canon or {}
    extra = extra or {}
    blocks = []
    for term in (a, b):
        t = str(term or "").strip()
        if not t:
            continue
        aliases = {t, canon_norm(t, canon)}
        for k, v in canon.items():
            if k and v and k in t and v != t:
                aliases.add(v)
        for v in extra.get(t, []) or []:
            if v:
                aliases.add(str(v).strip())
        aliases = {x for x in aliases if x}
        if not aliases:
            continue
        blocks.append("(" + " OR ".join(sorted(aliases)) + ")")
    return " AND ".join(blocks)


def query_selftest():
    canon = {"延迟退休": "退休年龄"}
    q1 = build_query("延迟退休年龄", "青年就业", canon)
    q2 = build_query("地方住房价格", "住房价格", {"地方住房": "住房"})
    checks = [
        ("退休年龄年龄" not in q1, "延迟退休不得出现词内重复"),
        ("住房价格格" not in q2, "住房价格不得出现词内重复"),
        ("延迟退休年龄" in q1 and "青年就业" in q1, "两个概念块都要出现"),
        (" OR " not in build_query("甲", "乙", {}), "空别名不产生多余 OR"),
    ]
    return {"ok": all(x[0] for x in checks),
            "cases": [{"pass": x[0], "name": x[1]} for x in checks],
            "samples": [q1, q2]}


# ---------------------------------------------------------------- 种子导入

_BAD_RE = re.compile(r"现状|体系|发展|政策建议|理论思考|反应模式|CEO|Overconfidence|Stock Option|How |Does |Why ", re.I)


def _seed_paths():
    here = os.path.dirname(os.path.abspath(__file__))
    return (os.path.join(here, "seed_topics_v4.json"),
            os.path.join(here, "topic_bank_v4.1.json"))


def _load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        log("读取 %s 失败 %r" % (os.path.basename(path), e))
        return {}


def import_seeds():
    """8 个深度种子 + 31 个候选题；seed_id/id 幂等，人工改过不覆盖。"""
    s4, b41 = _seed_paths()
    d4 = _load_json(s4)
    db = _load_json(b41)
    n = 0
    c = _conn()
    try:
        for t in d4.get("topics", []):
            sid = t.get("seed_id") or ""
            if not sid:
                continue
            row = c.execute("SELECT human_edited FROM topics WHERE id=?", (sid,)).fetchone()
            if row and row["human_edited"]:
                c.execute("UPDATE topics SET source='seed_v4' WHERE id=? AND source='extract'", (sid,))
                continue
            data_plan = json.dumps(t.get("data", []), ensure_ascii=False)
            der = json.dumps(t.get("derivatives", {}), ensure_ascii=False)
            warn = ""
            if "延迟退休" in (t.get("title") or ""):
                warn = "政策后观测不足，当前只能做预期效应/政策前分析，不得写成政策评估结论。"
            vals = (sid, t.get("title", ""), "seed_v4", sid, t.get("title", ""), t.get("title", ""),
                    t.get("research_question", ""), t.get("direction_hint", "") or "policy_eval",
                    t.get("identification", ""), t.get("identification", ""), data_plan,
                    t.get("mechanism", ""), t.get("contribution", ""), t.get("risks", ""), warn,
                    der, "", "", CAT_MAP.get(t.get("cat_primary", ""), t.get("cat_primary", "")),
                    t.get("var_a", ""), t.get("var_b", ""),
                    t.get("direction_hint", ""), "draft", 0, now_s(), now_s())
            c.execute("""INSERT OR REPLACE INTO topics
                (id,name,source,seed_id,title,title_human,research_question,ptype,design,identification,
                 data_plan,mechanism,contribution,risks,data_window_warning,derivatives_json,
                 maturity_json,linked_pair_id,cat,x,y,direction,topic_status,human_edited,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", vals)
            n += 1
        for t in db.get("topics", []):
            tid = t.get("id") or ""
            if not tid:
                continue
            row = c.execute("SELECT human_edited FROM topics WHERE id=?", (tid,)).fetchone()
            if row and row["human_edited"]:
                continue
            warn = "政策后数据窗口不足" if "延迟退休" in (t.get("title") or "") else (t.get("caveat") or "")
            c.execute("""INSERT OR REPLACE INTO topics
                (id,name,source,seed_id,title,title_human,ptype,design,data_plan,risks,data_window_warning,
                 linked_pair_id,cat,x,y,topic_status,human_edited,created_at,updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (tid, t.get("title", ""), "seed_v41", tid, t.get("title", ""), t.get("title", ""),
                       t.get("ptype", ""), t.get("design", ""), t.get("data", ""),
                       t.get("caveat", "") or warn, warn, "", t.get("cat", ""),
                       t.get("x", ""), t.get("y", ""), "draft", 0, now_s(), now_s()))
            n += 1
        for row in VARS_SEED:
            c.execute("""INSERT OR IGNORE INTO vars_map
                (var,dataset,variable_cn,module,field_or_question,wave_years,sample_note,
                 apply_url,access_status,verified_at,verify_note,status)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (row[1], row[0], row[1], row[2], row[3], row[4], row[5], row[6],
                       row[7], now_s(), row[8], "ready" if row[7] == "public" else "apply"))
        c.commit()
    finally:
        c.close()
    log("种子导入完成 %d 题 + vars_map %d 条" % (n, len(VARS_SEED)))
    return {"seeds": n, "vars": len(VARS_SEED)}


# ---------------------------------------------------------------- job_queue

def enqueue(job_type, ref_id="", payload=None, run_after=None):
    c = _conn()
    try:
        dup = c.execute("""SELECT id FROM job_queue WHERE job_type=? AND COALESCE(ref_id,'')=?
                           AND status IN ('queued','running')""", (job_type, ref_id or "")).fetchone()
        if dup:
            return {"ok": True, "queued": False, "id": dup["id"]}
        cur = c.execute("""INSERT INTO job_queue(job_type,ref_id,payload,status,run_after,created_at)
                           VALUES(?,?,?,'queued',?,?)""",
                        (job_type, ref_id or "", json.dumps(payload or {}, ensure_ascii=False),
                         run_after or now_s(), now_s()))
        c.commit()
        return {"ok": True, "queued": True, "id": cur.lastrowid}
    finally:
        c.close()


def process_jobs(max_jobs=5):
    """消费队列：重算类立即执行；抓取类只写终态，不让进度永久 running。"""
    c = _conn()
    try:
        todo = [dict(r) for r in c.execute(
            "SELECT * FROM job_queue WHERE status='queued' AND run_after<=datetime('now') ORDER BY id LIMIT ?",
            (int(max_jobs),))]
    finally:
        c.close()
    done = []
    for job in todo:
        c = _conn()
        try:
            c.execute("UPDATE job_queue SET status='running',started_at=?,attempts=attempts+1 WHERE id=?",
                      (now_s(), job["id"]))
            c.commit()
        finally:
            c.close()
        try:
            jt = job.get("job_type") or ""
            ref = job.get("ref_id") or ""
            if jt == "recompute_all":
                recompute()
            elif jt == "recompute_pair":
                recompute(ref)
            elif jt == "enrich_pair":
                enqueue("recompute_pair", ref)
            # harvest_source/match_anchor/expand_search 由抓取线程另写 ok/fail 终态
            status, err = "ok", ""
        except Exception as e:
            status, err = "fail", str(e)[:200]
        c = _conn()
        try:
            c.execute("UPDATE job_queue SET status=?,last_err=?,finished_at=? WHERE id=?",
                      (status, err, now_s(), job["id"]))
            c.commit()
        finally:
            c.close()
        done.append({"id": job["id"], "job_type": jt, "status": status})
    return {"processed": len(done), "jobs": done}


def leads(pool=None, limit=100):
    c = _conn()
    try:
        have = _cols(c, "leads")
        if not have:
            return {"leads": []}
        rows = []
        for r in c.execute("SELECT * FROM leads ORDER BY rowid DESC LIMIT ?", (int(limit),)):
            d = dict(r)
            src = str(d.get("src") or d.get("source") or "")
            title = str(d.get("title") or "")
            if "pool" in have and d.get("pool"):
                p = d["pool"]
            elif any(k in src + title for k in ("gov.cn", "人社部", "医保局", "政策")):
                p = "policy"
            elif any(k in src for k in ("crossref", "openalex", "doi", "journal")) or d.get("doi"):
                p = "journal"
            elif d.get("is_noise") or any(k in title for k in ("广告", "招聘", "促销")):
                p = "noise"
            else:
                p = "news"
            if pool and pool != "all" and p != pool:
                continue
            d["pool"] = p
            rows.append(d)
        return {"leads": rows}
    finally:
        c.close()


def jobs(limit=50):
    c = _conn()
    try:
        rows = [dict(r) for r in c.execute(
            "SELECT * FROM job_queue ORDER BY id DESC LIMIT ?", (int(limit),))]
        counts = {r[0]: r[1] for r in c.execute(
            "SELECT status, COUNT(*) FROM job_queue GROUP BY status")}
        return {"jobs": rows, "counts": counts}
    finally:
        c.close()


def reset_stale():
    c = _conn()
    try:
        cur = c.execute("""UPDATE job_queue SET status='interrupted', finished_at=?
                           WHERE status='running' AND created_at < datetime('now','-10 minutes')""",
                        (now_s(),))
        c.commit()
        return {"reset": cur.rowcount}
    finally:
        c.close()


# ---------------------------------------------------------------- 三证新规则

def _norm_cat_rules(label):
    return bool(_BAD_RE.search(label or ""))


def recompute(pair_id=None, do_crash=False):
    """按 v4.1 档位矩阵重算 pair_check；不删除任何旧行。"""
    import lab_v31 as v31
    c = _conn()
    try:
        if pair_id:
            ids = [r[0] for r in c.execute("SELECT id FROM pairs WHERE id=?", (pair_id,))]
        else:
            ids = [r[0] for r in c.execute("SELECT id FROM pairs")]
    finally:
        c.close()
    out = []
    for pid in ids:
        try:
            p = v31.decide_pair(pid, do_crash=do_crash)
            if not p:
                continue
            c = _conn()
            try:
                crow = c.execute("SELECT * FROM pair_check WHERE pair_id=? ORDER BY decided_at DESC LIMIT 1",
                                 (pid,)).fetchone()
                prow = c.execute("SELECT * FROM pairs WHERE id=?", (pid,)).fetchone()
            finally:
                c.close()
            if not crow or not prow:
                continue
            vd = json.loads(crow["vacant_detail"] or "{}")
            dd = json.loads(crow["data_detail"] or "[]")
            rd = json.loads(crow["reality_detail"] or "{}")
            md = json.loads(crow["mech_detail"] or "{}")
            covered = int(vd.get("journals_covered") or 0)
            verdict = "vacuum" if covered >= 40 else "insufficient_coverage"
            vd["verdict"] = verdict
            dcnt = sum(1 for x in dd if x.get("status") in ("ready", "apply", "clean")
                       and (x.get("field_or_question") or x.get("field")))
            d_ok = len(dd) >= 2 and dcnt == len(dd)
            r_ok = int(rd.get("n_anchor") or 0) >= 1 and bool(rd.get("has_a1"))
            m_ok = int(md.get("support") or 0) >= 2
            invalid = _norm_cat_rules(p.get("label") or prow["label"] or "")
            if invalid:
                tier = "invalid"
            elif verdict != "vacuum":
                tier = "white"
            elif d_ok and (r_ok or m_ok) and prow["dir_status"] not in ("uncertain", "default"):
                tier = "green"
            elif d_ok and r_ok:
                tier = "yellow"
            elif d_ok and m_ok:
                tier = "yellow"
            else:
                tier = "white"
            certs = [1 if verdict == "vacuum" else 0, 1 if r_ok else 0, 1 if d_ok else 0, 1 if m_ok else 0]
            basis = "V=%s D=%s R=%s M=%s；%s" % (
                certs[0], certs[1], certs[2], certs[3],
                "覆盖不足，不能判定真空" if verdict != "vacuum" else (p.get("basis") or ""))
            next_action = ("补中文刊覆盖→" if verdict != "vacuum" else
                           "补字段级数据→" if not d_ok else
                           "核 A1 政策锚点→" if not r_ok else
                           "补机制链文献→" if not m_ok else "生成开题卡→")
            c = _conn()
            try:
                c.execute("UPDATE pairs SET status=?, next_action=?, invalid_reason=? WHERE id=?",
                          ("invalid" if invalid else "active", next_action,
                           "标题型/不可操作变量" if invalid else "", pid))
                c.execute("""UPDATE pair_check SET cert_vacuum=?,cert_reality=?,cert_data=?,cert_mech=?,
                             tier=?,basis=?,vacant_detail=? WHERE pair_id=? AND decided_at=?""",
                          (certs[0], certs[1], certs[2], certs[3], tier, basis,
                           json.dumps(vd, ensure_ascii=False), pid, crow["decided_at"]))
                c.commit()
            finally:
                c.close()
            out.append({"pair_id": pid, "tier": tier, "certs": certs,
                        "next_action": next_action, "basis": basis})
        except Exception as e:
            log("重算 %s 失败 %r" % (pid, e))
    return {"ok": True, "results": out}


# ---------------------------------------------------------------- 统一数据源

def overview():
    c = _conn()
    try:
        def n(sql, args=()):
            try:
                return c.execute(sql, args).fetchone()[0]
            except Exception:
                return 0
        tiers = {r[0]: r[1] for r in c.execute(
            "SELECT tier,COUNT(*) FROM pair_check GROUP BY tier")}
        nav = [dict(r) for r in c.execute("""SELECT primary_cat cat, COUNT(*) n_total
               FROM pairs WHERE COALESCE(status,'') NOT IN ('invalid','archived') GROUP BY primary_cat""")]
        leads = {r[0]: r[1] for r in c.execute("SELECT pool,COUNT(*) FROM leads GROUP BY pool")} \
            if _cols(c, "leads") and "pool" in _cols(c, "leads") else {}
        topics = {r[0]: r[1] for r in c.execute("SELECT cat,COUNT(*) FROM topics GROUP BY cat")}
        return {"ok": True, "counts": {"pairs": n("SELECT COUNT(*) FROM pairs"),
                                      "evidence": n("SELECT COUNT(*) FROM pair_evidence"),
                                      "topics": n("SELECT COUNT(*) FROM topics"),
                                      "leads": n("SELECT COUNT(*) FROM leads")},
                "tiers": tiers, "nav": nav, "lead_pools": leads, "topics_by_cat": topics}
    finally:
        c.close()


def pairs(include_invalid=False):
    c = _conn()
    try:
        sql = "SELECT * FROM pairs"
        if not include_invalid:
            sql += " WHERE COALESCE(status,'') NOT IN ('invalid','archived')"
        rows = []
        for r in c.execute(sql):
            d = dict(r)
            chk = c.execute("SELECT tier,basis,cert_vacuum,cert_reality,cert_data,cert_mech,total FROM pair_check WHERE pair_id=? ORDER BY decided_at DESC LIMIT 1",
                            (d["id"],)).fetchone()
            if chk:
                d.update({k: chk[k] for k in chk.keys()})
            else:
                d.update({"tier": "white", "basis": "", "cert_vacuum": 0,
                          "cert_reality": 0, "cert_data": 0, "cert_mech": 0, "total": 0})
            rows.append(d)
        # V8.3.4：好题工坊「有效变量对」并入 Codex 文献题录提炼的 172 对（独立表，不干扰 recompute_gaps）
        try:
            has_cdx = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='codex_pairs'").fetchone()
            if has_cdx:
                for r in c.execute("SELECT * FROM codex_pairs ORDER BY id"):
                    d = dict(r)
                    rows.append({
                        "id": d["id"], "label": "%s ↔ %s" % (d["x"], d["y"]),
                        "var_a": d["x"], "var_b": d["y"],
                        "cat": d["cat"], "primary_cat": d["cat_primary"] or d["cat"],
                        "tier": d["tier"], "status": "active",
                        "query_en": d["query_en"], "query_zh": d["query_zh"],
                        "basis": d["basis"], "verified": 0,
                        "total": int(d["hit_n"] or 0),
                    })
        except Exception:
            pass
        return {"pairs": rows}
    finally:
        c.close()


def topics_list(cat=None, source=None):
    c = _conn()
    try:
        sql = "SELECT * FROM topics WHERE 1=1"
        args = []
        if cat:
            sql += " AND cat=?"; args.append(cat)
        if source:
            sql += " AND source=?"; args.append(source)
        sql += " ORDER BY CASE source WHEN 'custom' THEN 0 WHEN 'seed_v4' THEN 1 ELSE 2 END, id"
        return {"topics": [dict(r) for r in c.execute(sql, args)]}
    finally:
        c.close()


def topic_save(body):
    tid = (body.get("id") or "").strip() or hashlib.md5(
        ((body.get("title") or "") + (body.get("research_question") or "") + now_s()).encode("utf-8")).hexdigest()[:12]
    c = _conn()
    try:
        old = c.execute("SELECT human_edited,created_at FROM topics WHERE id=?", (tid,)).fetchone()
        if old and old["human_edited"] and not body.get("force"):
            return {"ok": False, "error": "人工题不允许自动覆盖"}
        keys = ["name", "title", "research_question", "ptype", "design", "identification", "data_plan",
                "mechanism", "contribution", "risks", "data_window_warning", "derivatives_json",
                "maturity_json", "linked_pair_id", "cat", "x", "y", "direction", "topic_status"]
        vals = [body.get("title") or body.get("name") or ""] + [body.get(k, "") for k in keys[1:]]
        if old:
            sets = ",".join("%s=?" % k for k in keys)
            c.execute("UPDATE topics SET %s,source='custom',human_edited=1,updated_at=? WHERE id=?" % sets,
                      vals + [now_s(), tid])
        else:
            cols = ",".join(keys)
            qs = ",".join("?" for _ in keys)
            c.execute("INSERT INTO topics(id,source,human_edited,created_at,updated_at,%s) VALUES(?,?,1,?,?,%s)" % (cols, qs),
                      [tid, "custom", now_s(), now_s()] + vals)
        c.commit()
        return {"ok": True, "id": tid}
    finally:
        c.close()


# ---------------------------------------------------------------- 衍生词/检索/聚类/导出

_AXES = ["core", "policy", "mechanism", "method", "data", "exclude"]


def deriv_terms(topic_id):
    c = _conn()
    try:
        t = c.execute("SELECT * FROM topics WHERE id=?", (topic_id,)).fetchone() or \
            c.execute("SELECT * FROM pairs WHERE id=?", (topic_id,)).fetchone()
    finally:
        c.close()
    if not t:
        return {"ok": False, "error": "题目不存在"}
    d = dict(t)
    try:
        der = json.loads(d.get("derivatives_json") or "{}")
    except Exception:
        der = {}
    out = {k: [] for k in _AXES}
    out["core"] = list(dict.fromkeys([d.get("x") or "", d.get("var_a") or "", d.get("label") or ""] + der.get("core", [])))
    out["outcome"] = list(dict.fromkeys([d.get("y") or "", d.get("var_b") or ""] + der.get("outcome", der.get("policy", []))))
    for k in ("mechanism", "method", "data", "exclude"):
        out[k] = list(dict.fromkeys(der.get(k, der.get("en", []))))
    c = _conn()
    try:
        for axis, terms in out.items():
            hits = []
            for term in terms:
                if not term:
                    continue
                try:
                    n = c.execute("""SELECT COUNT(*) FROM pair_evidence WHERE title LIKE ? OR abstract LIKE ?""",
                                  ("%" + term + "%", "%" + term + "%")).fetchone()[0]
                except Exception:
                    n = 0
                hits.append({"term": term, "hit_local": n})
            out[axis] = hits
    finally:
        c.close()
    return {"ok": True, "topic_id": topic_id, "axes": out}


def _title_norm(t):
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", str(t or "").lower())


def _fetch_crossref(q, rows=20):
    url = "https://api.crossref.org/works?" + urllib.parse.urlencode(
        {"query.bibliographic": q, "rows": rows, "mailto": "rebang-helper@example.com"})
    req = urllib.request.Request(url, headers={"User-Agent": "rebang-helper/8.1 (mailto:rebang-helper@example.com)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        d = json.loads(r.read().decode("utf-8"))
    out = []
    for it in d.get("message", {}).get("items", []):
        title = (it.get("title") or [""])[0]
        if not title:
            continue
        out.append({"title": title, "doi": it.get("DOI", ""),
                    "journal": (it.get("container-title") or [""])[0],
                    "pub_date": str((it.get("published-print") or it.get("published-online") or {}).get("date-parts", [[None]])[0][0] or ""),
                    "abstract": re.sub(r"<[^>]+>", "", it.get("abstract", "")),
                    "url": it.get("URL", ""), "src": "crossref"})
    return out


def search(topic_id, body):
    sel = body.get("selected") or {}
    query = build_query(" ".join(sel.get("core", [])), " ".join(sel.get("outcome", [])), {})
    c = _conn()
    try:
        local = []
        if body.get("local", True) and sel.get("core"):
            for term in sel["core"][:5]:
                for r in c.execute("SELECT id,title,abstract,journal,pub_date,doi,url FROM pair_evidence WHERE title LIKE ? LIMIT 30",
                                   ("%" + term + "%",)):
                    local.append(dict(r))
        cur = c.execute("""INSERT INTO search_session(owner_type,owner_id,query_json,query_zh,query_en,
                           n_local,n_remote,n_dedup,n_noise,status,created_at)
                           VALUES('topic',?,?,?,?,?,?,?,?,?,?)""",
                        (topic_id, json.dumps(body, ensure_ascii=False), query, query,
                         len(local), 0, len(local), 0, "ok", now_s()))
        sid = cur.lastrowid
        c.commit()
    finally:
        c.close()
    remote = []
    if body.get("remote", True):
        try:
            remote = _fetch_crossref(query, int(body.get("rows") or 20))
        except Exception as e:
            log("Crossref 检索失败 %r" % e)
    rows = []
    seen = set()
    for r in local + remote:
        key = (r.get("doi") or "").lower() or _title_norm(r.get("title"))[:80]
        if key in seen:
            continue
        seen.add(key)
        rows.append(r)
    # 二次检索结果落库：同一文献只保留一条主记录，通过 session_evidence 关联多个会话
    c = _conn()
    try:
        for r in rows:
            tn = _title_norm(r.get("title"))
            if not tn:
                continue
            try:
                c.execute("""INSERT OR IGNORE INTO pair_evidence
                    (pair_id,kind,title,title_norm,doi,journal,pub_date,lang,url,src,abstract,
                     fetched_at,first_seen,last_seen)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (topic_id, "search", r.get("title") or "", tn, r.get("doi") or "",
                           r.get("journal") or "", str(r.get("pub_date") or ""), "en" if r.get("doi") else "zh",
                           r.get("url") or "", r.get("src") or "local", r.get("abstract") or "",
                           now_s(), now_s(), now_s()))
                ev = c.execute("SELECT id FROM pair_evidence WHERE title_norm=? ORDER BY id LIMIT 1", (tn,)).fetchone()
                if ev:
                    c.execute("INSERT OR IGNORE INTO session_evidence(session_id,evidence_id) VALUES(?,?)",
                              (sid, str(ev[0])))
            except Exception as e:
                log("检索结果落库失败 %r" % e)
        c.execute("UPDATE search_session SET n_local=?,n_remote=?,n_dedup=?,n_noise=? WHERE id=?",
                  (len(local), len(remote), len(rows), 0, sid))
        c.commit()
    finally:
        c.close()
    clusters = cluster_rows(sid, rows, body)
    return {"ok": True, "session_id": sid, "query": query, "rows": rows,
            "clusters": clusters, "n": len(rows)}


_METHOD_RE = re.compile(r"DID|双重差分|RDD|断点|IV|工具变量|面板|FE|PSM|RCT|实验|结构模型", re.I)
_DATA_RE = re.compile(r"CHARLS|CHFS|CFPS|统计年鉴|上市公司|调查|实验|UHS", re.I)
_CONCL_RE = re.compile(r"find|show|evidence|suggest|提高|降低|显著|影响", re.I)


def cluster_rows(sid, rows, body):
    groups = {}
    for r in rows:
        text = (r.get("title") or "") + " " + (r.get("abstract") or "")
        axes = []
        if _METHOD_RE.search(text):
            axes.append(("method", _METHOD_RE.search(text).group(0)))
        if _DATA_RE.search(text):
            axes.append(("data", _DATA_RE.search(text).group(0)))
        for term in (body.get("selected", {}).get("mechanism", []) or [])[:4]:
            if term and term in text:
                axes.append(("mechanism", term))
        m = _CONCL_RE.search(text)
        if m:
            axes.append(("conclusion", m.group(0)))
        if not axes:
            axes = [("title_only", "题录待读")]
        for axis, label in axes[:3]:
            groups.setdefault((axis, label), []).append(r)
    out = []
    c = _conn()
    try:
        for (axis, label), members in groups.items():
            summary = "；".join([(x.get("title") or "")[:80] for x in members[:3]])
            c.execute("INSERT INTO lit_cluster(session_id,axis,label,n,summary_extractive,created_at) VALUES(?,?,?,?,?,?)",
                      (sid, axis, label, len(members), summary, now_s()))
            out.append({"axis": axis, "label": label, "n": len(members),
                        "summary": summary, "members": [x.get("title") for x in members]})
        c.commit()
    finally:
        c.close()
    return out


def _xml_escape(s):
    return (str(s or "").replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _write_docx(path, lines):
    """无第三方依赖的最小 DOCX：标题 + 段落。"""
    import zipfile
    paras = "".join('<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % _xml_escape(x)
                    for x in lines)
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           '<w:body>%s</w:body></w:document>' % paras)
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)


def _write_xlsx(path, rows, headers):
    """无第三方依赖的最小 XLSX：单 sheet + inlineStr。"""
    import zipfile
    def col(i):
        s = ""
        i += 1
        while i:
            i, r = divmod(i - 1, 26)
            s = chr(65 + r) + s
        return s
    sheet_rows = []
    for ri, row in enumerate([headers] + rows, 1):
        cells = []
        for ci, val in enumerate(row):
            cells.append('<c r="%s%d" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>'
                         % (col(ci), ri, _xml_escape(val)))
        sheet_rows.append('<row r="%d">%s</row>' % (ri, "".join(cells)))
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             '<sheetData>%s</sheetData></worksheet>' % "".join(sheet_rows))
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
          '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
          '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>')
    wb = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
          '<sheets><sheet name="文献矩阵" sheetId="1" r:id="rId1"/></sheets></workbook>')
    wbrels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
              '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
              '</Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/_rels/workbook.xml.rels", wbrels)
        z.writestr("xl/worksheets/sheet1.xml", sheet)


def export_review(session_id, kind="md"):
    base = os.path.join(_RES, "导出综述")
    os.makedirs(base, exist_ok=True)
    c = _conn()
    try:
        s = c.execute("SELECT * FROM search_session WHERE id=?", (session_id,)).fetchone()
        rows = [dict(r) for r in c.execute("""SELECT pe.* FROM pair_evidence pe
                JOIN session_evidence se ON se.evidence_id=CAST(pe.id AS TEXT)
                WHERE se.session_id=?""", (session_id,))]
        if not rows:
            rows = [dict(r) for r in c.execute("SELECT * FROM pair_evidence ORDER BY id DESC LIMIT 50")]
        clusters = [dict(r) for r in c.execute("SELECT * FROM lit_cluster WHERE session_id=?", (session_id,))]
    finally:
        c.close()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    kinds = (["md", "docx", "xlsx", "bib", "ris", "csv"] if kind == "all" else [kind])
    md_lines = ["文献综述初稿（机器归纳 + 原文摘录，需人工核对）", "",
                "检索式：%s" % ((s["query_zh"] if s else "") or ""),
                "命中 %d 篇；标注【原文摘录】的句子来自摘要，无摘要不得作为结论。" % len(rows), ""]
    for cl in clusters:
        md_lines += ["%s · %s（%d 篇）" % (cl["axis"], cl["label"], cl["n"]),
                     cl["summary_extractive"] or "【待人工补充】", ""]
    for r in rows:
        md_lines.append("【原文摘录】%s（%s, %s）" % ((r.get("abstract") or r.get("title") or "")[:220],
                                                 r.get("journal") or "", r.get("pub_date") or ""))
    made = []
    for k in kinds:
        ext = k
        path = os.path.join(base, "综述-%s-%s.%s" % (session_id, stamp, ext))
        if k == "md":
            open(path, "w", encoding="utf-8").write("\n".join(md_lines))
        elif k == "docx":
            _write_docx(path, md_lines)
        elif k == "xlsx":
            cols = ["title", "journal", "pub_date", "doi", "url", "abstract"]
            _write_xlsx(path, [[str(r.get(c) or "") for c in cols] for r in rows], cols)
        elif k == "csv":
            cols = ["title", "journal", "pub_date", "doi", "url", "abstract"]
            with open(path, "w", encoding="utf-8-sig") as f:
                f.write(",".join(cols) + "\n")
                for r in rows:
                    f.write(",".join('"%s"' % str(r.get(c) or "").replace('"', '""') for c in cols) + "\n")
        elif k == "bib":
            with open(path, "w", encoding="utf-8") as f:
                for i, r in enumerate(rows):
                    f.write("@article{ref%d,\n  title={%s},\n  journal={%s},\n  year={%s},\n  doi={%s}\n}\n\n" %
                            (i + 1, r.get("title") or "", r.get("journal") or "",
                             r.get("pub_date") or "", r.get("doi") or ""))
        elif k == "ris":
            with open(path, "w", encoding="utf-8") as f:
                for r in rows:
                    f.write("TY  - JOUR\nTI  - %s\nJO  - %s\nPY  - %s\nDO  - %s\nUR  - %s\nER  - \n\n" %
                            (r.get("title") or "", r.get("journal") or "",
                             r.get("pub_date") or "", r.get("doi") or "", r.get("url") or ""))
        else:
            continue
        made.append(path)
    c = _conn()
    try:
        for p in made:
            c.execute("INSERT INTO review_export(session_id,kind,path,n_rows,status,created_at) VALUES(?,?,?,?,?,?)",
                      (session_id, os.path.splitext(p)[1].lstrip("."), p, len(rows), "ok", now_s()))
        c.commit()
    finally:
        c.close()
    return {"ok": True, "files": made, "dir": base, "n": len(rows)}


def topic_pack(topic_id):
    """用本地库生成素材包：七段装配，每条带表名与 id，证据不足明说。"""
    c = _conn()
    try:
        t = c.execute("SELECT * FROM topics WHERE id=?", (topic_id,)).fetchone()
    finally:
        c.close()
    if not t:
        return {"ok": False, "error": "题目不存在"}
    d = dict(t)
    try:
        der = json.loads(d.get("derivatives_json") or "{}")
    except Exception:
        der = {}
    terms = list(dict.fromkeys((der.get("core", []) + der.get("outcome", []) +
                                der.get("mechanism", []))))[:8]
    if not terms:
        terms = [x for x in (d.get("x"), d.get("y")) if x]
    sections = {k: [] for k in ("现实证据", "中文文献", "英文文献", "数据与字段", "机制与方法", "缺口与撞车")}
    c = _conn()
    try:
        for term in terms:
            for src, table in (("线索", "leads"), ("题录", "radar_items"), ("证据", "pair_evidence")):
                try:
                    for r in c.execute("SELECT * FROM %s WHERE title LIKE ? LIMIT 8" % table,
                                       ("%" + term + "%",)):
                        row = dict(r)
                        row["_source"] = table
                        sections["英文文献" if row.get("doi") else "中文文献"].append(row)
                except Exception:
                    pass
        for r in VARS_SEED:
            if any(x in (r[1] or "") for x in terms):
                sections["数据与字段"].append({"dataset": r[0], "field": r[3], "status": r[7]})
    finally:
        c.close()
    lines = ["# 素材包 · %s" % (d.get("title_human") or d.get("title") or topic_id), "",
             "> 研究问题：%s" % (d.get("research_question") or "—"),
             "> 设计：%s" % (d.get("identification") or d.get("design") or "—"),
             "> 警示：%s" % (d.get("data_window_warning") or "无"), ""]
    for name, items in sections.items():
        lines += ["## %s（%d 条）" % (name, len(items))]
        for it in items[:12]:
            lines.append("- [%s] %s %s %s" % (it.get("_source") or it.get("dataset") or "",
                                            it.get("pub_date") or it.get("wave_years") or "",
                                            it.get("title") or it.get("field") or "",
                                            it.get("url") or it.get("apply_url") or ""))
        if not items:
            lines.append("- 本地暂无相关材料，请用「衍生词检索与综述」补充外部检索。")
        lines.append("")
    lines += ["## 检索式附录", "", (d.get("research_question") or ""), ""]
    os.makedirs(os.path.join(_RES, "素材包"), exist_ok=True)
    path = os.path.join(_RES, "素材包", "素材包-%s-%s.md" % (topic_id[:24], time.strftime("%Y%m%d-%H%M%S")))
    open(path, "w", encoding="utf-8").write("\n".join(lines))
    return {"ok": True, "path": path, "md": "\n".join(lines), "sections": {k: len(v) for k, v in sections.items()}}


# ---------------------------------------------------------------- 路由

def dispatch(path, query=None, body=None):
    query = query or {}
    body = body or {}
    try:
        if path == "/api/labv41/health":
            return overview()
        if path == "/api/labv41/selftest":
            return query_selftest()
        if path == "/api/labv41/import-seeds":
            return {"ok": True, "result": import_seeds()}
        if path == "/api/labv41/pairs":
            return pairs(query.get("invalid") == "1")
        if path == "/api/labv41/recompute":
            return recompute(query.get("pair") or body.get("pair") or None,
                             do_crash=str(query.get("crash", "0")) != "0")
        if path == "/api/labv41/jobs":
            reset_stale()
            return jobs(int(query.get("limit") or 50))
        if path == "/api/labv41/job-run":
            reset_stale()
            return process_jobs(int(query.get("max") or 5))
        if path == "/api/labv41/leads":
            return leads(query.get("pool"), int(query.get("limit") or 100))
        if path == "/api/labv41/enqueue":
            return enqueue(query.get("type") or body.get("type") or "recompute_all",
                           query.get("ref") or body.get("ref") or "",
                           body.get("payload") or {})
        if path == "/api/labv41/topics":
            return topics_list(query.get("cat"), query.get("source"))
        if path == "/api/labv41/topic-save":
            return topic_save(body)
        if path == "/api/labv41/topic-pack":
            return topic_pack(query.get("topic") or body.get("topic") or "")
        if path == "/api/labv41/expand":
            return deriv_terms(query.get("topic") or body.get("topic") or "")
        if path == "/api/labv41/search":
            return search(query.get("topic") or body.get("topic") or "", body)
        if path == "/api/labv41/export":
            return export_review(int(query.get("session") or body.get("session") or 0),
                                 query.get("kind") or body.get("kind") or "md")
        return {"ok": False, "error": "unknown path"}
    except Exception as e:
        log("dispatch 错误 %r" % e)
        return {"ok": False, "error": str(e)[:300]}
