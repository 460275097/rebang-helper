# -*- coding: utf-8 -*-
"""V8.1.47 科研基金（科研资助全景 / 统一项目卡数据模型）。

设计原则：
1. 国自然(NSFC)与国社科(NSSFC)是两套独立体系，但产品在「科研基金」统一入口下展示，
   用 system 字段区分，不各自建表。
2. applyable 分级（A 自由申报 / B 单位牵头 / C 身份限定 / D 非基金）比"属于哪个体系"更重要，
   避免用户白忙。
3. 数据来源分三层：auto(有公开API) / semi(通知页半自动) / manual(人工维护入口卡)。
4. 五类研究方向对口矩阵（match_dims + MATCH），落到用户固化的五个置顶方向。
5. 术语统一：用「项目编号 / 基金编号」，不出现"资助号"。

只增路由，不改既有模块。静态数据为主，文献⇄基金打通走公开学术元数据(OpenAlex/Crossref)。
"""
import json
import re
import time
import threading
import urllib.parse
import urllib.request

_LOG = print
_LOCK = threading.RLock()
_LAST = {}
_MIN_GAP = 0.8

# 用户固化的五个置顶研究方向（与 topic_bank_v4.1.json 一致）
DIMS = [
    "养老保障体系",
    "养老金融、家庭养老储蓄",
    "家庭金融与养老金融",
    "行为经济学与行为金融学",
    "住房财富、家庭跨期资产配置",
]

# 申报主体分级
APPLYABLE = {
    "A": "个人可自由申报",
    "B": "单位牵头 · 个人不可自由申报",
    "C": "身份/资格限定",
    "D": "非基金 · 合作或校内经费",
}

# 数据来源分层
SOURCE_TIER = {
    "auto": "公开API可取（基金编号/题录）",
    "semi": "官网通知页半自动（抽取后人工核）",
    "manual": "人工维护入口卡（按季校对）",
}

# ---------------------------------------------------------------- 项目卡数据
# 字段：id,name,system,tier,applyable,agency,dept,window,amount,match_dims,official,award_no,note,source_tier
FUNDS = [
    # ===== 国自然（独立体系一）=====
    dict(id="nsfc_general", name="面上项目", system="国自然", tier="国家级", applyable="A",
         agency="国家自然科学基金委员会", dept="管理科学部 / 各学部", window="每年3月集中提交",
         amount="直接经费约60–80万/项（以当年指南为准）",
         match_dims=[DIMS[2], DIMS[3], DIMS[4]], award_no="获批项目有项目编号（如 7 开头）",
         official="https://www.nsfc.gov.cn/", source_tier="semi",
         note="覆盖家庭金融、行为金融、跨期配置；管理科学部 G01 切口最贴。已在本机「国自然基金」子页接大数据门户检索。"),
    dict(id="nsfc_youth", name="青年科学基金项目", system="国自然", tier="国家级", applyable="C",
         agency="国家自然科学基金委员会", dept="管理科学部 / 各学部", window="每年3月集中提交",
         amount="直接经费约20–30万/项", match_dims=[DIMS[2], DIMS[3]], award_no="获批项目有项目编号",
         official="https://www.nsfc.gov.cn/", source_tier="semi",
         note="35周岁以下（截止当年1月1日），身份限定；青年学者起步主渠道。"),
    dict(id="nsfc_regional", name="地区科学基金项目", system="国自然", tier="国家级", applyable="C",
         agency="国家自然科学基金委员会", dept="管理科学部 / 各学部", window="每年3月集中提交",
         amount="直接经费约30–45万/项", match_dims=[DIMS[0], DIMS[2]],
         award_no="获批项目有项目编号", official="https://www.nsfc.gov.cn/", source_tier="semi",
         note="限指定地区（含陕西等）依托单位人员，身份限定。"),
    dict(id="nsfc_joint", name="联合基金（区域/企业联合）", system="国自然", tier="国家级", applyable="B",
         agency="国家自然科学基金委员会", dept="各学部 + 联合出资方", window="按各联合基金公告，多全年滚动",
         amount="视专项而定", match_dims=[DIMS[0], DIMS[1], DIMS[2]], award_no="获批项目有项目编号",
         official="https://www.nsfc.gov.cn/", source_tier="semi",
         note="仍属国自然体系，不另立门户；多由区域或企业出题、单位牵头或限项推荐。"),
    dict(id="nsfc_distinguished", name="国家杰出青年科学基金", system="国自然", tier="国家级", applyable="C",
         agency="国家自然科学基金委员会", dept="各学部", window="每年集中受理（以指南为准）",
         amount="直接经费约400万/项（管理科学口径，待核）", match_dims=[DIMS[2], DIMS[3]],
         award_no="获批项目有项目编号", official="https://www.nsfc.gov.cn/", source_tier="manual",
         note="属国自然体系内人才项目，45周岁以下、门槛高，不单列为独立基金。"),
    dict(id="nsfc_excellent", name="优秀青年科学基金", system="国自然", tier="国家级", applyable="C",
         agency="国家自然科学基金委员会", dept="各学部", window="每年集中受理（以指南为准）",
         amount="直接经费约120–180万/项（待核）", match_dims=[DIMS[2], DIMS[3]],
         award_no="获批项目有项目编号", official="https://www.nsfc.gov.cn/", source_tier="manual",
         note="属国自然体系内人才项目，38周岁以下，不单列为独立基金。"),

    # ===== 国社科（独立体系二）=====
    dict(id="nssfc_general", name="国家社会科学基金 · 年度项目", system="国社科", tier="国家级", applyable="A",
         agency="全国哲学社会科学工作办公室", dept="经济学 / 社会学 / 管理学等学科", window="每年1–3月申报（以公告为准）",
         amount="一般项目约20–35万（待核）", match_dims=[DIMS[0], DIMS[1], DIMS[2]],
         award_no="立项有项目编号", official="https://www.nopss.gov.cn/", source_tier="semi",
         note="养老保障、养老储蓄政策向选题最对口；与国自然互不隶属，可分别申报。"),
    dict(id="nssfc_youth", name="国家社会科学基金 · 青年项目", system="国社科", tier="国家级", applyable="C",
         agency="全国哲学社会科学工作办公室", dept="各学科", window="每年1–3月申报（以公告为准）",
         amount="约15–25万（待核）", match_dims=[DIMS[0], DIMS[1]], award_no="立项有项目编号",
         official="https://www.nopss.gov.cn/", source_tier="semi", note="40周岁以下，身份限定。"),

    # ===== 国家级科技计划（不叫基金，但属科研项目）=====
    dict(id="nrdp", name="国家重点研发计划", system="科技计划", tier="国家级", applyable="B",
         agency="科学技术部", dept="重点专项（健康、科技强体、养老、主动健康等）", window="按专项指南，全年分批",
         amount="专项经费，千万级", match_dims=[DIMS[0], DIMS[1]], award_no="立项有课题编号",
         official="https://www.most.gov.cn/", source_tier="semi",
         note="应用导向、重大技术攻关；一般单位牵头、个人不能自由申报。仅作方向情报参考。"),
    dict(id="megaproj", name="国家科技重大专项 / 科技创新2030", system="科技计划", tier="国家级", applyable="B",
         agency="科学技术部", dept="重大工程", window="按专项公告", amount="重大专项经费",
         match_dims=[], award_no="立项有课题编号", official="https://www.most.gov.cn/", source_tier="manual",
         note="卡脖子、大工程、有组织攻关；个人基本无法自由申报，仅作情报与方向参考。"),
    dict(id="tech_guide", name="技术创新引导专项（基金）", system="科技计划", tier="国家级", applyable="B",
         agency="科学技术部 / 地方科技厅", dept="成果转化、产业化", window="按地方/专项公告",
         amount="视专项而定", match_dims=[], award_no="立项有项目编号", official="https://www.most.gov.cn/",
         source_tier="manual", note="面向成果转化与产业化，多由单位组织申报。"),
    dict(id="base_talent", name="基地和人才专项", system="科技计划", tier="国家级", applyable="B",
         agency="科学技术部", dept="国家实验室、工程中心、高层次人才团队", window="按专项公告",
         amount="平台/团队经费", match_dims=[], award_no="立项有编号", official="https://www.most.gov.cn/",
         source_tier="manual", note="国家实验室、工程中心、人才团队；单位主体，非个人课题。"),

    # ===== 人才类基金 =====
    dict(id="postdoc", name="中国博士后科学基金（面上/特别资助）", system="人才", tier="国家级", applyable="A",
         agency="中国博士后科学基金会", dept="面上资助 / 特别资助", window="每年3月、8月两批（以公告为准）",
         amount="面上约5–8万，特别约15–18万（待核）", match_dims=[DIMS[2], DIMS[3], DIMS[4]],
         award_no="资助有项目编号", official="https://www.chinapostdoc.com/", source_tier="semi",
         note="在站博士后个人可申报，很常用；与国自然青年项目不冲突，可并行筹备。"),
    dict(id="csc", name="国家留学基金（CSC）", system="人才", tier="国家级", applyable="C",
         agency="国家留学基金管理委员会", dept="访问学者 / 联合培养", window="每年3月、9月两批（以公告为准）",
         amount="资助访学期间生活与往返旅费，非课题经费", match_dims=[], award_no="录取有派出编号",
         official="https://www.csc.edu.cn/", source_tier="semi",
         note="出国访学、联合培养，不是课题经费；身份/派出手续限定。"),
    dict(id="moe_talent", name="教育部人才项目", system="人才", tier="省部级", applyable="C",
         agency="教育部", dept="长江学者、青年长江、新世纪优秀人才等", window="按各项目公告",
         amount="人才支持经费", match_dims=[DIMS[2], DIMS[3]], award_no="入选有编号",
         official="http://www.moe.gov.cn/", source_tier="manual", note="身份/资历限定，单位推荐为主。"),
    dict(id="shaanxi_talent", name="陕西省级人才计划", system="人才", tier="省级", applyable="C",
         agency="陕西省相关主管部门", dept="省级人才工程", window="按年度公告", amount="人才支持经费",
         match_dims=[], award_no="入选有编号", official="https://www.shaanxi.gov.cn/", source_tier="manual",
         note="省级人才计划，身份限定，单位推荐；按最新年度公告核对。"),

    # ===== 部委专项 =====
    dict(id="moe_hss", name="教育部人文社会科学研究项目", system="部委", tier="省部级", applyable="A",
         agency="教育部", dept="人文社科各学科", window="每年1–4月（以公告为准）",
         amount="一般/青年项目约8–10万（待核）", match_dims=[DIMS[0], DIMS[1], DIMS[2]],
         award_no="立项有项目编号", official="http://www.moe.gov.cn/", source_tier="semi",
         note="家庭金融、养老储蓄政策向选题对口；个人可申报（经单位科研管理部门提交）。"),
    dict(id="moe_basic", name="高校基本科研业务费", system="部委", tier="校院级", applyable="D",
         agency="教育部 / 各高校", dept="学校自主经费", window="各校自定", amount="校内自主经费",
         match_dims=[DIMS[2], DIMS[3], DIMS[4]], award_no="校内项目编号", official="http://www.moe.gov.cn/",
         source_tier="manual", note="学校自主经费，非对外申报基金；由校内科研处发布，作起步经费看待。"),
    dict(id="nation_eduplan", name="全国教育科学规划课题", system="部委", tier="国家级", applyable="A",
         agency="全国教育科学规划领导小组办公室", dept="教育学各学科", window="每年5–6月（以公告为准）",
         amount="重点/一般/青年项目（待核）", match_dims=[DIMS[0], DIMS[1]], award_no="立项有课题编号",
         official="http://www.cnse.gov.cn/", source_tier="semi",
         note="教育学独立体系，不属国社科；养老教育、金融素养教育切口可对口。"),
    # V8.1.48：用户本次新点的国家级部委专项
    dict(id="nhc_med", name="国家卫健委医药卫生科研专项", system="部委", tier="国家级", applyable="B",
         agency="国家卫生健康委员会", dept="医药卫生科技计划 / 行业科研专项", window="按年度指南（以公告为准）",
         amount="视专项而定（待核）", match_dims=[DIMS[0], DIMS[4]], award_no="立项有课题编号",
         official="http://www.nhc.gov.cn/", source_tier="semi",
         note="医药卫生、主动健康、运动损伤康复相关；多由单位牵头，个人能否主持以当年指南为准。"),
    dict(id="sport_total", name="国家体育总局科技创新项目", system="部委", tier="国家级", applyable="A",
         agency="国家体育总局", dept="体育科技创新 / 运动医学科技创新 / 科技强体专项", window="按年度通知（以公告为准）",
         amount="视专项而定（待核）", match_dims=[DIMS[4], DIMS[0]], award_no="立项有课题编号",
         official="https://www.sport.gov.cn/", source_tier="semi",
         note="跳水动作视频分析、运动损伤康复、队医方向很对口；科技强体专项部分并入国家重点研发计划。"),
    dict(id="natcm", name="国家中医药管理局科研专项", system="部委", tier="国家级", applyable="A",
         agency="国家中医药管理局", dept="中医药科研专项 / 临床研究", window="按年度通知（以公告为准）",
         amount="视专项而定（待核）", match_dims=[DIMS[0]], award_no="立项有课题编号",
         official="http://www.natcm.gov.cn/", source_tier="semi",
         note="中医临床研究对口；省中医药科研项目可同步关注（见省级厅局课题）。"),
    dict(id="policy_ministry", name="民政部/人社部/央行/统计局政策课题", system="部委", tier="省部级", applyable="A",
         agency="民政部 / 人社部 / 中国人民银行 / 国家统计局等", dept="社科与政策类课题", window="按各部门年度通知",
         amount="视课题而定（待核）", match_dims=[DIMS[0], DIMS[1], DIMS[2]], award_no="立项有课题编号",
         official="https://www.mca.gov.cn/", source_tier="semi",
         note="养老金融、家庭金融、养老储蓄政策向重点看：民政部(养老)、央行(金融)、人社部(社保)、统计局(数据)。"),

    # ===== 省级、地方 =====
    dict(id="shaanxi_nsfc", name="陕西省自然科学基础研究计划", system="省级", tier="省级", applyable="A",
         agency="陕西省科学技术厅", dept="自然科学基金", window="每年上半年（以通知为准）",
         amount="面上/青年项目（待核）", match_dims=[DIMS[2], DIMS[3], DIMS[4]], award_no="立项有项目编号",
         official="http://kjt.shaanxi.gov.cn/", source_tier="manual",
         note="陕西省「省基金」，个人经单位可申报；金融/行为/配置方向可对口。"),
    dict(id="shaanxi_ss", name="陕西省社会科学基金", system="省级", tier="省级", applyable="A",
         agency="陕西省社会科学界联合会 / 省委宣传部", dept="社科各学科", window="按年度通知",
         amount="一般项目（待核）", match_dims=[DIMS[0], DIMS[1], DIMS[2]], award_no="立项有项目编号",
         official="https://www.sxskj.cn/", source_tier="manual",
         note="省级社科基金，养老保障/养老储蓄政策向对口；按最新通知核对。"),
    dict(id="shaanxi_rd", name="陕西省科技厅重点研发 / 软科学", system="省级", tier="省级", applyable="B",
         agency="陕西省科学技术厅", dept="重点研发计划、软科学项目", window="按年度通知",
         amount="重点项目经费（待核）", match_dims=[DIMS[0], DIMS[1]], award_no="立项有课题编号",
         official="http://kjt.shaanxi.gov.cn/", source_tier="manual",
         note="多由单位牵头组织；软科学对政策研究友好，个人能否牵头以当年通知为准。"),
    dict(id="xian_plan", name="西安市科技计划", system="市级", tier="市厅级", applyable="B",
         agency="西安市科学技术局", dept="各类科技计划", window="按年度通知", amount="视专项而定",
         match_dims=[], award_no="立项有项目编号", official="http://kjj.xa.gov.cn/", source_tier="manual",
         note="市级科技计划，多由单位组织；按最新年度指南核对。"),
    dict(id="dept_edu", name="教育厅项目", system="省级", tier="市厅级", applyable="A",
         agency="陕西省教育厅", dept="科学研究计划 / 人文社科专项", window="按年度通知",
         amount="一般/专项（待核）", match_dims=[DIMS[0], DIMS[2]], award_no="立项有项目编号",
         official="http://jyt.shaanxi.gov.cn/", source_tier="manual",
         note="厅局级项目，个人经单位可申报；门槛低于省部级，适合起步。"),
    dict(id="dept_health", name="卫健委课题", system="省级", tier="市厅级", applyable="A",
         agency="卫健委（省/市）", dept="卫生健康科研课题", window="按年度通知", amount="视专项而定",
         match_dims=[DIMS[0]], award_no="立项有课题编号", official="https://www.shaanxi.gov.cn/",
         source_tier="manual", note="养老健康、主动健康方向可关注；按各级卫健委通知核对。"),
    dict(id="dept_sport", name="体育局课题", system="省级", tier="市厅级", applyable="A",
         agency="体育局（省/市）", dept="体育科研课题", window="按年度通知", amount="视专项而定",
         match_dims=[DIMS[0], DIMS[4]], award_no="立项有课题编号", official="https://www.sport.gov.cn/",
         source_tier="manual", note="运动科学、健康促进方向可关注；结合你的运动科学期刊源看题。"),
    dict(id="school_level", name="高校校级课题", system="校院", tier="校院级", applyable="A",
         agency="各高校科研处", dept="校级科研基金 / 培育项目", window="各校自定", amount="校内经费",
         match_dims=[DIMS[2], DIMS[3], DIMS[4]], award_no="校内项目编号", official="",
         source_tier="manual", note="校内发布，起步最快；查询本校科研处通知。"),
    dict(id="college_level", name="院级课题", system="校院", tier="校院级", applyable="A",
         agency="各学院", dept="院级培育课题", window="各院自定", amount="院内经费",
         match_dims=[DIMS[2], DIMS[3]], award_no="院内编号", official="",
         source_tier="manual", note="院内发布，门槛最低；查询本院科研秘书。"),

    # ===== 其他 =====
    dict(id="assoc_fund", name="行业学会基金（中华医学会 / 中国体育科学学会等）", system="行业学会", tier="学会级", applyable="A",
         agency="各全国性学会", dept="学会科研基金 / 专项", window="按各学会公告", amount="视学会而定",
         match_dims=[DIMS[0], DIMS[4]], award_no="立项有项目编号", official="https://www.cma.org.cn/",
         source_tier="manual", note="学会课题，医学/运动科学方向对口；入会与申报条件看各学会公告。"),
    dict(id="horizontal", name="企业横向课题（委托研究）", system="横向", tier="非基金", applyable="D",
         agency="企业 / 事业单位", dept="委托研究、咨询服务", window="全年，双方商定", amount="按合同约定",
         match_dims=[DIMS[1], DIMS[2]], award_no="合同编号（非项目编号）", official="",
         source_tier="manual", note="不是基金，是委托研究；家庭金融/养老储蓄可与机构、企业合作立项。"),
]

_BY_ID = {f["id"]: f for f in FUNDS}


def now_s():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _throttle(key):
    with _LOCK:
        last = _LAST.get(key, 0)
        gap = time.time() - last
        if gap < _MIN_GAP:
            time.sleep(_MIN_GAP - gap)
        _LAST[key] = time.time()


def _fetch_json(url, timeout=18):
    """公开学术元数据 GET（OpenAlex / Crossref）。礼貌间隔 + 明确 UA，失败返回 None。"""
    _throttle(urllib.parse.urlparse(url).netloc)
    req = urllib.request.Request(url, headers={
        "User-Agent": "RebangHelper/8.1 (+research; mailto:research@example.com)",
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        _LOG("fund fetch fail: %r" % (e,))
        return None


# ---------------------------------------------------------------- 视图数据
def overview():
    by_system = {}
    by_applyable = {}
    by_source = {}
    for f in FUNDS:
        by_system[f["system"]] = by_system.get(f["system"], 0) + 1
        by_applyable[f["applyable"]] = by_applyable.get(f["applyable"], 0) + 1
        by_source[f["source_tier"]] = by_source.get(f["source_tier"], 0) + 1
    return {
        "ok": True,
        "total": len(FUNDS),
        "dims": DIMS,
        "applyable": APPLYABLE,
        "source_tier": SOURCE_TIER,
        "by_system": by_system,
        "by_applyable": by_applyable,
        "by_source": by_source,
        "systems": sorted(by_system.keys()),
        "note": "统一「科研基金」入口；国自然与国社科是两套独立体系，用 system 区分。按可申报性(A/B/C/D)与对口方向筛选，避免白忙。所有金额/窗口以当年官方指南为准，缺项标待核，不编造。",
        "at": now_s(),
    }


def cards(query=None):
    query = query or {}
    system = (query.get("system") or "").strip()
    applyable = (query.get("applyable") or "").strip().upper()
    dim = (query.get("dim") or "").strip()
    q = (query.get("q") or "").strip().lower()
    out = []
    for f in FUNDS:
        if system and f["system"] != system:
            continue
        if applyable and f["applyable"] != applyable:
            continue
        if dim and dim not in f.get("match_dims", []):
            continue
        if q and q not in (f["name"] + " " + f["agency"] + " " + f["system"] + " " + f["dept"]).lower():
            continue
        out.append(f)
    return {"ok": True, "cards": out, "count": len(out), "at": now_s()}


def matrix():
    """五类研究方向 × 项目卡 对口矩阵。3=强 2=中 1=弱；空白=不对口。"""
    rows = []
    for d in DIMS:
        hit = []
        for f in FUNDS:
            if d in f.get("match_dims", []):
                # 对口强度：国自然/国社科/教育部人文社科对家庭金融养老方向最强
                strong = f["id"] in ("nsfc_general", "nssfc_general", "moe_hss",
                                     "shaanxi_nsfc", "shaanxi_ss", "postdoc")
                hit.append({"id": f["id"], "name": f["name"], "system": f["system"],
                            "applyable": f["applyable"], "strength": 3 if strong else 2,
                            "source_tier": f["source_tier"]})
        hit.sort(key=lambda x: (-x["strength"], x["system"], x["name"]))
        rows.append({"dim": d, "funds": hit,
                     "note": _dim_note(d)})
    return {"ok": True, "dims": DIMS, "rows": rows, "at": now_s()}


def _dim_note(d):
    notes = {
        DIMS[0]: "偏政策与社会保障；国社科、教育部人文社科、部委政策课题更对口，国自然相对弱。",
        DIMS[1]: "养老储蓄/金融素养政策向；国社科 + 教育部人文社科 + 部委政策课题，横向合作可补。",
        DIMS[2]: "主攻方向；国自然管理科学部(G01)第一，国社科、博士后面上、教育部人文社科均可。",
        DIMS[3]: "行为实验方法在国自然更受欢迎；国社科、博士后面上、校级起步均可布局。",
        DIMS[4]: "住房财富与跨期配置；国自然管理科学部、国社科，省软科学可作政策延伸。",
    }
    return notes.get(d, "")


# V8.1.48：用户点名的 3 个具体应用方向 → 对口基金/体系。独立于五类宏观方向，落到可申请项目。
TOPIC_MATCH = [
    {"topic": "跳水动作视频分析、运动损伤康复", "tag": "运动医学/队医",
     "main": ["国家体育总局科技创新项目", "国自然医学部", "省科技计划"],
     "also": ["国家卫健委医药卫生科研专项", "国家体育总局运动医学科技创新", "文化部/体育总局科技强体专项（多并入重点研发）"],
     "fund_ids": ["sport_total", "nhc_med", "shaanxi_nsfc", "shaanxi_rd"],
     "note": "你的运动科学期刊源（AJSM/BJSM/运动医学等）可直接支撑选题与文献佐证；运动损伤康复与队医方向尤以体育总局+国自然医学部最贴。"},
    {"topic": "中医临床研究", "tag": "中医药",
     "main": ["国家中医药管理局科研专项", "省中医药科研项目"],
     "also": ["国自然医学部（中医中药口）", "国家卫健委医药卫生专项"],
     "fund_ids": ["natcm", "nhc_med", "nsfc_general"],
     "note": "国家级走中医药管理局专项，省级走省中医药科研项目；具体窗口与限项以当年指南为准。"},
    {"topic": "家庭金融/养老储蓄", "tag": "金融/养老",
     "main": ["国自然管理科学部", "国社科（经济/社会学）"],
     "also": ["部委政策课题（央行/民政部/人社部）", "教育部人文社科", "陕西省社科基金"],
     "fund_ids": ["nsfc_general", "nssfc_general", "policy_ministry", "moe_hss", "shaanxi_ss"],
     "note": "管理科学部(G01)最贴行为金融/跨期配置；政策向可看央行(金融素养)、民政部(养老)、人社部(社保)的政策课题。"},
]


def topic_guide(query=None):
    """具体应用方向 → 对口基金（用户点名的 3 个方向）。"""
    rows = TOPIC_MATCH
    kw = (query or {}).get("q", "").strip() if query else ""
    if kw:
        rows = [r for r in rows if kw in (r["topic"] + r["tag"])]
    # 补齐每个方向里项目卡是否内置
    have = {f["id"]: f["name"] for f in FUNDS}
    out = []
    for r in rows:
        x = dict(r)
        x["builtin"] = [{"id": i, "name": have[i]} for i in r.get("fund_ids", []) if i in have]
        out.append(x)
    return {"ok": True, "topics": out, "at": now_s()}


def calendar():
    """申报窗口日历：按月份归集对口的 A/C 档项目（个人/身份可申报的）。"""
    month_of = {}
    for f in FUNDS:
        if f["applyable"] not in ("A", "C"):
            continue
        w = f.get("window", "")
        months = []
        for m in re.findall(r"(\d{1,2})月", w):
            n = int(m)
            if 1 <= n <= 12:
                months.append(n)
        for n in sorted(set(months)):
            month_of.setdefault(n, []).append({
                "id": f["id"], "name": f["name"], "system": f["system"],
                "applyable": f["applyable"], "window": w, "official": f.get("official", ""),
            })
    months = [{"month": n, "items": month_of[n]} for n in sorted(month_of)]
    return {"ok": True, "months": months,
            "note": "仅汇总个人可申报(A)与身份限定(C)项目的常规窗口月份；具体日期以当年官方通知为准，建议提前1–2个月准备。",
            "at": now_s()}


def detail(query=None):
    query = query or {}
    fid = (query.get("id") or "").strip()
    f = _BY_ID.get(fid)
    if not f:
        return {"ok": False, "error": "未找到该项目卡"}
    out = dict(f)
    out["ok"] = True
    out["applyable_label"] = APPLYABLE.get(f["applyable"], "")
    out["source_label"] = SOURCE_TIER.get(f["source_tier"], "")
    return out


# ---------------------------------------------------------------- 文献⇄基金打通
def _norm_doi(s):
    s = (s or "").strip().lower()
    for p in ("https://doi.org/", "http://doi.org/", "doi:"):
        if s.startswith(p):
            s = s[len(p):]
    return s.strip()


def lit_by_project(query=None):
    """从项目/主题找成果文献：OpenAlex works + 抽取 grants（项目编号/基金方）。"""
    query = query or {}
    term = (query.get("q") or "").strip()
    if not term:
        term = "家庭金融 养老"
    filt = (query.get("filter") or "").strip()
    params = {
        "search": term,
        "per-page": "12",
        # V8.2.1：OpenAlex 现版本 select 不接受 grants（返回 400），去掉 grant 字段保证检索有结果；
        # 基金信息在该接口不可用，前端标「接口未提供」，不编造。
        "select": "id,doi,title,publication_year,cited_by_count,authorships,primary_location",
    }
    if filt.startswith("doi:"):
        params = {"filter": "doi:" + _norm_doi(filt[4:]),
                  "select": params["select"]}
    url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
    data = _fetch_json(url)
    if not data or not isinstance(data.get("results"), list):
        return {"ok": False, "error": "OpenAlex 暂不可用", "items": []}
    items = []
    for w in data["results"]:
        grants = []
        for g in (w.get("grants") or [])[:6]:
            if isinstance(g, dict):
                grants.append({
                    "funder": (g.get("funder") or "").split("/")[-1] if isinstance(g.get("funder"), str) else "",
                    "award": g.get("funder_award_id") or g.get("award_id") or "",
                })
        items.append({
            "title": w.get("title") or w.get("display_name") or "",
            "doi": w.get("doi") or "",
            "year": w.get("publication_year"),
            "cited": w.get("cited_by_count"),
            "venue": ((w.get("primary_location") or {}).get("source") or {}).get("display_name", "") if isinstance(w.get("primary_location"), dict) else "",
            "grants": grants,
        })
    return {"ok": True, "source": "OpenAlex", "query": term, "items": items,
            "note": "题名/DOI/年份/被引来自 OpenAlex 公开元数据；grants(基金方与项目编号)缺项标空，不编造。",
            "at": now_s()}


def lit_by_award(query=None):
    """从项目编号/基金方反查成果文献：Crossref funder + OpenAlex grants 搜索。"""
    query = query or {}
    award = (query.get("award") or "").strip()
    funder = (query.get("funder") or "").strip()
    if not award and not funder:
        return {"ok": False, "error": "请提供项目编号或基金方", "items": []}
    term = award or funder
    url = "https://api.openalex.org/works?" + urllib.parse.urlencode({
        "search": term, "per-page": "12",
        # V8.2.1：grants 字段在 OpenAlex 现版本 select 中返回 400，去掉保证检索可用
        "select": "id,doi,title,publication_year,cited_by_count,primary_location",
    })
    data = _fetch_json(url)
    if not data or not isinstance(data.get("results"), list):
        return {"ok": False, "error": "OpenAlex 暂不可用", "items": []}
    items = []
    for w in data["results"]:
        matched = []
        for g in (w.get("grants") or []):
            if isinstance(g, dict):
                ga = g.get("funder_award_id") or g.get("award_id") or ""
                fn = g.get("funder") or ""
                if (award and award.lower() in str(ga).lower()) or (funder and funder.lower() in str(fn).lower()):
                    matched.append({"funder": fn.split("/")[-1] if isinstance(fn, str) else "", "award": ga})
        # V8.2.1：grants 已不在 select（接口 400），search 命中即返回题录，
        # 基金编号字段本次接口未提供则标空，不把结果全过滤掉导致「搜索什么都没有」。
        items.append({
            "title": w.get("title") or "",
            "doi": w.get("doi") or "",
            "year": w.get("publication_year"),
            "grants": matched[:6],
        })
    return {"ok": True, "source": "OpenAlex", "award": award, "funder": funder, "items": items,
            "note": "以公开元数据按项目编号/基金方检索题录；基金字段本次接口未提供时标空，不编造。",
            "at": now_s()}


def acceptance():
    """无网络自检：数据模型/分档/矩阵/日历/术语合规。"""
    checks = []
    checks.append(("数据模型字段齐全", all(
        all(k in f for k in ("id", "name", "system", "tier", "applyable", "agency", "window", "amount", "match_dims", "official", "award_no", "source_tier"))
        for f in FUNDS)))
    ids = [f["id"] for f in FUNDS]
    checks.append(("项目卡ID唯一", len(ids) == len(set(ids))))
    checks.append(("国自然与国社科独立标注",
                   any(f["system"] == "国自然" for f in FUNDS) and any(f["system"] == "国社科" for f in FUNDS)))
    checks.append(("四档可申报性齐全", set(APPLYABLE) == {f["applyable"] for f in FUNDS}))
    checks.append(("三层数据来源定义齐全",
                   set(SOURCE_TIER) == {"auto", "semi", "manual"} and
                   all(f["source_tier"] in SOURCE_TIER for f in FUNDS)))
    checks.append(("五类方向对口矩阵覆盖", all(any(d in f["match_dims"] for f in FUNDS) for d in DIMS)))
    checks.append(("三个应用方向对口齐全", len(TOPIC_MATCH) == 3 and all(r.get("main") for r in TOPIC_MATCH)))
    checks.append(("新点部委专项已收录", all(any(f["id"] == i for f in FUNDS)
                                       for i in ("nhc_med", "sport_total", "natcm", "policy_ministry"))))
    checks.append(("申报日历有月份", len(calendar()["months"]) > 0))
    checks.append(("术语合规(无资助号)", "资助号" not in json.dumps(FUNDS, ensure_ascii=False)))
    checks.append(("全部项目卡有官方或说明", all(f.get("official") or f.get("note") for f in FUNDS)))
    return {"ok": all(pass_ for _, pass_ in checks),
            "checks": [{"name": n, "pass": bool(p)} for n, p in checks],
            "total": len(FUNDS), "at": now_s()}


def dispatch(path, query=None, body=None):
    query = query or {}
    if path == "/api/fund/health":
        return {"ok": True, "db": False, "total": len(FUNDS), "at": now_s()}
    if path == "/api/fund/overview":
        return overview()
    if path == "/api/fund/cards":
        return cards(query)
    if path == "/api/fund/matrix":
        return matrix()
    if path == "/api/fund/topic-guide":
        return topic_guide(query)
    if path == "/api/fund/calendar":
        return calendar()
    if path == "/api/fund/detail":
        return detail(query)
    if path == "/api/fund/lit-by-project" or path == "/api/fund/find-by-project":
        # V8.2.1：旧版 EXE/缓存 UI 调用 find-by-project，别名兼容，避免 "unknown path"
        return lit_by_project(query)
    if path == "/api/fund/lit-by-award":
        return lit_by_award(query)
    if path == "/api/fund/acceptance":
        return acceptance()
    return {"ok": False, "error": "unknown path: " + path}
