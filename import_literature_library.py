# -*- coding: utf-8 -*-
"""V8.3.2：把外部「文献采集库」导出的近十年带 DOI 文献导入 AI科研 素材库。

来源：E:/文献采集库/_热榜助手接口/hotlist_literature.jsonl（21949 条带 DOI）
筛选：year >= 2017（近十年 2017-2026，约 18095 条）
落点（三端种子库 seed_lab/lab.db 与服务器运行库 lab.db）：
  - radar_items：文献本体（14 字段完整落库）
      title 题名 / journal 刊名 / pub 年 / issue 期 / startpage-endpage 起止页 /
      authors 作者 / keywords 关键词 / abstract 摘要 / doi DOI / issn ISSN /
      type 类型 / institutions 机构 / url 原始网址
      cat=五分类标准名、themes=[题目名]、hits=[term]、jid='litlib'
  - topic_evidence：按 topic 标签挂接到 44 个题目/五个内建分类（relation='supports'）

关键映射（topic 第二段 -> topics.id）：
  - T1-T8 / A01-A06 / B01-B05 / C01-C06 / D01-D07 / E01-E07 直接对应 topics.id
  - N1-N5 是五个研究分类的英文代号，映射到 builtin 分类 t1-t5，
    注意编号交叉：N3-housing -> t4住房财富、N4-pension-savings -> t3养老金融

幂等：radar_items.id = md5(doi)[:16]；已存在行自动补齐 V8.3.2 新增的 8 个字段；
      topic_evidence 用 (topic_id,source_table,source_id,relation) 去重。
支持参数：python import_literature_library.py <db_path> <src_jsonl> [min_year]
"""
import os, sys, json, hashlib, sqlite3, time

BASE = os.path.dirname(os.path.abspath(__file__))
SRC = r"E:\文献采集库\_热榜助手接口\hotlist_literature.jsonl"
DB = os.path.join(BASE, "seed_lab", "lab.db")
MIN_YEAR = 2017

# V8.3.2：文献完整 14 字段扩展列（兼容既有 21 列表结构，ALTER 增量添加）
EXTRA_COLS = ("issue", "startpage", "endpage", "authors", "keywords",
              "issn", "type", "institutions")

# N 系列（五个研究分类英文代号）-> builtin 分类 id
# 语义映射，编号交叉，切勿按数字直接对应
N_TO_T = {
    "N1-family-pension-finance": "t1",        # 家庭金融与养老金融
    "N2-behavioral-finance": "t2",            # 行为经济学与行为金融学
    "N3-housing-wealth-intertemporal": "t4",  # 住房财富、家庭跨期资产配置（交叉！）
    "N4-pension-savings": "t3",               # 养老金融、家庭养老储蓄（交叉！）
    "N5-pension-system": "t5",                # 养老保障体系
}

# 内建分类 t1-t5 的标准 cat 名（与 research_scope.DOMAIN / B/T 系列一致）
# topics 表 t2 的旧名「行为经济学 & 行为金融学」统一为「行为经济学与行为金融学」，
# 否则同一分类在文献流与侧栏被拆成两项。
BUILTIN_CAT = {
    "t1": "家庭金融与养老金融",
    "t2": "行为经济学与行为金融学",
    "t3": "养老金融、家庭养老储蓄",
    "t4": "住房财富、家庭跨期资产配置",
    "t5": "养老保障体系",
}


def now_s():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _s(v):
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return ", ".join(str(x) for x in v)
    return str(v).strip()


def ensure_cols(c):
    have = {r[1] for r in c.execute("PRAGMA table_info(radar_items)")}
    for col in EXTRA_COLS:
        if col not in have:
            c.execute("ALTER TABLE radar_items ADD COLUMN %s TEXT DEFAULT ''" % col)
    # 统一 t2 内建分类名，避免 "&" 与 "与" 分裂
    for tid, name in BUILTIN_CAT.items():
        c.execute("UPDATE topics SET name=? WHERE id=? AND builtin=1 AND name<>?", (name, tid, name))
    c.commit()


def main():
    db_path = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else DB
    src_path = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2] else SRC
    min_year = int(sys.argv[3]) if len(sys.argv) > 3 else MIN_YEAR
    if not os.path.exists(src_path):
        print("源文件不存在:", src_path); sys.exit(2)
    print("DB:", db_path)
    print("SRC:", src_path)
    print("MIN_YEAR:", min_year)
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    ensure_cols(c)

    topics = {}
    for r in c.execute("SELECT id,name,cat FROM topics"):
        topics[r["id"]] = (r["name"] or "", r["cat"] or "")

    # 已有 id -> 是否缺 8 个扩展字段（旧导入行需要回填）
    exist = {}
    for r in c.execute("SELECT id," + ",".join(EXTRA_COLS) + " FROM radar_items"):
        exist[r["id"]] = any(not (r[k] or "") for k in EXTRA_COLS)
    exist_ev = set()
    for r in c.execute("SELECT topic_id,source_table,source_id,relation FROM topic_evidence"):
        exist_ev.add((r[0], r[1], r[2], r[3]))

    n_in = n_item = n_ev = n_upd = n_skip = 0
    unmapped = set()
    seen_doi = set()
    cat_dist = {}
    t_dist = {}

    with open(src_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            try:
                year = int(str(d.get("year", "")).strip()[:4])
            except Exception:
                continue
            if year < min_year:
                continue
            doi = _s(d.get("doi")).lower()
            if not doi:
                continue
            if doi in seen_doi:      # 文件内 DOI 去重
                n_skip += 1
                continue
            seen_doi.add(doi)
            n_in += 1

            topic_raw = _s(d.get("topic"))
            second = topic_raw.split(" ", 1)[-1].strip() if topic_raw else ""
            if second in N_TO_T:
                topic_id = N_TO_T[second]
            elif second in topics:
                topic_id = second
            else:
                unmapped.add(topic_raw)
                n_skip += 1
                continue
            tname, tcat = topics.get(topic_id, ("", ""))
            if not tcat:
                tcat = BUILTIN_CAT.get(topic_id, tname or topic_id)
            cat_dist[tcat] = cat_dist.get(tcat, 0) + 1
            t_dist[topic_id] = t_dist.get(topic_id, 0) + 1

            rid = hashlib.md5(doi.encode("utf-8")).hexdigest()[:16]
            fields = {
                "title": _s(d.get("title")),
                "journal": _s(d.get("journal")),
                "pub": str(year),
                "issue": _s(d.get("issue")),
                "startpage": _s(d.get("startpage")),
                "endpage": _s(d.get("endpage")),
                "authors": _s(d.get("authors")),
                "keywords": _s(d.get("keywords")),
                "abstract": _s(d.get("abstract")),
                "doi": doi,
                "issn": _s(d.get("issn")),
                "type": _s(d.get("type")),
                "institutions": _s(d.get("institutions")),
                "url": _s(d.get("url")) or ("https://doi.org/" + doi),
            }
            term = _s(d.get("term"))
            themes = json.dumps([tname or topic_id], ensure_ascii=False)
            hits = json.dumps([term] if term else [], ensure_ascii=False)
            created = now_s()

            if rid not in exist:
                cols = ("id", "cat", "jid", "journal", "tier", "lang", "title", "url", "doi",
                        "pub", "score", "themes", "hits", "vpair", "evidence", "method",
                        "context", "created", "vtype", "abs_cached", "abstract") + EXTRA_COLS
                vals = (rid, tcat, "litlib", fields["journal"], "", "zh", fields["title"],
                        fields["url"], doi, fields["pub"], 6, themes, hits, "", "", "", "",
                        created, "", "", fields["abstract"]) + tuple(fields[k] for k in EXTRA_COLS)
                c.execute("INSERT OR IGNORE INTO radar_items(%s) VALUES(%s)" % (
                    ",".join(cols), ",".join("?" for _ in cols)), vals)
                exist[rid] = False
                n_item += 1
            elif exist[rid]:
                # 旧导入行补齐 14 字段 + 纠正分类名
                c.execute("UPDATE radar_items SET " + ",".join("%s=?" % k for k in EXTRA_COLS)
                          + ",cat=?,journal=?,title=?,pub=?,abstract=?,url=?,doi=? WHERE id=?",
                          tuple(fields[k] for k in EXTRA_COLS)
                          + (tcat, fields["journal"], fields["title"], fields["pub"],
                             fields["abstract"], fields["url"], doi, rid))
                exist[rid] = False
                n_upd += 1

            # 挂接到题目（每个题目都有真实证据行）
            evkey = (topic_id, "radar_items", rid, "supports")
            if evkey not in exist_ev:
                c.execute("""INSERT OR IGNORE INTO topic_evidence
                    (topic_id,source_table,source_id,relation,score,extract_text,created_at)
                    VALUES(?,?,?,?,?,?,?)""",
                    (topic_id, "radar_items", rid, "supports", 1.0,
                     (fields["title"] or "")[:240], created))
                exist_ev.add(evkey)
                n_ev += 1
            # 同时挂接到五个内建分类（t1-t5），使分类详情可直接按 topic_evidence 聚合
            cid = topic_id if topic_id in BUILTIN_CAT else {
                "养老保障体系": "t5", "行为经济学与行为金融学": "t2",
                "家庭金融与养老金融": "t1", "养老金融、家庭养老储蓄": "t3",
                "住房财富、家庭跨期资产配置": "t4"}.get(tcat, "")
            if cid:
                evcat = (cid, "radar_items", rid, "supports")
                if evcat not in exist_ev:
                    c.execute("""INSERT OR IGNORE INTO topic_evidence
                        (topic_id,source_table,source_id,relation,score,extract_text,created_at)
                        VALUES(?,?,?,?,?,?,?)""",
                        (cid, "radar_items", rid, "supports", 1.0,
                         (fields["title"] or "")[:240], created))
                    exist_ev.add(evcat)
                    n_ev += 1
    c.commit()
    c.close()

    print("导入完成:")
    print("  源文件入选(近%d年,唯一DOI):" % min_year, n_in)
    print("  新增 radar_items:", n_item)
    print("  回填旧行14字段:", n_upd)
    print("  新增 topic_evidence:", n_ev)
    print("  跳过(重复/年份/未映射):", n_skip)
    if unmapped:
        print("  未映射 topic:", unmapped)
    print("\n五分类分布(cat):")
    for k, v in sorted(cat_dist.items(), key=lambda x: -x[1]):
        print("  %5d  %s" % (v, k))
    print("\n题目挂接覆盖:", len(t_dist), "个题目")
    print("  Top10:", sorted(t_dist.items(), key=lambda x: -x[1])[:10])


if __name__ == "__main__":
    main()
