# -*- coding: utf-8 -*-
"""V8.3.5：期刊 JCR / 中科院分区参考、适配方向说明与经济期刊新增源。

口径说明：
  * JCR 分区（Q1–Q4）按 Clarivate JCR 最佳小类分区；中科院分区（1–4区）按 2025 升级版大类参考。
  * 同一本刊在不同学科小类、不同年份榜单可能浮动；本表仅作「参考」，
    投稿/考核请以 Clarivate JCR 与所在单位的中科院分区表为准。
  * 中文 CSSCI / 聚合检索 / 通知类源没有 JCR/中科院分区，不添加前缀并排在最后。
"""
import re

# id -> (jcr 1-4, cas 1-4, 适配方向, 简要说明)
RANK_BY_ID = {
    # ===== 经济期刊 · 已有源 =====
    "aer": (1, 1, "养老保障、家庭决策、住房财富", "经济学顶刊，生命周期、退休行为、公共养老政策经典来源，JCR Q1"),
    "qje": (1, 1, "生命周期、住房财富、跨期选择、养老", "经济学顶刊，家庭消费 / 住房财富经典来源，JCR Q1"),
    "jpe": (1, 1, "家庭决策、养老保障、住房财富", "经济学顶刊，宏观与公共政策权威来源，JCR Q1"),
    "econometrica": (1, 1, "计量方法、生命周期与家庭决策", "计量经济学顶刊，因果识别与结构模型标杆，JCR Q1"),
    "restud": (1, 1, "家庭金融、生命周期、宏观政策", "经济学顶刊，理论与实证研究权威来源，JCR Q1"),
    "jfe": (1, 1, "家庭金融、行为金融、资产选择", "金融三大顶刊，经常刊发家庭 / 养老相关实证，JCR Q1"),
    "rfs": (1, 1, "家庭金融、行为金融、退休储蓄", "金融三大顶刊，家庭金融高频目标刊，JCR Q1"),
    "jpube": (1, 1, "公共养老、家庭决策、税收与转移支付", "公共经济学权威刊，养老保障与家庭政策核心来源，JCR Q1"),
    "jde": (1, 1, "家庭储蓄、养老与代际转移、发展政策", "发展经济学顶刊，家庭与不平等研究重要来源，JCR Q1"),
    "jie": (1, 1, "家庭资产、开放经济与宏观资产负债表", "国际经济学顶刊，跨境资产与汇率研究权威，JCR Q1"),
    "jr_jmcb": (2, 4, "家庭信贷、储蓄、货币与财富分配", "经济学 Q2 / 金融 Q3；中科院经济学 4 区（2026 新锐 3 区）"),
    "jr_riw": (2, 3, "收入与财富分配、养老金测算", "收入与财富测量权威刊，JCR Economics Q2"),
    "jr_jei": (2, 2, "不平等、财富分配与代际流动", "经济不平等专刊，JCR Q2 / 中科院经济学 2 区"),
    "jr_jep": (2, 2, "行为经济、经济心理、家庭决策", "经济心理学权威刊，JCR Q2 / 中科院经济学 2 区"),
    "jr_jbf": (2, 3, "投资者行为、金融素养、家庭投资偏差", "最佳 Q2；金融小类常为 Q3，中科院经济学 3 区"),
    "jr_jbee": (1, 2, "行为经济、行为金融、储蓄偏差", "JCR Q1 / SJR Q1，中科院经济学 2 区"),
    "jr_jebo": (2, 2, "行为经济学、行为决策、实验研究", "JCR Q2，中科院经济学 2 区"),
    "jr_jpef": (3, 3, "养老金、养老储蓄、退休金融，最对口的细分刊之一", "JCR Q3 / SJR Q2，中科院经济学 3 区；Cambridge FirstView 在线优先"),
    "jr_jhe": (1, 3, "住房财富、房贷、家庭跨期配置", "住房经济专刊，JCR Q1–Q2（城市研究 Q1 / 经济 Q2），中科院 3 区"),
    "jr_ree": (2, 2, "住房财富、房贷、房地产资产配置", "JCR Q2 / SJR Q1，中科院经济学 2 区"),
    "jr_rsue": (2, 2, "住房与城市经济、家庭空间配置", "JCR Q2（城市研究 Q2），中科院经济学 2 区 Top"),
    "jr_rof": (1, 2, "家庭金融、资产定价与金融中介", "JCR Q1，中科院经济学 2 区（2026 新锐 1 区）"),
    "jr_jpope": (1, 3, "老龄化、家庭储蓄、养老金、住房", "人口学 Q1 / 经济学 Q2，中科院经济学 3 区"),
    "jr_demo": (1, 1, "人口老龄化、家庭结构与养老", "人口学顶刊，JCR Q1 / 中科院 1 区"),
    "jr_jheal": (1, 2, "健康经济、养老照护与劳动供给", "JCR Q1，中科院经济学 2 区"),

    # ===== 经济期刊 · 本版新增源 =====
    "jf": (1, 1, "家庭金融、资产配置、养老储蓄", "金融三大顶刊，家庭金融领域公认顶级，JCR Finance Q1"),
    "jfqa": (1, 1, "家庭资产组合、储蓄、金融决策", "金融定量研究权威刊，JCR Q1 / 中科院 1 区参考"),
    "jr_jbf_new": (1, 2, "家庭金融、银行信贷、养老金融", "JCR Q1 / 中科院 2 区"),
    "jr_jfei": (1, 2, "家庭财务、养老储蓄、家庭资产配置", "Family Studies Q1；经济学 Q2"),
    "jr_jri": (2, 2, "养老保险、年金、风险偏好、保障决策", "经济学 Q2；金融 Q3；SJR Q1，中科院 2 区"),
    "jr_jrefe": (2, 3, "住房金融、抵押贷款、REITs、房产财富", "JCR Q2，部分小类 Q3"),
    "jr_ime": (2, 2, "年金、长寿风险、养老金精算、保险定价", "JCR Q2，部分小类 Q3，中科院 2 区"),
    "jr_hstud": (2, 3, "住房制度、老年居住、住房财富与社会政策", "JCR 最佳 Q2；SJR Q1，中科院 3 区"),
    "jr_asoc": (2, 3, "养老保障、长期照护、老年家庭支持", "老年学 Q2；SJR Q1，中科院 3 区"),
    "jr_applecon": (2, 3, "养老金融、家庭杠杆、消费储蓄实证", "JCR Q2，中科院经济学 3 区"),
    "jr_jasp": (3, 3, "养老保障、长期照护、养老金与老年政策", "老年学 Q2–Q3，中科院 3 区"),
    "jr_geneva": (2, 3, "保险、养老金、长寿风险、金融包容", "JCR Q2–Q3，年度间有波动，中科院 3 区"),
    "jr_aja": (3, 4, "老年政策、照护、退休与健康养老；金融属性较弱", "老年学 Q3、老年医学 Q4"),
    "jr_jepersp": (1, 1, "综述类，养老、家庭金融、行为经济", "邀请综述，领域权威，Economics Q1"),

    # ===== 医学顶刊 / 生物 / 学术刊 =====
    "nejm": (1, 1, "医学与公共卫生、衰老健康", "医学顶刊，JCR Q1 / 中科院医学 1 区 Top"),
    "lancet": (1, 1, "公共卫生、老年健康政策", "医学顶刊，JCR Q1 / 中科院医学 1 区 Top"),
    "jama": (1, 1, "临床与公共卫生、老年健康", "医学顶刊，JCR Q1 / 中科院医学 1 区 Top"),
    "natmed": (1, 1, "转化医学、健康老龄化", "Nature 系医学顶刊，JCR Q1 / 中科院 1 区"),
    "cellmed": (1, 1, "转化医学、细胞与临床", "Cell 系医学刊，JCR Q1 / 中科院 1 区"),
    "annintmed": (1, 1, "内科与循证医学、老年照护", "JCR Q1 / 中科院医学 1 区 Top"),
    "circulation": (1, 1, "心血管、老龄健康", "JCR Q1 / 中科院医学 1 区 Top"),
    "gastro": (1, 1, "消化与代谢健康", "JCR Q1 / 中科院医学 1 区"),
    "blood": (1, 1, "血液与老年疾病", "JCR Q1 / 中科院医学 1 区"),
    "acad_lancet": (1, 1, "公共卫生、老年健康政策", "医学顶刊，JCR Q1 / 中科院医学 1 区 Top"),
    "acad_jama": (1, 1, "临床与公共卫生、老年健康", "医学顶刊，JCR Q1 / 中科院医学 1 区 Top"),
    "bio_nature": (1, 1, "跨学科基础研究", "综合顶刊，JCR Q1 / 中科院 1 区 Top"),
    "acad_nature": (1, 1, "跨学科基础研究", "综合顶刊，JCR Q1 / 中科院 1 区 Top"),
    "bio_science": (1, 1, "跨学科基础研究", "综合顶刊，JCR Q1 / 中科院 1 区 Top"),
    "acad_science": (1, 1, "跨学科基础研究", "综合顶刊，JCR Q1 / 中科院 1 区 Top"),
    "bio_cell": (1, 1, "生命科学基础研究", "综合顶刊，JCR Q1 / 中科院 1 区 Top"),
    "acad_cell": (1, 1, "生命科学基础研究", "综合顶刊，JCR Q1 / 中科院 1 区 Top"),
    "acad_pnas": (1, 1, "跨学科基础研究", "JCR Q1 / 中科院综合性 1 区 Top"),

    # ===== 材料 / 环境 / 公共卫生 / 神经 / 化学 / 农林 / 计算机 / 法学 / 药学 =====
    "mat_natmat": (1, 1, "材料科学前沿", "JCR Q1 / 中科院材料 1 区 Top"),
    "acad_advmat": (1, 1, "材料科学前沿", "JCR Q1 / 中科院材料 1 区 Top"),
    "mat_advmat": (1, 1, "材料科学前沿", "JCR Q1 / 中科院材料 1 区 Top"),
    "acad_acs_nano": (1, 1, "纳米材料与器件", "JCR Q1 / 中科院材料 1 区 Top"),
    "mat_acs_nano": (1, 1, "纳米材料与器件", "JCR Q1 / 中科院材料 1 区 Top"),
    "mat_today": (1, 1, "材料综述前沿", "JCR Q1 / 中科院材料 1 区 Top"),
    "mat_natnano": (1, 1, "纳米科学与技术", "JCR Q1 / 中科院材料 1 区 Top"),
    "mat_aem": (1, 1, "能源材料与储能", "JCR Q1 / 中科院材料 1 区 Top"),
    "mat_frontiers": (2, 3, "材料综合研究", "JCR Q2 / 中科院材料 3 区"),
    "mat_jmst": (1, 1, "金属与材料工程", "JCR Q1 / 中科院材料 1 区"),
    "env_natsustain": (1, 1, "可持续发展与环境政策", "JCR Q1 / 中科院环境 1 区 Top"),
    "env_est": (1, 2, "环境科学与技术", "JCR Q1 / 中科院环境 2 区 Top"),
    "env_pollution": (1, 2, "环境污染与治理", "JCR Q1 / 中科院环境 2 区"),
    "env_natwater": (1, 1, "水科学与水政策", "JCR Q1 / 中科院环境 1 区"),
    "env_nclimate": (1, 1, "气候变化与政策", "JCR Q1 / 中科院环境 1 区 Top"),
    "env_waterres": (1, 1, "水环境与工程", "JCR Q1 / 中科院环境 1 区 Top"),
    "env_ehp": (1, 2, "环境健康与公共政策", "JCR Q1 / 中科院环境健康 2 区"),
    "env_gcb": (1, 1, "全球变化与生态", "JCR Q1 / 中科院生物 1 区 Top"),
    "pub_lancet_ph": (1, 1, "公共卫生政策与 population health", "JCR Q1 / 中科院公共卫生 1 区"),
    "pub_ajph": (1, 2, "公共卫生政策与流行病学", "JCR Q1 / 中科院公共卫生 2 区"),
    "pub_bmc_ph": (1, 3, "公共卫生与健康教育", "JCR Q1 / 中科院公共卫生 3 区"),
    "pub_epi": (1, 2, "流行病学与因果推断", "JCR Q1 / 中科院公共卫生 2 区"),
    "pub_frontiers": (2, 3, "公共卫生服务与政策", "JCR Q2 / 中科院公共卫生 3 区"),
    "pub_jeph": (2, 3, "全球流行病与健康政策", "JCR Q2 / 中科院公共卫生 3 区"),
    "pub_prevmed": (1, 2, "预防医学与行为干预", "JCR Q1 / 中科院公共卫生 2 区"),
    "pub_phr": (2, 3, "公共卫生管理与政策", "JCR Q2 / 中科院公共卫生 3 区"),
    "neuro_natneuro": (1, 1, "神经科学前沿", "JCR Q1 / 中科院神经 1 区 Top"),
    "neuro_neuron": (1, 1, "神经科学机制研究", "JCR Q1 / 中科院神经 1 区 Top"),
    "neuro_jn": (1, 2, "神经科学与行为", "JCR Q1 / 中科院神经 2 区"),
    "neuro_frontiers": (2, 3, "神经科学综合", "JCR Q2 / 中科院神经 3 区"),
    "neuro_nrn": (1, 1, "神经科学综述", "JCR Q1 / 中科院神经 1 区 Top"),
    "neuro_cercor": (1, 2, "认知神经与皮层", "JCR Q1 / 中科院神经 2 区"),
    "neuro_molbrain": (2, 3, "分子脑科学", "JCR Q2 / 中科院神经 3 区"),
    "neuro_brain": (1, 1, "临床与认知神经", "JCR Q1 / 中科院神经 1 区 Top"),
    "chem_natchem": (1, 1, "化学前沿", "JCR Q1 / 中科院化学 1 区 Top"),
    "chem_jacs": (1, 1, "化学综合", "JCR Q1 / 中科院化学 1 区 Top"),
    "chem_anal": (1, 2, "分析化学", "JCR Q1 / 中科院化学 2 区"),
    "chem_angew": (1, 1, "化学综合", "JCR Q1 / 中科院化学 1 区 Top"),
    "chem_iecr": (1, 2, "工业与工程化学", "JCR Q1 / 中科院化工 2 区"),
    "agri_natfood": (1, 1, "食品与农业可持续", "JCR Q1 / 中科院农林 1 区 Top"),
    "agri_jafc": (1, 1, "农业与食品化学", "JCR Q1 / 中科院农林 1 区 Top"),
    "agri_foodchem": (1, 1, "食品化学", "JCR Q1 / 中科院食品 1 区 Top"),
    "agri_jas": (1, 2, "农业经济与食物政策", "JCR Q1 / 中科院农林 2 区"),
    "agri_foodfunction": (1, 2, "食品功能与健康", "JCR Q1 / 中科院食品 2 区"),
    "cs_acmcs": (1, 1, "计算机综述", "JCR Q1 / 中科院计算机 1 区 Top"),
    "cs_ieee_it": (1, 1, "信息论与编码", "JCR Q1 / 中科院计算机 1 区"),
    "cs_jacm": (1, 1, "计算机理论", "JCR Q1 / 中科院计算机 1 区 Top"),
    "cs_siam": (1, 2, "计算复杂性理论", "JCR Q1 / 中科院数学 2 区"),
    "law_hlr": (1, 1, "法学综述与制度研究", "JCR Q1 / 中科院法学 1 区"),
    "law_ajil": (1, 1, "国际法与国际治理", "JCR Q1 / 中科院法学 1 区"),
    "law_ejil": (1, 2, "国际法与欧洲治理", "JCR Q1 / 中科院法学 2 区"),
    "pharm_natmed": (1, 1, "转化医学与药物", "JCR Q1 / 中科院医学 1 区"),
    "pharm_pharmrev": (1, 1, "药理学综述", "JCR Q1 / 中科院药学 1 区 Top"),
    "pharm_jmc": (1, 1, "药物化学", "JCR Q1 / 中科院药学 1 区 Top"),
    "pharm_jco": (1, 1, "临床肿瘤与药物", "JCR Q1 / 中科院医学 1 区 Top"),
    "pharm_nrco": (1, 1, "临床肿瘤综述", "JCR Q1 / 中科院医学 1 区 Top"),
    "psy_review": (1, 1, "心理学理论与行为决策", "JCR Q1 / 中科院心理学 1 区 Top"),
    "psy_annual": (1, 1, "心理学综述", "JCR Q1 / 中科院心理学 1 区 Top"),
    "psy_jpsp": (1, 1, "人格与社会心理、行为决策", "JCR Q1 / 中科院心理学 1 区 Top"),
    "psy_bbs": (1, 1, "行为与脑科学综述", "JCR Q1 / 中科院心理学 1 区"),
    "psy_frontiers": (1, 3, "心理学综合", "JCR Q1 / 中科院心理学 3 区"),
    "acad_qje": (1, 1, "生命周期、住房财富、跨期选择、养老", "经济学顶刊，家庭消费 / 住房财富经典来源，JCR Q1"),
    "acad_psychrev": (1, 1, "心理学理论与行为决策", "JCR Q1 / 中科院心理学 1 区 Top"),
    "urban_us": (1, 1, "住房制度、城市与区域研究", "Urban Studies Q1，中科院社科 1 区 Top"),
    "urban_lup": (1, 1, "景观与城市规划", "JCR Q1 / 中科院城市研究 1 区"),
    "urban_cities": (1, 2, "城市经济与空间治理", "JCR Q1 / 中科院城市研究 2 区"),
    "urban_jupd": (1, 2, "城市规划与发展", "JCR Q1 / 中科院城市研究 2 区"),
    "urban_ijurr": (2, 2, "国际城市与区域研究", "JCR Q2 / 中科院城市研究 2 区"),
    "phys_natphys": (1, 1, "物理学前沿", "JCR Q1 / 中科院物理 1 区 Top"),
    "phys_prl": (1, 1, "物理与天文综合", "JCR Q1 / 中科院物理 1 区 Top"),
    "phys_nastron": (1, 1, "天体物理与宇宙学", "JCR Q1 / 中科院天文 1 区"),
    "phys_prx": (1, 1, "物理前沿", "JCR Q1 / 中科院物理 1 区"),
    "phys_aa": (1, 2, "天体物理与空间科学", "JCR Q1 / 中科院天文 2 区"),
    "phys_mnras": (2, 3, "天文与天体物理", "JCR Q2 / 中科院天文 3 区"),
    "ajsm": (1, 1, "运动医学与损伤", "JCR Q1 / 中科院运动医学 1 区 Top"),
    "msse": (1, 2, "运动科学与体能", "JCR Q1 / 中科院运动医学 2 区"),
    "sportsmed": (1, 1, "运动医学综述", "JCR Q1 / 中科院运动医学 1 区 Top"),
    "bjsm_rss": (1, 1, "运动医学与公共健康", "JCR Q1 / 中科院运动医学 1 区 Top"),
    "bjsm": (1, 1, "运动医学与公共健康", "JCR Q1 / 中科院运动医学 1 区 Top"),
    "spmed": (1, 1, "运动医学综述", "JCR Q1 / 中科院运动医学 1 区 Top"),
    "jshs": (1, 1, "运动与健康科学", "JCR Q1 / 中科院运动医学 1 区"),
    "jospt": (1, 2, "骨科与运动物理治疗", "JCR Q1 / 中科院康复 2 区"),
    "kssta": (1, 2, "运动创伤与膝关节", "JCR Q1 / 中科院运动医学 2 区"),
    "cjsm": (2, 3, "临床运动医学", "JCR Q2 / 中科院运动医学 3 区"),
    "jat": (2, 3, "运动训练与防护", "JCR Q2 / 中科院运动医学 3 区"),
    "ptj": (1, 1, "物理治疗与康复", "JCR Q1 / 中科院康复 1 区"),
    "apmr": (1, 2, "物理医学与康复", "JCR Q1 / 中科院康复 2 区"),
    "scandj": (1, 2, "运动医学与科学", "JCR Q1 / 中科院运动医学 2 区"),
}

# 名称/ISSN 兜底匹配（新源或用户自定义源，只要刊名/ISSN 命中即可补齐分区）
NAME_RULES = [
    ("0022-1082", "jf"), ("0022-1090", "jfqa"), ("0378-4266", "jr_jbf_new"),
    ("1058-0476", "jr_jfei"), ("0022-4367", "jr_jri"), ("0895-5638", "jr_jrefe"),
    ("0167-6687", "jr_ime"), ("0267-3037", "jr_hstud"), ("0144-686X", "jr_asoc"),
    ("2212-0130", "jr_jeoa"), ("0003-6846", "jr_applecon"), ("0895-9420", "jr_jasp"),
    ("1018-5895", "jr_geneva"), ("1877-6574", "jr_popa"), ("1440-6381", "jr_aja"),
    ("0895-3309", "jr_jepersp"), ("1474-7472", "jr_jpef"),
    ("the journal of finance", "jf"),
    ("journal of financial and quantitative analysis", "jfqa"),
    ("journal of banking & finance", "jr_jbf_new"),
    ("journal of family and economic issues", "jr_jfei"),
    ("journal of risk and insurance", "jr_jri"),
    ("journal of real estate finance and economics", "jr_jrefe"),
    ("insurance: mathematics and economics", "jr_ime"),
    ("housing studies", "jr_hstud"),
    ("ageing & society", "jr_asoc"),
    ("journal of the economics of ageing", "jr_jeoa"),
    ("applied economics", "jr_applecon"),
    ("journal of aging & social policy", "jr_jasp"),
    ("geneva papers on risk and insurance", "jr_geneva"),
    ("journal of population ageing", "jr_popa"),
    ("australasian journal on ageing", "jr_aja"),
    ("journal of economic perspectives", "jr_jepersp"),
]

# 本版新增到「经济期刊」分类的源（来自用户提供的 JCR / 中科院分区清单）
# id, 名称（不含前缀）, ISSN, JCR/中科院表里的 Latest Articles 入口
NEW_ECON_JOURNALS = [
    ("jf", "The Journal of Finance", "0022-1082", "https://onlinelibrary.wiley.com/toc/15406261/0/0"),
    ("jfqa", "Journal of Financial and Quantitative Analysis", "0022-1090",
     "https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/latest-issue"),
    ("jr_jbf_new", "Journal of Banking & Finance", "0378-4266",
     "https://www.sciencedirect.com/journal/journal-of-banking-and-finance/articles-in-press"),
    ("jr_jfei", "Journal of Family and Economic Issues", "1058-0476",
     "https://link.springer.com/journal/10834/articles"),
    ("jr_jri", "Journal of Risk and Insurance", "0022-4367",
     "https://onlinelibrary.wiley.com/journal/15396975"),
    ("jr_jrefe", "The Journal of Real Estate Finance and Economics", "0895-5638",
     "https://link.springer.com/journal/11146/online-first"),
    ("jr_ime", "Insurance: Mathematics and Economics", "0167-6687",
     "https://www.sciencedirect.com/journal/insurance-mathematics-and-economics/articles-in-press"),
    ("jr_hstud", "Housing Studies", "0267-3037",
     "https://www.tandfonline.com/action/showAxaArticles?journalCode=chos20"),
    ("jr_asoc", "Ageing & Society", "0144-686X",
     "https://www.cambridge.org/core/journals/ageing-and-society/latest-issue"),
    ("jr_applecon", "Applied Economics", "0003-6846",
     "https://www.tandfonline.com/action/showAxaArticles?journalCode=raec20"),
    ("jr_jasp", "Journal of Aging & Social Policy", "0895-9420",
     "https://www.tandfonline.com/toc/wasp20/0/0"),
    ("jr_geneva", "The Geneva Papers on Risk and Insurance — Issues and Practice", "1018-5895",
     "https://link.springer.com/journal/41288/online-first"),
    ("jr_aja", "Australasian Journal on Ageing", "1440-6381",
     "https://onlinelibrary.wiley.com/journal/17416612"),
    ("jr_jepersp", "Journal of Economic Perspectives", "0895-3309",
     "https://www.aeaweb.org/journals/jep"),
]

# JPEF 按用户指定改为 Cambridge Latest articles（按最新发布日期排序）
JPEF_LISTING = (
    "https://www.cambridge.org/core/journals/journal-of-pension-economics-and-finance/listing"
    "?q=&searchWithinIds=560E8ABB5E1E3B43322192E13AAC6C43"
    "&aggs%5BproductTypes%5D%5Bfilters%5D=JOURNAL_ARTICLE&sortBy=publication_date"
)

# 内置烘焙清单里被截断到 24 字的英文刊名，顺便恢复为完整刊名
FULL_NAMES = {
    "jr_jmcb": "Journal of Money, Credit and Banking",
    "jr_riw": "Review of Income and Wealth",
    "jr_jei": "The Journal of Economic Inequality",
    "jr_jep": "Journal of Economic Psychology",
    "jr_jbf": "Journal of Behavioral Finance",
    "jr_jbee": "Journal of Behavioral and Experimental Finance",
    "jr_jebo": "Journal of Economic Behavior & Organization",
    "jr_jpef": "Journal of Pension Economics & Finance（养老金经济学与金融杂志）",
    "jr_jhe": "Journal of Housing Economics",
    "jr_rsue": "Regional Science and Urban Economics",
    "jr_jpope": "Journal of Population Economics",
    "jr_jheal": "Journal of Health Economics",
    "jr_jepersp": "Journal of Economic Perspectives",
    "jr_jbf_new": "Journal of Banking & Finance",
}

# V8.3.7：前缀全部清除（兼容旧配置里残留的「Q1 1区 」「Q1 」「1区 」等），分区统一改后缀
_PREFIX_RE = re.compile(r"^(?:Q[1-4](?:\s+[1-4]区)?\s*)")
_CAS_ONLY_RE = re.compile(r"^(?:[1-4]区\s*)")
_SUFFIX_RE = re.compile(r"\s*(?:Q[1-4](?:\s+[1-4]区)?|[1-4]区)\s*$")


def is_journal_src(src):
    """是否属于期刊类源（分类名含「刊」或 crossref 期刊通道）。"""
    if not isinstance(src, dict):
        return False
    cat = str(src.get("cat") or "")
    if any(c.endswith("刊") for c in cat.split(",") if c):
        return True
    return str(src.get("parser") or "") == "crossref"


def base_name(name):
    nm = str(name or "").strip()
    nm = _CAS_ONLY_RE.sub("", _PREFIX_RE.sub("", nm)).strip()
    nm = _SUFFIX_RE.sub("", nm).strip()
    return nm


def lookup(src):
    """返回 (jcr, cas, fit, brief, latest) 或 None。"""
    if not isinstance(src, dict):
        return None
    sid = str(src.get("id") or "")
    rec = RANK_BY_ID.get(sid)
    if not rec:
        url = str(src.get("url") or "")
        nm = base_name(src.get("name")).lower()
        for key, target in NAME_RULES:
            if (len(key) == 9 and key.lower() in url.lower()) or (len(key) > 12 and key in nm):
                rec = RANK_BY_ID.get(target)
                if rec:
                    break
    if not rec:
        return None
    jcr, cas, fit, brief = rec
    latest = str(src.get("latest") or "")
    if not latest:
        for _id, _nm, _issn, _u in NEW_ECON_JOURNALS:
            if _id == sid:
                latest = _u
                break
        if sid == "jr_jpef":
            latest = JPEF_LISTING
    return (jcr, cas, fit, brief, latest)


def suffix_name(src):
    """V8.3.7：期刊名后加「 Q1」–「 Q4」JCR 后缀；中科院分区只用于内部排序，不显示。"""
    nm = base_name(src.get("name"))
    if not nm:
        return str(src.get("name") or "")
    r = lookup(src)
    if not r or not r[0]:
        return nm
    return "%s Q%d" % (nm, r[0])


# 兼容旧调用名
prefix_name = suffix_name


def adapt_text(src):
    """校准弹窗「适配方向 + 简要说明」一段话（仅显示 JCR 分区，不显示中科园区）。"""
    r = lookup(src)
    if not r:
        cat = str(src.get("cat") or "未分类")
        return "适配方向：%s 相关研究；简要说明：该源暂未收录 JCR 分区参考，请按来源官网与本单位认定口径使用。" % cat
    jcr, cas, fit, brief = r[:4]
    bits = ["适配方向：%s" % (fit or "经济 / 金融相关研究"), "简要说明：%s" % (brief or "")]
    if jcr:
        bits.append("分区参考 JCR Q%s（以 Clarivate JCR 为准）" % jcr)
    return "；".join([b for b in bits if b and not b.endswith("：")])


def sort_key(src, idx=0):
    """经济期刊排序：Q1 1区 → Q2 2区 → Q3 3区 → Q4 4区 → 无分区。"""
    r = lookup(src)
    if not r:
        return (9, 9, idx)
    return (r[0] or 9, r[1] or 9, idx)


def build_new_sources():
    """生成新增经济期刊源字典（parser=crossref，按最新发表排序）。"""
    out = []
    for sid, nm, issn, latest in NEW_ECON_JOURNALS:
        r = RANK_BY_ID.get(sid) or (None, None, "", "")
        tag = (" Q%d" % r[0]) if r[0] else ""
        out.append({
            "id": sid,
            "name": (nm + tag).strip(),
            "url": "https://api.crossref.org/journals/%s/works?rows=20&sort=published&order=desc" % issn,
            "parser": "crossref",
            "cat": "经济期刊",
            "count": 20,
            "enabled": True,
            "note": nm,
            "latest": latest,
            "jcr": r[0] or 0,
            "cas": r[1] or 0,
            "fit": r[2] or "",
            "brief": r[3] or "",
        })
    return out


def apply_sources(srcs, removed=()):
    """统一幂等处理：删除已下架源、补新增源、加分区前缀、写适配字段、按分区排序经济期刊。
    返回新列表（不原地改传入列表）。
    """
    removed = set(removed or ())
    out = []
    for s in srcs or []:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("id") or "")
        if sid in removed or sid == "ghr_gitstars":
            continue
        s = dict(s)
        # JPEF 按用户要求改为 Cambridge Latest articles（最新发布排序）
        if sid == "jr_jpef":
            s["url"] = JPEF_LISTING
            s["parser"] = "cambridge"
        if sid in FULL_NAMES:
            s["name"] = FULL_NAMES[sid]
        r = lookup(s)
        if r and is_journal_src(s):
            s["name"] = suffix_name(s)
            s["jcr"], s["cas"], s["fit"], s["brief"], s["latest"] = r
        elif r:
            s["jcr"], s["cas"], s["fit"], s["brief"], s["latest"] = r
        else:
            # 无分区源彻底清空旧分区缓存，避免客户端排序键串档
            s["jcr"], s["cas"] = 0, 0
        out.append(s)
    have = {s.get("id") for s in out}
    for ns in build_new_sources():
        if ns["id"] not in have:
            out.append(ns)
            have.add(ns["id"])
    # 只在「经济期刊」分类内按分区排序，其他分类保持用户/内置原顺序
    _econ_idx = [i for i, s in enumerate(out)
                 if any(c == "经济期刊" for c in str(s.get("cat") or "").split(",") if c)]
    if _econ_idx:
        econ = sorted((out[i] for i in _econ_idx), key=lambda s: sort_key(s, 0))
        # 稳定排序：同档保留相对顺序；回填原槽位以免打乱其他分类源的位置
        # 但用户要求「经济期刊分类下的源」按分区排列，故按槽位顺序写入经济期刊源
        for pos, s in zip(_econ_idx, econ):
            out[pos] = s
    return out


# V8.3.8：文献流按刊名 / 源 ID 反查 JCR 分区（Q1–Q4），供文献卡片与来源可追溯区显示后缀
def _norm_jname(name):
    s = base_name(name).lower()
    s = re.sub(r"（[^）]*）|\([^)]*\)", "", s)
    s = re.sub(r"^the\s+", "", s.strip())
    s = s.replace("&", " and ").replace("，", ",")
    return re.sub(r"\s+", " ", s).strip()


_ALIAS_JCR = {
    "aer": 1, "qje": 1, "jpe": 1, "econometrica": 1, "restud": 1, "jfe": 1, "rfs": 1,
    "jpube": 1, "jde": 1, "jie": 1, "jf": 1, "jfqa": 1, "jr_rof": 1, "jr_demo": 1,
    "jr_jhe": 1, "jr_jbee": 1, "jr_jpope": 1, "jr_jheal": 1, "jr_jepersp": 1,
    "jr_jmcb": 2, "jr_riw": 2, "jr_jei": 2, "jr_jep": 2, "jr_jbf": 2, "jr_jebo": 2,
    "jr_ree": 2, "jr_rsue": 2, "jr_jpef": 3,
}
JCR_NAME_MAP = {}
for _sid, _nm in FULL_NAMES.items():
    if _sid in _ALIAS_JCR:
        JCR_NAME_MAP[_norm_jname(_nm)] = _ALIAS_JCR[_sid]
for _sid, _nm, _issn, _u in NEW_ECON_JOURNALS:
    if _sid in _ALIAS_JCR:
        JCR_NAME_MAP[_norm_jname(_nm)] = _ALIAS_JCR[_sid]
JCR_NAME_MAP.update({
    "aer 美国经济评论": 1, "american economic review": 1,
    "qje 经济学季刊": 1, "the quarterly journal of economics": 1, "quarterly journal of economics": 1,
    "jpe 政治经济学杂志": 1, "journal of political economy": 1,
    "restud 经济研究评论": 1, "review of economic studies": 1,
    "jfe 金融经济学": 1, "journal of financial economics": 1,
    "review of financial studies": 1, "j public economics": 1, "journal of public economics": 1,
    "j development economics": 1, "journal of development economics": 1,
    "journal of behavioral and experimental economics": 1,
    "demography": 1, "review of finance": 1,
    "the journal of economic inequality": 2, "journal of money credit and banking": 2,
    "review of income and wealth": 2, "journal of economic psychology": 2,
    "journal of behavioral finance": 2, "journal of economic behavior and organization": 2,
    "real estate economics": 2, "regional science and urban economics": 2,
    "journal of health economics": 1, "journal of housing economics": 1,
    "journal of population economics": 1, "journal of pension economics and finance": 3,
    "journal of financial and quantitative analysis": 1, "the journal of finance": 1,
})


def jcr_for_name(name="", jid=""):
    """返回 JCR 档位 1–4；无匹配返回 0。"""
    if jid and jid in RANK_BY_ID and RANK_BY_ID[jid][0]:
        return int(RANK_BY_ID[jid][0])
    key = _norm_jname(name)
    if not key:
        return 0
    if key in JCR_NAME_MAP:
        return int(JCR_NAME_MAP[key])
    if len(key) >= 10:
        for k, v in JCR_NAME_MAP.items():
            if len(k) >= 16 and (k in key or key in k):
                return int(v)
    return 0

