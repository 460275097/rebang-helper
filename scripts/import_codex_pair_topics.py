# -*- coding: utf-8 -*-
"""V8.3.8：为 172 个 Codex 有效变量对补生成候选题，并补录 18 条未入库文献 DOI。

数据源（默认 C:/Users/Administrator/Desktop/科研/文献导出）：
  05_pairs_all_extracted.csv        172 个有效变量对（X/Y/类/命中数/年份/DOI/依据）
  05_pairs_all_source_matches.csv   177 条 pair↔文献题录证据匹配（175 个唯一 DOI）
  codex_pairs                       已导入的 172 条有效变量对（含核心/规则召回档位）

落库（幂等）：
  topics            source='codex'，id='CDX-PAIR-<pair_id>'，共 172 题，每题 6 项完整内容
  radar_items       jid='litlib'、vtype='codex_supp'，补录缺失的 DOI 文献（OpenAlex/Crossref 元数据 + CSV 回退）
  topic_evidence    按 05_pairs_all_source_matches.csv 的精确 DOI↔pair 关系挂接真实证据

用法：python import_codex_pair_topics.py [--db <lab.db>] [--src <导出目录>] [--no-net]
"""
import argparse
import csv
import datetime
import json
import os
import re
import sqlite3
import sys
import time
import urllib.parse
import urllib.request

DEFAULT_SRC = r"C:/Users/Administrator/Desktop/科研/文献导出"
DEFAULT_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_lab", "lab.db")

# N 系列 → 五分类标准名（N3-housing→住房、N4-pension-savings→养老金融，按数字对应会错）
CAT_N5 = {
    "N1 家庭养老金金融": "家庭金融与养老金融",
    "N2 行为金融": "行为经济学与行为金融学",
    "N3 住房财富与生命周期": "住房财富、家庭跨期资产配置",
    "N4 养老金储蓄": "养老金融、家庭养老储蓄",
    "N5 养老金制度": "养老保障体系",
}
UA = "Mozilla/5.0 (compatible; rebang-helper/1.0; +https://rebang.nvd.de5.net)"


def _now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _norm_doi(s):
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", str(s or "").strip(), flags=re.I).lower()


def _abstract_from_inverted(inv):
    if not isinstance(inv, dict) or not inv:
        return ""
    pos = {}
    for w, idxs in inv.items():
        for i in idxs:
            pos[int(i)] = w
    return " ".join(pos[i] for i in sorted(pos))[:2000]


def _load_clean(src_dir):
    """01_clean.csv 是 Codex 原始清洗题录，含中文 DOI 的刊名/作者/摘要等 14 字段。"""
    p = os.path.join(src_dir, "01_clean.csv")
    out = {}
    if not os.path.exists(p):
        return out
    with open(p, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            d = _norm_doi(r.get("DOI"))
            if d:
                out[d] = r
    return out


def _clean_meta(rec):
    if not rec:
        return {}
    return {
        "title": (rec.get("题名") or "").strip(),
        "journal": (rec.get("刊名") or "").strip(),
        "issn": (rec.get("ISSN") or "").strip(),
        "pub": (rec.get("年") or "").strip(),
        "authors": (rec.get("作者") or "").strip()[:600],
        "institutions": (rec.get("机构") or "").strip()[:600],
        "abstract": (rec.get("摘要") or "").strip()[:2000],
        "keywords": (rec.get("关键词") or "").strip(),
        "type": (rec.get("类型") or "").strip(),
        "url": (rec.get("原始网址") or "").strip(),
        "issue": (rec.get("期") or "").strip(),
        "startpage": (rec.get("起页") or "").strip(),
        "endpage": (rec.get("止页") or "").strip(),
    }


def _fetch_meta(doi, use_net=True, clean=None):
    """中文 DOI 优先用 01_clean.csv 原始题录；英文 DOI 用 OpenAlex（有摘要/作者/机构），失败回退 Crossref。"""
    cm = _clean_meta((clean or {}).get(doi))
    if cm.get("journal") and not cm.get("journal").startswith("待核"):
        return cm
    if not use_net:
        return cm
    q = urllib.parse.quote("https://doi.org/" + doi, safe="")
    for url in ("https://api.openalex.org/works/" + q,
                "https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="") + "?mailto=rebang@example.com"):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=15) as r:
                d = json.load(r)
            if "title" in d:  # OpenAlex
                src = (d.get("primary_location") or {}).get("source") or {}
                auth = [((a.get("author") or {}).get("display_name") or "").strip()
                        for a in (d.get("authorships") or [])]
                inst = []
                for a in (d.get("authorships") or []):
                    for i in (a.get("institutions") or []):
                        nm = (i.get("display_name") or "").strip()
                        if nm and nm not in inst:
                            inst.append(nm)
                biblio = d.get("biblio") or {}
                return {
                    "title": (d.get("title") or "").strip(),
                    "journal": (src.get("display_name") or "").strip(),
                    "issn": ", ".join(src.get("issn_l") or src.get("issn") or []),
                    "pub": str(d.get("publication_year") or ""),
                    "authors": ", ".join(x for x in auth if x)[:600],
                    "institutions": ", ".join(inst[:10])[:600],
                    "abstract": _abstract_from_inverted(d.get("abstract_inverted_index")),
                    "type": d.get("type") or "",
                    "url": d.get("doi") or ("https://doi.org/" + doi),
                    "issue": str(biblio.get("issue") or ""),
                    "startpage": str(biblio.get("first_page") or ""),
                    "endpage": str(biblio.get("last_page") or ""),
                }
            m = d.get("message") or {}
            if m:
                auth = [((a.get("given") or "") + " " + (a.get("family") or "")).strip()
                        for a in (m.get("author") or [])]
                dp = ((m.get("published") or m.get("published-print") or m.get("published-online") or {})
                      .get("date-parts") or [[None]])[0]
                return {
                    "title": (m.get("title") or [""])[0].strip(),
                    "journal": (m.get("container-title") or [""])[0].strip(),
                    "issn": ", ".join(m.get("ISSN") or []),
                    "pub": str(dp[0] or "") if dp else "",
                    "authors": ", ".join(x for x in auth if x)[:600],
                    "abstract": str(m.get("abstract") or "")[:2000],
                    "type": m.get("type") or "",
                    "url": m.get("URL") or ("https://doi.org/" + doi),
                    "issue": str(m.get("issue") or ""),
                    "startpage": str(m.get("page") or "").split("-")[0],
                    "endpage": str(m.get("page") or "").split("-")[-1] if "-" in str(m.get("page") or "") else "",
                }
        except Exception:
            continue
    return cm


def _topic_fields(pair, cp, match):
    """按 pair 生成保守、不臆造的 6 项内容。"""
    pid = pair["pair_id"]
    x = pair["X（自变量/政策/冲击）"].strip()
    y = pair["Y（因变量）"].strip()
    cat_n = pair["所属类"].strip()
    cat = CAT_N5.get(cat_n, cat_n)
    tier = cp.get("tier") or ""
    source = cp.get("source") or ""
    hit_n = pair["命中文献数"] or "0"
    yr = pair["最近一篇年份"] or ""
    doi = _norm_doi(pair["代表文献DOI"])
    basis = (pair["判断依据（题目原文片段）"] or "").strip()
    anchor = (match.get("title") or "").strip()
    hit_x = match.get("关键词命中X") or "待核"
    hit_y = match.get("关键词命中Y") or "待核"

    if "候选真空" in tier:
        title = "%s与%s：候选真空（需二次核实）的待检验开题" % (x, y)
    elif "规则召回" in source or "规则召回" in tier:
        title = "%s与%s：规则召回、待人工复核的候选题" % (x, y)
    else:
        title = "%s对%s的影响：基于题录证据的待检验开题" % (x, y)

    rq = ("核心问题：%s 与 %s 在已有题录中呈现何种关系？在可比微观数据与可核验暴露下，"
          "这种关系是否稳健、通过哪些可观测环节传导？" % (x, y))
    design = ("先以家庭/个人面板固定效应与波次效应估计同一单位内「%s」与「%s」的共同变化，"
              "并预先报告滞后项、缺失处理与异质性；这不是外生因果识别。本题录本身不提供可核验的"
              "外生冲击，不能编造 IV/DID/RDD。只有找到满足排除限制的政策分配规则、外生冲击或随机试验后，"
              "才升级为 DID / 事件研究 / IV / RCT。" % (x, y))
    data = ("首选 CHFS 2011/2013/2015/2017/2019/2021、CFPS 2010–2024 双年波次、"
            "CHARLS 2011–2021–23，逐波查 codebook 核对「%s」与「%s」的题项、年份与模块映射；"
            "政策/制度类解释变量另需省市政策时点行政数据。若波次无同名字段则改题或另采数据。" % (x, y))
    mech = ("待检验机制：%s 通过改变信息搜寻成本、预算/流动性约束或风险与制度激励影响 %s；"
            "具体传导链须结合理论、文献与可观测中介变量设定，并检验城乡、收入与年龄异质性。"
            "应区分「能力不足」与「渠道不可得」。" % (x, y))
    contrib = ("若核心变量在多波问卷中可比并完成中英文数据库扩展检索，可把「%s—%s」从题录共现"
               "推进为可复核的实证证据；当前仅为待验证假说，不宣称学术空白。" % (x, y))
    risks = ("证据状态：%s（%s）；题录命中 %s 篇；最近一篇 %s 年；代表 DOI：%s；"
             "匹配题录：「%s」；关键词命中 X %s / Y %s。题录筛查状态≠学术空白。"
             % (tier or "待核", source or "有效变量对", hit_n, yr or "待核", doi or "待核",
                anchor or basis or "题名待核", hit_x, hit_y))
    warn = ("题录筛查状态≠学术空白；CHFS/CFPS/CHARLS 各波次题项须先查 codebook，无字段则改题或另采数据。"
            "规则召回项须人工确认变量含义、题名方向性与结果领域归属。")
    return {
        "id": "CDX-PAIR-" + pid, "title": title, "rq": rq, "design": design,
        "data": data, "mech": mech, "contrib": contrib, "risks": risks,
        "warn": warn, "cat": cat, "x": x, "y": y, "pair_id": pid,
    }


def run(db_path, src_dir, use_net=True):
    pairs = _read_csv(os.path.join(src_dir, "05_pairs_all_extracted.csv"))
    matches = _read_csv(os.path.join(src_dir, "05_pairs_all_source_matches.csv"))
    clean = _load_clean(src_dir)
    by_pid = {}
    for m in matches:
        by_pid.setdefault(m["pair_id"], []).append(m)

    conn = sqlite3.connect(db_path, timeout=60)
    conn.row_factory = sqlite3.Row
    try:
        cp = {r["id"]: dict(r) for r in conn.execute("SELECT * FROM codex_pairs")}
        now = _now()

        # 1) 172 道候选题
        n_topics = 0
        for p in pairs:
            pid = p["pair_id"]
            f = _topic_fields(p, cp.get(pid, {}), (by_pid.get(pid) or [{}])[0])
            conn.execute("""INSERT OR REPLACE INTO topics
                (id,name,title,research_question,source,identification,data_plan,mechanism,contribution,
                 risks,data_window_warning,cat,x,y,linked_pair_id,topic_status,human_edited,enabled,builtin)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                f["id"], f["title"], f["title"], f["rq"], "codex",
                f["design"], f["data"], f["mech"], f["contrib"], f["risks"], f["warn"],
                f["cat"], f["x"], f["y"], f["pair_id"], "draft", 0, 1, 0))
            n_topics += 1

        # 2) 补录缺失 DOI
        have_doi = {_norm_doi(r[0]) for r in conn.execute("SELECT doi FROM radar_items")}
        need = {}
        for m in matches:
            d = _norm_doi(m.get("doi"))
            if d and d not in have_doi:
                need.setdefault(d, m)
        n_lit = 0
        lit_meta = {}
        for doi, m in need.items():
            meta = dict(_clean_meta(clean.get(doi)))
            for k, v in (_fetch_meta(doi, use_net, clean) or {}).items():
                if v and not meta.get(k):
                    meta[k] = v
            title = meta.get("title") or m.get("title") or ""
            journal = meta.get("journal") or ""
            pub = meta.get("pub") or m.get("year") or ""
            cat_n = m.get("category") or ""
            cat = CAT_N5.get(cat_n, "")
            kw = m.get("keywords") or meta.get("keywords") or ""
            row = {
                "id": "codexsupp_" + re.sub(r"[^a-z0-9]+", "", doi)[:28],
                "cat": cat, "jid": "litlib", "journal": journal, "tier": "补充核验文献",
                "lang": "zh" if re.search(r"[\u4e00-\u9fff]", title) else "en",
                "title": title, "url": meta.get("url") or ("https://doi.org/" + doi),
                "doi": doi, "pub": pub, "score": 6, "themes": "[]", "hits": "[]",
                "vpair": "", "evidence": "", "method": "", "context": "",
                "created": now, "vtype": "codex_supp", "abs_cached": "",
                "abstract": meta.get("abstract") or "", "issue": meta.get("issue") or "",
                "startpage": meta.get("startpage") or "", "endpage": meta.get("endpage") or "",
                "authors": meta.get("authors") or "", "keywords": kw,
                "issn": meta.get("issn") or "", "type": meta.get("type") or "journal-article",
                "institutions": meta.get("institutions") or "",
            }
            cols = list(row.keys())
            conn.execute("INSERT OR IGNORE INTO radar_items(%s) VALUES(%s)"
                         % (",".join(cols), ",".join("?" * len(cols))),
                         [row[k] for k in cols])
            n_lit += 1
            lit_meta[doi] = row
        conn.commit()

        # 3) 精确 DOI↔pair 证据挂接（新 172 题 + 已有 134 题）
        rid_by_doi = {_norm_doi(r[0]): r[1] for r in conn.execute("SELECT doi,id FROM radar_items")}
        n_ev = 0
        for m in matches:
            doi = _norm_doi(m.get("doi"))
            rid = rid_by_doi.get(doi)
            pid = m.get("pair_id") or ""
            if not rid or not pid:
                continue
            tids = ["CDX-PAIR-" + pid, "CDX-" + pid + "-T1", "CDX-" + pid + "-T2"]
            exists = {r[0] for r in conn.execute(
                "SELECT id FROM topics WHERE id IN (?,?,?)", tids)}
            for tid in tids:
                if tid not in exists:
                    continue
                cur = conn.execute(
                    "INSERT OR IGNORE INTO topic_evidence(topic_id,source_table,source_id,relation,score,extract_text,created_at)"
                    " VALUES(?,?,?,?,?,?,?)",
                    (tid, "radar_items", rid, "supports", 3.0, str(m.get("title") or "")[:180], now))
                n_ev += cur.rowcount
        conn.commit()
        return {"ok": True, "topics": n_topics, "missing_doi": len(need), "lit_added": n_lit,
                "evidence_added": n_ev, "lit_enriched": sum(1 for x in lit_meta.values() if x["journal"]),
                "at": now}
    finally:
        conn.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--src", default=DEFAULT_SRC)
    ap.add_argument("--no-net", action="store_true")
    a = ap.parse_args()
    print(json.dumps(run(a.db, a.src, not a.no_net), ensure_ascii=False))
