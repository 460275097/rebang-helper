# -*- coding: utf-8 -*-
"""V8.3.4：把 Codex 结合缓存文献产出的候选题 / 方向缺口 / 有效变量对导入 lab.db。

数据源（默认 C:/Users/Administrator/Desktop/科研/文献导出）：
  07_topics.md              67 对 × 2 = 134 个候选题，每题 6 项完整内容
  08_summary.md             五类判断中的「值得进一步检验的方向」（5 条）
  06_vacuum.md              67 对近期证据分层（6 个候选真空 + 61 个薄）
  05_pairs.csv              67 条核心变量对
  05_pairs_all_extracted.csv 172 条规则召回 + 补充对（好题工坊「有效变量对」）
  05_pairs_excluded.csv     105 条排除原因
  05_pairs_labdb.csv        40 条中英检索式与 cat_primary 映射

落库：
  topics          source='codex'，134 题（不进 topics-digest 的 39 题完整证据块，避免响应膨胀）
  gap_recommend   id='CDX-*'，5 条方向判断 + 6 条候选真空 + 1 条口径说明
  codex_pairs     172 条有效变量对（由 lab_v41.pairs() 合并输出，不干扰 recompute_gaps）
  同时删除 pairs 表中的「气候政策 ↔ 绿色助推：心理学助力环保」。

用法：python import_codex_topics.py [--db <lab.db>] [--src <导出目录>]
"""
import argparse
import csv
import datetime
import json
import os
import re
import sqlite3
import sys

DEFAULT_SRC = r"C:/Users/Administrator/Desktop/科研/文献导出"
DEFAULT_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_lab", "lab.db")

CAT_MAP = {
    "N1 家庭养老金金融": "N1 家庭养老金金融",
    "N2 行为金融": "N2 行为金融",
    "N3 住房财富与生命周期": "N3 住房财富与生命周期",
    "N4 养老金储蓄": "N4 养老金储蓄",
    "N5 养老金制度": "N5 养老金制度",
}
CODE_CAT = {
    "01 N1-family-pension-finance": "N1 家庭养老金金融",
    "02 N2-behavioral-finance": "N2 行为金融",
    "03 N3-housing-wealth-intertemporal": "N3 住房财富与生命周期",
    "04 N4-pension-savings": "N4 养老金储蓄",
    "05 N5-pension-system": "N5 养老金制度",
}
FIELD_KEYS = {
    "题目": "title",
    "一句话研究问题": "research_question",
    "识别策略": "identification",
    "数据来源与变量映射": "data_plan",
    "机制": "mechanism",
    "一句话贡献": "contribution",
}
REMOVE_PAIR_LABEL = "气候政策 ↔ 绿色助推：心理学助力环保"


def _read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def parse_topics_md(path):
    """逐 pair 逐候选题解析 6 项字段 + 证据状态/代表 DOI。"""
    with open(path, encoding="utf-8") as f:
        lines = [x.rstrip("\r\n") for x in f]
    topics, pair = [], None
    cur = None
    pair_re = re.compile(r"^##\s+(P\d{4})｜(.+?)\s*→\s*(.+?)\s*$")
    fld_re = re.compile(r"^\d+\.\s*\*\*(.+?)：\*\*\s*(.*)$")
    for ln in lines:
        m = pair_re.match(ln)
        if m:
            pair = {"pair_id": m.group(1), "x": m.group(2).strip(), "y": m.group(3).strip(),
                    "status": "", "recent6": "", "total": "", "doi": ""}
            cur = None
            continue
        if pair is None:
            continue
        if ln.startswith("证据状态："):
            pair["status"] = ln.split("；")[0].replace("证据状态：", "").strip()
            mr = re.search(r"近6年命中\s*(\d+)\s*篇", ln)
            mt = re.search(r"题录命中总数\s*(\d+)\s*篇", ln)
            md = re.search(r"代表 DOI：([^\s。；]+)", ln)
            if mr:
                pair["recent6"] = mr.group(1)
            if mt:
                pair["total"] = mt.group(1)
            if md:
                pair["doi"] = md.group(1).strip("。")
            continue
        if ln.startswith("### 候选题"):
            idx = ln.split()[-1].strip()
            cur = {"pair_id": pair["pair_id"], "x": pair["x"], "y": pair["y"],
                   "status": pair["status"], "recent6": pair["recent6"],
                   "total": pair["total"], "doi": pair["doi"], "slot": idx}
            topics.append(cur)
            continue
        if cur is not None:
            fm = fld_re.match(ln)
            if fm:
                key = FIELD_KEYS.get(fm.group(1).strip())
                if key:
                    cur[key] = fm.group(2).strip()
    return topics


def parse_vacuum(path):
    """06_vacuum.md 全量逐 pair 计数表 → {pair_id: {...}}"""
    out = {}
    for ln in open(path, encoding="utf-8"):
        if not ln.startswith("| P"):
            continue
        cells = [x.strip() for x in ln.strip().strip("|").split("|")]
        if len(cells) < 9:
            continue
        pid = cells[0]
        doi = re.search(r"\]\((https?://doi\.org/)?([^)]+)\)", cells[7])
        out[pid] = {"pair_id": pid, "x": cells[1], "y": cells[2], "cat": cells[3],
                    "recent6": cells[4], "recent12": cells[5], "total": cells[6],
                    "doi": doi.group(2) if doi else "", "tier": cells[8]}
    return out


def parse_summary(path):
    """08_summary.md 五类判断 → 5 条值得进一步检验的方向。"""
    out = []
    for ln in open(path, encoding="utf-8"):
        if not ln.startswith("| N"):
            continue
        cells = [x.strip() for x in ln.strip().strip("|").split("|")]
        if len(cells) < 3:
            continue
        out.append({"cat": cells[0], "saturated": cells[1], "worth": cells[2]})
    return out


def _now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _ensure_schema(c):
    c.execute("""CREATE TABLE IF NOT EXISTS codex_pairs(
        id TEXT PRIMARY KEY, x TEXT, y TEXT, cat TEXT, tier TEXT,
        hit_n INTEGER, recent_year TEXT, doi TEXT, basis TEXT,
        query_en TEXT, query_zh TEXT, cat_primary TEXT, source TEXT)""")
    c.execute("CREATE INDEX IF NOT EXISTS idx_codex_pairs_cat ON codex_pairs(cat)")
    c.commit()


def _gap_row(gid, label, cat, title, rq, design, data, evidence_n, blank, score, basis, pair_id=""):
    return (gid, pair_id, label, cat, title, rq, design, data,
            int(evidence_n), float(blank), float(score), basis, _now())


def run(db_path, src_dir):
    pairs_csv = _read_csv(os.path.join(src_dir, "05_pairs.csv"))
    all_csv = _read_csv(os.path.join(src_dir, "05_pairs_all_extracted.csv"))
    exc_csv = _read_csv(os.path.join(src_dir, "05_pairs_excluded.csv"))
    labdb_csv = _read_csv(os.path.join(src_dir, "05_pairs_labdb.csv"))
    topics = parse_topics_md(os.path.join(src_dir, "07_topics.md"))
    vacuum = parse_vacuum(os.path.join(src_dir, "06_vacuum.md"))
    summary = parse_summary(os.path.join(src_dir, "08_summary.md"))

    core_key = {(r["X（自变量/政策/冲击）"], r["Y（因变量）"], r["所属类"]): r for r in pairs_csv}
    exc_key = {(r["X（自变量/政策/冲击）"], r["Y（因变量）"]): r for r in exc_csv}
    labdb_by_pid = {r["pair_id"]: r for r in labdb_csv}
    vac_by_xy = {(v["x"], v["y"]): v for v in vacuum.values()}

    conn = sqlite3.connect(db_path)
    try:
        conn.row_factory = sqlite3.Row
        _ensure_schema(conn)
        n_removed = conn.execute("DELETE FROM pairs WHERE label=?", (REMOVE_PAIR_LABEL,)).rowcount

        # 1) 有效变量对 172 条（67 核心 + 105 规则召回）
        n_pairs = 0
        for r in all_csv:
            x = r["X（自变量/政策/冲击）"].strip()
            y = r["Y（因变量）"].strip()
            cat = r["所属类"].strip()
            v = vac_by_xy.get((x, y)) or {}
            is_core = (x, y, cat) in core_key
            cp = labdb_by_pid.get(core_key[(x, y, cat)]["pair_id"], {}) if is_core else {}
            tier = (v.get("tier") or "") if is_core else "规则召回·待人工复核"
            if is_core and not tier:
                tier = "核心·薄"
            pid = r["pair_id"]
            conn.execute("""INSERT OR REPLACE INTO codex_pairs
                (id,x,y,cat,tier,hit_n,recent_year,doi,basis,query_en,query_zh,cat_primary,source)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                pid, x, y, cat, tier, int(r["命中文献数"] or 0), r["最近一篇年份"] or "",
                r["代表文献DOI"] or "", (exc_key.get((x, y)) or {}).get("排除原因", "")
                or r["判断依据（题目原文片段）"] or "",
                cp.get("query_en", ""), cp.get("query_zh", ""),
                CODE_CAT.get(cp.get("cat_primary", ""), CAT_MAP.get(cat, cat)),
                "核心67" if is_core else "规则召回105"))
            n_pairs += 1

        # 2) 134 个候选题 → topics 表（source='codex'）
        n_topics = 0
        for i, t in enumerate(topics, 1):
            tid = "CDX-%s-%s" % (t["pair_id"], t["slot"].replace("候选题", "T"))
            v = vac_by_xy.get((t["x"], t["y"]), {})
            doi = t["doi"] or v.get("doi", "")
            risk = ("证据状态：%s；近6年命中 %s 篇；本库命中 %s 篇%s。以下两题均为待验证假说，不宣称学术真空。"
                    % (t["status"], t["recent6"], t["total"], ("；代表 DOI：" + doi) if doi else ""))
            warn = "题录筛查状态≠学术空白；CHFS/CFPS/CHARLS 各波次题项须先查 codebook，无字段则改题或另采数据。"
            fields = (tid, t["title"], t["title"], t["research_question"], "codex",
                      t.get("identification", ""), t.get("data_plan", ""),
                      t.get("mechanism", ""), t.get("contribution", ""), risk, warn,
                      CAT_MAP.get(v.get("cat", ""), v.get("cat", "") or "N1 家庭养老金金融"),
                      t["x"], t["y"], t["pair_id"], "draft", 0, 1, 0)
            conn.execute("""INSERT OR REPLACE INTO topics
                (id,name,title,research_question,source,identification,data_plan,mechanism,contribution,
                 risks,data_window_warning,cat,x,y,linked_pair_id,topic_status,human_edited,enabled,builtin)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", fields)
            n_topics += 1

        # 3) 方向缺口：5 条值得进一步检验 + 6 个候选真空 + 1 条口径说明
        gap_rows = []
        for k, s in enumerate(summary, 1):
            gid = "CDX-SUM-N%d" % k
            gap_rows.append(_gap_row(
                gid, s["cat"] + " · 值得进一步检验", s["cat"],
                "值得进一步检验的方向：" + s["worth"],
                "在「%s」相对饱和的题录背景下，如何把「%s」做成有可识别暴露与数据支撑的新题？" % (s["saturated"], s["worth"]),
                "先核验省市政策时点/可比面板与微观题项可得性，再选择 DID / 事件研究 / 面板固定效应；不得臆造外生冲击。",
                "CHFS / CFPS / CHARLS + 政策行政数据（字段与年份待查 codebook）",
                0, 0.9, 0.92,
                "题录判断：相对饱和——%s ｜ 值得进一步检验——%s（来源：08_summary.md 五类判断；候选真空/薄不等于已证明学术空白）。"
                % (s["saturated"], s["worth"])))
        vac_rows = [v for v in vacuum.values() if "候选真空" in v["tier"]]
        for v in vac_rows:
            gap_rows.append(_gap_row(
                "CDX-VAC-" + v["pair_id"], v["x"] + " ↔ " + v["y"], v["cat"],
                "候选真空（需二次核实）：%s 对 %s 的近六年题录组合" % (v["x"], v["y"]),
                "变量对「%s → %s」在本库近六年（2021–2026）命中 0 篇，是否值得作为新方向进一步检验？" % (v["x"], v["y"]),
                "先用目标刊清单与中英文数据库二次核实，再按数据可得性选择识别设计；0 篇只表示本数据未命中。",
                "CHFS / CFPS / CHARLS（字段与年份待核对）",
                v["total"], 1.0, 0.85,
                "06_vacuum.md：近6年 0 篇、近12个月（2026代理）%s 篇、本数据命中 %s 篇、档位「%s」；代表 DOI %s。"
                % (v["recent12"], v["total"], v["tier"], v["doi"] or "待核"),
                pair_id=v["pair_id"]))
        gap_rows.append(_gap_row(
            "CDX-NOTE", "证据分层口径与边界", "全库",
            "67 个变量对的证据分层与年份断档说明",
            "如何正确解读「候选真空 / 薄」与题录年份断档，避免把本库未命中误判为学术空白？",
            "描述性口径说明，不涉及因果识别。",
            "本库 18787 条带 DOI 题录 + 13 篇补充核验文献",
            0, 0.0, 0.5,
            "本轮 67 个变量对没有一个达到近6年 ≥3 篇：6 个「候选真空」、61 个「薄」；年份断档 N1 缺 1996/2004、"
            "N2 缺 1990–2000、N3 缺 1990–2009/2011–14/2017/2019、N4 缺 1990–94/1997–2000/2006、"
            "N5 缺 1990–93/1995–96；缺年只表示本库未命中。另有 39 个分类值未并入 N1–N5。"
            "检索日志/目标刊清单未记录，不能可靠点名漏抓期刊；须用目标刊表回查。"))
        for row in gap_rows:
            conn.execute("""INSERT OR REPLACE INTO gap_recommend
                (id,pair_id,label,cat,title,rq,design,data,evidence_n,blank,score,basis,created_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""", row)
        conn.commit()
        print(json.dumps({
            "ok": True, "db": db_path, "src": src_dir,
            "codex_topics": n_topics, "codex_pairs": n_pairs,
            "codex_gaps": len(gap_rows), "vacuum_gaps": len(vac_rows),
            "removed_pair_rows": n_removed,
        }, ensure_ascii=False))
    finally:
        conn.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--src", default=DEFAULT_SRC)
    a = ap.parse_args()
    run(a.db, a.src)
