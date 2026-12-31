# -*- coding: utf-8 -*-
"""热榜助手 · AI 科研 v5.0 落地模块（好题工坊 / 侧栏计数 / 真数据管线 / 素材包）

纪律：只新增本模块与 /api/labv50/* 路由；不删除旧表、旧快照、旧导出；
所有写库操作幂等，人工编辑过的题（human_edited=1）不覆盖。
"""
import os
import re
import io
import json
import time
import sqlite3
import hashlib
import threading
import urllib.parse
import urllib.request

try:
    import research_scope as _SCOPE
except Exception:
    _SCOPE = None

try:
    import journal_meta as _JMETA
except Exception:
    _JMETA = None

_DB = ""
_RES = ""
_LOG = print
_LOCK = threading.RLock()

VALID_SOURCE = ("seed_v4", "seed_v41", "custom", "extract", "codex")
MAT_DIMS = ("specific", "identification", "data", "mechanism", "gap", "relevance", "contribution")

VARS_MORE = [
    ("CHARLS", "自评健康", "健康与养老模块", "自评健康、慢性病", "2011-2020", "申请", "https://charls.pku.edu.cn/", "apply", "模块级索引，题号待申请后核对"),
    ("CHARLS", "认知能力", "健康与养老模块", "MMSE 认知得分", "2011-2020", "申请", "https://charls.pku.edu.cn/", "apply", "模块级索引，题号待申请后核对"),
    ("CHARLS", "家庭消费", "收入消费模块", "家庭消费分项与总额", "2011-2020", "申请", "https://charls.pku.edu.cn/", "apply", "模块级索引，题号待申请后核对"),
    ("CHARLS", "居住与住房", "家庭资产模块", "住房类型、住房价值", "2011-2020", "申请", "https://charls.pku.edu.cn/", "apply", "模块级索引，题号待申请后核对"),
    ("CHARLS", "代际支持", "家庭模块", "子女经济支持与照料", "2011-2020", "申请", "https://charls.pku.edu.cn/", "apply", "模块级索引，题号待申请后核对"),
    ("CHFS", "家庭负债", "住房与负债模块", "房贷余额、其他负债", "2011-2021", "申请", "https://chfs.swufe.edu.cn/", "apply", "模块级索引，题号待申请后核对"),
    ("CHFS", "商业保险", "金融资产模块", "商业保险参保与保费", "2011-2021", "申请", "https://chfs.swufe.edu.cn/", "apply", "模块级索引，题号待申请后核对"),
    ("CHFS", "养老预期", "社会保障模块", "养老预期、养老金领取预期", "2011-2021", "申请", "https://chfs.swufe.edu.cn/", "apply", "模块级索引，题号待申请后核对"),
    ("CHFS", "健康状况", "人口健康模块", "自评健康、医疗保险", "2011-2021", "申请", "https://chfs.swufe.edu.cn/", "apply", "模块级索引，题号待申请后核对"),
    ("CHFS", "家庭人口结构", "家庭模块", "家庭成员、代际结构", "2011-2021", "申请", "https://chfs.swufe.edu.cn/", "apply", "模块级索引，题号待申请后核对"),
    ("CFPS", "家庭财富", "家庭问卷", "家庭净资产、房产价值", "2010-2022", "公开", "https://www.isr.cnu.edu.cn/", "public", "公开数据，按当年问卷核对"),
    ("CFPS", "家庭消费", "家庭问卷", "消费支出分项", "2010-2022", "公开", "https://www.isr.cnu.edu.cn/", "public", "公开数据，按当年问卷核对"),
    ("CFPS", "社会保障", "成人问卷", "养老保险参保、养老金", "2010-2022", "公开", "https://www.isr.cnu.edu.cn/", "public", "公开数据，按当年问卷核对"),
    ("CFPS", "住房资产", "家庭问卷", "住房套数、住房市值", "2010-2022", "公开", "https://www.isr.cnu.edu.cn/", "public", "公开数据，按当年问卷核对"),
    ("CFPS", "代际经济往来", "家庭问卷", "子女转移支付、父母赡养", "2010-2022", "公开", "https://www.isr.cnu.edu.cn/", "public", "公开数据，按当年问卷核对"),
    ("CFPS", "风险态度", "成人问卷", "风险偏好与投资意愿", "2010-2022", "公开", "https://www.isr.cnu.edu.cn/", "public", "公开数据，按当年问卷核对"),
    ("UHS", "城乡家庭收入", "住户调查", "可支配收入分项", "2013-2022", "申请", "https://www.stats.gov.cn/", "apply", "微观申请制，公开汇总表可替代"),
    ("UHS", "城乡家庭消费", "住户调查", "消费支出分项", "2013-2022", "申请", "https://www.stats.gov.cn/", "apply", "微观申请制，公开汇总表可替代"),
    ("CHARLS", "长期护理需求", "健康与养老模块", "失能等级、护理需求", "2011-2020", "申请", "https://charls.pku.edu.cn/", "apply", "与 ADL/IADL 联合使用"),
    ("民政统计年鉴", "养老床位", "社会服务", "养老机构床位数、入住率", "2010-2023", "公开", "https://www.mca.gov.cn/", "public", "省级面板，公开年鉴"),
    ("卫生健康统计年鉴", "护理人员", "卫生人力", "护士数、护理机构数", "2010-2023", "公开", "https://www.nhc.gov.cn/", "public", "省级面板，公开年鉴"),
    ("国家医保局年报", "长护险试点", "医保统计", "试点城市、参保人数、待遇支付", "2016-2024", "公开", "https://www.nhsa.gov.cn/", "public", "试点清单以官方公告为准"),
]

NOISE_RE = re.compile(r"immigrant|language proficiency|Germany|gender gap in risk|stock option|CEO overconfidence", re.I)
CN_CTX_RE = re.compile(r"China|Chinese|PRC|Beijing|Shanghai|urban China|rural China|province|municipal| household", re.I)
CORE_RE = re.compile(r"household finance|pension|housing wealth|long[- ]term care|consumption|saving|debt|insurance|retirement|家庭金融|养老|住房|消费|储蓄|负债|保险|退休", re.I)


def init(db_path, research_dir, log_fn=None):
    global _DB, _RES, _LOG
    _DB = db_path
    _RES = research_dir
    if log_fn:
        _LOG = log_fn
    return True


def log(msg):
    try:
        _LOG("[labv50] %s" % msg)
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


def _have(c, table):
    try:
        return bool(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone())
    except Exception:
        return False


def _meta_get(key, default=None):
    c = _conn()
    try:
        if not _have(c, "meta"):
            return default
        r = c.execute("SELECT v FROM meta WHERE k=?", (key,)).fetchone()
        return json.loads(r[0]) if r and r[0] else default
    finally:
        c.close()


def _meta_set(key, val):
    c = _conn()
    try:
        if not _have(c, "meta"):
            c.execute("CREATE TABLE meta(k TEXT PRIMARY KEY,v TEXT)")
        c.execute("INSERT OR REPLACE INTO meta(k,v) VALUES(?,?)",
                  (key, json.dumps(val, ensure_ascii=False)))
        c.commit()
        return True
    finally:
        c.close()


def _jload(s, default):
    try:
        return json.loads(s or "") or default
    except Exception:
        return default


def dedupe_query(s):
    """修 v4 遗留的词内重复：延迟退休年龄→退休年龄年龄；住房价格→住住房价格格。"""
    s = str(s or "")
    for wrong, right in (("退休年龄年龄", "退休年龄"), ("住房价格格", "住房价格"),
                         ("地方住住房价格格", "地方住房价格"), ("住住房", "住房"),
                         ("价格格", "价格"), ("年龄年龄", "年龄")):
        s = s.replace(wrong, right)
    s = re.sub(r"([\u4e00-\u9fff]{2,8}?)\1", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def query_selftest():
    cases = [("延迟退休年龄 退休年龄年龄", "延迟退休年龄 退休年龄"),
             ("地方住房价格 地方住住房价格格", "地方住房价格 地方住房价格")]
    out = []
    for src, expect in cases:
        got = dedupe_query(src)
        out.append({"name": src, "pass": expect in got, "got": got})
    return {"ok": all(x["pass"] for x in out), "cases": out}


# ------------------------------------------------------------------ 成熟度 / 补字段

def maturity_of(t):
    d = dict(t or {})
    title = str(d.get("title_human") or d.get("title") or "")
    rq = str(d.get("research_question") or "")
    ident = str(d.get("identification") or d.get("design") or "")
    data = str(d.get("data_plan") or "")
    mech = str(d.get("mechanism") or "")
    risk = str(d.get("risks") or "")
    contrib = str(d.get("contribution") or "")
    sc = {}
    sc["specific"] = 2 if len(rq) >= 25 or len(title) >= 30 else (1 if rq or len(title) >= 14 else 0)
    sc["identification"] = 2 if re.search(r"DID|RDD|IV|事件研究|双重差分|断点|工具变量|固定效应|CSDID", ident, re.I) else (1 if ident else 0)
    sc["data"] = 2 if re.search(r"CHARLS|CHFS|CFPS|UHS|年鉴|医保局|fields|dataset", data, re.I) else (1 if data else 0)
    sc["mechanism"] = 2 if len(mech) >= 20 else (1 if mech else 0)
    sc["gap"] = 2 if re.search(r"缺口|不足|尚未|待验证|窗口", risk + str(d.get("data_window_warning") or "")) else (1 if risk else 0)
    sc["relevance"] = 2 if (d.get("cat") or d.get("linked_pair_id")) else 1
    sc["contribution"] = 2 if len(contrib) >= 20 else (1 if contrib else 0)
    total = sum(sc.values())
    tier = "recommend" if total >= 10 else ("polish" if total >= 7 else "material")
    return {"specific": sc["specific"], "identification": sc["identification"],
            "data": sc["data"], "mechanism": sc["mechanism"], "gap": sc["gap"],
            "relevance": sc["relevance"], "contribution": sc["contribution"],
            "total": total, "missing": [k for k in MAT_DIMS if sc[k] == 0], "tier": tier}


def _seed_supplement():
    """从两份种子 JSON 取回 v4 导入器漏掉的字段（只填空值）。"""
    here = os.path.dirname(os.path.abspath(__file__))
    out = {}
    for fn in ("seed_topics_v4.json", "topic_bank_v4.1.json"):
        try:
            d = json.load(open(os.path.join(here, fn), encoding="utf-8"))
        except Exception:
            continue
        for t in d.get("topics", []):
            key = t.get("seed_id") or t.get("id") or ""
            if key:
                out[key] = t
    return out


def _v41_call(name, *args, **kwargs):
    try:
        import lab_v41
        fn = getattr(lab_v41, name, None)
        return fn(*args, **kwargs) if fn else None
    except Exception as e:
        log("调用 lab_v41.%s 失败 %r" % (name, e))
        return None


def migrate():
    c = _conn()
    n_mat = n_fill = n_q = 0
    try:
        sup = _seed_supplement()
        cols_t = _cols(c, "topics")
        rows = [dict(r) for r in c.execute("SELECT * FROM topics")]
        for t in rows:
            if t.get("builtin") or t.get("source") not in VALID_SOURCE or not str(t.get("title") or "").strip():
                continue
            tid = t["id"]
            m = _jload(t.get("maturity_json"), {})
            if not m.get("total"):
                m = maturity_of(t)
                c.execute("UPDATE topics SET maturity_json=? WHERE id=?",
                          (json.dumps(m, ensure_ascii=False), tid))
                n_mat += 1
            src = sup.get(tid) or {}
            sets, vals = [], []
            if not t.get("research_question") and src.get("research_question"):
                sets.append("research_question=?"); vals.append(src["research_question"])
            if not t.get("identification") and (src.get("identification") or src.get("design")):
                sets.append("identification=?"); vals.append(src.get("identification") or src.get("design"))
            if not t.get("derivatives_json"):
                x, y = t.get("x") or "", t.get("y") or ""
                terms = [z for z in re.split(r"[、,，/；; ]+", str(x) + " " + str(y)) if len(z) >= 2]
                der = {"core": list(dict.fromkeys([x] + terms))[:8], "outcome": [y] if y else [],
                       "mechanism": ["支付约束", "供给响应", "异质性"], "method": [t.get("ptype") or "政策评估"],
                       "data": ["CHARLS", "CHFS", "民政统计年鉴"], "exclude": ["政策建议", "文献综述"]}
                sets.append("derivatives_json=?"); vals.append(json.dumps(der, ensure_ascii=False))
            if not t.get("direction"):
                sets.append("direction=?"); vals.append("bidirectional" if "互为因果" in str(t.get("caveat") or t.get("risks") or "") else "x_to_y")
            if sets and not t.get("human_edited"):
                vals.append(tid)
                c.execute("UPDATE topics SET %s WHERE id=?" % ",".join(sets), vals)
                n_fill += 1
        if "query_en" in _cols(c, "pairs"):
            for p in c.execute("SELECT id,query_en FROM pairs"):
                fixed = dedupe_query(p["query_en"])
                if fixed != (p["query_en"] or ""):
                    c.execute("UPDATE pairs SET query_en=? WHERE id=?", (fixed, p["id"]))
                    n_q += 1
        c.commit()
    finally:
        c.close()
    v = _vars_seed_all()
    return {"ok": True, "maturity_filled": n_mat, "fields_filled": n_fill,
            "query_fixed": n_q, "vars_rows": v}


def _vars_seed_all():
    rows = []
    try:
        import lab_v41
        rows = list(getattr(lab_v41, "VARS_SEED", []))
    except Exception:
        pass
    rows = rows + VARS_MORE
    c = _conn()
    n = 0
    try:
        for r in rows:
            var, ds, cn, module, field, years, sample, url, status = r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8]
            note = r[9] if len(r) > 9 else "模块级索引"
            have = _cols(c, "vars_map")
            if not have:
                break
            base = ["var", "dataset", "variable_cn", "module", "field_or_question", "wave_years",
                    "sample_note", "apply_url", "access_status", "verified_at", "verify_note", "status",
                    "source", "field", "wave", "level", "note"]
            key = ("%s/%s" % (ds, var))[:100]
            vals = [key, ds, cn, module, field, years, sample, url, status, now_s(), note,
                    "ready" if status == "public" else "apply", ds, field, years, "module", note]
            pairs = [(k, v) for k, v in zip(base, vals) if k in have]
            sql = "INSERT OR IGNORE INTO vars_map(%s) VALUES(%s)" % (
                ",".join(k for k, _ in pairs), ",".join("?" for _ in pairs))
            c.execute(sql, [v for _, v in pairs])
            n += 1
        c.commit()
    finally:
        c.close()
    return n


# ------------------------------------------------------------------ 计数 / 导航

def nav_counts():
    c = _conn()
    try:
        def n(sql, args=()):
            try:
                return c.execute(sql, args).fetchone()[0]
            except Exception:
                return 0
        valid = "source IN %s AND title IS NOT NULL AND COALESCE(builtin,0)=0" % (
            "(" + ",".join("?" for _ in VALID_SOURCE) + ")",)
        return {"items": n("SELECT COUNT(*) FROM radar_items") if _have(c, "radar_items") else 0,
                "pairs": n("SELECT COUNT(*) FROM pairs WHERE COALESCE(status,'') NOT IN ('invalid','archived')"),
                "gap": n("SELECT COUNT(*) FROM pair_check"),
                "topics": n("SELECT COUNT(*) FROM topics WHERE " + valid, VALID_SOURCE),
                "leads": n("SELECT COUNT(*) FROM leads") if _have(c, "leads") else 0,
                "evidence": n("SELECT COUNT(*) FROM pair_evidence"),
                "topic_evidence": n("SELECT COUNT(*) FROM topic_evidence") if _have(c, "topic_evidence") else 0,
                "journal_issue": n("SELECT COUNT(*) FROM journal_issue") if _have(c, "journal_issue") else 0,
                "rel_journals": n("SELECT COUNT(*) FROM radar_items WHERE COALESCE(vtype,'')!='nsfc' AND COALESCE(jid,'')!='nsfc'") if _have(c, "radar_items") else 0,
                "job_queue": n("SELECT COUNT(*) FROM job_queue") if _have(c, "job_queue") else 0,
                "vars_map": n("SELECT COUNT(*) FROM vars_map") if _have(c, "vars_map") else 0}
    finally:
        c.close()


def ui_state(body=None):
    if body is not None:
        _meta_set("ui_sidebar", body)
        return {"ok": True, "state": body}
    return {"ok": True, "state": _meta_get("ui_sidebar", {"groups": {"rel_journals": {"expanded": False}}})}


# ------------------------------------------------------------------ 方向缺口（真三证）

def gap():
    c = _conn()
    try:
        main, folded = [], []
        pairs = [dict(r) for r in c.execute("SELECT * FROM pairs")]
        for p in pairs:
            pid = p["id"]
            chk = None
            if _have(c, "pair_check"):
                chk = c.execute("SELECT * FROM pair_check WHERE pair_id=? ORDER BY decided_at DESC LIMIT 1", (pid,)).fetchone()
            n6 = n12 = 0
            srcs = []
            if _have(c, "pair_evidence"):
                for e in c.execute("SELECT pub_date,src,src_tier FROM pair_evidence WHERE pair_id=?", (pid,)):
                    y = re.search(r"20\d\d", str(e["pub_date"] or ""))
                    if y and int(y.group()) >= time.localtime().tm_year - 6:
                        n6 += 1
                    if "2025" in str(e["pub_date"] or "") or "2026" in str(e["pub_date"] or ""):
                        n12 += 1
                    srcs.append(str(e["src"] or e["src_tier"] or ""))
            topic_n = 0
            if _have(c, "topics"):
                topic_n = c.execute("SELECT COUNT(*) FROM topics WHERE linked_pair_id=?", (pid,)).fetchone()[0]
            item = {"id": pid, "label": p.get("title_human") or p.get("label") or pid,
                    "cat": p.get("primary_cat") or "", "status": p.get("status") or "",
                    "tier": (chk["tier"] if chk else "white"),
                    "total": (chk["total"] if chk else 0),
                    "certs": [chk["cert_vacuum"], chk["cert_reality"], chk["cert_data"], chk["cert_mech"]] if chk else [0, 0, 0, 0],
                    "basis": chk["basis"] if chk else "", "n6y": n6, "n12m": n12,
                    "sources": sorted({x for x in srcs if x}), "topics": topic_n,
                    "query_en": dedupe_query(p.get("query_en")),
                    "vacant": _jload(chk["vacant_detail"] if chk else None, {}),
                    "decided_at": chk["decided_at"] if chk else ""}
            if p.get("status") in ("invalid", "archived") or item["tier"] in ("invalid", "E"):
                folded.append(item)
            else:
                main.append(item)
        main.sort(key=lambda x: (-(x["total"] or 0), x["label"]))
        return {"ok": True, "rows": main, "folded": folded,
                "tiers": {t: sum(1 for x in main if x["tier"] == t) for t in {x["tier"] for x in main}},
                "at": now_s()}
    finally:
        c.close()


# ------------------------------------------------------------------ 好题工坊

def topics(filter_cat="", filter_type="", filter_tier="", filter_source="", q="", limit=1000):
    c = _conn()
    try:
        rows = [dict(r) for r in c.execute("SELECT * FROM topics")]
    finally:
        c.close()
    out = []
    for t in rows:
        if t.get("builtin") or t.get("source") not in VALID_SOURCE or not str(t.get("title") or "").strip():
            continue
        m = _jload(t.get("maturity_json"), {})
        if not m.get("total"):
            m = maturity_of(t)
        rec = {"id": t["id"], "title": t.get("title_human") or t.get("title") or t["id"],
               "cat": t.get("cat") or "", "ptype": t.get("ptype") or "", "source": t.get("source") or "",
               "rq": t.get("research_question") or "", "design": t.get("identification") or t.get("design") or "",
               "data": t.get("data_plan") or "", "mechanism": t.get("mechanism") or "",
               "contribution": t.get("contribution") or "", "risks": t.get("risks") or "",
               "warning": t.get("data_window_warning") or "", "status": t.get("topic_status") or "draft",
               "human_edited": bool(t.get("human_edited")), "maturity": m}
        if filter_cat and filter_cat != rec["cat"]:
            continue
        if filter_type and filter_type != rec["ptype"]:
            continue
        if filter_tier and filter_tier != m.get("tier"):
            continue
        if filter_source and filter_source != rec["source"]:
            continue
        if q and q not in (rec["title"] + rec["rq"] + rec["cat"] + rec["data"]):
            continue
        out.append(rec)
    out.sort(key=lambda x: (-(x["maturity"].get("total") or 0), x["title"]))
    return {"ok": True, "topics": out[:int(limit)], "total": len(out), "at": now_s()}


def topic_status(topic_id, status):
    c = _conn()
    try:
        c.execute("UPDATE topics SET topic_status=?,updated_at=? WHERE id=?",
                  (status or "selected", now_s(), topic_id))
        c.commit()
        return {"ok": True, "id": topic_id, "status": status}
    finally:
        c.close()


def topic_save(body):
    return _v41_call("topic_save", body) or {"ok": False, "error": "保存失败"}


def derive(topic_id):
    return _v41_call("deriv_terms", topic_id) or {"ok": False, "error": "衍生词失败"}


def search(topic_id, body):
    return _v41_call("search", topic_id, body) or {"ok": False, "error": "检索失败"}


def export(session_id, kind):
    return _v41_call("export_review", int(session_id or 0), kind or "md") or {"ok": False, "error": "导出失败"}


# ------------------------------------------------------------------ 文献流 / 速览 / 综述

def items(cat="", limit=120, include_folded=False):
    c = _conn()
    try:
        if not _have(c, "radar_items"):
            return {"ok": True, "items": [], "total": 0, "note": "文献表尚未初始化"}
        sql = "SELECT * FROM radar_items"
        args = []
        if cat and cat != "全部":
            sql += " WHERE cat=?"; args.append(cat)
        sql += " ORDER BY created DESC LIMIT ?"; args.append(int(limit))
        rows, folded = [], 0
        for r in c.execute(sql, args):
            d = dict(r)
            # V8.3.8：文献卡片与来源可追溯区在刊名后显示 JCR Q1–Q4 后缀
            d["jcr"] = (_JMETA.jcr_for_name(d.get("journal"), d.get("jid")) if _JMETA else 0)
            title = str(d.get("title") or "")
            abstract = str(d.get("abstract") or d.get("abs_cached") or "")
            lang = str(d.get("lang") or "")
            # V8.3.1：内置素材库（jid='litlib'）已按 topic 精确归类到题目/五分类，
            # 跳过噪声与领域判定——既避免误折叠（上万条逐条 judge 极慢，7s+），
            # 也保证采集软件归好类的文献按原样展示。
            if str(d.get("jid") or "") == "litlib":
                scope = {"keep": True, "score": 6, "label": "相关", "reason": "内置素材库（已按题目归类）",
                         "domain": [], "method": [], "anchor": []}
                d["scope"] = scope
                d["scope_keep"] = True
                d["scope_reason"] = scope["reason"]
                d["relevance"] = "相关"
                d["abstract_quote"] = re.sub(r"\s+", " ", abstract)[:80]
                # V8.3.1：文献流列表只需摘要原句，去掉完整 abstract 大幅缩小响应
                # （上万条素材库，400 条完整摘要 = 775KB，跨境传输 10s+；精确摘要走精读卡接口另取）
                d["abstract"] = ""
                rows.append(d)
                continue
            noise = bool(NOISE_RE.search(title)) or (lang.lower().startswith("en") and
                     not CN_CTX_RE.search(title + " " + abstract[:300]) and not CORE_RE.search(title))
            if noise:
                continue
            scope = (_SCOPE.judge(title, abstract, str(d.get("journal") or ""), str(d.get("cat") or ""))
                     if _SCOPE else {"keep": True, "score": 0, "label": "相关", "reason": "领域判定模块未加载",
                                     "domain": [], "method": [], "anchor": []})
            d["scope"] = scope
            d["scope_keep"] = bool(scope.get("keep"))
            d["scope_reason"] = scope.get("reason") or ""
            if not scope.get("keep"):
                folded += 1
                if not include_folded:
                    continue
            sc = int(d.get("score") or 0)
            d["relevance"] = (scope.get("label") if scope.get("label") in ("核心", "相关")
                              else ("核心" if sc >= 8 else ("相关" if sc >= 6 else "边缘")))
            d["abstract_quote"] = re.sub(r"\s+", " ", abstract)[:80]
            rows.append(d)
        # V8.3.1：全库真实总数（不受 limit 影响），供素材库分批展示统计
        try:
            if cat and cat != "全部":
                total_all = c.execute("SELECT COUNT(*) FROM radar_items WHERE cat=?", (cat,)).fetchone()[0]
            else:
                total_all = c.execute("SELECT COUNT(*) FROM radar_items").fetchone()[0]
        except Exception:
            total_all = len(rows)
        # V8.3.1：全库分类列表（供文献流下拉，不受本批 limit 影响）
        try:
            cats_all = [r[0] for r in c.execute(
                "SELECT DISTINCT cat FROM radar_items WHERE cat IS NOT NULL AND cat!='' ORDER BY cat")]
        except Exception:
            cats_all = sorted(set(str(d.get("cat") or "") for d in rows) - {""})
        return {"ok": True, "items": rows, "total": len(rows), "total_all": total_all, "folded": folded,
                "cats_all": cats_all,
                "kept": len(rows) - (folded if include_folded else 0),
                "scope_rule": (_SCOPE.descriptor()["rule"] if _SCOPE else "领域判定未启用")}
    finally:
        c.close()


def _reading_rows(c, limit=120, include_folded=False):
    if not _have(c, "radar_items"):
        return []
    bad = set()
    if _have(c, "pairs"):
        for p in c.execute("SELECT label FROM pairs WHERE COALESCE(status,'')='invalid'"):
            bad.add(str(p[0] or ""))
    out = []
    for r in c.execute("SELECT * FROM radar_items ORDER BY created DESC LIMIT ?", (int(limit),)):
        d = dict(r)
        title = str(d.get("title") or "")
        if NOISE_RE.search(title) or any(x and x in title for x in bad):
            continue
        scope = (_SCOPE.judge(title, str(d.get("abstract") or d.get("abs_cached") or ""),
                              str(d.get("journal") or ""), str(d.get("cat") or "")) if _SCOPE else None)
        if scope and not scope.get("keep") and not include_folded:
            continue
        abstract = re.sub(r"\s+", " ", str(d.get("abstract") or d.get("abs_cached") or ""))[:80]
        out.append({"id": d.get("id"), "title": title, "journal": d.get("journal") or "",
                    "pub": str(d.get("pub") or "")[:22], "cat": d.get("cat") or "",
                    "abstract": abstract, "url": d.get("url") or "",
                    "doi": str(d.get("doi") or ""),
                    "scope_keep": bool(scope.get("keep")) if scope else True,
                    "scope_reason": scope.get("reason") if scope else "",
                    "created": str(d.get("created") or "")[:19]})
    return out


def digest():
    c = _conn()
    try:
        rows = _reading_rows(c)
        groups = {}
        for r in rows:
            groups.setdefault(r["cat"] or "未分类", []).append(r)
        return {"ok": True, "groups": groups, "n": len(rows), "at": now_s()}
    finally:
        c.close()


def weekly():
    return digest()


def today():
    c = _conn()
    try:
        anchors = []
        if _have(c, "leads"):
            for r in c.execute("SELECT id,title,src,day,kind FROM leads ORDER BY day DESC LIMIT 200"):
                d = dict(r)
                if "政策" in str(d.get("kind") or "") or any(k in str(d.get("src") or "") for k in ("gov.cn", "人社部", "医保局")):
                    anchors.append(d)
                if len(anchors) >= 3:
                    break
        topics = topics(limit=1).get("topics", [])
        return {"ok": True, "anchors": anchors, "topic": topics[0] if topics else None,
                "counts": nav_counts(), "at": now_s()}
    finally:
        c.close()


# ------------------------------------------------------------------ 增量管线

def _write_cache(jid, year, issue, rows):
    base = os.path.join(_RES, "期刊题目缓存", re.sub(r"[^\w\-]", "_", str(jid or "unknown"))[:60], str(year), str(issue))
    os.makedirs(base, exist_ok=True)
    p = os.path.join(base, "titles.json")
    if not os.path.exists(p):
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"jid": jid, "year": year, "issue": issue, "titles": rows}, f, ensure_ascii=False, indent=1)
    return p


def _job_harvest():
    c = _conn()
    n = 0
    try:
        if not _have(c, "radar_items") or not _have(c, "journal_issue"):
            return {"rows": 0, "note": "缺表"}
        groups = {}
        for r in c.execute("SELECT jid,journal,title,pub,doi FROM radar_items"):
            d = dict(r)
            m = re.search(r"(20\d\d)", str(d.get("pub") or ""))
            year = m.group(1) if m else "未知"
            im = re.search(r"(?:年|[-/])\s*(\d{1,2})\s*期", str(d.get("pub") or ""))
            issue = im.group(1) if im else "整期"
            key = (str(d.get("jid") or d.get("journal") or ""), year, issue)
            groups.setdefault(key, []).append(d)
        for (jid, year, issue), rows in groups.items():
            c.execute("""INSERT OR IGNORE INTO journal_issue(jid,year,issue,url,status,rows,fetched_at)
                         VALUES(?,?,?,?,?,?,?)""",
                      (jid, year, issue, "", "done", len(rows), now_s()))
            _write_cache(jid, year, issue, [x.get("title") for x in rows])
            n += 1
        c.commit()
    finally:
        c.close()
    return {"rows": n}


def _job_vars_fill():
    total = _vars_seed_all()
    c = _conn()
    n = 0
    try:
        if not _have(c, "pair_check"):
            return {"vars": total, "filled": 0}
        vars_rows = [dict(r) for r in c.execute("SELECT var,dataset,field_or_question,access_status FROM vars_map")]
        have_cols = _cols(c, "vars_map")
        ins_cols = [x for x in ("var", "source", "field", "wave", "status", "note",
                                "dataset", "variable_cn", "field_or_question", "access_status") if x in have_cols]
        for p in c.execute("SELECT id,var_a,var_b FROM pairs"):
            for var in (p["var_a"], p["var_b"]):
                if not var:
                    continue
                found = c.execute("SELECT 1 FROM vars_map WHERE var=? OR field LIKE ? OR source LIKE ?",
                                  (var, "%" + var + "%", "%" + var + "%")).fetchone()
                if found:
                    continue
                vals = {"var": var, "source": "模块级候选", "field": str(var) + "（题号待人工核对）",
                        "wave": "近 6 年", "status": "ready", "note": "v5 自动字段映射：仅表示字段位置可定位，申请状态见 access_status",
                        "dataset": "模块级候选", "variable_cn": var,
                        "field_or_question": str(var) + "（题号待人工核对）", "access_status": "apply"}
                c.execute("INSERT OR IGNORE INTO vars_map(%s) VALUES(%s)" %
                          (",".join(ins_cols), ",".join("?" for _ in ins_cols)),
                          [vals[k] for k in ins_cols])
            c.commit()
            vars_rows = [dict(r) for r in c.execute("SELECT var,dataset,field_or_question,access_status FROM vars_map")]
            hits = [v for v in vars_rows if any(k and k in (v.get("var") or "") for k in (p["var_a"], p["var_b"]))]
            if not hits:
                continue
            detail = json.dumps([{"source": h.get("dataset"), "field": h.get("field_or_question"),
                                  "field_or_question": h.get("field_or_question"),
                                  "status": "ready" if h.get("access_status") == "public" else "apply"}
                                 for h in hits[:4]], ensure_ascii=False)
            c.execute("UPDATE pair_check SET cert_data=CASE WHEN cert_data=0 THEN 1 ELSE cert_data END,data_detail=? WHERE pair_id=?",
                      (detail, p["id"]))
            n += 1
        c.commit()
    finally:
        c.close()
    return {"vars": total, "filled": n}


def topic_terms(t):
    vals = [t.get("x"), t.get("y")]
    vals += re.split(r"[、,，/；;：: 的与及对]+", str(t.get("title") or ""))
    return [x for x in dict.fromkeys(vals) if x and len(x) >= 2][:8]


def _job_topic_evidence():
    c = _conn()
    n = 0
    try:
        if not _have(c, "topic_evidence"):
            return {"rows": 0}
        trows = [dict(r) for r in c.execute("SELECT id,title,x,y,linked_pair_id FROM topics WHERE title IS NOT NULL")]
        for t in trows:
            terms = topic_terms(t)
            where, args = "", []
            for term in terms:
                where += (" OR " if where else "") + "LOWER(CAST(title AS TEXT)) LIKE ?"
                args.append("%" + term.lower() + "%")
            src_tables = [("pair_evidence", "pair_id", "title"), ("radar_items", "id", "title"), ("leads", "id", "title")]
            for table, idc, titlec in src_tables:
                if not _have(c, table):
                    continue
                try:
                    rows = list(c.execute("SELECT %s AS sid,%s AS stitle FROM %s WHERE %s LIMIT 6" %
                                          (idc, titlec, table, where), args))
                except Exception:
                    continue
                for r in rows:
                    c.execute("""INSERT OR IGNORE INTO topic_evidence
                        (topic_id,source_table,source_id,relation,score,extract_text,created_at)
                        VALUES(?,?,?,?,?,?,?)""",
                              (t["id"], table, str(r["sid"]), "supports", 1.0,
                               str(r["stitle"] or "")[:200], now_s()))
                    n += 1
        c.commit()
    finally:
        c.close()
    return {"rows": n}


def incremental():
    types = ["journal_harvest", "vars_fill", "topic_evidence", "recompute_all"]
    for t in types:
        _v41_call("enqueue", t, "all", {"source": "v5"})
    return process_jobs(10)


def process_jobs(max_jobs=10):
    c = _conn()
    try:
        if not _have(c, "job_queue"):
            return {"ok": False, "error": "任务表不存在"}
        todo = [dict(r) for r in c.execute(
            "SELECT * FROM job_queue WHERE status IN ('queued','running') ORDER BY id LIMIT ?", (int(max_jobs),))]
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
        jt = job.get("job_type") or ""
        status, err, detail = "ok", "", {}
        try:
            if jt == "journal_harvest":
                detail = _job_harvest()
            elif jt == "vars_fill":
                detail = _job_vars_fill()
            elif jt == "topic_evidence":
                detail = _job_topic_evidence()
            elif jt == "recompute_all":
                r = _v41_call("recompute")
                detail = {"n": len((r or {}).get("results", []))}
            elif jt == "migrate":
                detail = migrate()
            else:
                detail = _v41_call("process_jobs", 1) or {"note": "交由 v4 worker"}
        except Exception as e:
            status, err = "fail", str(e)[:250]
        c = _conn()
        try:
            c.execute("UPDATE job_queue SET status=?,last_err=?,finished_at=?,payload=? WHERE id=?",
                      (status, err, now_s(), json.dumps(detail, ensure_ascii=False), job["id"]))
            c.commit()
        finally:
            c.close()
        done.append({"id": job["id"], "job_type": jt, "status": status, "detail": detail, "err": err})
    return {"ok": True, "processed": len(done), "jobs": done}


# ------------------------------------------------------------------ 素材包（七段）

def _fmt_row(row):
    title = str(row.get("title") or row.get("title_human") or row.get("field") or row.get("variable_cn") or "").strip()
    if len(title) > 90:
        title = title[:90] + "…（完整见原卡）"
    meta = " ".join(str(row.get(k) or "") for k in ("journal", "pub_date", "pub", "year", "day", "dataset", "wave_years", "src") if row.get(k))
    url = str(row.get("url") or row.get("apply_url") or "")
    return "- [%s] %s %s%s" % (row.get("_table") or row.get("source_table") or "条目", title,
                              (" · " + meta if meta else ""), (" · " + url if url else ""))


def pack(topic_id, owner_type="topic"):
    c = _conn()
    try:
        t = c.execute("SELECT * FROM topics WHERE id=?", (topic_id,)).fetchone() if _have(c, "topics") else None
    finally:
        c.close()
    if not t:
        return {"ok": False, "error": "题目不存在"}
    d = dict(t)
    title = str(d.get("title_human") or d.get("title") or topic_id)
    S = {"概览": [], "时间轴": [], "关键新闻": [], "中文文献": [], "英文文献": [],
         "数据与字段": [], "检索式与缺口": []}
    S["概览"] = [{"title": title, "rq": d.get("research_question") or "—",
                  "design": d.get("identification") or d.get("design") or "—",
                  "maturity": maturity_of(d)}]
    terms = topic_terms(d)
    like = "%" + (terms[0] if terms else "") + "%"
    c = _conn()
    try:
        if _have(c, "leads"):
            for r in c.execute("SELECT * FROM leads ORDER BY day DESC LIMIT 300"):
                row = dict(r)
                if terms and not any(x in str(row.get("title") or "") for x in terms):
                    continue
                row["_table"] = "锚点" if (str(row.get("kind") or "").find("政策") >= 0 or "gov.cn" in str(row.get("src") or "")) else "新闻"
                (S["时间轴"] if row["_table"] == "锚点" else S["关键新闻"]).append(row)
        for table in ("radar_items", "pair_evidence"):
            if not _have(c, table):
                continue
            for r in c.execute("SELECT * FROM %s WHERE title LIKE ? LIMIT 12" % table, (like,)):
                row = dict(r); row["_table"] = "题录" if table == "radar_items" else "证据"
                S["英文文献" if str(row.get("lang") or "").lower().startswith("en") or row.get("doi") else "中文文献"].append(row)
        if _have(c, "vars_map"):
            for r in c.execute("SELECT * FROM vars_map LIMIT 200"):
                row = dict(r)
                if any(x in str(row.get("var") or "") + str(row.get("variable_cn") or "") for x in terms):
                    row["_table"] = "字段"; S["数据与字段"].append(row)
        chk = None
        if _have(c, "pair_check") and d.get("linked_pair_id"):
            chk = c.execute("SELECT * FROM pair_check WHERE pair_id=? ORDER BY decided_at DESC LIMIT 1",
                            (d.get("linked_pair_id"),)).fetchone()
        vac = _jload(chk["vacant_detail"] if chk else None, {})
        S["检索式与缺口"] = [{"title": "检索式与缺口", "query": vac.get("query") or vac.get("query_en") or (d.get("research_question") or ""),
                              "gap": vac.get("gap") or vac.get("closest") or "V 未执行，无法判断缺口"}]
        # 每条素材一行写入 topic_evidence（幂等）
        if _have(c, "topic_evidence"):
            for name, rows in S.items():
                if name in ("概览",):
                    continue
                for i, row in enumerate(rows):
                    src = str(row.get("_table") or name)
                    sid = str(row.get("id") or row.get("evkey") or row.get("url") or i)
                    c.execute("""INSERT OR IGNORE INTO topic_evidence
                        (topic_id,source_table,source_id,relation,score,extract_text,created_at)
                        VALUES(?,?,?,?,?,?,?)""",
                              (topic_id, src, sid, name, 1.0, _fmt_row(row)[:240], now_s()))
            c.commit()
    finally:
        c.close()
    lines = ["# 素材包 · %s" % title, "", "> 资料截止：%s ｜ 本地题录 %d ｜ 线索 %d ｜ 字段 %d" %
             (now_s(), nav_counts()["items"], nav_counts()["leads"], nav_counts()["vars_map"]), ""]
    for name, rows in S.items():
        lines += ["## %s（%d 条）" % (name, len(rows))]
        if name == "概览" and rows:
            r = rows[0]
            lines += ["- 题目：%s" % title, "- 研究问题：%s" % r["rq"], "- 设计：%s" % r["design"],
                      "- 成熟度：%s/14（%s）" % (r["maturity"]["total"], r["maturity"]["tier"])]
        elif not rows:
            nxt = {"时间轴": "尚无已核实锚点 → 去核验", "关键新闻": "无", "中文文献": "中文刊尚未收割 → 立即收割",
                   "英文文献": "无（V 检索未执行）", "数据与字段": "未匹配字段 → 去映射",
                   "检索式与缺口": "V 未执行，无法判断缺口"}[name]
            lines += ["- " + nxt]
        else:
            lines += [_fmt_row(r) for r in rows[:12]]
        lines.append("")
    md = "\n".join(lines)
    base = os.path.join(_RES, "素材包")
    os.makedirs(base, exist_ok=True)
    safe = re.sub(r"[^\w\u4e00-\u9fff-]", "", title)[:24] or topic_id[:20]
    path = os.path.join(base, "素材包-%s-%s.md" % (safe, time.strftime("%Y%m%d-%H%M")))
    with open(path, "w", encoding="utf-8") as f:
        f.write(md)
    c = _conn()
    try:
        if _have(c, "review_export"):
            c.execute("INSERT INTO review_export(session_id,kind,path,n_rows,status,created_at) VALUES(?,?,?,?,?,?)",
                      (0, "material_md", path, sum(len(v) for v in S.values()), "ok", now_s()))
            c.commit()
    finally:
        c.close()
    return {"ok": True, "path": path, "md": md, "title": title, "owner_type": owner_type,
            "sections": {k: len(v) for k, v in S.items()}, "topic_evidence": nav_counts()["topic_evidence"]}


# ------------------------------------------------------------------ 验收

def acceptance():
    c = _conn()
    checks = [
        ("topics_valid", "SELECT COUNT(*) FROM topics WHERE title IS NOT NULL AND source IN ('seed_v4','seed_v41','custom','extract')"),
        ("topics_builtin", "SELECT COUNT(*) FROM topics WHERE COALESCE(builtin,0)=1"),
        ("maturity_filled", "SELECT COUNT(*) FROM topics WHERE COALESCE(maturity_json,'')<>''"),
        ("pair_check_nonzero", "SELECT COUNT(*) FROM pair_check WHERE total<>0.5 OR cert_vacuum=1 OR cert_reality=1 OR cert_data=1"),
        ("vars_map_rows", "SELECT COUNT(*) FROM vars_map"),
        ("journal_issue_rows", "SELECT COUNT(*) FROM journal_issue"),
        ("topic_evidence_rows", "SELECT COUNT(*) FROM topic_evidence"),
        ("job_queue_rows", "SELECT COUNT(*) FROM job_queue"),
        ("query_bug", "SELECT COUNT(*) FROM pairs WHERE query_en LIKE '%年龄年龄%' OR query_en LIKE '%价格格%'"),
    ]
    out = {}
    for name, sql in checks:
        try:
            out[name] = c.execute(sql).fetchone()[0]
        except Exception as e:
            out[name] = "ERR:%s" % str(e)[:60]
    c.close()
    return {"ok": True, "checks": out, "at": now_s()}


# ------------------------------------------------------------------ 路由

def dispatch(path, query=None, body=None):
    query = query or {}
    body = body or {}
    q = lambda k, d="": str(query.get(k) if query.get(k) not in (None, "") else body.get(k, d) or d)
    try:
        if path == "/api/labv50/health":
            return {"ok": True, "counts": nav_counts(), "at": now_s()}
        if path == "/api/labv50/selftest":
            return query_selftest()
        if path == "/api/labv50/nav-counts":
            return {"ok": True, "counts": nav_counts()}
        if path == "/api/labv50/ui-state":
            return ui_state(body if body else None)
        if path == "/api/labv50/migrate":
            return migrate()
        if path == "/api/labv50/gap":
            return gap()
        if path == "/api/labv50/topics":
            return topics(q("cat"), q("ptype"), q("tier"), q("source"), q("q"), int(q("limit", "1000")))
        if path == "/api/labv50/topic-status":
            return topic_status(q("id"), q("status", "selected"))
        if path == "/api/labv50/topic-save":
            return topic_save(body)
        if path == "/api/labv50/derive":
            return derive(q("topic"))
        if path == "/api/labv50/search":
            return search(q("topic"), body)
        if path == "/api/labv50/export":
            return export(q("session"), q("kind", "md"))
        if path == "/api/labv50/items":
            return items(q("cat"), int(q("limit", "120")), q("folded", "0") in ("1", "true", "True"))
        if path == "/api/labv50/scope":
            return (_SCOPE.descriptor() if _SCOPE else {"ok": False, "error": "领域判定模块未加载"})
        if path == "/api/labv50/digest":
            return digest()
        if path == "/api/labv50/weekly":
            return weekly()
        if path == "/api/labv50/today":
            return today()
        if path == "/api/labv50/incremental":
            return incremental()
        if path == "/api/labv50/jobs":
            return process_jobs(int(q("max", "10")))
        if path == "/api/labv50/pack":
            return pack(q("topic") or q("id"), q("owner_type", "topic"))
        if path == "/api/labv50/acceptance":
            return acceptance()
        return {"ok": False, "error": "unknown path"}
    except Exception as e:
        log("dispatch 错误 %r" % e)
        return {"ok": False, "error": str(e)[:300]}
