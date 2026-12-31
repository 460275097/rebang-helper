# -*- coding: utf-8 -*-
"""V8.3.6：为 Codex 候选题挂接本地真实题录证据。

Codex 导入的 134 个候选题（topics.source='codex'）此前只有题目/研究问题/识别策略等文字，
没有 topic_evidence 行，因此侧栏计数 0、候选详情「可引用论文」空。
本脚本只从本地 radar_items 的真实题录挂接：
  1) codex_pairs 代表文献 DOI 命中的题录（最高权重）；
  2) 题目 X / Y 变量词在题名/关键词/摘要中真实命中的题录（最多 12 篇/题）。
幂等：UNIQUE(topic_id, source_table, source_id)，INSERT OR IGNORE。
"""
import os
import re
import sqlite3
import sys
import time

STOP = set("家庭 金融 养老 储蓄 消费 住房 房价 医疗 保险 风险 冲击 影响 研究 分析 政策 制度 中国 数据 实证 机制 效应 关系 问题 方法 决策 行为 选择 水平 差异 变化 收入 资产 保障 服务 参与 预期 负担 配置 投资".split())


def norm(s):
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", str(s or "")).lower()


def terms_of(x, y):
    out = []
    for v in (x, y):
        v = str(v or "").strip()
        if len(norm(v)) >= 2:
            out.append(norm(v))
        # 拆出更具体的 3–6 字词，避免整句短语过窄
        for run in re.findall(r"[\u4e00-\u9fff]{3,}|[A-Za-z]{4,}", v):
            for n in range(3, min(7, len(run) + 1)):
                for i in range(len(run) - n + 1):
                    g = run[i:i + n]
                    if g not in STOP:
                        out.append(g)
    return list(dict.fromkeys(out))[:24]


def run(db_path, limit_per_topic=12):
    c = sqlite3.connect(db_path, timeout=60)
    c.row_factory = sqlite3.Row
    try:
        cp = {r["id"]: dict(r) for r in c.execute("SELECT * FROM codex_pairs")}
        topics = [dict(r) for r in c.execute(
            "SELECT id,title,linked_pair_id,x,y FROM topics WHERE source='codex'")]
        # 一次读入轻量索引（题名+关键词+摘要）
        lit = [(r["id"], norm(str(r["title"] or "") + " " + str(r["keywords"] or "") + " "
                              + str(r["abstract"] or "")[:600]), norm(str(r["doi"] or "")))
               for r in c.execute("SELECT id,title,keywords,abstract,doi FROM radar_items")]
        doi_idx = {}
        for i, (rid, _, d) in enumerate(lit):
            if d:
                doi_idx.setdefault(d, []).append(i)
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        added = 0
        zero = []
        for t in topics:
            tid = str(t["id"])
            pair = cp.get(str(t["linked_pair_id"] or ""), {})
            x, y = str(t["x"] or pair.get("x") or ""), str(t["y"] or pair.get("y") or "")
            terms = terms_of(x, y)
            doi = norm(pair.get("doi") or "")
            cand = []
            for i, (rid, hay, d) in enumerate(lit):
                score = 0.0
                if doi and d == doi:
                    score = 3.0
                else:
                    hits = sum(1 for k in terms if k and k in hay)
                    if hits >= 2:
                        score = 1.0 + 0.25 * min(hits, 6)
                    elif hits == 1 and len(terms) <= 6:
                        score = 0.6
                if score > 0:
                    cand.append((score, rid, str(t["title"] or tid)[:180]))
            cand.sort(key=lambda z: (-z[0], z[1]))
            for score, rid, txt in cand[:limit_per_topic]:
                cur = c.execute(
                    "INSERT OR IGNORE INTO topic_evidence(topic_id,source_table,source_id,relation,score,extract_text,created_at) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (tid, "radar_items", rid, "supports", round(score, 2), txt, now))
                added += cur.rowcount
            if not cand:
                zero.append(tid)
        c.commit()
        return {"ok": True, "topics": len(topics), "added": added, "zero": len(zero), "at": now}
    finally:
        c.close()


if __name__ == "__main__":
    db = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_lab", "lab.db")
    print(run(db))
