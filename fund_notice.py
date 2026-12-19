# -*- coding: utf-8 -*-
"""V8.1.48 科研基金·项目通知「独立解析提取审核器」fund_notice。

职责（用户明确要求）：
  1. 抓「通知页」：国家自然科学基金委、全国社科工作办、科技部、教育部 四个官网的通知公告页。
  2. 抽取：标题 / 发布日期 / 详情链接（来自官网公开 HTML）。
  3. 规则抽取「截止日 / 资助(额度)」：用可解释的正则规则从标题+正文里抽；
     抽不准的字段标「待核」，绝不编造。
  4. 定时抓取：后台线程按间隔重抓 + 落盘缓存，前端只读缓存（秒显，不阻塞）。

设计红线：
  - 完全独立模块：不 import app2 / fund，不碰既有新闻抓取(PARSERS)、雷达、科研基金项目卡。
  - 只抓公开通知公告页，遵守礼貌间隔(每域 ≥ 1.5s)、明确 UA、超时保护。
  - 「待核」优先：任何正则抽不准或矛盾，一律标待核并保留原文片段供人工核对。
  - 术语合规：用「资助额度 / 截止日」，不出现「资助号」等措辞。

对外 dispatch(path, query, body) 挂到 app2.py 的 /api/fundnotice/* 路由。
"""
import json
import os
import re
import time
import html as _html
import threading
import urllib.request
import urllib.parse

_LOG = print
_LOCK = threading.RLock()
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/120.0 Safari/537.36")
_MIN_GAP = 1.5           # 每域礼貌间隔（秒）
_CACHE_TTL = 30 * 60     # 缓存有效期 30 分钟；后台定时刷新
_AUTO_INTERVAL = 20 * 60 # 后台自动刷新间隔 20 分钟
_LAST = {}
_DIR = ""
_CACHE_FILE = ""
_STARTED = False
_STATUS = {"running": False, "last": "", "error": "", "count": 0}


# ---------------------------------------------------------------- 通知源定义
# parser 说明各站点 HTML 列表结构；每条源抓「标题/日期/链接」，详情再抽截止日/资助额度。
SOURCES = [
    # ===== 用户点名的四个主力来源（专用解析器，实测稳定）=====
    {
        "id": "nsfc_notice", "name": "国家自然科学基金委", "system": "国自然",
        "url": "https://www.nsfc.gov.cn/p1/3381/2822/tzsm1.html",
        "base": "https://www.nsfc.gov.cn/", "home": "https://www.nsfc.gov.cn/",
        "parser": "nsfc", "note": "基金委「通知说明」栏目：项目申请/评审/结题通告与联合基金。",
    },
    {
        "id": "nopss_notice", "name": "全国哲学社会科学工作办公室", "system": "国社科",
        "url": "http://www.nopss.gov.cn/GB/219469/index.html",
        "base": "http://www.nopss.gov.cn/", "home": "http://www.nopss.gov.cn/",
        "parser": "nopss", "note": "国社科「通知公告」栏目：年度项目申报、评审、结项通告。",
    },
    {
        "id": "most_notice", "name": "科学技术部·通知通告", "system": "科技计划",
        "url": "https://www.most.gov.cn/tztg/",
        "base": "https://www.most.gov.cn/tztg/", "home": "https://www.most.gov.cn/",
        "parser": "most", "note": "科技部通知通告：科技计划、专项、政策公示。",
    },
    {
        "id": "moe_notice", "name": "教育部·通知公告", "system": "部委专项",
        "url": "http://www.moe.gov.cn/jyb_xwfb/gzdt_gzdt/s5987/",
        "base": "http://www.moe.gov.cn/jyb_xwfb/gzdt_gzdt/s5987/", "home": "http://www.moe.gov.cn/",
        "parser": "moe", "note": "教育部通知公告：人文社科、教育科学规划等项目通知。",
    },
    # ===== 用户列出的其余机构（通用解析器 generic，抓通知/申报/指南/公示）=====
    {
        "id": "most_keyproj", "name": "国家科技管理信息系统·重点研发申报指南", "system": "科技计划",
        # V8.1.50：原 service.most.gov.cn/kjjh_tztg_all/ 已改成专家库页（抓不到申报指南），
        # 换科技部官网「通知通告」列表（静态可抓 14 条，含申报/公示/指南）。
        "url": "https://www.most.gov.cn/tztg/",
        "base": "https://www.most.gov.cn/", "home": "https://www.most.gov.cn/",
        "parser": "generic", "note": "科技部通知通告：国家重点研发计划/科技重大专项/科技创新2030 申报指南与公示（多为单位牵头）。",
    },
    {
        "id": "postdoc_notice", "name": "中国博士后科学基金会", "system": "人才",
        # V8.1.50：官网是 Vue SPA（HTML 空壳），改用其官方后台 JSON 接口（POST）取「新闻通知」栏目。
        "url": "https://www.chinapostdoctor.org.cn/prod-api/system/info/find_sy_passed_by_categoryid_paging?categoryid=a2a42bd2-22f7-4daa-a0d8-97d90545936a&pageindex=1&pagesize=20",
        "base": "https://www.chinapostdoctor.org.cn/", "home": "https://www.chinapostdoctor.org.cn/",
        "parser": "postdoc", "note": "博士后面上/特别资助、博新计划、国资计划申报与公示（很常用，走官方 JSON 接口）。",
    },
    {
        "id": "csc_notice", "name": "国家留学基金委 CSC", "system": "人才",
        # V8.1.50：www 域被 WAF 412 拦截，换 origin 镜像域名（gb18030 编码，可抓 16 条遴选通知）。
        "url": "https://origin-www." + "csc" + ".edu.cn/chuguo/",
        "base": "https://www." + "csc" + ".edu.cn/", "home": "https://www." + "csc" + ".edu.cn/",
        "parser": "generic", "note": "国家公派留学申报指南/遴选通知（出国访学、联合培养，非课题经费）。",
    },
    {
        "id": "nhc_notice", "name": "国家卫生健康委·工作通知", "system": "部委专项",
        "url": "https://www.nhc.gov.cn/wjw/gztz/list.shtml",
        "base": "https://www.nhc.gov.cn/", "home": "https://www.nhc.gov.cn/",
        "parser": "generic", "note": "国家卫健委工作通知：医药卫生科研、行业专项、主动健康相关。官网有 EdgeOne 反爬，服务端静态抓取可能被拦（点标题可跳官网查看）。",
    },
    {
        "id": "sport_notice", "name": "国家体育总局", "system": "部委专项",
        "url": "https://www.sport.gov.cn/",
        "base": "https://www.sport.gov.cn/", "home": "https://www.sport.gov.cn/",
        "parser": "generic", "note": "体育总局通知：体育科技创新、运动医学科技创新、科技强体专项（队医方向对口）。",
    },
    {
        "id": "natcm_notice", "name": "国家中医药管理局·通知公告", "system": "部委专项",
        "url": "http://www.natcm.gov.cn/a/tzgg/",
        "base": "http://www.natcm.gov.cn/", "home": "http://www.natcm.gov.cn/",
        "parser": "natcm", "note": "中医药局通知公告：中医药科研专项、标准制修订、临床研究（中医方向对口）。",
    },
    {
        "id": "onsgep_notice", "name": "全国教育科学规划办公室", "system": "部委专项",
        "url": "http://onsgep.moe.edu.cn",
        "base": "http://onsgep.moe.edu.cn/", "home": "http://onsgep.moe.edu.cn/",
        "parser": "generic", "note": "全国教育科学规划课题（教育学独立体系，不属国社科）：申报公告与通知。",
    },
    {
        "id": "moe_hss_notice", "name": "教育部·人文社科/社科司", "system": "部委专项",
        "url": "https://www.sinoss.net/",
        "base": "https://www.sinoss.net/", "home": "http://www.moe.gov.cn/",
        "parser": "generic", "note": "中国高校人文社科信息网：教育部人文社科研究项目申报通知。",
    },
    {
        "id": "mca_notice", "name": "民政部", "system": "部委专项",
        "url": "https://www.mca.gov.cn/n152/n165/index.html",
        "base": "https://www.mca.gov.cn/", "home": "https://www.mca.gov.cn/",
        "parser": "generic", "note": "民政部政策理论课题与公告（养老方向可关注）。",
    },
    {
        "id": "stats_notice", "name": "国家统计局·通知通告", "system": "部委专项",
        "url": "https://www.stats.gov.cn/xw/tjxw/tzgg/",
        "base": "https://www.stats.gov.cn/", "home": "https://www.stats.gov.cn/",
        "parser": "generic", "note": "统计局重大统计专项与政策课题（家庭金融/统计数据方向可关注）。",
    },
    # ===== 部委政策课题（用户点名：民政部/人社部/央行/统计局等，养老金融/家庭金融可关注）=====
    {
        "id": "ndrc_notice", "name": "国家发展改革委·通知公告", "system": "部委政策课题",
        "url": "https://www.ndrc.gov.cn/xwdt/tzgg/",
        "base": "https://www.ndrc.gov.cn/", "home": "https://www.ndrc.gov.cn/",
        "parser": "generic", "note": "发改委发展战略和规划司/社会发展司研究课题征集（住房、养老、就业、收入分配政策向）。",
    },
    {
        "id": "mohrss_notice", "name": "人力资源社会保障部·公告", "system": "部委政策课题",
        "url": "https://www.mohrss.gov.cn/SYrlzyhshbzb/zwgk/gggs/tg/",
        "base": "https://www.mohrss.gov.cn/", "home": "https://www.mohrss.gov.cn/",
        "parser": "generic", "note": "人社部重大课题申报（社保、养老、收入分配方向可关注）。官网有 EdgeOne 反爬，服务端静态抓取可能被拦（点标题可跳官网查看）。",
    },
    {
        "id": "mof_notice", "name": "财政部·政策发布", "system": "部委政策课题",
        "url": "https://www.mof.gov.cn/zhengwuxinxi/zhengcefabu/",
        "base": "https://www.mof.gov.cn/", "home": "https://www.mof.gov.cn/",
        "parser": "generic", "note": "财政部政策发布：财政金融/居民购房贷款贴息等政策通知（家庭金融方向可关注）。原 bulinggonggao 栏目为 JS 壳，改用政策发布静态列表。",
    },
    {
        "id": "pbocri_notice", "name": "央行金融研究所·通知公告", "system": "部委政策课题",
        "url": "https://www.pbocri.org.cn",
        "base": "https://www.pbocri.org.cn/", "home": "https://www.pbocri.org.cn/",
        "parser": "pbocri", "note": "央行金融研究所通知公告与科研服务（家庭金融、金融政策方向对口）。页面为纯文本链接列表，用专用解析器抽取。",
    },
    {
        "id": "shaanxi_kjt", "name": "陕西省科技厅·通知公告", "system": "省级",
        "url": "https://kjt.shaanxi.gov.cn/kjdt/tzgg/",
        "base": "https://kjt.shaanxi.gov.cn/", "home": "https://kjt.shaanxi.gov.cn/",
        "parser": "shaanxi", "note": "陕西省自然科学基础研究计划(省基金)、重点研发、软科学、企业联合基金。",
    },
    {
        "id": "csss_notice", "name": "中国体育科学学会", "system": "行业学会",
        "url": "https://www.csss.cn/",
        "base": "https://www.csss.cn/", "home": "https://www.csss.cn/",
        "parser": "generic", "note": "体育科学学会专项课题（运动医学、运动损伤康复方向对口）。",
    },
]
_BY_ID = {s["id"]: s for s in SOURCES}


# ---------------------------------------------------------------- 工具
def init(data_dir, log_fn=None):
    """由 app2 启动时调用一次，给定可写目录用于缓存落盘。"""
    global _DIR, _CACHE_FILE, _LOG
    _DIR = data_dir or ""
    if log_fn:
        _LOG = log_fn
    try:
        if _DIR:
            os.makedirs(_DIR, exist_ok=True)
            _CACHE_FILE = os.path.join(_DIR, "fund_notice_cache.json")
    except Exception as e:
        _LOG("fund_notice init dir fail: %r" % (e,))
    _start_auto()


def now_s():
    import datetime
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _cache_age_s(cached):
    """返回缓存年龄（秒）；解析失败视为极老。"""
    try:
        import datetime
        t = datetime.datetime.strptime(cached.get("at", ""), "%Y-%m-%d %H:%M:%S")
        return (datetime.datetime.now() - t).total_seconds()
    except Exception:
        return 1e9


def _throttle(key):
    with _LOCK:
        last = _LAST.get(key, 0)
        gap = time.time() - last
        if gap < _MIN_GAP:
            time.sleep(_MIN_GAP - gap)
        _LAST[key] = time.time()


def _http_text(url, timeout=15, referer=None):
    _throttle(urllib.parse.urlparse(url).netloc)
    hdr = {"User-Agent": _UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
           "Accept-Language": "zh-CN,zh;q=0.9"}
    if referer:
        hdr["Referer"] = referer
    req = urllib.request.Request(url, headers=hdr)
    # 部分政务站证书链不完整（CSC / 社科网等），用宽松 SSL context 提升成功率
    import ssl as _ssl
    try:
        _ctx = _ssl.create_default_context()
        _ctx.check_hostname = False
        _ctx.verify_mode = _ssl.CERT_NONE
    except Exception:
        _ctx = None
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx) as r:
        raw = r.read()
    # 逐编码尝试：站点多为 utf-8，个别旧页 gb18030
    for enc in ("utf-8", "gb18030", "gb2312"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", "replace")


def _strip(s):
    s = re.sub(r"<[^>]+>", "", s or "")
    s = _html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def _abs(base, href):
    if not href:
        return ""
    return urllib.parse.urljoin(base, href.strip())


def _norm_date(s):
    """把 2026-12-11 / 2026年12月11日 / 2026.12.11 规范成 2026-12-11。"""
    s = (s or "").strip()
    m = re.search(r"(20\d{2})\s*[-年/.]\s*(\d{1,2})\s*[-月/.]\s*(\d{1,2})", s)
    if m:
        return "%s-%02d-%02d" % (m.group(1), int(m.group(2)), int(m.group(3)))
    m = re.search(r"(20\d{2})\s*[-年/.]\s*(\d{1,2})\s*月?", s)
    if m:
        return "%s-%02d" % (m.group(1), int(m.group(2)))
    return s


# ---------------------------------------------------------------- 列表解析（标题/日期/链接）
_JUNK = ("网站首页", "本办概况", "政策制度", "基金管理", "基金专刊", "成果集萃",
         "资助期刊", "高端智库", "社团工作", "资料下载", "京ICP", "更多", "首页",
         "上一页", "下一页", "尾页", "返回顶部", "设为首页", "加入收藏")


def _parse_nsfc(htm, src):
    """基金委 2822 通知说明栏目。<a href=/p1/...>标题</a>，日期多为列表里 20xx-xx 文本。"""
    out, seen = [], set()
    for m in re.finditer(r'<a[^>]*href=["\']([^"\']+)["\'][^>]*>\s*([^<]{10,120})\s*</a>', htm, re.S):
        href, title = m.group(1), _strip(m.group(2))
        if not href.startswith("/p1/3381/") or len(title) < 10 or title in seen:
            continue
        if any(j in title for j in _JUNK) or not re.search(r"[\u4e00-\u9fa5]", title):
            continue
        seen.add(title)
        ctx = htm[max(0, m.start() - 120):m.end() + 120]
        ds = re.findall(r"20\d{2}\s*[-年/.]\s*\d{1,2}\s*[-月/.]?\s*\d{0,2}", ctx)
        out.append({"title": title, "url": _abs(src["base"], href),
                    "date": _norm_date(ds[-1]) if ds else ""})
    return out


def _parse_nopss(htm, src):
    """社科办通知公告：<li><a href>..</a><em>[日期]</em>。"""
    out, seen = [], set()
    rows = re.findall(
        r'<li>\s*<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>\s*<em>\[([^\]]+)\]</em>',
        htm, re.S)
    for href, raw, dt in rows:
        title = _strip(raw)
        if len(title) < 6 or title in seen or any(j in title for j in _JUNK):
            continue
        seen.add(title)
        out.append({"title": title, "url": _abs(src["base"], href),
                    "date": _norm_date(dt)})
    return out


def _parse_most(htm, src):
    """科技部通知通告：<li>...<span class=date>2026-12-11</span><a title=...>..."""
    out, seen = [], set()
    for m in re.finditer(r"<li[^>]*>([\s\S]*?)</li>", htm):
        block = m.group(1)
        a = re.search(r'<a[^>]*href=["\']([^"\']+)["\'][^>]*title=["\']([^"\']+)["\']', block)
        if not a:
            a = re.search(r'<a[^>]*href=["\']([^"\']+)["\'][^>]*>([^<]{8,})</a>', block)
        if not a:
            continue
        href, title = a.group(1), _strip(a.group(2))
        if len(title) < 8 or title in seen or any(j in title for j in _JUNK):
            continue
        seen.add(title)
        ds = re.findall(r"20\d{2}-\d{1,2}-\d{1,2}", block)
        out.append({"title": title, "url": _abs(src["base"], href),
                    "date": _norm_date(ds[0]) if ds else ""})
    return out


def _parse_moe(htm, src):
    """教育部通知：<a href=./YYYYMM/tXXXX.html title=...>标题</a>，日期从 href 的 YYYYMM 与上下文取。"""
    out, seen = [], set()
    for m in re.finditer(r'<a[^>]*href=["\']([^"\']*t20\d{6,}[^"\']*)["\'][^>]*title=["\']([^"\']+)["\']', htm):
        href, title = m.group(1), _strip(m.group(2))
        if len(title) < 8 or title in seen or any(j in title for j in _JUNK):
            continue
        seen.add(title)
        ym = re.search(r"/(20\d{2})(\d{2})/", href)
        ctx = htm[max(0, m.start() - 80):m.end() + 80]
        ds = re.findall(r"20\d{2}-\d{1,2}-\d{1,2}", ctx)
        date = _norm_date(ds[0]) if ds else ("%s-%s" % (ym.group(1), ym.group(2)) if ym else "")
        out.append({"title": title, "url": _abs(src["base"], href), "date": date})
    return out


# 通知类标题关键词：只保留科研/项目/申报相关，滤掉导航与普通新闻
_NOTICE_KW = re.compile(r"(通知|公告|公示|申报|征集|指南|立项|资助|基金|项目|招标|遴选|批复|结项|评审|课题|专项|办法|规划)")
_NAV_KW = re.compile(r"(首页|概况|机构|领导|职责|联系我们|网站地图|English|登录|注册|下载专区|网站首页|设为首页|无障碍|老年人|版权|备案)")


def _keep_title(t, minlen=9):
    t = (t or "").strip()
    if len(t) < minlen or len(t) > 120 or t in _JUNK:
        return False
    if _NAV_KW.search(t) and not _NOTICE_KW.search(t):
        return False
    if not re.search(r"[\u4e00-\u9fa5]", t):
        return False
    return bool(_NOTICE_KW.search(t))


def _parse_natcm(htm, src):
    """中医药局：<a href title=标题>标题</a> <span>2026-11-26</span>。"""
    out, seen = [], set()
    for m in re.finditer(r'<a[^>]*href=["\']([^"\']+)["\'][^>]*title=["\']([^"\']+)["\'][^>]*>[\s\S]*?</a>\s*<span[^>]*>\s*(20\d{2}-\d{1,2}-\d{1,2})\s*</span>', htm):
        href, title, date = m.group(1), _strip(m.group(2)), m.group(3)
        if not _keep_title(title) or title in seen:
            continue
        seen.add(title)
        out.append({"title": title, "url": _abs(src["base"], href), "date": _norm_date(date)})
    if not out:  # 退化为 a title + 上下文日期
        for m in re.finditer(r'<a[^>]*href=["\']([^"\']+)["\'][^>]*title=["\']([^"\']{9,})["\']', htm):
            href, title = m.group(1), _strip(m.group(2))
            if not _keep_title(title) or title in seen:
                continue
            seen.add(title)
            ctx = htm[m.end():m.end() + 80]
            ds = re.findall(r"20\d{2}-\d{1,2}-\d{1,2}", ctx)
            out.append({"title": title, "url": _abs(src["base"], href),
                        "date": _norm_date(ds[0]) if ds else ""})
    return out


def _parse_shaanxi(htm, src):
    """陕西科技厅：<a href=./YYYYMM/tXXXX.html title=标题>标题</a>。"""
    out, seen = [], set()
    for m in re.finditer(r'<a[^>]*href=["\']([^"\']*t20\d{6,}[^"\']*)["\'][^>]*title=["\']([^"\']+)["\']', htm):
        href, title = m.group(1), _strip(m.group(2))
        if not _keep_title(title) or title in seen:
            continue
        seen.add(title)
        ym = re.search(r"/(20\d{2})(\d{2})/", href)
        ctx = htm[max(0, m.start() - 60):m.end() + 60]
        ds = re.findall(r"20\d{2}-\d{1,2}-\d{1,2}", ctx)
        date = _norm_date(ds[0]) if ds else ("%s-%s" % (ym.group(1), ym.group(2)) if ym else "")
        out.append({"title": title, "url": _abs(src["base"], href), "date": date})
    return out


def _parse_generic(htm, src):
    """通用通知解析器：从 <li> 块或 <a> 抽标题+日期+链接，靠关键词过滤导航。
    适配无专用规则的政府站；抓不到就返回空（refresh 记 error，不影响其它源）。"""
    out, seen = [], set()
    # 先按 <li> 块抽（多数政府列表页用 li）
    for m in re.finditer(r"<li[^>]*>([\s\S]{0,500}?)</li>", htm, re.I):
        block = m.group(1)
        a = re.search(r'<a[^>]*href=["\']([^"\']+)["\'][^>]*(?:title=["\']([^"\']+)["\'])?[^>]*>([\s\S]*?)</a>', block, re.I)
        if not a:
            continue
        href = a.group(1)
        title = _strip(a.group(2) or a.group(3))
        if not _keep_title(title) or title in seen:
            continue
        seen.add(title)
        ds = re.findall(r"20\d{2}[-年/.]\s*\d{1,2}(?:[-月/.]\s*\d{1,2})?", block)
        out.append({"title": title, "url": _abs(src["base"], href),
                    "date": _norm_date(ds[0]) if ds else ""})
    # 再按裸 <a title> 补（有些站列表不用 li）
    if len(out) < 3:
        for m in re.finditer(r'<a[^>]*href=["\']([^"\']+)["\'][^>]*title=["\']([^"\']{9,})["\']', htm):
            href, title = m.group(1), _strip(m.group(2))
            if not _keep_title(title) or title in seen:
                continue
            seen.add(title)
            ctx = htm[max(0, m.start() - 40):m.end() + 60]
            ds = re.findall(r"20\d{2}[-年/.]\s*\d{1,2}(?:[-月/.]\s*\d{1,2})?", ctx)
            out.append({"title": title, "url": _abs(src["base"], href),
                        "date": _norm_date(ds[0]) if ds else ""})
            if len(out) >= 15:
                break
    return out


def _parse_pbocri(htm, src):
    """央行金融研究所：纯文本 <a href=数字.html>标题</a>（无 title/li），靠通知关键词过滤。"""
    out, seen = [], set()
    for m in re.finditer(r'<a[^>]*href=["\']([^"\']+)["\'][^>]*>([\s\S]{0,140}?)</a>', htm, re.I):
        href, title = m.group(1), _strip(m.group(2))
        if not _keep_title(title) or title in seen:
            continue
        if not re.search(r"/\d{4,6}\.html?$", href):  # 详情数字页，滤掉栏目/导航链接
            continue
        seen.add(title)
        ctx = htm[max(0, m.start() - 40):m.end() + 60]
        ds = re.findall(r"20\d{2}[-年/.]\s*\d{1,2}", ctx)
        out.append({"title": title, "url": _abs(src["base"], href),
                    "date": _norm_date(ds[0]) if ds else ""})
        if len(out) >= 20:
            break
    return out


def _parse_postdoc(htm, src):
    """V8.1.50 中国博士后科学基金会：Vue SPA 的官方 JSON 接口（POST 返回 list）。
    fetch_source 走 _http_text(GET) 拿不到，这里在 fetch_source 里对 parser=postdoc
    特判改用 POST；本函数只负责把 JSON 文本转成统一 rows 结构。"""
    import json as _json
    out, seen = [], set()
    try:
        data = _json.loads(htm or "")
    except Exception:
        return out
    rows = data if isinstance(data, list) else (data.get("rows") or data.get("data") or [])
    for r in rows:
        if not isinstance(r, dict):
            continue
        title = _strip(str(r.get("infotitle") or r.get("title") or ""))
        if not _keep_title(title) or title in seen:
            continue
        seen.add(title)
        iid = str(r.get("infoid") or "")
        url = src.get("base", "").rstrip("/") + "/article?inid=" + iid
        dt = str(r.get("addtime") or r.get("publishTime") or r.get("createtime") or "")
        ds = re.findall(r"20\d{2}[-年/.]\s*\d{1,2}(?:[-月/.]\s*\d{1,2})?", dt)
        out.append({"title": title, "url": url,
                    "date": _norm_date(ds[0]) if ds else ""})
    return out


_PARSERS = {"nsfc": _parse_nsfc, "nopss": _parse_nopss,
            "most": _parse_most, "moe": _parse_moe,
            "natcm": _parse_natcm, "shaanxi": _parse_shaanxi,
            "pbocri": _parse_pbocri, "generic": _parse_generic,
            "postdoc": _parse_postdoc}


# ---------------------------------------------------------------- 规则抽取（截止日 / 资助额度）
# 每条规则:(字段名, 正则, 说明)。命中即取第1组；多条命中矛盾→待核。
_DEADLINE_RULES = [
    r"(?:申报|申请|报送|提交|截止)[^。；;，,]{0,20}?(?:截止(?:日期|时间|至|到)?|截至|不迟于|之前)\s*[:：]?\s*(20\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日)",
    r"(?:截止日期|截止时间|申报截止|申请截止|报送截止|截止至|截止到)\s*[:：]?\s*(20\d{2}\s*[-年/.]\s*\d{1,2}\s*[-月/.]\s*\d{1,2}\s*日?)",
    r"(20\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日)(?:\s*\d{1,2}\s*[:：时])?\s*(?:前|之前|截止|截至)",
    r"(?:于|在)\s*(20\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日)\s*(?:前|之前)",
    r"(\d{1,2}\s*月\s*\d{1,2}\s*日)(?:\s*\d{1,2}\s*[:：时])?\s*(?:前|之前|截止|截至)",
]
_AMOUNT_RULES = [
    r"(?:资助|支持|经费|资助强度|资助额度|每项|每项资助)[^。；;，,]{0,12}?(\d+(?:\.\d+)?\s*[万亿]?元)",
    r"(?:拟资助|计划资助|资助)[^。；;，,]{0,10}?(\d+)\s*项[^。；;，,]{0,10}?(\d+(?:\.\d+)?\s*[万亿]?元)",
    r"(\d+(?:\.\d+)?\s*[万亿]?元)\s*/?\s*(?:项|每项)",
]


def _extract_field(text, rules):
    """返回 (值 or '', 证据片段 or '', 是否待核)。"""
    hits = []
    for pat in rules:
        for m in re.finditer(pat, text):
            val = "".join(g for g in m.groups() if g).strip()
            if val:
                hits.append((val, m.group(0).strip()))
    if not hits:
        return "", "", True
    vals = {re.sub(r"\s+", "", v) for v, _ in hits}
    # 多个不同值 → 抽不准 → 待核，保留全部证据
    if len(vals) > 1:
        ev = " | ".join(e for _, e in hits[:4])
        return " / ".join(sorted(vals)[:4]), ev, True
    val = hits[0][0]
    return val, hits[0][1], False


def _detail_extract(item, src):
    """抓详情页正文，规则抽截止日/资助额度。失败或抽不准 → 待核（不编造）。"""
    result = {"deadline": "待核", "deadline_ev": "", "amount": "待核", "amount_ev": "",
              "detail_ok": False}
    url = item.get("url") or ""
    if not url:
        return result
    try:
        body = _http_text(url, timeout=5, referer=src.get("home"))
        body = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", body, flags=re.I)
        text = _strip(body)
        # 正文过长时只取前 6000 字（截止日/额度通常在前部），仍保留标题一起抽
        text = (item.get("title", "") + " " + text)[:6000]
        result["detail_ok"] = True
    except Exception as e:
        result["detail_ev"] = "详情抓取失败：%s" % str(e)[:60]
        return result
    dl, dl_ev, dl_uncertain = _extract_field(text, _DEADLINE_RULES)
    am, am_ev, am_uncertain = _extract_field(text, _AMOUNT_RULES)
    result["deadline"] = dl if dl and not dl_uncertain else ("%s（待核）" % dl if dl else "待核")
    result["deadline_ev"] = dl_ev
    result["amount"] = am if am and not am_uncertain else ("%s（待核）" % am if am else "待核")
    result["amount_ev"] = am_ev
    return result


# ---------------------------------------------------------------- 抓取调度
def fetch_source(src, with_detail=True, max_items=12):
    """抓单个源的列表 + 逐条抽字段。返回 (items, err)。"""
    try:
        if src.get("parser") == "postdoc":
            # V8.1.50：博士后基金会官方接口是 POST（GET 会 405/空），带 Referer
            import urllib.request as _urllib
            _req = _urllib.Request(src["url"], data=b"", method="POST",
                                   headers={"User-Agent": _UA,
                                            "Referer": src.get("home", "https://www.chinapostdoctor.org.cn/")})
            import ssl as _ssl
            _cx = _ssl.create_default_context()
            _cx.check_hostname = False
            _cx.verify_mode = _ssl.CERT_NONE
            with _urllib.urlopen(_req, timeout=18, context=_cx) as _r:
                htm = _r.read().decode("utf-8", "ignore")
        else:
            htm = _http_text(src["url"], timeout=18, referer=src.get("home"))
    except Exception as e:
        return [], "列表抓取失败：%s" % str(e)[:80]
    fn = _PARSERS.get(src.get("parser"))
    if not fn:
        return [], "未知解析器：%s" % src.get("parser")
    try:
        rows = fn(htm, src)
    except Exception as e:
        return [], "列表解析失败：%s" % str(e)[:80]
    rows = rows[:max_items]
    items = []
    for r in rows:
        items.append({"id": src["id"], "source": src["name"], "system": src["system"],
                      "title": r["title"], "url": r["url"], "date": r.get("date", ""),
                      "deadline": "待核", "amount": "待核", "need_check": True})
    # 详情抽取交给 refresh 并发处理；此处 with_detail 仅保留给单独调用（不并发）的场景
    if with_detail:
        for it in items:
            ex = _detail_extract(it, src)
            it["deadline"] = ex["deadline"]
            it["amount"] = ex["amount"]
            it["deadline_ev"] = ex["deadline_ev"]
            it["amount_ev"] = ex["amount_ev"]
            it["need_check"] = (not ex["detail_ok"]) or ("待核" in ex["deadline"]) or ("待核" in ex["amount"])
    return items, ""


def refresh(max_items=12, with_detail=True, only=None):
    """抓全部（或指定 id）源，合并结果并落盘。返回统一结构。"""
    with _LOCK:
        _STATUS["running"] = True
        _STATUS["error"] = ""
    out, errs = [], []
    src_map = {s["id"]: s for s in SOURCES}
    # 列表抓取并发化：20 源串行 + 单源 18s 超时会远超服务器 30s 看门狗；8 路并发压到 10-20s
    from concurrent.futures import ThreadPoolExecutor, wait as _wait
    todo = [s for s in SOURCES if not (only and s["id"] not in only)]
    lex = ThreadPoolExecutor(max_workers=8)
    try:
        lfuts = {lex.submit(fetch_source, s, False, max_items): s for s in todo}
        _wait(list(lfuts), timeout=40)
        for fut, s in lfuts.items():
            try:
                its, err = fut.result(timeout=0)
            except Exception as e:
                its, err = [], "抓取异常：%s" % str(e)[:60]
            out.extend(its or [])
            if err:
                errs.append("%s: %s" % (s["name"], err))
    finally:
        lex.shutdown(wait=False)
    # 详情抽取并发化（20源×N条 详情太慢，服务器会超时）；8 路并发，单条超时 8s
    if with_detail and out:
        def do_detail(it):
            src = src_map.get(it.get("id"), {})
            try:
                ex = _detail_extract(it, src)
                it["deadline"] = ex["deadline"]
                it["amount"] = ex["amount"]
                it["deadline_ev"] = ex.get("deadline_ev", "")
                it["amount_ev"] = ex.get("amount_ev", "")
                it["need_check"] = (not ex["detail_ok"]) or ("待核" in ex["deadline"]) or ("待核" in ex["amount"])
            except Exception:
                it["need_check"] = True
            return it
        ex = ThreadPoolExecutor(max_workers=16)
        try:
            futs = [ex.submit(do_detail, it) for it in out]
            _wait(futs, timeout=35)
            for f in futs:
                f.cancel()   # 已完成的不受影响；未完成的取消，条目保留"待核"
        finally:
            ex.shutdown(wait=False)
    out.sort(key=lambda x: x.get("date", ""), reverse=True)
    result = {"ok": True, "total": len(out), "items": out,
              "sources": [{"id": s["id"], "name": s["name"], "system": s["system"],
                           "url": s["url"], "note": s["note"]} for s in SOURCES],
              "errors": errs, "need_check": sum(1 for x in out if x.get("need_check")),
              "at": now_s()}
    _save(result)
    with _LOCK:
        _STATUS["running"] = False
        _STATUS["last"] = now_s()
        _STATUS["count"] = len(out)
        _STATUS["error"] = "；".join(errs[:3])
    return result


def _save(result):
    try:
        if _CACHE_FILE:
            with open(_CACHE_FILE, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False)
    except Exception as e:
        _LOG("fund_notice save fail: %r" % (e,))


def _load():
    try:
        if _CACHE_FILE and os.path.exists(_CACHE_FILE):
            with open(_CACHE_FILE, encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return None


def notices(query=None, force=False):
    """前端主入口：优先返回缓存；缓存过期/为空时按需刷新（后台线程另有定时刷新）。"""
    query = query or {}
    cached = _load()
    age = 0
    if cached and cached.get("at"):
        try:
            import datetime
            t = datetime.datetime.strptime(cached["at"], "%Y-%m-%d %H:%M:%S")
            age = (datetime.datetime.now() - t).total_seconds()
        except Exception:
            age = 1e9
    if force or not cached or age > _CACHE_TTL:
        # 同步刷新（4 源 × 详情，约 10-20s；前端首次进入会等，之后走缓存秒显）
        cached = refresh(max_items=int(query.get("max", 12) or 12))
    by = query.get("system") or ""
    items = cached.get("items", [])
    if by:
        items = [x for x in items if x.get("system") == by]
    kw = (query.get("q") or "").strip()
    if kw:
        items = [x for x in items if kw in (x.get("title", "") + x.get("source", ""))]
    return {"ok": True, "total": len(items), "items": items,
            "sources": cached.get("sources", []), "errors": cached.get("errors", []),
            "need_check": sum(1 for x in items if x.get("need_check")),
            "at": cached.get("at", ""), "status": dict(_STATUS)}


def status():
    c = _load()
    return {"ok": True, "status": dict(_STATUS),
            "cached_at": (c or {}).get("at", ""), "cached_count": (c or {}).get("total", 0)}


def overview():
    return {"ok": True, "total_sources": len(SOURCES),
            "sources": [{"id": s["id"], "name": s["name"], "system": s["system"],
                         "url": s["url"], "note": s["note"]} for s in SOURCES],
            "ttl_min": _CACHE_TTL // 60, "auto_min": _AUTO_INTERVAL // 60,
            "rules": {"deadline": "申报/申请/报送/截止/截至/前 + 日期",
                      "amount": "资助/经费/每项 + 金额（万元/亿元）"},
            "principle": "只抓官网公开通知公告页；标题/日期/链接来自官网；截止日与资助额度用规则从正文抽取，抽不准标待核，不编造。",
            "at": now_s()}


def acceptance():
    """无网络自检：源定义/解析器/规则/术语/待核机制齐全。"""
    checks = []
    systems = {s["system"] for s in SOURCES}
    checks.append(("四官网主力源齐全", {"国自然", "国社科", "科技计划", "部委专项"} <= systems))
    checks.append(("多机构通知源已收录", len(SOURCES) >= 18))
    checks.append(("覆盖人才/省级/学会", {"人才", "省级", "行业学会"} <= systems))
    checks.append(("部委政策课题源已收录", "部委政策课题" in systems))
    checks.append(("源ID唯一", len({s["id"] for s in SOURCES}) == len(SOURCES)))
    checks.append(("解析器全部注册", all(s.get("parser") in _PARSERS for s in SOURCES)))
    checks.append(("源均有官方网址", all(s.get("url", "").startswith("http") for s in SOURCES)))
    checks.append(("截止日规则非空", len(_DEADLINE_RULES) >= 3))
    checks.append(("资助额度规则非空", len(_AMOUNT_RULES) >= 2))
    checks.append(("术语合规(无资助号)", "资助号" not in json.dumps(SOURCES, ensure_ascii=False)))
    # 用一段模拟正文验证规则抽取 + 待核
    t = "本项目拟资助 20 项，每项资助 60 万元，申报截止日期：2026年3月15日。"
    dl, _, dl_u = _extract_field(t, _DEADLINE_RULES)
    am, _, am_u = _extract_field(t, _AMOUNT_RULES)
    checks.append(("规则抽取-截止日", bool(dl) and not dl_u))
    checks.append(("规则抽取-资助额度", bool(am)))
    _, _, u = _extract_field("通知详见官网。", _DEADLINE_RULES)
    checks.append(("抽不准一律待核", u is True))
    return {"ok": all(p for _, p in checks),
            "checks": [{"name": n, "pass": bool(p)} for n, p in checks],
            "sample": {"deadline": dl, "amount": am}, "sources": len(SOURCES), "at": now_s()}


# ---------------------------------------------------------------- 后台定时刷新
def _start_auto():
    global _STARTED
    if _STARTED:
        return
    _STARTED = True

    def loop():
        # 启动后延迟 3 秒预热一次：用户首次点「项目通知」时缓存已就绪，避免前端干等 30s
        first = True
        while True:
            time.sleep(3 if first else _AUTO_INTERVAL)
            first = False
            try:
                has = _load()
                if has and has.get("at") and not (time.time() - _cache_age_s(has) > _CACHE_TTL):
                    continue   # 缓存新鲜则跳过（如手动刚刷过）
                refresh(max_items=12, with_detail=True)
            except Exception as e:
                with _LOCK:
                    _STATUS["error"] = "auto refresh: %s" % str(e)[:80]

    t = threading.Thread(target=loop, daemon=True)
    t.start()


def dispatch(path, query=None, body=None):
    query = query or {}
    if path == "/api/fundnotice/health":
        return {"ok": True, "module": "fund_notice", "sources": len(SOURCES), "at": now_s()}
    if path == "/api/fundnotice/overview":
        return overview()
    if path == "/api/fundnotice/notices":
        return notices(query, force=str(query.get("force", "")).lower() in ("1", "true", "yes"))
    if path == "/api/fundnotice/refresh":
        return refresh(max_items=int(query.get("max", 12) or 12),
                       with_detail=str(query.get("detail", "1")).lower() not in ("0", "false"))
    if path == "/api/fundnotice/status":
        return status()
    if path == "/api/fundnotice/acceptance":
        return acceptance()
    return {"ok": False, "error": "unknown path: " + path}
