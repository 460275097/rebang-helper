# -*- coding: utf-8 -*-
"""AI 科研领域判定（V8.1.38）

原则：只做“显示层过滤”，绝不物理删除 radar_items / nsfc_items / works 的任何记录。
判定锚点：五个置顶研究分类 + 候选题全表（8 深度种子 + 31 候选题 + 5 内建类目 + 16 缺口草案）。

绿色（保留）：命中养老 / 家庭金融 / 住房财富 / 家庭跨期资产配置 / 行为金融等研究对象词。
红色（默认折叠）：只出现“行为经济学 / 助推 / 博弈 / 决策”等方法词，研究对象落在
侧信道安全、校园欺负、环保气候、慢病自我管理等方向；或完全不命中研究领域。
"""
import csv
import json
import os
import re
import time

BASE = os.path.dirname(os.path.abspath(__file__))

# 强领域词：命中即认为与研究主题相关，方法词单独出现不算。
DOMAIN = {
    "养老保障体系": [
        "养老保险", "养老保障", "养老金", "养老金融", "养老储蓄", "养老资产", "个人养老金",
        "退休", "延迟退休", "退休年龄", "长期护理", "长护险", "护理保险", "社会保障", "社保",
        "失能", "养老服务", "养老机构", "养老床位", "养老护理", "年金", "参保", "缴费",
        "pension", "retirement", "old-age", "social security", "long-term care", "annuity",
        "elderly care", "nursing home",
    ],
    "家庭金融与家庭储蓄": [
        "家庭金融", "家庭资产", "家庭财富", "家庭储蓄", "居民资产", "居民储蓄", "家庭负债",
        "资产配置", "金融资产", "预防性储蓄", "消费", "借贷", "负债", "代际支持", "代际转移",
        "household finance", "household asset", "household saving", "household wealth",
        "family finance", "saving", "debt", "consumption",
    ],
    "住房财富与跨期配置": [
        "住房财富", "住房资产", "房产", "房价", "住房", "跨期资产", "跨期配置", "资产配置",
        "housing wealth", "housing price", "house price", "real estate", "housing asset",
        "intertemporal",
    ],
    # 注意：行为经济学 / 助推 / 前景理论只是方法词，不能单独作为“研究对象”命中，
    # 否则会像截图红框那样把侧信道攻防、校园欺负、环保助推都收进来。
    # 这里只保留行为金融真正落到金融研究对象的词。
    "行为金融研究对象": [
        "投资者行为", "投资者情绪", "金融市场", "风险资产", "投资组合", "资产定价",
        "心理账户", "有限理性", "investor behavior", "investor sentiment",
        "asset pricing", "portfolio choice", "mental accounting",
    ],
}
DOMAIN_ALL = []
for _v in DOMAIN.values():
    for _t in _v:
        if _t not in DOMAIN_ALL:
            DOMAIN_ALL.append(_t)

# 方法/工具词：本身不能证明题目属于用户的五个研究方向。
METHOD = [
    "行为经济学", "行为金融", "前景理论", "过度自信", "风险偏好", "金融素养", "助推", "助推理论",
    "绿色助推", "博弈", "决策", "干预", "实验", "心理学视角", "应用现状", "推广建议",
    "behavioral economics", "prospect theory", "nudge", "game theory", "experiment",
]

# 明显领域外词：这些词出现且没有强领域词时，默认折叠（不删除）。
OUT_OF_SCOPE = [
    "侧信道", "攻防", "网络安全", "密码算法", "信息安全", "宿舍", "欺负", "校园欺凌",
    "环保", "气候", "气候政策", "气候变化", "绿色助推", "以小接大", "反应模式",
    "慢性病", "自我管理", "大学生", "游客", "民宿", "旅游",
    "疫苗接种", "儿童教育", "语言熟练度", "股票期权", "CEO 过度自信",
    "side-channel", "cybersecurity", "climate", "environmental", "bullying", "chronic disease",
    "self-management", "tourism", "tourist", "student", "language proficiency", "stock option",
]

STOP = {"影响", "研究", "分析", "基于", "政策", "情境", "视角", "机制", "效应", "实证", "估计",
        "变量", "家庭", "中国", "市场", "一个", "是否", "如何", "的", "与", "和", "对"}
_ANCHORS = None


def _load_json_terms(path):
    out = []
    try:
        d = json.load(open(path, encoding="utf-8"))
    except Exception:
        return out
    for t in (d.get("topics") or []):
        if not isinstance(t, dict):
            continue
        for k in ("title", "research_question", "var_a", "var_b", "dv", "x", "y", "cat", "cat_primary"):
            v = str(t.get(k) or "")
            for seg in re.findall(r"[\u4e00-\u9fff]{2,10}", v):
                if seg in STOP or len(seg) < 2:
                    continue
                out.append(seg)
    return out


def _load_gap_terms(path):
    out = []
    try:
        with open(path, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                for k in ("变量对", "选题草案", "可用数据", "结论"):
                    v = str(row.get(k) or "")
                    for seg in re.findall(r"[\u4e00-\u9fff]{2,10}", v):
                        if seg in STOP or len(seg) < 2:
                            continue
                        out.append(seg)
    except Exception:
        pass
    return out


def anchors():
    """五分类衍生词 + 候选题全表词条（去重后缓存）。"""
    global _ANCHORS
    if _ANCHORS is None:
        words = []
        for f in ("seed_topics_v4.json", "topic_bank_v4.1.json"):
            words += _load_json_terms(os.path.join(BASE, f))
        words += _load_gap_terms(os.path.join(BASE, "gap.csv"))
        try:
            import nsfc
            for terms in (nsfc.DEFAULT_CATEGORIES or {}).values():
                words += list(terms or [])
        except Exception:
            pass
        seen, out = set(), []
        for w in words:
            if w not in seen:
                seen.add(w)
                out.append(w)
        _ANCHORS = out
    return _ANCHORS


def judge(title, abstract="", journal="", cat=""):
    """返回 keep / 标签 / 命中词 / 原因。只输出判定，不做任何写库。"""
    text = " ".join(str(x or "") for x in (title, abstract, journal, cat))
    tl = text.lower()
    domain_hits = [w for w in DOMAIN_ALL if w.lower() in tl]
    out_hits = [w for w in OUT_OF_SCOPE if w.lower() in tl]
    method_hits = [w for w in METHOD if w.lower() in tl]
    anchor_hits = [w for w in anchors() if w and w in text and w not in domain_hits][:6]

    # 1) 强领域词优先：即使标题里有“助推/行为经济学”，只要研究对象是养老/家庭金融/住房，就保留。
    if domain_hits:
        score = 3 if len(domain_hits) >= 2 else 2
        if len(anchor_hits) >= 2:
            score += 1
        return {"keep": True, "score": score, "label": "核心" if score >= 3 else "相关",
                "domain": domain_hits[:6], "method": method_hits[:4], "anchor": anchor_hits,
                "reason": "命中研究对象：" + "、".join(domain_hits[:3])}

    # 2) 领域外词且没有强领域词：典型红框误收，默认折叠。
    #    不要求一定出现方法词——候选题里的「以小接大 / 反应模式」等没有显式方法词也要拦住。
    if out_hits:
        why = ("领域外（" + "、".join(out_hits[:2]) + "）" +
               ("且仅命中方法词" if method_hits else "") + "，未命中研究对象")
        return {"keep": False, "score": 0, "label": "已折叠", "domain": [], "method": method_hits[:4],
                "anchor": anchor_hits, "out": out_hits[:4], "reason": why}

    # 3) 候选题词条命中但无强领域词：可能是有效边缘题，保守保留并标“相关”。
    if anchor_hits:
        return {"keep": True, "score": 1, "label": "相关", "domain": [], "method": method_hits[:4],
                "anchor": anchor_hits, "reason": "命中候选题词条：" + "、".join(anchor_hits[:3])}

    # 4) 其余（尤其只有方法词）默认折叠，但原始数据仍在库里，可在界面展开查看。
    why = "仅命中方法词，未命中研究对象" if method_hits else "未命中五分类 / 候选题领域词"
    return {"keep": False, "score": 0, "label": "已折叠", "domain": [], "method": method_hits[:4],
            "anchor": [], "out": out_hits[:4], "reason": why}


def descriptor():
    return {"ok": True, "rule": "研究对象词优先；仅方法词且命中领域外词则默认折叠；不物理删除数据",
            "domain": DOMAIN, "method": METHOD, "out_of_scope": OUT_OF_SCOPE,
            "anchor_count": len(anchors()), "at": time.strftime("%Y-%m-%d %H:%M:%S")}
