# -*- coding: utf-8 -*-
"""
热榜助手 V2.0
作者：七度

纯 Python 标准库实现的多站点热榜聚合阅读器：
  - 后端：内置 HTTP 服务，40+ 新闻源抓取/解析、收藏、浏览记录、整页翻译
  - 前端：内嵌单页界面（有图/无图、朗读、关键词搜索、主题背景、源拖拽排序）
  - 关闭窗口可退到系统托盘常驻（Win32 托盘，纯 ctypes）
  - 无第三方依赖，可 PyInstaller 打包为单文件 exe
"""

import base64
import difflib
import gzip
import hashlib, html as _html, io, json, shutil
import os
import re
import html as _html
import socket
import sqlite3
import subprocess
import ssl
import sys
import threading
sys.setswitchinterval(0.0005)   # V8.0.25：默认 5ms 切换间隔下，32 个 worker 抢 GIL 时每请求要等好几个 5ms，并发 p99 被拉的极高
import time
import urllib.parse
import urllib.request
import zlib
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# V3.1：AI科研板块双通道+三证——独立模块（只增表/路由，不动 radar_items/journals 与热榜任何逻辑）
try:
    import lab_v31 as _LABV31
except Exception as _e:
    _LABV31 = None
    print("lab_v31 模块加载失败: %r" % (_e,))

# V4.1：AI科研选题质量/衍生收缩导出/自定义开题——只增路由，不改 v3.1 逻辑
try:
    import lab_v41 as _LABV41
except Exception as _e:
    _LABV41 = None
    print("lab_v41 模块加载失败: %r" % (_e,))

# V5.0：好题工坊落地/侧栏计数/真数据管线/素材包——只增路由，不改 v3.1/v4.1 逻辑
try:
    import lab_v50 as _LABV50
except Exception as _e:
    _LABV50 = None
    print("lab_v50 模块加载失败: %r" % (_e,))

# V5.2：第二轮迭代（证据链/论证卡/候选题全表/自拟入口/刷新分级）——只增路由，不改既有模块
try:
    import lab_v52 as _LABV52
except Exception as _e:
    _LABV52 = None
    print("lab_v52 模块加载失败: %r" % (_e,))

# V5.3：素材包回归 / 来源状态 / 研究比较矩阵 / 分类计数审计——只增路由
try:
    import lab_v53 as _LABV53
except Exception as _e:
    _LABV53 = None
    print("lab_v53 模块加载失败: %r" % (_e,))

# V8.3.2：五分类详情 / 候选选题主区详情 / 近十年文献重算方向缺口
try:
    import lab_v54 as _LABV54
except Exception as _e:
    _LABV54 = None
    print("lab_v54 模块加载失败: %r" % (_e,))

# V8.3.6：周期速览 = 本期新到文献的初筛值班表（入库时间基准 / 本期新增 / 三档分层）
try:
    import lab_v55 as _LABV55
except Exception as _e:
    _LABV55 = None
    print("lab_v55 模块加载失败: %r" % (_e,))

# V8.3.3：国家哲学社会科学文献中心（NCPSSD）国内文献检索与 14 字段解析
try:
    import ncpssd as _NCPSSD
except Exception as _e:
    _NCPSSD = None
    print("ncpssd 模块加载失败: %r" % (_e,))

# V8.3.9：GitHub 商店独立一级分类（细分 100 榜单 + 系统/用途 16，每周提取一次）
try:
    import ghstore as _GHSTORE
except Exception as _e:
    _GHSTORE = None
    print("ghstore 模块加载失败: %r" % (_e,))

# V8.4.0：Hugging Face 模型独立一级分类（8 主要任务 × 按星标/按下载，每周提取一次）
try:
    import hfstore as _HFSTORE
except Exception as _e:
    _HFSTORE = None
    print("hfstore 模块加载失败: %r" % (_e,))

# V8.3.5：期刊 JCR / 中科院分区参考与「新提取」标识
try:
    import journal_meta as _JMETA
    import new_marks as _NMARKS
except Exception as _e:
    _JMETA = None
    _NMARKS = None
    print("journal_meta / new_marks 模块加载失败: %r" % (_e,))

# V8.1.37：国家自然科学基金委 kd.nsfc.cn 检索接入（五分类衍生词→基金/论文→缺口方向）——只增路由
try:
    import nsfc as _NSFC
except Exception as _e:
    _NSFC = None
    print("nsfc 模块加载失败: %r" % (_e,))

# V8.1.47：科研基金（统一项目卡模型 / 科研资助全景 / 五类方向对口 / 申报日历 / 文献⇄基金打通）——只增路由
try:
    import fund as _FUND
except Exception as _e:
    _FUND = None
    print("fund 模块加载失败: %r" % (_e,))

# V8.1.48：科研基金·项目通知「独立解析提取审核器」——抓基金委/社科办/科技部/教育部通知公告页，
# 抽标题/日期/链接 + 规则抽截止日/资助额度（抽不准标待核），只增路由，不碰既有新闻抓取。
try:
    import fund_notice as _FUNDNOTICE
except Exception as _e:
    _FUNDNOTICE = None
    print("fund_notice 模块加载失败: %r" % (_e,))

# V8.1.38：Crossref / OpenAlex 七类学术实体（works/authors/sources/institutions/publishers/funders/topics）
try:
    import litmeta as _LITMETA
except Exception as _e:
    _LITMETA = None
    print("litmeta 模块加载失败: %r" % (_e,))

APP_NAME = "热榜助手"
APP_VER = "8.4.2"
# V8.2.9：跨端「已见指纹」同步中心——三端共享 radar_seen（DOI 主键），
# 换设备不再重抓已抓过的文献。服务端(REBANG_SERVER=1)是中心，本身不做 pull/push。
FP_SYNC_SERVER = os.environ.get("REBANG_FP_SERVER") or "https://rebang.nvd.de5.net"
FP_SYNC_CODE = "2SURQEZFNL"
PRESET_VER = "8.1.20"   # 内置源清单版本：变化时启动会把内置源的新地址/说明同步进用户已有配置（V8.1.20：删 AO3 同人 / Epic 喜加一 / 国务院文件，新智元换文章列表页——老配置自动迁移）
AUTHOR = "七度"
# 安装包下载页（云托管静态页，手机浏览器可直接下载 exe/apk）
DL_PAGE_URL = "https://quickest-ocelot-d9fti0mr03ae447f-1518118034.tcloudbaseapp.com/dl/"

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

# ---------------------------------------------------------------- 路径

def exe_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def data_dir():
    env = os.environ.get("REBANG_DATA")
    if env:
        os.makedirs(env, exist_ok=True)
        return env
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    d = os.path.join(base, APP_NAME + "V2")
    try:
        os.makedirs(d, exist_ok=True)
        return d
    except Exception:
        return exe_dir()


CONFIG_PATH = os.path.join(data_dir(), "热榜助手配置.json")
CACHE_PATH = os.path.join(data_dir(), "热榜缓存.json")
LOG_PATH = os.path.join(data_dir(), "热榜助手.log")
NEW_MARKS = _NMARKS.NewMarks(os.path.join(data_dir(), "new_seen.json")) if _NMARKS else None


def log(msg):
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


# ============================================================
# V8.1.24：使用数据统计（方案B 埋点） —— 服务器本地 sqlite
# 三端共用同一套 /api/track(上报) /api/me(个人) /api/stats(全网)
# 设备ID由前端生成存 localStorage；EXE 上报到服务器域名，网页/APK 同源上报。
# ============================================================
USAGE_DB = os.path.join(data_dir(), "usage.db")

# 等级晋级表：按活跃积分从低到高。正向激励、贴合软件主题。
LEVELS = [
    (0,      "萌新"),
    (30,     "初出茅庐"),
    (90,     "小试牛刀"),
    (200,    "渐入佳境"),
    (400,    "驾轻就熟"),
    (700,    "炉火纯青"),
    (1200,   "融会贯通"),
    (2000,   "一览众山"),
    (3200,   "登峰造极"),
    (5000,   "热榜宗师"),
]

def usage_conn():
    try:
        os.makedirs(os.path.dirname(USAGE_DB), exist_ok=True)
        c = sqlite3.connect(USAGE_DB, timeout=12)
        c.row_factory = sqlite3.Row
        try:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA busy_timeout=5000")
        except Exception:
            pass
        c.execute("""CREATE TABLE IF NOT EXISTS devices(
            did TEXT PRIMARY KEY,
            first_seen TEXT, last_seen TEXT,
            days INTEGER DEFAULT 0, streak INTEGER DEFAULT 0, max_streak INTEGER DEFAULT 0,
            open_count INTEGER DEFAULT 0, views INTEGER DEFAULT 0,
            favs INTEGER DEFAULT 0, src_added INTEGER DEFAULT 0, src_opened INTEGER DEFAULT 0,
            seconds INTEGER DEFAULT 0,
            last_day TEXT,
            ver TEXT, ua TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            did TEXT, ev TEXT, ts REAL, day TEXT, val TEXT
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_ev_did ON events(did, ts)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_ev_day ON events(day)")
        # V8.1.26：老统计库平滑升级，不丢历史数据
        try:
            cols = {r[1] for r in c.execute("PRAGMA table_info(devices)")}
            if "src_opened" not in cols:
                c.execute("ALTER TABLE devices ADD COLUMN src_opened INTEGER DEFAULT 0")
        except Exception:
            pass
        c.execute("CREATE TABLE IF NOT EXISTS accounts(uid TEXT PRIMARY KEY, first_seen TEXT, did TEXT)")
        return c
    except Exception:
        return None

def _today_str():
    return time.strftime("%Y-%m-%d")

def _level_of(score):
    name = LEVELS[0][1]
    for thr, nm in LEVELS:
        if score >= thr:
            name = nm
        else:
            break
    return name

def _active_score(d):
    """活跃积分：打卡为主，浏览/收藏/新增源为辅；连续天数给额外激励。"""
    days = int(d.get("days") or 0)
    streak = int(d.get("max_streak") or d.get("streak") or 0)
    opens = int(d.get("open_count") or 0)
    views = int(d.get("views") or 0)
    favs = int(d.get("favs") or 0)
    adds = int(d.get("src_added") or 0)
    mins = int((d.get("seconds") or 0) // 60)
    return (days * 20 + streak * 10 + min(opens, 1000) // 2
            + min(views, 5000) // 10 + min(favs, 500) * 2
            + min(adds, 200) * 5 + min(mins, 10000) // 30)

def usage_track(did, ev, val=None, ver=None, ua=None):
    """上报一个事件并更新设备档案。ev ∈ open/view/fav/src_add/active/cat/src。"""
    did = str(did or "")[:80]
    if not did:
        return {"ok": False, "error": "缺少设备ID"}
    c = usage_conn()
    if not c:
        return {"ok": False, "error": "统计库不可用"}
    try:
        now = time.time(); day = _today_str()
        cur = c.execute("INSERT OR IGNORE INTO devices(did,first_seen,last_seen,last_day,days,streak,max_streak,ver,ua) VALUES(?,?,?,?,?,?,?,?,?)",
                  (did, day, day, day, 1, 1, 1, str(ver or "")[:30], str(ua or "")[:200]))
        row = c.execute("SELECT * FROM devices WHERE did=?", (did,)).fetchone()
        d = dict(row)
        # 连续打卡：按自然日判断，隔天断签（新设备首日已在 INSERT 记 1 天）
        last = d.get("last_day")
        if last and last != day:
            try:
                y = datetime.date.fromordinal(datetime.date.today().toordinal() - 1).isoformat()
            except Exception:
                y = ""
            new_streak = (int(d.get("streak") or 0) + 1) if last == y else 1
            days = int(d.get("days") or 0) + 1
            c.execute("UPDATE devices SET days=?, streak=?, max_streak=?, last_day=? WHERE did=?",
                      (days, new_streak, max(int(d.get("max_streak") or 0), new_streak), day, did))
        upd = {"open": "open_count=open_count+1", "view": "views=views+1",
               "fav": "favs=?", "src_add": "src_added=src_added+1",
               "src_open": "src_opened=src_opened+1",
               "active": "seconds=seconds+?"}.get(ev)
        if upd:
            if ev in ("fav", "active"):
                try: v = int(float(val or 0))
                except Exception: v = 0
                # fav 用 val 作为绝对收藏数（前端传当前收藏总数），不累加
                if ev == "fav":
                    c.execute("UPDATE devices SET favs=? WHERE did=?", (max(0, v), did))
                else:
                    c.execute("UPDATE devices SET seconds=seconds+? WHERE did=?", (max(0, v), did))
            else:
                c.execute("UPDATE devices SET %s WHERE did=?" % upd, (did,))
        c.execute("UPDATE devices SET last_seen=? WHERE did=?", (day, did))
        c.execute("INSERT INTO events(did,ev,ts,day,val) VALUES(?,?,?,?,?)",
                  (did, ev, now, day, str(val or "")[:120]))
        # 明细只留 90 天
        try:
            cutoff = time.time() - 90 * 86400
            c.execute("DELETE FROM events WHERE ts<?", (cutoff,))
        except Exception:
            pass
        c.commit()
        return {"ok": True}
    except Exception as e:
        try: c.rollback()
        except Exception: pass
        return {"ok": False, "error": str(e)[:120]}
    finally:
        try: c.close()
        except Exception: pass

def usage_me(did):
    did = str(did or "")[:80]
    c = usage_conn()
    if not c:
        return {"ok": False}
    try:
        row = c.execute("SELECT * FROM devices WHERE did=?", (did,)).fetchone()
        d = dict(row) if row else {"did": did, "days": 0, "streak": 0, "open_count": 0,
                                   "views": 0, "favs": 0, "src_added": 0, "src_opened": 0, "seconds": 0}
        score = _active_score(d)
        nxt = next((t for t, _ in LEVELS if t > score), None)
        return {"ok": True, "me": {
            "days": int(d.get("days") or 0), "streak": int(d.get("streak") or 0),
            "max_streak": int(d.get("max_streak") or 0),
            "opens": int(d.get("open_count") or 0), "views": int(d.get("views") or 0),
            "favs": int(d.get("favs") or 0), "src_added": int(d.get("src_added") or 0),
            "src_opened": int(d.get("src_opened") or 0),
            "seconds": int(d.get("seconds") or 0),
            "score": score, "level": _level_of(score),
            "next": nxt, "next_level": _level_of(nxt) if nxt else "已满级",
        }}
    finally:
        try: c.close()
        except Exception: pass

def usage_register(uid, did=None):
    """注册成功上报：uid 为账号标识（建议哈希值），按 uid 去重统计注册人数。"""
    uid = str(uid or "")[:120]
    if not uid:
        return {"ok": False}
    c = usage_conn()
    if not c:
        return {"ok": False}
    try:
        c.execute("INSERT OR IGNORE INTO accounts(uid,first_seen,did) VALUES(?,?,?)",
                  (uid, _today_str(), str(did or "")[:80]))
        c.commit()
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)[:80]}
    finally:
        try: c.close()
        except Exception: pass


def usage_stats(did, topn=3, allow_global=False):
    """全网汇总 + 我的排名。排名按浏览量与打卡天数分别算。"""
    c = usage_conn()
    if not c:
        return {"ok": False}
    try:
        total = c.execute("SELECT COUNT(*) FROM devices").fetchone()[0]
        accounts = c.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
        secs = c.execute("SELECT COALESCE(SUM(seconds),0) FROM devices").fetchone()[0]
        # 近 7 天活跃人数（last_seen 近似，用 events 精确）
        weekago = time.time() - 7 * 86400
        week_users = c.execute("SELECT COUNT(DISTINCT did) FROM events WHERE ts>=?", (weekago,)).fetchone()[0]
        # 常开分类 / 常开源：从 val 字段统计（前端上报 cat/src 事件时把名称放 val）
        cats = c.execute("SELECT val, COUNT(*) n FROM events WHERE ev='cat' AND val<>'' GROUP BY val ORDER BY n DESC LIMIT ?", (topn,)).fetchall()
        srcs = c.execute("SELECT val, COUNT(*) n FROM events WHERE ev='src' AND val<>'' GROUP BY val ORDER BY n DESC LIMIT ?", (topn,)).fetchall()
        # 我的排名
        my_views = my_days = None
        rank_view = rank_day = None
        if did:
            r = c.execute("SELECT views,days FROM devices WHERE did=?", (did,)).fetchone()
            if r:
                my_views, my_days = int(r["views"]), int(r["days"])
                rank_view = c.execute("SELECT COUNT(*)+1 FROM devices WHERE views>?", (my_views,)).fetchone()[0]
                rank_day = c.execute("SELECT COUNT(*)+1 FROM devices WHERE days>? OR (days=? AND last_seen<COALESCE((SELECT last_seen FROM devices WHERE did=?),''))",
                                     (my_days, my_days, did)).fetchone()[0]
        # V8.1.26：全网人数、注册数、排名、热门分类/源仅作者账号可见。
        # 普通用户只拿自己的匿名个人数据，响应里不携带任何全网字段。
        author = bool(allow_global)
        out = {"my_views": my_views, "my_days": my_days}
        if author:
            out.update({
                "users": int(total), "accounts": int(accounts), "week_users": int(week_users),
                "total_seconds": int(secs or 0),
                "top_cats": [{"name": x["val"], "n": int(x["n"])} for x in cats],
                "top_srcs": [{"name": x["val"], "n": int(x["n"])} for x in srcs],
                "rank_view": rank_view, "rank_day": rank_day,
            })
        me = usage_me(did)
        out["me"] = me.get("me", {}) if me.get("ok") else {}
        return {"ok": True, "isAdmin": author, "stats": out}
    finally:
        try: c.close()
        except Exception: pass


# V8.1.14 启动优化：Windows 上所有子进程统一不弹控制台黑框。
# 以前 taskkill / netstat / certutil / powershell / 无头浏览器都会各自闪一个 cmd 框。
def _sub_hidden():
    if os.name != "nt":
        return {}
    return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)}


def _rotate_log():
    """日志超过 32MB 就轮转一次：450MB 的日志让每次 write 都变成磁盘大文件寻址。"""
    try:
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 32 * 1024 * 1024:
            bak = LOG_PATH + ".old"
            if os.path.exists(bak):
                os.remove(bak)
            os.replace(LOG_PATH, bak)
    except Exception:
        pass


# ---------------------------------------------------------------- 源清单

def S(sid, name, url, parser="auto", sel=None, count=30, enabled=True, note="", search="",
      cat="综合", alt=None, ghaxis="", ghgroup=""):
    return {"id": sid, "name": name, "url": url, "parser": parser, "sel": sel or {},
            "count": count, "enabled": enabled, "note": note, "search": search, "cat": cat,
            "alt": [str(a).strip() for a in (alt or []) if str(a or "").strip()][:5],
            "ghaxis": ghaxis, "ghgroup": ghgroup}


def split_cat(raw):
    """V8.0.2：一个源可以同时属于多个分类，源里的 cat 用逗号分隔（如「开源,资源」）
    V8.1.9：历史配置被反复 JSON 序列化污染（如 '["[\\'综合\\']"]'），这里先剥掉
    [] ' " \\ 等噪声字符再按逗号拆，保证「纯文字」分类名，兼容新旧两种写法。"""
    s = str(raw if raw is not None else "")
    for ch in "[]'\"\\":
        s = s.replace(ch, "")
    # V8.1.13：分隔符只认中英文逗号/分号——顿号「、」和斜杠是分类名的合法字符
    # （如「住房财富、家庭跨期资产配置」），之前被当分隔符拆开，改名一保存名字就被拆碎
    parts = re.split(r"[,，;；]+", s)
    out = []
    for p in parts:
        p = p.strip().strip(". ")[:CAT_MAX]
        if p and p not in out and p not in ("全部", "总排行", "地区新闻", "本地"):
            out.append(p)
    return out


def join_cat(raw):
    """把任意写法的分类字段规范成「主分类,次分类…」字符串"""
    cs = split_cat(raw)
    return ",".join(cs[:4]) if cs else "综合"


# 分类：综合 / 财经 / 娱乐 / 科技 / 社区 / 小说（M8.2：国际新闻、币圈整类下线）
# V8.1.2：「Agent」分类删除——4 个 Agent 竞技榜源并入「Skill榜」（用户 11-28 指定）
CATS = ["综合", "财经", "娱乐", "科技", "社区", "小说", "资源",
        "医学顶刊", "运动科学", "经济期刊", "开源", "推广", "科研基金", "github商店", "huggingface"]

CAT_MAX = 24          # V8.1.13：单个分类名最大长度（原 12 会截断「住房财富、家庭跨期资产配置」这类长名，改名看起来像没生效）
CAT_MAXN = 60         # 最多分类数


def norm_cats(raw, fallback=None):
    """清洗用户自定义分类：去空、去重、限长、限量；始终保证有「综合」。"""
    out = []
    if isinstance(raw, (list, tuple)):
        for c in raw:
            c = str(c or "").strip()[:CAT_MAX]
            if not c or c in ("全部", "总排行", "地区新闻", "本地"):
                continue
            if c not in out:
                out.append(c)
            if len(out) >= CAT_MAXN:
                break
    if not out:
        out = list(fallback or CATS)
    if "综合" not in out:
        out.insert(0, "综合")
    return out


_MIRROR = "https://tophub.today/n/"

DEFAULT_SOURCES = [
    S("baidu", "百度热搜", "https://top.baidu.com/board?tab=realtime", "baidu", note="百度实时热搜",
      search="https://www.baidu.com/s?wd={q}", cat="综合"),
    S("weibo", "微博热搜", "https://weibo.com/ajax/side/hotSearch", "weibo", note="官方接口 + 镜像兜底",
      search="https://s.weibo.com/weibo?q={q}", cat="娱乐"),
    S("zhihu", "知乎热榜", _MIRROR + "mproPpoq6O", "tophub", note="热榜镜像",
      search="https://www.zhihu.com/search?q={q}", cat="综合"),
    S("zhihudaily", "知乎日报", _MIRROR + "KMZd7VOvrO", "tophub",
      note="每日精选", search="https://www.zhihu.com/search?q={q}", cat="综合"),
    S("bilibili", "哔哩哔哩", "https://api.bilibili.com/x/web-interface/ranking/v2?rid=0&type=all",
      "bilibili", note="全站排行榜", search="https://search.bilibili.com/all?keyword={q}", cat="娱乐"),
    S("douyin", "抖音", _MIRROR + "DpQvNABoNE", "tophub", count=20, note="热点总榜",
      search="https://www.douyin.com/search/{q}", cat="娱乐"),
    S("toutiao", "今日头条", "https://www.toutiao.com/hot-event/hot-board/?origin=toutiao_pc",
      "toutiao", note="头条热榜", search="https://so.toutiao.com/search?keyword={q}", cat="综合"),
    S("qqnews", "腾讯新闻", "https://r.inews.qq.com/gw/event/hot_ranking_list?page_size=50",
      "qqnews", note="热点榜", search="https://so.html5.qq.com/page/real/search_news?docid=&query={q}", cat="综合"),
    S("ithome", "IT之家", "https://api.ithome.com/json/newslist/news", "ithome", note="最新资讯",
      search="https://so.ithome.com/s/{q}", cat="科技"),
    S("hupu", "虎扑", _MIRROR + "G47o8weMmN", "tophub", note="步行街热帖",
      search="https://search.hupu.com/search?q={q}", cat="娱乐"),
    S("douban_group", "豆瓣社区", _MIRROR + "WYKd6jdaPj", "tophub", note="小组讨论精选",
      search="https://www.douban.com/search?q={q}", cat="社区"),
    S("douban_movie", "豆瓣书影音", _MIRROR + "mDOvnyBoEB", "tophub", note="新片榜",
      search="https://search.douban.com/movie/subject_search?search_text={q}", cat="小说"),
    S("sspai", "少数派", "https://sspai.com/api/v1/article/index/page/get?limit=20&offset=0",
      "sspai", note="热门文章", search="https://sspai.com/search/post/{q}", cat="科技"),
    S("buzzing_zh", "Buzzing·中文导读", "https://www.buzzing.cc/zh-Hant/feed.json", "buzzing",
      count=30, note="国外媒体/社交热门的中文导读（官方 JSON Feed，无导航目录）", cat="综合,财经"),
    S("thepaper", "澎湃新闻", _MIRROR + "wWmoO5Rd4E", "tophub", note="热榜",
      search="https://www.thepaper.cn/searchResult?inpsearch={q}", cat="综合"),
    S("ifeng", "凤凰新闻", "https://www.ifeng.com/", "html",
      {"block": "div.index_news_list_p78su", "link": "a"},
      note="要闻", search="https://search.ifeng.com/sofeng/search.action?q={q}", cat="综合"),
    S("netease", "网易新闻", "https://news.163.com/", "html",
      {"link": "ul.newsdata_list a"},
      note="要闻", search="https://www.163.com/search?keyword={q}", cat="综合"),
    S("dapenti", "喷嚏网", "https://www.dapenti.com/", "html",
      {"block": "div.section-content", "link": "h3 a"},
      note="喷嚏图卦/资讯", search="https://www.dapenti.com/", cat="娱乐"),
    S("guancha", "观风闻", "https://www.guancha.cn/", "html",
      {"link": "h4.module-title a"},
      note="风闻社区", search="https://www.guancha.cn/search?q={q}", cat="综合"),
    S("52pojie", "吾爱破解", "https://www.52pojie.cn/forum.php?mod=forumdisplay&fid=16"
      "&filter=typeid&typeid=232", "52pojie", count=30,
      note="软件安全 › 精品软件区 › [Android]", 
      search="https://www.52pojie.cn/search.php?mod=forum&srchtxt={q}", cat="资源"),
    S("10jqka", "同花顺", "https://news.10jqka.com.cn/", "html",
      {"link": "span.arc-title a"},
      note="财经要闻", search="https://search.10jqka.com.cn/search?q={q}", cat="财经"),
    S("landian", "蓝点网", "https://www.landiannews.com/", "html",
      {"block": "article.post-list-main", "link": "h2 a"},
      note="科技资讯", search="https://www.landiannews.com/?s={q}", cat="科技"),
    S("appinn", "小众软件", "https://www.appinn.com/", "html",
      {"link": "h2.post-title a"},
      note="软件推荐", search="https://www.appinn.com/?s={q}", cat="科技"),
    S("huanqiu", "环球网", "https://www.huanqiu.com/", "html",
      {"block": "dl.thrnewslist dd", "link": "a"},
      note="要闻", search="https://www.huanqiu.com/search?q={q}", cat="综合"),
    S("gamersky", "游民星空", "https://www.gamersky.com/", "html",
      {"block": "li.li3", "link": "a"},
      note="游戏资讯", search="https://so.gamersky.com/all?s={q}", cat="娱乐"),
    S("oschina", "开源中国", "https://www.oschina.net/news", "html",
      {"block": "div.event", "link": "a"},
      note="开源资讯", search="https://www.oschina.net/search?scope=news&q={q}", cat="科技"),
    S("github", "GitHub今日上升", "https://github.com/trending?since=daily", "github",
      note="按今日新增 Star 排序", search="https://github.com/search?q={q}", cat="开源,资源"),
    S("dangdang", "当当图书榜",
      "http://bang.dangdang.com/books/bestsellers/01.00.00.00.00.00-recent7-0-0-1-1",
      "html", {"block": "ul.bang_list li", "link": "div.name a", "heat": "div.star"},
      count=20, note="近7日畅销榜", search="http://search.dangdang.com/?key={q}", cat="小说"),
    S("ifanr", "爱范儿", "https://www.ifanr.com/", "html",
      {"block": "div.article-item--list", "link": "h3 a"},
      note="科技资讯", search="https://www.ifanr.com/?s={q}", cat="科技"),
    S("d423", "423Down", "https://www.423down.com/", "d423", count=20, note="软件更新",
      search="https://www.423down.com/search/{q}", cat="资源"),
    S("ypojie", "易破解", "https://www.ypojie.com/", "ypojie", count=20, note="软件更新",
      search="https://www.ypojie.com/?s={q}", cat="资源"),
    S("cr173", "下载吧", "https://www.cr173.com/", "cr173", count=20, note="软件更新",
      search="https://so.cr173.com/?q={q}", cat="资源"),
    # V8.0.2：删除「微线报」（baicaio）、「虎嗅」、「Apifox API 中心」、「GoodNovel」、
    # 「Property Week」，并记入 REMOVED_SOURCES，老配置升级时一并清掉
    # V7.8.1：微信读书榜单页（https://weread.qq.com/#rank）是服务端渲染，无需登录即可拿到
    # 「大家都在读 / 近期热读」书单 —— 换成专用解析器后实测可抓 40+ 条
    S("weread", "微信读书·读书榜", "https://weread.qq.com/#rank",
      "weread", count=20, enabled=False, note="微信读书热门书单（实测可抓，建议开启）",
      search="https://weread.qq.com/", cat="小说"),
    S("tieba", "百度贴吧", _MIRROR + "Om4ejxvxEN", "tophub", note="热议榜",
      search="https://tieba.baidu.com/f/search/res?qw={q}", cat="社区"),
    S("xiaohongshu", "小红书", "https://www.xiaohongshu.com/explore", "html", {}, enabled=False,
      note="需登录态，建议在设置里换成自己的接口地址", cat="社区"),

    # ---------------- V3.2 新增：科技 ----------------
    S("juejin", "掘金", "https://api.juejin.cn/content_api/v1/content/article_rank?category_id=1&type=hot",
      "juejin", count=20, note="综合热榜", search="https://juejin.cn/search?query={q}", cat="科技"),
    S("ithome_rss", "IT之家·最新", "https://www.ithome.com/rss/", "rss", count=30,
      note="官方 RSS 实时资讯", search="https://www.ithome.com/search/?q={q}", cat="科技"),
    S("sspai_rss", "少数派·最新", "https://sspai.com/feed", "rss", count=20,
      note="官方 RSS", search="https://sspai.com/search/post/{q}", cat="科技"),
    # M5.7/V7.4：36氪热榜的 tophub 镜像已失效，改抓官方「快讯」页（云端实测 20 条）
    S("kr36_hot", "36氪·快讯", "https://www.36kr.com/newsflashes/", "html", count=20,
      note="36氪官方快讯流", search="https://www.36kr.com/search/articles/{q}", cat="科技"),
    # M5.7/V7.4：用户新增——百度热搜（云端实测 51 条）
    S("baidu_hot", "百度热搜", "https://top.baidu.com/board?tab=realtime", "html", count=20,
      note="百度实时热搜榜", search="https://www.baidu.com/s?wd={q}", cat="综合"),
    # M5.7/V7.4：用户新增——哔哩哔哩热门（官方 API，云端实测 20 条；「每周必看」接口有风控 -352 不可用）
    S("bili_hot", "哔哩哔哩·热门", "https://api.bilibili.com/x/web-interface/popular?ps=20",
      "json", count=20, note="B站综合热门视频", search="", cat="娱乐"),
    S("landian_rss", "蓝点网·最新", "https://www.landiannews.com/feed", "rss", count=20,
      note="官方 RSS", cat="科技"),

    # ---------------- V3.2 新增：财经 ----------------
    S("eastmoney", "东方财富", "https://finance.eastmoney.com/", "html", count=25,
      note="财经要闻", search="https://so.eastmoney.com/news/s?keyword={q}", cat="财经"),
    S("yicai", "第一财经", "https://www.yicai.com/api/ajax/getlatest?page=1&pagesize=20", "yicai",
      count=20, note="最新资讯", search="https://www.yicai.com/search?keys={q}", cat="财经"),
    S("jiemian", "界面新闻", "https://www.jiemian.com/lists/2.html", "html", count=25,
      note="财经频道", search="https://www.jiemian.com/search.html?keyword={q}", cat="财经"),
    S("sina_fin", "新浪财经", "https://finance.sina.com.cn/", "html", count=25,
      note="财经要闻", search="https://search.sina.com.cn/?q={q}", cat="财经"),

    # ---------------- V3.2 新增：娱乐 ----------------
    S("douban_movie_hot", "豆瓣·热门电影", "https://movie.douban.com/j/search_subjects"
      "?type=movie&tag=%E7%83%AD%E9%97%A8&sort=recommend&page_limit=20&page_start=0",
      "douban_movie", count=20, note="热门推荐", search="https://movie.douban.com/explore#!type=movie&q={q}",
      cat="娱乐", alt=["https://rsshub.rssforever.com/douban/movie/weekly|rss"]),
    S("douyin_ent", "抖音·娱乐榜", _MIRROR + "DpQvNABoNE", "tophub", count=20,
      note="娱乐热点", cat="娱乐"),
    S("bili_rss", "B站·热门", "https://api.bilibili.com/x/web-interface/ranking/v2?rid=0&type=all",
      "bilibili", count=30, note="排行榜", search="https://search.bilibili.com/all?keyword={q}",
      cat="娱乐"),
    S("ifeng_ent", "凤凰·娱乐", "https://ent.ifeng.com/", "html", count=20,
      note="娱乐资讯", cat="娱乐"),

    # ---------------- V3.2 新增：社区 ----------------
    S("v2ex", "V2EX·热门", "https://www.v2ex.com/api/topics/hot.json", "json", count=20,
      note="技术社区热帖（官方接口；部分地区直连不了可换自己的镜像）", search="https://www.google.com/search?q=site:v2ex.com+{q}", cat="社区"),

    S("tieba_hot", "贴吧·热议", _MIRROR + "Om4ejxvxEN", "tophub", count=20,
      note="热议榜", search="https://tieba.baidu.com/f/search/res?qw={q}", cat="社区"),
    S("hupu_bxj", "虎扑·步行街", _MIRROR + "G47o8weMmN", "tophub", count=20,
      note="步行街热帖", search="https://search.hupu.com/bxj?q={q}", cat="社区"),

    # ---------------- V3.2 新增：综合 ----------------
    S("chinanews_rss", "中国新闻网·滚动", "https://www.chinanews.com.cn/rss/scroll-news.xml",
      "rss", count=25, note="官方 RSS 滚动新闻", search="https://sou.chinanews.com.cn/search.do?q={q}",
      cat="综合"),
    S("thepaper_rss", "澎湃新闻·热榜", _MIRROR + "wWmoO5Rd4E", "tophub", count=25,
      note="热榜", search="https://www.thepaper.cn/searchResult?inpsearch={q}", cat="综合"),
    S("zaobao", "联合早报", "https://www.zaobao.com/realtime/china", "html", count=20,
      note="中国即时新闻", cat="综合"),

    # ---------------- V4.2 新增：股票财经 ----------------
    S("bloomberg", "彭博社", "https://news.so.com/ns?q=%E5%BD%AD%E5%8D%9A%E7%A4%BE&pn=1", "360news",
      count=20, note="经360新闻聚合（官网境外）", search="https://news.so.com/ns?q={q}", cat="财经"),
    S("taoguba", "淘股吧", "https://news.so.com/ns?q=%E6%B7%98%E8%82%A1%E5%90%A7&pn=1", "360news",
      count=20, note="经360新闻聚合（社区页JS渲染）", search="https://www.tgb.cn/search?type=news&keywords={q}", cat="财经"),
    S("gov_cn", "国务院文件", "https://www.gov.cn/", "html", count=20,
      note="中国政府网·国务院最新文件与要闻", search="https://sousuo.www.gov.cn/sousuo/search.shtml?code=17da70961a7&searchWord={q}", cat="财经"),
    S("sse_news", "上交所", "http://www.sse.com.cn/", "sse", count=20,
      note="新闻发布会与公告", search="http://query.sse.com.cn/search/portalSearch.do?keyword={q}", cat="财经"),
    S("modelscope", "ModelScope模型榜", "https://modelscope.cn/api/v1/dolphin/models", "modelscope",
      count=30, note="魔搭社区·热门模型", search="https://modelscope.cn/models?name={q}", cat="Skill榜"),
    S("sputnik", "卫星通讯社·中国", "https://sputniknews.cn/china/", "html", count=20,
      note="俄罗斯卫星通讯社中文版", search="https://sputniknews.cn/search/?query={q}", cat="财经"),

    # ---------------- 小说排行（国内 + 海外网文/电子书） ----------------
    S("nov_shuqi", "七猫小说排行", "https://www.qimao.com/paihang/", "html", count=25,
      note="七猫免费小说·排行榜（书旗官网为JS渲染抓不到，用七猫代替）", search="", cat="小说"),
    S("nov_weread", "纵横小说排行", "https://www.zongheng.com/rank/", "html", count=25,
      note="纵横中文网·排行榜（微信读书为JS渲染抓不到，用纵横代替）", search="", cat="小说"),
    S("nov_fanqie", "番茄小说排行", "https://fanqienovel.com/api/rank/list?rank_type=1", "fanqie", count=25,
      note="番茄免费小说·排行榜（走官方接口；网页版文字是字体加密的）", search="", cat="小说"),
    S("nov_fanshu", "帆书热门", "https://www.dushu365.com", "html", count=25,
      note="帆书（原樊登读书）·热门好书", search="", cat="小说"),
    S("nov_dangdang", "当当网排行", "http://bang.dangdang.com/books/bestsellers/01.00.00.00.00.00-recent7-0-0-1-1", "html",
      sel={"block": "ul.bang_list li", "link": "div.name a", "heat": "div.star"}, count=25,
      note="当当·畅销热卖榜（近7日）", search="http://search.dangdang.com/?key={q}", cat="小说"),
    S("nov_wattpad", "Wattpad", "https://www.wattpad.com", "html", count=25,
      note="全球最大社交网文（青春/言情/同人）", search="https://www.wattpad.com/search/{q}", cat="小说"),

    S("nov_tapas", "Tapas", "https://tapas.io", "html", count=25,
      note="都市/奇幻/浪漫连载", search="https://tapas.io/search?query={q}", cat="小说"),
    S("nov_ao3", "AO3 同人", "https://archiveofourown.org", "html", count=25,
      note="Archive of Our Own 同人创作大站", search="https://archiveofourown.org/works/search?work_search[query]={q}", cat="小说"),
    # Kindle Vella（亚马逊 2025 年已停运）与 XinXii（站点改版后无可提取的图书列表）
    # 已从内置源移除；老用户配置里保留的不受影响。
    S("nov_smashwords", "Smashwords", "https://www.smashwords.com", "html", count=25,
      note="独立作者电子书分发", search="https://www.smashwords.com/search/?query={q}", cat="小说"),
    # 豆瓣·热门小组（403 反爬）、WebNovel（403）、古登堡计划（503 反爬）已删，见 REMOVED_SOURCES
    S("nov_overdrive", "OverDrive / Libby", "https://overdrive.com", "html", count=25,
      note="图书馆借阅电子书", search="", cat="小说"),
    S("nov_foxnovel", "FoxNovel", "https://www.foxnovel.com", "html", count=25,
      note="海外多语种网文", search="", cat="小说"),

    # ---------------- Agent（AI 智能体/模型竞技榜，M4.6 用户指定） ----------------
    S("agent_aiclub", "AI·Club Agent 榜", "https://www.ai-club.cn/rank/arena/agent", "html", count=20,
      note="AI Club 竞技场·Agent 排行（Elo 分）", search="", cat="Skill榜"),
    S("agent_aitnt", "AITNT Agent 排行", "https://www.aitntnews.com/arena/agent/", "html", count=20,
      note="AI TNT News·Agent 竞技场", search="", cat="Skill榜"),
    S("agent_atease", "临境 Arena Agent 榜", "https://arena.atease.dev/agent/", "html", count=25,
      note="临境竞技场·Agent 模型排行", search="", cat="Skill榜"),
    S("app_seadata", "SeaData Google Play 榜", "https://www.seadata.ai/rankings/google-play", "html", count=25, enabled=False,
      note="动态渲染且榜单需登录，暂无法抓取", search="", cat="科技"),
    S("app_socialpeta", "SocialPeta Google Play 榜", "https://socialpeta.com/zh/downloads-revenue-charts/google-play/apps", "html", count=30,
      note="Google Play 应用下载/收入榜", search="", cat="财经"),
    # V7.8.1：微软商店换到「Top free apps」分类页（服务端渲染），实测可抓 23 条应用名
    S("app_msstore", "微软商店热门应用", "https://apps.microsoft.com/store/category/Productivity?hl=zh-CN&gl=CN", "html", count=25, enabled=False,
      note="Top Free 应用下载榜（实测可抓，建议开启）", search="", cat="科技"),
    S("autohome_rank", "汽车之家销量榜", "https://www.autohome.com.cn/rank/1/", "autohome", count=20,
      note="车系月销榜（销量为热度）", search="https://so.autohome.com.cn/z?q={q}", cat="综合"),
    S("stats_gov", "国家统计局·数据发布", "https://www.stats.gov.cn/sj/zxfb/", "stats", count=30,
      note="首页›数据›数据发布（新闻标题）", search="https://so.stats.gov.cn/search?q={q}", cat="财经"),
    S("chinanews_site", "中国新闻网", "https://www.chinanews.com.cn/", "html",
      sel={"block": "div.rdph-list li", "link": "a"}, count=25,
      note="中新热榜", search="https://sou.chinanews.com.cn/search.do?q={q}", cat="综合"),
    S("cctv_news", "央视网新闻", "https://news.cctv.com/2019/07/gaiban/cmsdatainterface/page/news_1.jsonp?cp=1", "jsonp", count=30,
      note="央视网·要闻（官方接口）", search="https://search.cctv.com/search.php?qtext={q}", cat="综合"),
    S("chinacom_news", "中国网·要闻", "http://news.china.com.cn/node_7247300.htm", "html", count=30,
      note="国家重点新闻网站·要闻", search="http://search.china.com.cn/search?q={q}", cat="综合"),

    S("sucaizy", "素材资源", "https://www.sucaizy.com/", "sucaizy", count=20,
      note="最新发布·软件与素材资源", search="https://www.sucaizy.com/?s={q}", cat="资源"),
    S("guohe", "果核剥壳", "https://www.ghxi.com/feed", "rss", count=15,
      note="果核剥壳·绿色软件/破解资源更新", search="https://www.ghxi.com/?s={q}", cat="资源"),
    # V8.0.22：HuggingFace 两个榜（同站不同榜，互不影响其他源）
    S("hf_trending", "HuggingFace上升榜", "https://huggingface.co/api/models?sort=trendingScore&direction=-1&limit=30",
      "hf_trending", count=30, note="HF·上升榜（trendingScore 官方榜序，需本机代理）",
      search="https://huggingface.co/models?search={q}", cat="资源"),
    S("oscar_films", "奥斯卡·历届最佳影片", "", "oscar", count=98,
      note="第1届(1927/28)至第98届(2025)历届最佳影片（内置数据，离线可用）", search="", cat="娱乐"),

    # ---------------- 综合 · 票房 ----------------
    # M5.2/V6.9：piaofang.maoyan.com 是 JS 渲染的空壳页，本机与云端都取不到列表；
    # 换成猫眼主站「正在热映」列表页（静态 HTML，云端实测 18 条，含类型/主演/上映时间）
    S("maoyan_box", "猫眼·正在热映", "https://www.maoyan.com/films?showType=2", "html",
      count=20, note="猫眼电影·正在热映（含类型/主演/上映时间）", search="", cat="娱乐"),
    # M5.2/V6.9：淘票票「正在热映」列表（云端实测 93 条，带评分/导演/主演）——票房位可用替代
    S("taopiaopiao", "淘票票·正在热映", "https://www.taopiaopiao.com/showList.htm?cn=310100",
      "html", count=20, note="淘票票·正在热映（上海站，含评分/导演/主演）",
      search="", cat="娱乐"),
    # M5.2/V6.9：BoxOfficeMojo 全球票房总榜（云端实测 99 条，英文原始榜位）
    S("bom_chart", "BoxOfficeMojo·全球票房榜",
      "https://www.boxofficemojo.com/chart/top_lifetime_gross/", "html", count=20,
      note="BoxOfficeMojo 全球票房总榜（英文）", search="", cat="娱乐"),
]

# ---------------------------------------------------------------- M8.1：下线源与默认顺序
# 用户要求三端移除的源：已从清单剔除，同时会从用户旧配置里彻底删掉
REMOVED_SOURCES = (
    "zhihudaily",        # 知乎日报
    "36kr",              # 36氪
    "kr36_hot",          # 36氪·快讯
    "thepaper_rss",      # 澎湃新闻·热榜
    "douban_group",      # 豆瓣社区
    "douban_movie",      # 豆瓣书影音
    # M8.2：用户要求三端整类下线「国际新闻」「币圈」
    "intl_cnn", "intl_nyt", "intl_trends24", "intl_youtube", "intl_wapo",
    "intl_wsj", "intl_abcus", "intl_bbc", "intl_guardian", "intl_reuters",
    "intl_telegraph", "intl_economist", "intl_cbc", "intl_globemail", "intl_ctv",
    "intl_abcau", "intl_aus", "intl_newscomau", "intl_cna", "intl_straits",
    "intl_dw", "intl_lemonde",
    "cry_coindesk", "cry_cointelegraph", "cry_cryptopanic", "cry_theblock",
    "cry_decrypt", "cry_newsbtc", "cry_beincrypto",
    # M8.3：用户点名的 10 个源一并下线
    "agent_apirank", "nov_reedsy", "nov_feedbooks", "nov_novelcat", "nov_bnnoook",
    # M8.4：用户要求删掉「抓不到/已失效」的 34 个源（原名 _DEAD_SRC 清单 + 国务院新闻办）
    "scio_gov",
    "sourceforge_blog", "codeberg",
    "nmjc", "zhnk", "zhwk", "zhped", "zhbl", "zhcv", "zhjh", "zhsj", "yiigle",
    "pkuyxb", "fduyxb", "scuyxb", "sysuyxb", "hjmun", "hjkd",
    "scichina_life", "pumc", "wanfang_med", "cnki_med",
    "cjsm_cn", "sportinfo",
    "ceq", "iwec", "cqte", "cjryj",
    "gitlab", "gitee", "gitcode", "coding", "osdn", "launchpad",
    # M9.1：整类下线的 5 个分类 + 点名删除的 27 个实测失败源
    "macro_xinhua", "ind_miit",     # M9.1：把目录/源名当新闻标题抓（实测）
    "agri_spkx",
    "agri_zuowu",
    "ai_baai",
    "auto_autocar",
    "brand_36kr",
    "brand_chinagoods",
    "brand_digitaling",
    "brand_huxiu",
    "brand_iyiou",
    "brand_kuaibao",
    "brand_prn",
    "brand_retailplanet",
    "brand_star",
    "brand_wgsn",
    "chem_cuihua",
    "chem_ranliao",
    "cross_100ec",
    "cross_amz123",
    "cross_chwang",
    "cross_cifnews",
    "cross_crunchbase",
    "cross_dny123",
    "cross_gd",
    "cross_mjzj",
    "cross_singlewindow",
    "cross_wto",
    "cs_scichina",
    "hist_behistorical",
    "ind_huxiu",
    "ind_iyiou",
    "law_fsyj",
    "mat_gsytb",
    "pharm_cjnc",
    "pharm_zgyxzz",
    "pharm_zyyl",
    "phil_ajs",
    "phil_ars",
    "phil_cssn",
    "phil_ethics",
    "phil_jp",
    "phil_pr",
    "phil_soc",
    "phil_whz",
    "phil_xsj",
    "phil_zxyj",
    "phys_inspire",
    "psy_nps",
    "psy_science",
    "pub_xdyfyx",
    "pub_zhyfyx",
    "real_jsb",
    "space_avic",
    "space_breakingdefense",
    "space_casc",
    "space_casic",
    "space_cmse",
    "space_cnsa",
    "space_dsti",
    "space_news",
    "space_norinco",
    "space_spacenews",
    "sport_bbc",
    "sport_cctv5",
    "sport_daily",
    "sport_dongqiudi",
    "sport_espn",
    "sport_gov",
    "sport_hupu",
    "sport_olympics",
    "sport_skysports",
    "sport_zhibo8",
    # M9.2：用户实测抓取失败清单（11-17）：反爬 403/412/503 或站点失效；能换通道的已换，换不了的 36 个删除
    "auto_autonews",
    "bio_cbes",
    "bio_europepmc",
    "bio_sciencedirect",
    "chem_hgxb",
    "cs_joc",
    "douban_group_hot",
    "energy_powertech",
    "energy_rew",
    "energy_sgcc",
    "energy_solar",
    "env_ecology",
    "hist_research",
    "hist_shorpy",
    "law_fxyj",
    "law_xzfx",
    "law_zwfx",
    "mat_pmse",
    "neuro_cjnd",
    "neuro_nsr",
    "nov_gutenberg",
    "nov_webnovel",
    "pharm_cnj",
    "phys_astro",
    "psy_progress",
    "psy_psychonomic",
    "real_crb",
    "real_jijiantong",
    "urban_lalavista",
    "urban_planning",
    "urban_upf",
    "vc_dealroom",
    "vc_itjuzi",
    "vc_lieyun",
    "vc_pencil",
    # V7.9.14：用户要求删除「产业赛道」分类及其下全部新闻源（国资委迁入宏观政策，不在此列）
    "ind_yicai",
    "ind_caixin",
    "ind_cnii",
    "ind_36kr",
    "ind_techcrunch",
    "ind_mit",
    "bmj",   # V8.0.0：The BMJ 英国医学杂志，用户点名删除
    # V8.0.2：用户点名删除的 5 个源
    "huxiu", "baicaio", "nov_goodnovel", "agent_apifox", "real_propertyweek",
    # V8.1.4：用户 11-28 点名删除的 16 个源（三端下线，老配置一并清除）
    "skill_vibecodes",        # Agent Skills 周榜
    "skill_best100",          # Best Agent Skills 综合榜
    "skill_best_official",    # Best Agent Skills 官方技能榜
    "skill_best_rising",      # Best Agent Skills 新星榜
    "skill_openskills_tr",    # Open Skills 本周增长榜
    "skill_devsly_week",      # DevSly 本周上升榜
    "skill_skillhub_api",     # 腾讯 SkillHub Open API
    "skill_skillhub_dl",      # 腾讯 SkillHub 技能列表
    "skill_continue",         # Continue.dev 版本发布
    "skill_cursor",           # Cursor 更新日志
    "skill_deepseek",         # DeepSeek 官方新闻
    "ai_openreview",          # OpenReview
    "ai_mit",                 # MIT Tech Review
    "lwn",                    # LWN 内核周报
    "atlassian_blog",         # Atlassian（Bitbucket）动态
    "bio_geneng",             # GEN 生物技术
)

# M8.2：整类下线的分类（源按分类一并清掉，老配置里的分类名也会被摘除）
DROP_CATS = ("国际新闻", "币圈", "医疗期刊", "航天军工", "消费品牌", "跨境出海", "体育赛事",
             "哲学社会刊", "产业赛道",   # V8.0.0：产业赛道整类下线（国资委迁入宏观政策）
             "Agent",                    # V8.1.2：Agent 分类删除，4 源并入 Skill榜（用户 11-28 指定）
             "楼市基建")                 # V8.1.8：楼市基建分类删除（用户 12-01 指定）


def strip_drop_cats(cats):
    """剔掉已整类下线的分类名：老配置、旧客户端回传、云端同步都可能把它们带回来"""
    return [c for c in (cats or []) if str(c or "").strip() not in DROP_CATS]

# 默认源顺序：决定侧边栏、看板、总排行里各源出现的先后（未列出的保持原有相对顺序）
SOURCE_ORDER = ["toutiao",
    "gov_cn",
    "zaobao",
    "baidu",
    "weibo",
    "chinanews_site",
    "chinacom_news",
    "huanqiu",
    "qqnews",
    "sucaizy",
    "github",
    "hf_trending",
    "hf_models",
    "bom_chart",
    "ithome_rss",
    "10jqka",
    "bloomberg",
    "thepaper",
    "zhihu",
    "ifeng_ent",
    "bili_hot",
    "douyin",
    "ithome",
    "umwlybe33",
    "bilibili",
    "netease",
    "guancha",
    "ifeng",
    "xiaohongshu",
    "douyin_ent"]

DEFAULT_SOURCES = [s for s in DEFAULT_SOURCES if s["id"] not in REMOVED_SOURCES]
_SRC_RANK = {sid: i for i, sid in enumerate(SOURCE_ORDER)}
DEFAULT_SOURCES.sort(key=lambda s: _SRC_RANK.get(s["id"], len(SOURCE_ORDER)))


# ---------------------------------------------------------------- 期刊 / 开源（M5.0）
# 付费墙期刊站（NEJM/Lancet/JAMA/Nature 系/Elsevier 系）几乎都挡爬虫，
# 统一走 Crossref 公开元数据取「该刊最新发表的论文」；能拿到 RSS 的优先用 RSS（更及时）。
# M5.2/V6.9：带 mailto 进 Crossref「礼貌池」，云端批量抓 12 个期刊源的 429 明显缓解
CROSSREF_API = ("https://api.crossref.org/journals/%s/works"
                "?rows=20&sort=published&order=desc"
                "&select=title,DOI,published,published-online,issued"
                "&mailto=rebang-helper@outlook.com")

# (id, 显示名, ISSN, 分类)
_JOURNALS = [
    # ---- 国际医学顶刊 ----
    ("nejm", "NEJM 新英格兰医学杂志", "0028-4793", "医学顶刊"),
    ("lancet", "The Lancet 柳叶刀", "0140-6736", "医学顶刊"),
    ("jama", "JAMA 美国医学会杂志", "0098-7484", "医学顶刊"),
    # V7.9.14：「The BMJ 英国医学杂志」按用户要求删除
    ("natmed", "Nature Medicine 自然·医学", "1546-170X", "医学顶刊"),
    ("cellmed", "Cell Reports Medicine", "2666-3791", "医学顶刊"),
    ("annintmed", "Annals of Internal Medicine", "0003-4819", "医学顶刊"),
    ("circulation", "Circulation 循环", "0009-7322", "医学顶刊"),
    ("gastro", "Gastroenterology 胃肠病学", "0016-5085", "医学顶刊"),
    ("blood", "Blood 血液学", "0006-4971", "医学顶刊"),
    # ---- 运动科学（国际） ----
    ("ajsm", "AJSM 美国运动医学杂志", "0363-5465", "运动科学"),
    ("msse", "MSSE 运动医学与科学", "0195-9131", "运动科学"),
    ("sportsmed", "Sports Medicine 运动医学综述", "0112-1642", "运动科学"),
    ("jospt", "JOSPT 骨科与运动物理治疗", "1938-1344", "运动科学"),
    ("kssta", "KSSTA 膝外科学与运动创伤", "0942-2056", "运动科学"),
    ("cjsm", "CJSM 临床运动医学", "1050-642X", "运动科学"),
    ("jat", "J Athletic Training", "1062-6050", "运动科学"),
    # ---- 经济期刊（国际顶刊） ----
    ("aer", "AER 美国经济评论", "0002-8282", "经济期刊"),
    ("qje", "QJE 经济学季刊", "0033-5533", "经济期刊"),
    ("jpe", "JPE 政治经济学杂志", "0022-3808", "经济期刊"),
    ("econometrica", "Econometrica 计量经济学", "1468-0262", "经济期刊"),
    ("restud", "REStud 经济研究评论", "1467-937X", "经济期刊"),
    ("rfs", "RFS 金融研究评论", "1465-7368", "经济期刊"),
]
for _sid, _nm, _issn, _cat in _JOURNALS:
    DEFAULT_SOURCES.append(S(
        _sid, _nm, CROSSREF_API % _issn, "crossref", count=20,
        note="最新论文 · Crossref 元数据（付费墙站也能取到标题）", cat=_cat))


# RSS / API 类（实测可抓，默认开启）
DEFAULT_SOURCES += [
    S("pubmed", "PubMed 文献检索", "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
      "?db=pubmed&term=%22journal+article%22%5Bpt%5D&retmax=20&sort=pub_date&retmode=json",
      "pubmed", count=20, note="PubMed 最新收录的期刊论文（E-utilities）", cat="医学顶刊"),

    S("bjsm_rss", "BJSM 英国运动医学杂志", CROSSREF_API % "0306-3674", "crossref",
      count=20, note="全球最权威运动医学刊 · 官网 RSS 已失效，改走 Crossref 元数据", cat="运动科学"),
    S("jsms", "JSMS 运动科学与医学", "https://rss.sciencedirect.com/publication/science/14402440",
      "rss", count=20, note="澳大利亚运动医学 · Elsevier RSS", cat="运动科学"),
    S("ptsport", "Physical Therapy in Sport",
      "https://rss.sciencedirect.com/publication/science/1466853X", "rss", count=20,
      note="Elsevier RSS", cat="运动科学"),
    S("carm", "中国康复医学杂志", "http://www.carm.org.cn/", "auto", count=20,
      note="国内康复医学核心刊（HTML 列表页）", cat="运动科学"),

    S("jfe", "JFE 金融经济学", "https://rss.sciencedirect.com/publication/science/0304405X",
      "rss", count=20, note="Elsevier RSS", cat="经济期刊"),
    S("jpube", "J Public Economics", "https://rss.sciencedirect.com/publication/science/00472727",
      "rss", count=20, note="Elsevier RSS", cat="经济期刊"),
    S("jde", "J Development Economics", "https://rss.sciencedirect.com/publication/science/03043878",
      "rss", count=20, note="Elsevier RSS", cat="经济期刊"),
    S("jie", "J International Economics", "https://rss.sciencedirect.com/publication/science/00221996",
      "rss", count=20, note="Elsevier RSS", cat="经济期刊"),
    S("mwm", "管理世界", "http://www.mwm.net.cn/", "auto", count=20,
      note="CSSCI 权威刊（HTML 列表页）", cat="经济期刊"),

    S("oschina_news", "开源中国·资讯", "https://www.oschina.net/news/rss", "rss", count=20,
      note="OSCHINA 官方资讯 RSS", search="https://www.oschina.net/search?scope=news&q={q}",
      cat="开源"),
    # M5.2/V6.9：SourceForge 官方博客被 Cloudflare 挡（云端 403），换成三个云端实测可通的替代
    S("github_blog", "GitHub Blog", "https://github.blog/feed/", "rss", count=15,
      note="GitHub 官方博客（云端实测 10 条）", search="", cat="开源"),
    S("phoronix", "Phoronix 硬件开源", "https://www.phoronix.com/rss.php", "rss", count=20,
      note="Phoronix Linux 硬件/驱动资讯（云端实测 32 条）", search="", cat="开源"),
    S("gitea_blog", "Gitea 发布", "https://blog.gitea.io/index.xml", "rss", count=15,
      note="轻量自建 Git 平台版本动态", cat="开源"),
    # V8.0.22：HuggingFace 模型下载量榜（开源分类；上升榜在「资源」分类）
    S("hf_models", "HuggingFace模型榜", "https://huggingface.co/api/models?sort=downloads&direction=-1&limit=30",
      "hf_models", count=30, note="HF·按下载量排行（官方接口，需本机代理）",
      search="https://huggingface.co/models?search={q}", cat="开源"),
]

# ---------------------------------------------------------------- 学术期刊官网（V7.9.3）
# 用户点名要的「经济期刊」补充源：不是热榜站，要的是当期目录 / 最新论文 / 通知公告里的
# 文章题目，按网站自己的发布时间排序（不按热度、不按点击）。
DEFAULT_SOURCES += [
    S("econ_iwep", "世界经济与政治研究所", "http://ejournaliwep.cssn.cn/", "iwep", count=20,
      note="最新文章（《世界经济》《国际经济评论》等），按发布时间排序", cat="经济期刊"),
    S("econ_erj", "经济研究", "https://api.ajcass.com/api/SiteWebApi/GetCurrentPeriod"
      "?JournalID=201803050001", "ajcass", count=20,
      note="当期目录（官方接口，含卷期与作者），按当期目录顺序", cat="经济期刊",
      search="https://erj.ajcass.com/"),
    S("econ_jryj", "金融研究", "http://www.jryj.org.cn/CN/1002-7246/current.shtml", "jryj", count=20,
      note="当期目录（含出版日期），只取文章题目", cat="经济期刊"),
    S("econ_cie", "中国工业经济", "https://ciejournal.ajcass.com/", "cie", count=20,
      note="当期目录（文章页），只取文章题目", cat="经济期刊"),
    S("econ_cfrn", "金融学术（CFRN）", "https://www.cfrn.com.cn/lw/index.html", "cfrn", count=20,
      note="「最新论文」栏目文章", cat="经济期刊"),
    S("econ_nopss", "哲学社会科学·通知公告",
      "http://www.nopss.gov.cn/GB/219469/index.html", "nopss", count=20,
      note="通知公告栏目，按发布时间倒序", cat="经济期刊"),
    S("econ_gjjryj", "国际金融研究", "http://www.gjjryj.org.cn/CN/home", "gjjryj", count=20,
      note="最新当期目录（含年/期），只取中文标题", cat="经济期刊"),
    # 以下 2 个站是纯前端 / JS 人机校验：改用本机浏览器内核渲染后取内容（V7.9.6）
    S("econ_las", "智能制造·智库报告",
      "https://portal.las.ac.cn/reportFront/reportForIndustry?serverId=45", "las", count=20,
      note="中科院文献情报中心智库报告（浏览器渲染抓取，按时间倒序）", cat="经济期刊"),
    S("econ_nstl", "全球产业统计（NSTL）", "https://nstl.facisp.cn/", "nstl", count=20,
      note="NSTL 产业统计·资源推荐（数据看板站，条目为馆藏报告）", cat="经济期刊"),
    S("econ_kd", "国家自然科学基金·成果检索（经济）",
      "https://kd.nsfc.cn/resultSearchList?s=%E7%BB%8F%E6%B5%8E", "kd",
      count=20, note="基金成果题录（走站点检索接口，按发表年份倒序）", cat="经济期刊"),
    S("econ_kd_re", "国家自然科学基金·成果检索（房地产）",
      "https://kd.nsfc.cn/resultSearchList?s=%E6%88%BF%E5%9C%B0%E4%BA%A7", "kd", count=20,
      note="基金成果题录（走站点检索接口，按发表年份倒序）", cat="经济期刊"),
    S("econ_sci_jr", "SciEngine 检索·金融",
      "https://www.sciengine.com/plat/search?queryField_a=%E9%87%91%E8%9E%8D", "sci", count=20,
      note="SciEngine 检索结果（走站点检索接口，按出版日期倒序）", cat="经济期刊"),
    S("econ_sci_jj", "SciEngine 检索·经济",
      "https://www.sciengine.com/plat/search?queryField_a=%E7%BB%8F%E6%B5%8E", "sci", count=20,
      note="SciEngine 检索结果（走站点检索接口，按出版日期倒序）", cat="经济期刊"),
    S("econ_sci_sy", "SciEngine 检索·商业",
      "https://www.sciengine.com/plat/search?queryField_a=%E5%95%86%E4%B8%9A", "sci", count=20,
      note="SciEngine 检索结果（走站点检索接口，按出版日期倒序）", cat="经济期刊"),
    # V8.0.17：研究台 5 个主题词的期刊检索（同一站点、同一解析器，独立 5 个词）
    S("econ_sci_jtjj", "SciEngine·家庭经济",
      "https://www.sciengine.com/plat/search?queryField_a=%E5%AE%B6%E5%BA%AD%E7%BB%8F%E6%B5%8E", "sci", count=20,
      note="期刊论文检索（研究台「家庭经济」定向通道）", cat="经济期刊"),
    S("econ_sci_xwjj", "SciEngine·行为经济",
      "https://www.sciengine.com/plat/search?queryField_a=%E8%A1%8C%E4%B8%BA%E7%BB%8F%E6%B5%8E", "sci", count=20,
      note="期刊论文检索（研究台「行为经济」定向通道）", cat="经济期刊"),
    S("econ_sci_yljr", "SciEngine·养老金融",
      "https://www.sciengine.com/plat/search?queryField_a=%E5%85%BB%E8%80%81%E9%87%91%E8%9E%8D", "sci", count=20,
      note="期刊论文检索（研究台「养老金融」定向通道）", cat="经济期刊"),
    S("econ_sci_zfcf", "SciEngine·住房财富",
      "https://www.sciengine.com/plat/search?queryField_a=%E4%BD%8F%E6%88%BF%E8%B4%A2%E5%AF%8C", "sci", count=20,
      note="期刊论文检索（研究台「住房财富」定向通道）", cat="经济期刊"),
    S("econ_sci_ylbz", "SciEngine·养老保障体系",
      "https://www.sciengine.com/plat/search?queryField_a=%E5%85%BB%E8%80%81%E4%BF%9D%E9%9A%9C%E4%BD%93%E7%B3%BB", "sci", count=20,
      note="期刊论文检索（研究台「养老保障体系」定向通道）", cat="经济期刊"),
]

# ---------------------------------------------------------------- V8.0.18：选题雷达 · 26 本期刊源
# 规格书第七章的清单，全部挂到「经济期刊」分类；同时作为「选题雷达」的期刊库
# （等级 → 推送优先级，语言 → 走中文还是英文词库，feed → 抓取方式）。
# feed 形态：("crossref", ISSN) / ("ajcass2", JournalID) / ("ajcassmag", 站点) /
#           ("cnki", 门户) / ("magtech", 当期目录) / ("isc", 页面) / ("none", 说明)
_RADAR_JOURNALS_SEED = [
    ("jmcb", "Journal of Money, Credit and Banking", "国际领域权威", "en", "0022-2879",
     "https://onlinelibrary.wiley.com/journal/15384616", ("crossref", "0022-2879"),
     "家庭债务、信贷约束、货币政策如何穿透到居民资产负债表"),
    ("riw", "Review of Income and Wealth", "国际领域权威", "en", "0034-6586",
     "https://onlinelibrary.wiley.com/journal/00346586", ("crossref", "0034-6586"),
     "财富分布测量方法（含住房资产口径）"),
    ("jei", "The Journal of Economic Inequality", "国际领域刊", "en", "1569-1721",
     "https://link.springer.com/journal/10888", ("crossref", "1569-1721"),
     "家庭净资产 / 财富不平等，常与住房财富、养老金资产合并分析"),
    ("cmjj", "财贸经济", "国内权威", "zh", "",
     "https://cmjj.ajcass.com/", ("ajcass2", "20160121001"),
     "家庭金融、个人养老金、养老消费的实证多"),
    ("tjyj", "统计研究", "国内权威", "zh", "",
     "https://tjyj.cbpt.cnki.net/portal", ("cnki", "https://tjyj.cbpt.cnki.net/portal"),
     "家庭资产配置、微观调查数据处理方法"),
    ("jjxdt", "经济学动态", "国内权威", "zh", "",
     "https://jjxdt.ajcass.com/", ("ajcass2", "201903080001"),
     "前沿综述为主，快速摸清一个议题的学术脉络"),
    ("jep", "Journal of Economic Psychology", "国际领域权威", "en", "0167-4870",
     "https://www.sciencedirect.com/journal/journal-of-economic-psychology/articles-in-press",
     ("crossref", "0167-4870"), "风险认知、储蓄动机、金融素养的心理机制"),
    ("jbf", "Journal of Behavioral Finance", "国际领域刊", "en", "1542-7560",
     "https://www.tandfonline.com/toc/hbhf20/current", ("crossref", "1542-7560"),
     "投资者与市场行为，行为偏差的测度方法"),
    ("jbee", "Journal of Behavioral and Experimental Economics", "国际领域刊", "en",
     "2214-8043",
     "https://www.sciencedirect.com/journal/journal-of-behavioral-and-experimental-economics/articles-in-press",
     ("crossref", "2214-8043"), "助推、默认选项、实验设计"),
    ("jebo", "Journal of Economic Behavior & Organization", "国际权威", "en", "0167-2681",
     "https://www.sciencedirect.com/journal/journal-of-economic-behavior-and-organization/articles-in-press",
     ("crossref", "0167-2681"), "行为经济学综合主阵地，家庭决策、偏好异质性"),
    ("jpef", "Journal of Pension Economics & Finance", "国际领域权威", "en", "1474-7472",
     "https://www.cambridge.org/core/journals/journal-of-pension-economics-and-finance/listing",
     ("crossref", "1474-7472"), "本方向唯一对口的国际专刊，建议最高优先级"),
    ("shbzyj", "社会保障研究", "国内权威", "zh", "",
     "https://csss.whu.edu.cn/list.jsp?urltype=tree.TreeTempUrl&wbtreeid=1421",
     ("none", "官网目录页由 JS 渲染，暂不自动抓取；点标题可直达目录"),
     "武大社保中心主办，企业年金、养老保险基金、养老储蓄密集"),
    ("shbzpl", "社会保障评论", "国内权威", "zh", "",
     "https://sbpl.cbpt.cnki.net/portal", ("cnki", "https://sbpl.cbpt.cnki.net/portal"),
     "制度与政策取向强，养老保障体系章节的政策依据"),
    ("bxyj", "保险研究", "国内权威", "zh", "",
     "https://www.isc-org.cn/qkzz/index.jhtml",
     ("isc", "https://www.isc-org.cn/qkzz/index.jhtml"),
     "商业养老保险、长期护理保险、保险参与行为"),
    ("rkyj", "人口研究", "国内顶刊", "zh", "",
     "https://rkyj.ruc.edu.cn/CN/1000-6087/current.shtml",
     ("magtech", "https://rkyj.ruc.edu.cn/CN/1000-6087/current.shtml"),
     "老龄化、退休行为、代际支持，养老储蓄情景设定"),
    ("jhe", "Journal of Housing Economics", "国际领域权威", "en", "1051-1377",
     "https://www.sciencedirect.com/journal/journal-of-housing-economics/articles-in-press",
     ("crossref", "1051-1377"), "住房经济学对口专刊：房价、住房资产、财富效应"),
    ("ree", "Real Estate Economics", "国际领域权威", "en", "1080-8620",
     "https://onlinelibrary.wiley.com/journal/15406229", ("crossref", "1080-8620"),
     "AREUEA 会刊，住房与城市经济、房地产金融"),
    ("rsue", "Regional Science and Urban Economics", "国际权威", "en", "0166-0462",
     "https://www.sciencedirect.com/journal/regional-science-and-urban-economics/articles-in-press",
     ("crossref", "0166-0462"), "城市与区域视角的房价、迁移、住房供给"),
    ("rof", "Review of Finance", "国际顶刊", "en", "1572-3097",
     "https://academic.oup.com/rof/advance-articles", ("crossref", "1572-3097"),
     "跨期配置、主观预期、退休储蓄（欧洲金融学会会刊，不是 RFS）"),
    ("jqte", "数量经济技术经济研究", "国内顶刊", "zh", "",
     "http://www.jqte.net/",
     ("magtech", "https://www.jqte.net/sljjjsjjyj/ch/reader/issue_list.aspx"),
     "因果识别规范、微观数据实证，投稿最可能的目标之一"),
    ("jpope", "Journal of Population Economics", "国际权威", "en", "0933-1433",
     "https://link.springer.com/journal/148", ("crossref", "0933-1433"),
     "savings / pensions / social security / housing / aging 全覆盖"),
    ("demo", "Demography", "国际顶刊", "en", "0070-3370",
     "https://read.dukeupress.edu/demography", ("crossref", "0070-3370"),
     "老龄、家庭结构、代际转移，补齐保障体系的社会维度"),
    ("ssb", "Social Security Bulletin", "官方研究刊物", "en", "",
     "https://www.ssa.gov/policy/docs/ssb/archives-list.html",
     ("none", "美国社保总署站点屏蔽自动访问，保留直达链接"),
     "制度设计与微观数据结合，国际比较的制度事实来源"),
    ("zgrkkx", "中国人口科学", "国内权威", "zh", "",
     "https://zgrkkx.ajcass.com/", ("ajcassmag", "https://zgrkkx.ajcass.com/"),
     "老龄化、社会保障、养老服务，期期目录公开"),
    ("sle", "劳动经济研究", "国内权威", "zh", "",
     "https://sle.ajcass.com/", ("ajcass2", "201911110002"),
     "退休年龄、劳动参与、社保缴费，延迟退休主要阵地"),
    ("jheal", "Journal of Health Economics", "国际权威", "en", "0167-6296",
     "https://www.sciencedirect.com/journal/journal-of-health-economics/articles-in-press",
     ("crossref", "0167-6296"), "长期护理、医疗支出与老年财务风险"),
]

# 等级 → 推送优先级（规格书 7 章注 5）
_RADAR_TIER_W = {"国际顶刊": 1.0, "国际领域权威": 0.9, "国际领域刊": 0.75, "国际权威": 0.85,
                 "国内顶刊": 0.85, "国内权威": 0.8, "官方研究刊物": 0.8, "一般刊": 0.5}

# V8.0.25 阶段4 [22]：已人工核对的 ISSN 基线（md 2.9 两张表，40 本）。
# 只填空值、绝不覆盖已有值；配置里没有的刊自动忽略。
_RADAR_ISSN_BASELINE = {
    # 中文刊（10 本，按印刷版）
    "财贸经济": "1002-8102", "统计研究": "1002-4565", "经济学动态": "1002-8390",
    "社会保障研究": "1674-4802", "社会保障评论": "2096-3211", "保险研究": "1004-3306",
    "人口研究": "1000-6087", "数量经济技术经济研究": "1000-3894",
    "中国人口科学": "1000-7881", "劳动经济研究": "2095-6703",
    # 英文刊（30 本，OpenAlex / Crossref 逐本核对）
    "American Economic Review": "0002-8282", "Quarterly Journal of Economics": "0033-5533",
    "Journal of Political Economy": "0022-3808", "Econometrica": "0012-9682",
    "Review of Economic Studies": "0034-6527", "Review of Financial Studies": "0893-9454",
    "Journal of Financial Economics": "0304-405X", "Journal of Public Economics": "0047-2727",
    "Review of Finance": "1572-3097", "Journal of Health Economics": "0167-6296",
    "Journal of Housing Economics": "1051-1377", "Journal of Financial Stability": "1572-3089",
    "China Economic Review": "1043-951X", "Economic Modelling": "0264-9993",
    "Social Security Bulletin": "0037-7910",
    "Journal of Money, Credit and Banking": "0022-2879",
    "Review of Income and Wealth": "0034-6586",
    "The Journal of Economic Inequality": "1569-1721",
    "Journal of Economic Inequality": "1569-1721",
    "Journal of Economic Psychology": "0167-4870",
    "Journal of Pension Economics & Finance": "1474-7472",
    "Journal of Pension Economics and Finance": "1474-7472",
    "Journal of Banking & Finance": "0378-4266", "Journal of Banking and Finance": "0378-4266",
    "Journal of Economic Behavior & Organization": "0167-2681",
    "Journal of Economic Behavior and Organization": "0167-2681",
    "Journal of Behavioral and Experimental Economics": "2214-8043",
    "Journal of Behavioral and Experimental Finance": "2214-6350",
    "Regional Science and Urban Economics": "0166-0462",
    "Journal of Population Economics": "0933-1433",
    "Journal of Economic Surveys": "0950-0804",
    "Journal of Asian Economics": "1049-0078",
    "Journal of Consumer Affairs": "0022-0078",
    "Journal of Financial Counseling and Planning": "1052-3073",
    # 经济期刊分类源的显示名（双语，如「AER 美国经济评论」）——同名匹配
    "AER 美国经济评论": "0002-8282", "QJE 经济学季刊": "0033-5533",
    "JPE 政治经济学杂志": "0022-3808", "Econometrica 计量经济学": "0012-9682",
    "REStud 经济研究评论": "0034-6527", "RFS 金融研究评论": "0893-9454",
    "JFE 金融经济学": "0304-405X", "J Public Economics": "0047-2727",
}

for _jid, _jname, _jtier, _jlang, _jissn, _jurl, _jfeed, _jwhy in _RADAR_JOURNALS_SEED:
    _kind, _arg = _jfeed
    if _kind == "crossref":
        _u, _p = CROSSREF_API % _arg, "crossref"
    elif _kind == "ajcass2":
        _ref = urllib.parse.quote(_jurl, safe="")
        _u = ("https://api.ajcass.com/api/SiteWebApi/GetCurrentPeriod?JournalID="
              + _arg + "&ref=" + _ref)
        _p = "ajcass2"
    elif _kind == "ajcassmag":
        _u, _p = _arg, "ajcassmag"
    elif _kind == "cnki":
        _u, _p = _arg, "cnki_portal"
    elif _kind == "magtech":
        _u, _p = _arg, "magtech"
    elif _kind == "isc":
        _u, _p = _arg, "isc_qk"
    else:
        _u, _p = _jurl, "html"
    DEFAULT_SOURCES.append(S(
        "jr_" + _jid, _jname, _u, _p, count=20,
        enabled=(_kind != "none"),
        note=("%s · %s" % (_jtier, _jwhy))[:80] + ("" if _kind != "none" else " · 需手动查看"),
        cat="经济期刊"))

# ---------------------------------------------------------------- V8.0.22：经济期刊分类全量接入
# 用户要求：主界面「经济期刊」分类下的国内 / 国外期刊网址，也要进选题雷达的期刊库、并且进线索库。
# 这些源在 DEFAULT_SOURCES 里已经配好成熟解析器（crossref / rss / ajcass / 站点专用），
# 统一用 feed=("src", 源id)，由 run_parser 复用主程序抓取逻辑，不再重复写一套解析。
_RADAR_TIER_GUESS = [
    (("AER", "QJE", "JPE", "Econometrica", "REStud", "金融研究评论"), "国际顶刊"),
    (("JFE", "J Public Economics", "J Development Economics", "J International Economics",
      "Journal of Public Economics", "Journal of Development",
      "Journal of International"), "国际权威"),
    (("管理世界",), "国内顶刊"),
    (("经济研究", "金融研究", "中国工业经济"), "国内权威"),
]
# 这些域名下的刊直接走英文词库（显示名里常带中文译名，不能按名称判语言）
_RADAR_EN_HOSTS = ("crossref.org", "sciencedirect.com", "onlinelibrary.wiley.com",
                   "tandfonline.com", "cambridge.org", "academic.oup.com", "springer.com",
                   "jstor.org", "aeaweb.org", "dukeupress.edu")

# 这些是「检索通道」而不是期刊本体：线索库另有 SciEngine 专属通道，放进期刊库只会重复抓取
_RADAR_SRC_SKIP_LAB = ("econ_las", "econ_nstl", "econ_kd", "econ_sci")


def _radar_guess_tier(name):
    low = str(name or "").lower()
    for keys, tier in _RADAR_TIER_GUESS:
        for k in keys:
            if k.lower() in low:
                return tier
    return "一般刊"


def _radar_extra_journals():
    """把主程序「经济期刊」分类里的源转成雷达期刊条目（26 本种子之外的补充）。"""
    seed_ids = {"jr_" + j[0] for j in _RADAR_JOURNALS_SEED}
    out = []
    for s in DEFAULT_SOURCES:
        if (s.get("cat") or "") != "经济期刊":
            continue
        if s["id"] in seed_ids:
            continue
        name = s.get("name") or s["id"]
        tier = _radar_guess_tier(name)
        host = urllib.parse.urlparse(s.get("url") or "").netloc.lower()
        if any(h in host for h in _RADAR_EN_HOSTS):
            lang = "en"
        elif len(re.findall(r"[\u4e00-\u9fa5]", name)) >= 3:
            lang = "zh"
        else:
            lang = "en"
        out.append({
            "id": "js_" + s["id"], "name": name, "tier": tier,
            "tierW": _RADAR_TIER_W.get(tier, 0.5),
            "lang": lang,
            "issn": "", "url": s.get("url") or "", "feed": ["src", s["id"]],
            "note": (s.get("note") or "")[:80],
            "enabled": bool(s.get("enabled", True)),
            "extra_core": [], "threshold": None, "cats": [],
            "fromEconCat": True,
        })
    return out


# ---------------------------------------------------------------- M9.2/V7.9.13：新增分类（M9.1 基础上清理失效源）
# 数据格式：(分类名, [(源id, 显示名, 官网地址, 解析器, 备注), ...])
# 解析器写 issn:XXXX-XXXX 的走 Crossref 公开元数据（付费墙期刊站也能取到最新论文标题）
_NEW_CATS = [
    ('宏观政策', [
        ('macro_gov', '中国政府网', 'https://www.gov.cn/', 'html', '国务院政策文件·解读·公报'),
        ('macro_ndrc', '国家发改委', 'https://www.ndrc.gov.cn/', 'html', '宏观政策·产业规划·价格'),
        ('macro_pbc', '中国人民银行', 'https://www.pbc.gov.cn/goutongjiaoliu/113456/113469/index.html',
         'pbc', '沟通交流·新闻栏目（新闻发布页题目）'),
        ('macro_mof', '财政部', 'http://www.mof.gov.cn/zhengwuxinxi/zhengcefabu/',
         'mof', '新闻报道·政策发布'),
        ('macro_cctv', '央视新闻', 'https://news.cctv.com/2019/07/gaiban/cmsdatainterface/page/economy_zixun_1.jsonp',
         'cctv_econ', '经济频道·经济资讯'),
        ('macro_yicai', '第一财经', 'https://www.yicai.com/', 'html', '政策市场化解解读'),
        ('macro_caixin', '财新', 'https://economy.caixin.com/', 'caixin', '经济频道·头条与要闻'),
        # V7.9.14：国资委从「产业赛道」迁入宏观政策
        ('ind_sasac', '国资委', 'http://www.sasac.gov.cn/', 'html', '重大产业项目·产业链'),
        # V8.0.16：给科研线索库补官方「数据解读」与「养老服务政策」两个高价值源头
        ('macro_stats_read', '统计局·数据解读', 'https://www.stats.gov.cn/sj/sjjd/', 'html',
         '官方解读·居民收支/消费/人口（研究选题的高价值一手材料）'),
        ('macro_mca', '民政部', 'https://www.mca.gov.cn/n152/n165/index.html', 'html',
         '养老服务·社会救助·社会福利政策发布'),
    ]),
    ('前沿 AI', [
        ('ai_aiera', '新智元', 'https://aiera.com.cn/asi-articles.html', 'html', '新智元·文章列表页'),
        ('ai_infoq', 'InfoQ', 'https://www.infoq.cn/', 'html', 'AI 工程·技术落地'),
        ('ai_arxiv', 'arXiv', 'http://export.arxiv.org/rss/cs.AI', 'rss', '论文一手源头·官方RSS'),
        ('ai_openai', 'OpenAI Blog', 'https://openai.com/news/rss.xml', 'rss', '官方研究与产品更新·换官方 RSS'),
        ('ai_google', 'Google AI Blog', 'https://blog.google/rss/', 'rss', '谷歌 AI 前沿·官方RSS'),
        ('ai_venturebeat', 'VentureBeat', 'https://venturebeat.com/', 'html', 'AI 产业分析'),
        ('ai_verge', 'The Verge', 'https://www.theverge.com/', 'html', 'AI·产品动态'),
        # V8.1.4：Artificial Analysis 智力指数榜（用户 11-28 指定；首页榜单图为 JS 渲染，走浏览器渲染通道）
        ('ai_aa', 'AA 智力指数榜', 'https://artificialanalysis.ai/', 'aa_index',
         'Artificial Analysis 独立评测：领先大模型智力指数（Intelligence Index）排名，渲染抓取'),
        # V8.1.2：AI 产品的官方更新类源从「Skill榜」迁入（用户 11-28 指定）
        ('skill_claudecode', 'Claude Code 官方更新', 'https://claude.dev/rss.xml', 'rss',
         'Anthropic 官方 Claude Code 团队博客：终端里的 AI 编程智能体，能读改代码、跑测试、管 git'),
        ('skill_codex', 'OpenAI Codex 更新', 'https://openai.com/news/rss.xml', 'rss',
         'OpenAI 官方动态：Codex 云端并行编程智能体，能同时处理多个任务并提交 PR'),
        ('skill_opencode', 'OpenCode 版本发布', 'https://github.com/sst/opencode/releases.atom', 'gh_releases',
         'OpenCode 开源终端 AI 编程智能体：不绑定特定模型，支持多会话与自定义 Agent（GitHub releases 源，带更新说明）'),
        ('skill_grok', 'xAI Grok 更新', 'https://x.ai/news', 'html',
         'xAI 官方：Grok 大模型及其 coding / agent 能力更新，实时联网、与 X 生态打通'),
    ]),
    ('生物', [
        ('bio_nature', 'Nature', 'https://www.nature.com/', 'issn:0028-0836', '生命科学顶刊'),
        ('bio_science', 'Science', 'https://www.science.org/', 'issn:0036-8075', '综合科学前沿'),
        ('bio_cell', 'Cell', 'https://www.cell.com/', 'issn:0092-8674', '细胞与生命突破'),
        ('bio_frontiers', 'Frontiers in Cell Dev Bio', 'https://api.crossref.org/journals/2296-634X/works?rows=20&sort=published&order=desc', 'crossref', '开放获取生物医学·CellDevBio'),
        ('bio_bmc', 'BMC Biology', 'https://api.crossref.org/journals/1741-7007/works?rows=20&sort=published&order=desc', 'crossref', '生命科学期刊·BMCBiology'),
        ('bio_stat', 'STAT News', 'https://www.statnews.com/', 'html', '医疗前沿深度'),
    ]),
    ('心理学刊', [
        ('psy_acta', '心理学报', 'https://journal.psych.ac.cn/xlxb/CN/0439-755X/home.shtml', 'html', '国内权威心理顶刊'),
        ('psy_frontiers', 'Frontiers in Psychology', 'https://api.crossref.org/journals/1664-1078/works?rows=20&sort=published&order=desc', 'crossref', '国际开放心理刊·CrossRef'),
        ('psy_review', 'Psychological Review', 'https://psycnet.apa.org/', 'issn:0033-295X', '经典综述刊'),
        ('psy_annual', 'Annual Review of Psychology', 'https://www.annualreviews.org/journal/psych', 'issn:0066-4308', '年度综述'),
        ('psy_jpsp', 'JPSP 人格与社会心理', 'https://www.apa.org/pubs/journals/psp', 'issn:0022-3514', '社会人格顶刊'),
        ('psy_bbs', 'Behavioral and Brain Sciences', 'https://www.cambridge.org/core/journals/behavioral-and-brain-sciences', 'issn:0140-525X', '心理与神经跨学科'),
    ]),
    ('历史深度', [
        ('hist_qinghistory', '中华文史网', 'https://www.qinghistory.cn/', 'html', '权威历史综合站'),
        ('hist_nlc', '国家图书馆', 'https://www.nlc.cn/web/dsb_zx/gtxw/index.shtml', 'html', '国图新闻'),
        ('hist_modern', '近代史研究', 'http://jds.cass.cn/', 'html', '近代史权威刊'),
        ('hist_natgeo', 'National Geographic History', 'https://www.nationalgeographic.com/history', 'html', '世界史深度'),
        ('hist_historynet', 'HistoryNet', 'https://www.historynet.com/', 'html', '历史专题'),
        ('hist_fordham', 'Fordham 史料库', 'https://sourcebooks.fordham.edu/', 'html', '互联网历史史料库'),
        ('hist_channel', 'Smithsonian 历史', 'https://www.smithsonianmag.com/rss/latest_articles/', 'rss', '历史专题报道·SmithsonianRSS'),
    ]),
    ('楼市基建', [
        ('real_mohurd', '住建部', 'https://www.mohurd.gov.cn/', 'html', '房地产·基建顶层政策'),
        ('real_mohurdic', '住建部信息中心', 'https://www.mohurdic.org.cn/', 'html', '住建·城市基建'),
        ('real_fangchan', '中房网', 'http://www.fangchan.com/news/', 'fangchan', '中国房协·新闻资讯'),
        ('real_leju', '乐居财经', 'https://www.leju.com/', 'html', '楼市·房企动态'),
        ('real_guandian', '观点地产网', 'https://www.guandian.cn/', 'html', '地产与基建观点'),
        ('real_constructiondive', 'Construction Dive', 'https://www.constructiondive.com/feeds/news/', 'rss', '海外基建资讯·换 RSS'),
    ]),
    ('能源', [
        ('energy_nea', '国家能源局', 'https://www.nea.gov.cn/', 'html', '能源顶层政策与统计'),
        ('energy_cpnn', '中国能源新闻网', 'https://cpnn.com.cn/', 'html', '能源行业权威媒体'),
        ('energy_cp', '中国电力报', 'https://www.cpnn.com.cn/', 'html', '电力专业资讯'),
        ('energy_cnenergynews', '中国能源网', 'https://www.cnenergynews.cn/', 'html', '能源产业动态'),
        ('energy_nea_cn', '中国核能行业协会', 'https://www.china-nea.cn/', 'html', '核能前沿'),
        ('energy_global', 'Energy Global', 'https://www.energyglobal.com/news/', 'html', '全球能源产业·News'),
    ]),
    ('创业投融资', [
        ('vc_pedaily', '投资界', 'https://www.pedaily.cn/', 'html', '线下创投门户'),
        ('vc_chinaventure', '投中网', 'https://www.chinaventure.com.cn/', 'html', '创投深度与数据'),
        ('vc_cyzone', '创业邦', 'https://www.cyzone.cn/', 'html', '早期融资'),
        ('vc_news_cyzone', '新芽', 'https://news.cyzone.cn/', 'html', '投融资讯'),
        ('vc_crunchbase', 'TechCrunch 融资', 'https://techcrunch.com/feed/', 'rss', '海外融资·TechCrunchRSS'),
        ('vc_vnext', '科技成长路线图', 'https://www.v-next.cn/', 'html', '站点JS渲染·暂不可用', False),
    ]),
    ('学术顶刊', [
        ('acad_nature', 'Nature', 'https://www.nature.com/', 'issn:0028-0836', '综合科学顶刊'),
        ('acad_science', 'Science', 'https://www.science.org/', 'issn:0036-8075', '综合科学顶刊'),
        ('acad_cell', 'Cell', 'https://www.cell.com/', 'issn:0092-8674', '生命科学顶刊'),
        ('acad_lancet', 'The Lancet', 'https://www.thelancet.com/', 'issn:0140-6736', '医学顶刊'),
        ('acad_jama', 'JAMA', 'https://jamanetwork.com/', 'issn:0098-7484', '医学顶刊'),
        ('acad_pnas', 'PNAS', 'https://www.pnas.org/', 'issn:0027-8424', '美国国家科学院院刊'),
        ('acad_advmat', 'Advanced Materials', 'https://onlinelibrary.wiley.com/journal/15214095', 'issn:0935-9648', '材料顶刊'),
        ('acad_acs_nano', 'ACS Nano', 'https://pubs.acs.org/journal/ancac3', 'issn:1936-0851', '纳米材料'),
        ('acad_qje', 'QJE 经济学季刊', 'https://academic.oup.com/qje', 'issn:0033-5533', '经济学顶刊'),
        ('acad_psychrev', 'Psychological Review', 'https://psycnet.apa.org/', 'issn:0033-295X', '心理学顶刊'),
    ]),
    ('汽车产业', [
        ('auto_caam', '中国汽车工业协会', 'http://www.caam.org.cn/hyzx', 'html', '行业动态'),
        ('auto_cnautonews', '中国汽车报网', 'http://www.cnautonews.com/', 'cnautonews', '行业动态·官方数据接口', True),
        ('auto_dongchedi', '懂车帝', 'https://www.dongchedi.com/', 'html', '新车·新能源资讯'),
        ('auto_autohome', '汽车之家', 'https://www.autohome.com.cn/', 'html', '汽车垂直门户'),
        ('auto_pcauto', '太平洋汽车网', 'https://www.pcauto.com.cn/', 'html', '汽车垂直资讯'),
        ('auto_gasgoo', '盖世汽车', 'https://www.gasgoo.com/robot/news/', 'html', '资讯·机器人与供应链'),
        ('auto_sae', '中国汽车工程学会', 'https://www.sae-china.org/', 'html', '站点JS渲染·暂不可用', False),
        ('auto_topspeed', 'TopSpeed', 'https://www.topspeed.com/', 'html', '站点关闭·暂不可用', False),
    ]),
    ('材料科学刊', [
        ('mat_natmat', 'Nature Materials', 'https://www.nature.com/nmat', 'issn:1476-1122', '材料顶刊'),
        ('mat_advmat', 'Advanced Materials', 'https://onlinelibrary.wiley.com/journal/15214095', 'issn:0935-9648', '材料顶刊'),
        ('mat_acs_nano', 'ACS Nano', 'https://pubs.acs.org/journal/ancac3', 'issn:1936-0851', '纳米材料'),
        ('mat_today', 'Materials Today', 'https://www.journals.elsevier.com/materials-today', 'issn:1369-7021', '材料综述'),
        ('mat_natnano', 'Nature Nanotechnology', 'https://www.nature.com/nnano', 'issn:1748-3387', '纳米科技'),
        ('mat_aem', 'Advanced Energy Materials', 'https://onlinelibrary.wiley.com/journal/16146840', 'issn:1614-6832', '能源材料'),
        ('mat_frontiers', 'Frontiers in Materials', 'https://www.frontiersin.org/journals/materials', 'issn:2296-8016', '开放获取材料刊'),
        ('mat_jmst', 'J. Mater. Sci. Technol.', 'https://www.journals.elsevier.com/journal-of-materials-science-and-technology', 'issn:1005-0302', '材料科学与技术'),
    ]),
    ('环境生态刊', [
        ('env_natsustain', 'Nature Sustainability', 'https://www.nature.com/natsustain', 'issn:2398-9629', '可持续顶刊'),
        ('env_est', 'Environmental Science & Technology', 'https://pubs.acs.org/journal/esthag', 'issn:0013-936X', '环境科学顶刊'),
        ('env_pollution', 'Environmental Pollution', 'https://www.journals.elsevier.com/environmental-pollution', 'issn:0269-7491', '环境污染'),
        ('env_natwater', 'Nature Water', 'https://www.nature.com/nwater', 'issn:2731-6084', '水资源顶刊'),
        ('env_nclimate', 'Nature Climate Change', 'https://www.nature.com/nclimate', 'issn:1758-678X', '气候变化'),
        ('env_waterres', 'Water Research', 'https://www.journals.elsevier.com/water-research', 'issn:0043-1354', '水环境顶刊'),
        ('env_hjkx', '环境科学学报', 'https://www.hjkx.ac.cn/', 'html', '国内环境科学核心刊'),
        ('env_ehp', 'Environmental Health Perspectives', 'https://ehp.niehs.nih.gov/', 'issn:0091-6765', '环境健康'),
        ('env_gcb', 'Global Change Biology', 'https://onlinelibrary.wiley.com/journal/13652486', 'issn:1354-1013', '全球变化生物学'),
    ]),
    ('公共卫生刊', [
        ('pub_lancet_ph', 'Lancet Public Health', 'https://www.thelancet.com/journals/lanpub', 'issn:2468-2667', '公共卫生顶刊'),
        ('pub_ajph', 'American Journal of Public Health', 'https://ajph.aphapublications.org/', 'issn:0090-0036', '美国公共卫生刊'),
        ('pub_bmc_ph', 'BMC Public Health', 'https://bmcpublichealth.biomedcentral.com/', 'issn:1471-2458', '开放获取公卫刊'),
        ('pub_epi', 'Epidemiology', 'https://journals.lww.com/epidemiology', 'issn:1044-3983', '流行病学'),
        ('pub_frontiers', 'Frontiers in Public Health', 'https://www.frontiersin.org/journals/public-health', 'issn:2296-2565', '开放获取公卫刊'),
        ('pub_jeph', 'J. Epidemiology and Global Health', 'https://www.journals.elsevier.com/journal-of-epidemiology-and-global-health', 'issn:2210-6006', '全球健康'),
        ('pub_prevmed', 'Preventive Medicine', 'https://www.journals.elsevier.com/preventive-medicine', 'issn:0091-7435', '预防医学'),
        ('pub_phr', 'Public Health Reports', 'https://www.publichealthreports.org/', 'issn:0033-3549', '公共卫生报告'),
    ]),
    ('神经科学刊', [
        ('neuro_natneuro', 'Nature Neuroscience', 'https://www.nature.com/nneuro', 'issn:1097-6256', '神经科学顶刊'),
        ('neuro_neuron', 'Neuron', 'https://www.cell.com/neuron', 'issn:0896-6273', '神经科学顶刊'),
        ('neuro_jn', 'Journal of Neuroscience', 'https://www.jneurosci.org/', 'issn:0270-6474', '神经科学会刊'),
        ('neuro_frontiers', 'Frontiers in Neuroscience', 'https://www.frontiersin.org/journals/neuroscience', 'issn:1662-453X', '开放获取神经刊'),
        ('neuro_nrn', 'Nature Reviews Neuroscience', 'https://www.nature.com/nrn', 'issn:1471-003X', '神经综述'),
        ('neuro_cercor', 'Cerebral Cortex', 'https://academic.oup.com/cercor', 'issn:1047-3211', '大脑皮层'),
        ('neuro_molbrain', 'Molecular Brain', 'https://molecularbrain.biomedcentral.com/', 'issn:1756-6606', '分子脑科学'),
        ('neuro_brain', 'Brain', 'https://academic.oup.com/brain', 'issn:0006-8950', '神经病学顶刊'),
    ]),
    ('天文', [
        ('phys_natphys', 'Nature Physics', 'https://www.nature.com/nphys', 'issn:1745-2473', '物理顶刊'),
        ('phys_prl', 'Physical Review Letters', 'https://journals.aps.org/prl', 'issn:0031-9007', '物理顶刊'),
        ('phys_wulixb', '物理学报', 'https://api.crossref.org/journals/1000-3290/works?rows=20&sort=published&order=desc', 'crossref', '国内物理核心刊·CrossRef'),
        ('phys_aa', 'Astronomy & Astrophysics', 'https://www.aanda.org/', 'issn:0004-6361', '天文学顶刊'),
        ('phys_nastron', 'Nature Astronomy', 'https://www.nature.com/nastron', 'issn:2397-3366', '天文学顶刊'),
        ('phys_prx', 'Physical Review X', 'https://journals.aps.org/prx', 'issn:2160-3308', '开放获取物理刊'),
        ('phys_mnras', 'MNRAS', 'https://academic.oup.com/mnras', 'issn:0035-8711', '皇家天文学会月报'),
        ('phys_cqg', 'Classical and Quantum Gravity', 'https://iopscience.iop.org/journal/02649381', 'issn:0264-9381', '引力与量子引力'),
    ]),
    ('化学化工刊', [
        ('chem_natchem', 'Nature Chemistry', 'https://www.nature.com/nchem', 'issn:1755-4330', '化学顶刊'),
        ('chem_jacs', 'JACS', 'https://pubs.acs.org/journal/jacsat', 'issn:0002-7863', '化学顶刊'),
        ('chem_anal', 'Analytical Chemistry', 'https://pubs.acs.org/journal/ancham', 'issn:0003-2700', '分析化学顶刊'),
        ('chem_chemrxiv', 'ChemRxiv', 'https://api.crossref.org/works?filter=prefix:10.26434&rows=20&sort=published&order=desc&select=title,DOI,published,published-online,issued,container-title', 'crossref', '化学预印本·换 Crossref 预印本'),
        ('chem_huaxue', '化学学报', 'http://www.ccspublishing.org.cn/news?abbreviation=kexuedongtai', 'html', '科学动态·文章列表'),
        ('chem_angew', 'Angewandte Chemie', 'https://onlinelibrary.wiley.com/journal/15213773', 'issn:1433-7851', '化学顶刊'),
        ('chem_iecr', 'Ind. & Eng. Chem. Research', 'https://pubs.acs.org/journal/iecred', 'issn:0888-5885', '工业化学工程'),
    ]),
    ('农林食品刊', [
        ('agri_natfood', 'Nature Food', 'https://www.nature.com/nfood', 'issn:2662-1355', '食品顶刊'),
        ('agri_jafc', 'J. Agricultural and Food Chemistry', 'https://pubs.acs.org/journal/jafcau', 'issn:0021-8561', '农食化学顶刊'),
        ('agri_foodchem', 'Food Chemistry', 'https://www.journals.elsevier.com/food-chemistry', 'issn:0308-8146', '食品化学顶刊'),
        ('agri_tcsae', '农业工程学报', 'http://www.tcsae.org/', 'html', '站点JS渲染·暂不可用', False),
        ('agri_jfp', 'Journal of Food Protection', 'https://www.jfoodprotection.org/', 'issn:0362-028X', '食品安全'),
        ('agri_jas', 'Journal of Agricultural Science', 'https://www.cambridge.org/core/journals/journal-of-agricultural-science', 'issn:0021-8596', '农业科学'),
        ('agri_aes', '农业环境科学学报', 'https://www.aes.org.cn/', 'html', '站点JS渲染·暂不可用', False),
        ('agri_foodfunction', 'Food & Function', 'https://pubs.rsc.org/en/journals/journalissues/c9fo', 'issn:2042-6496', '食品功能'),
    ]),
    ('计算机理论刊', [
        ('cs_acmcs', 'ACM Computing Surveys', 'https://dl.acm.org/journal/csur', 'issn:0360-0300', '计算机综述顶刊'),
        ('cs_arxiv', 'arXiv 计算机理论', 'http://export.arxiv.org/rss/cs.CC', 'rss', '预印本一手源头·官方RSS'),
        ('cs_ieee_it', 'IEEE Trans. Information Theory', 'https://ieeexplore.ieee.org/xpl/RecentIssue.jsp?punumber=18', 'issn:0018-9448', '信息论顶刊'),
        ('cs_toc', 'Theory of Computing', 'https://api.crossref.org/journals/1557-3958/works?rows=20&sort=published&order=desc', 'crossref', '计算理论开放刊·CrossRef'),
        ('cs_jacm', 'Journal of the ACM', 'https://dl.acm.org/journal/jacm', 'issn:0004-5411', '计算机顶刊'),
        ('cs_jos', '软件学报', 'https://www.jos.org.cn/', 'html', '国内软件顶刊'),
        ('cs_siam', 'SIAM Journal on Computing', 'https://epubs.siam.org/journal/sico', 'issn:0097-5397', '计算理论顶刊'),
        ('cs_cc', 'Computational Complexity', 'https://link.springer.com/journal/37', 'issn:1016-3328', '计算复杂性'),
    ]),
    ('法学与治理刊', [
        ('law_hlr', 'Harvard Law Review', 'https://harvardlawreview.org/', 'issn:0017-811X', '法学顶刊'),
        ('law_zgfx', '中国法学', 'https://zgfx.cbpt.cnki.net/', 'html', '站点JS渲染·暂不可用', False),
        ('law_ejil', 'European Journal of International Law', 'https://ejil.org/', 'issn:0938-5428', '国际法顶刊'),
        ('law_jilp', 'J. International Law and Politics', 'https://www.jilp.org/', 'html', '站点无列表·暂不可用', False),
        ('law_ajil', 'American Journal of International Law', 'https://www.asil.org/ajil', 'issn:0002-9300', '国际法顶刊'),
        ('law_icon', 'I·CON 国际宪法学杂志', 'https://www.ijcon.org/', 'issn:1474-2640', '宪法学'),
    ]),
    ('城规刊', [
        ('urban_us', 'Urban Studies', 'https://journals.sagepub.com/home/usj', 'issn:0042-0980', '城市研究顶刊'),
        ('urban_lup', 'Landscape and Urban Planning', 'https://www.journals.elsevier.com/landscape-and-urban-planning', 'issn:0169-2046', '景观与城市规划'),
        ('urban_cities', 'Cities', 'https://www.journals.elsevier.com/cities', 'issn:0264-2751', '城市研究'),
        ('urban_planners', '规划师', 'http://www.planners.com.cn/magazine.html', 'planners',
         '最新一期·杂志目录导读'),
        ('urban_jupd', 'J. Urban Planning and Development', 'https://ascelibrary.org/journal/jupddm', 'issn:0733-9488', '城市规划与开发'),
        ('urban_mur', '现代城市研究', 'http://www.mur.cn/Columns/list120.html', 'mur',
         '检索浏览·土地与房地产'),
        ('urban_ijurr', 'IJURR', 'https://onlinelibrary.wiley.com/journal/14682427', 'issn:0309-1317', '城市与区域研究'),
    ]),
    ('药学与药理刊', [
        ('pharm_natmed', 'Nature Medicine', 'https://www.nature.com/nmed', 'issn:1078-8956', '医学顶刊'),
        ('pharm_pharmrev', 'Pharmacological Reviews', 'https://pharmrev.aspetjournals.org/', 'issn:0031-6997', '药理综述顶刊'),
        ('pharm_jmc', 'Journal of Medicinal Chemistry', 'https://pubs.acs.org/journal/jmed', 'issn:0022-2623', '药物化学顶刊'),
        ('pharm_jpa', 'Journal of Pharmaceutical Analysis', 'https://www.journals.elsevier.com/journal-of-pharmaceutical-analysis', 'issn:2095-1779', '药物分析'),
        ('pharm_jco', 'Journal of Clinical Oncology', 'https://ascopubs.org/journal/jco', 'issn:0732-183X', '肿瘤临床顶刊'),
        ('pharm_nrco', 'Nature Reviews Clinical Oncology', 'https://www.nature.com/nrclinonc', 'issn:1759-4774', '肿瘤综述顶刊'),
    ]),
    # V8.0.27：分类改名「AI智能体Skill榜」→「Skill榜」；三个 404 官方博客换成可达源；
    # 新增 skillhub.cn 付费榜与星榜（走官方 API，带中文一句话简介）。
    # 与「资源」分类里的「GitHub今日上升」(since=daily) 不同，本分类以 weekly 周榜 + skill 生态为主。
    # 备注(note) 会作为标题后的小字介绍显示，让不熟项目的人一眼看懂用途。
    ('Skill榜', [
        ('skill_gh_week', 'GitHub 技能周上升榜', 'https://github.com/trending?since=weekly', 'github',
         'GitHub 本周新增 Star 最多的仓库，coding agent / skill 类项目的周度上升榜（区别于"今日上升"）'),
        ('skill_hf', 'Hugging Face 技能热榜', 'https://huggingface.co/blog/feed.xml', 'rss',
         'Hugging Face 官方博客：开源 agent / skill 框架、本地部署与模型评测的最新动态'),
        ('skill_skillhub_pay', 'SkillHub Pay Skill 榜', 'https://skillhub.cn/skills?sortBy=score&paid=paid', 'skillhub',
         'SkillHub 收费技能评分榜：专业能力发布为可调用、可支付的服务，按综合评分排序（官方 API，含中文简介）'),
        ('skill_skillhub_stars', 'SkillHub 星榜', 'https://skillhub.cn/skills?sortBy=stars', 'skillhub',
         'SkillHub 全部技能按 Star 排序的人气榜（24 万+技能，官方 API，含中文一句话简介）'),
        # ---- V8.1.2：ModelScope + 3 个 Agent 竞技场从「Agent」分类迁入（该分类删除）。
        #      这 4 个源在上方 S() 清单里定义（cat 已改 Skill榜），此处不再重复登记。 ----
        # ---- V8.1.2：LinklyAI best-skills 官方数据仓（汇总 skills.sh / ClawHub / 腾讯 SkillHub / GitHub，
        #      直接吃 CSV 原始数据，带 description_zh 中文一句话简介；页面对应 linkly.ai/zh/skills） ----
        ('skill_best_installs', 'Best Agent Skills 安装量榜', 'https://raw.githubusercontent.com/LinklyAI/best-skills/main/data/latest/rankings/top-installs.csv', 'linkly_csv',
         '跨平台安装量/下载量排名（skills.sh + ClawHub + SkillHub 三口径合计）'),
        ('skill_best_trending', 'Best Agent Skills 本周趋势榜', 'https://raw.githubusercontent.com/LinklyAI/best-skills/main/data/latest/rankings/trending-7d.csv', 'linkly_csv',
         '本周安装增长排名（skills.sh 本周增长口径，非全平台统一周下载榜）'),
        ('skill_best_repos', 'Best Agent Skills 收藏星标榜', 'https://raw.githubusercontent.com/LinklyAI/best-skills/main/data/latest/rankings/top-repos.csv', 'linkly_csv',
         'GitHub Star 排名：技能仓库人气榜，带 1 日新增星与 7 日排名变化'),
        ('skill_best_buzz', 'Best Agent Skills 社区热度榜', 'https://raw.githubusercontent.com/LinklyAI/best-skills/main/data/latest/rankings/social-buzz.csv', 'linkly_csv',
         '最近 7 天社区讨论热度（X 提及 + Hacker News + Bluesky + GitHub 话题综合）'),
        ('skill_best_all', 'Best Agent Skills 全量数据', 'https://github.com/LinklyAI/best-skills', 'gh_commits',
         'LinklyAI best-skills 数据仓：每日更新全量 CSV（GitHub 提交流，看数据更新动态）'),
        # ---- V8.1.2：国外 AI 编程智能体 Skill 榜 ----
        ('skill_skillssh', 'Skills.sh 技能排行榜', 'https://skills.sh/', 'skillssh',
         'skills.sh 安装量总榜：Claude Code / Codex / Cursor 等 agent 技能安装排名'),
        ('skill_skillssh_tr', 'Skills.sh 本期趋势榜', 'https://skills.sh/trending', 'skillssh',
         'skills.sh 近期热门技能趋势（官方页面直接解析）'),
        ('skill_openskills', 'Open Skills 技能排行榜', 'https://openskills.app/skills', 'openskills',
         'Open Skills：Claude / Codex / Cursor 技能榜，区分累计安装与本周增长，每项带安全审计'),
        ('skill_devsly', 'DevSly AI Skills 排行榜', 'https://devsly.io/best-skills?view=ranking', 'devsly',
         'DevSly：GitHub 技能仓库排行（Star 口径，带 30 天增长）'),
        ('skill_skillsnav', 'SkillsNav 技能排行榜', 'https://skillsnav.net/', 'skillsnav',
         'SkillsNav：全部/每日/每周/每月趋势的技能导航榜'),
        ('skill_hotskills', 'HotSkills 技能热度榜', 'https://hotskills.dev/atom.xml', 'rss',
         'HotSkills：Star、7 天增长、热度综合排名（官方 atom feed）'),
        # ---- V8.1.2：中国 AI 智能体 Skill 榜 ----
        ('skill_skillhub_home', '腾讯 SkillHub 技能市场', 'https://skillhub.cn/', 'skillhub',
         'SkillHub 技能市场首页人气榜（官方 API，含中文一句话简介）'),
        ('skill_skillhub_top', '腾讯 SkillHub 下载量排行', 'https://api.skillhub.cn/api/skills/top', 'skillhub_top',
         'SkillHub 官方下载量排行接口（/api/skills/top，含中文简介）'),
        ('skill_skillhubnews', 'SkillHub.news 全球技能榜', 'https://www.skillhub.news/', 'skillhubnews',
         'SkillHub.news：全球 Skill / GitHub / 中国技能综合排行（公开目录数据）'),
        ('skill_shendeng', '神灯 AI 热点 Skill 榜', 'https://shendeng.news/feed.xml', 'rss',
         '神灯AI热点·官方 RSS 精选：中文 AI / 技能生态热点日报（技能榜页面 JS 渲染，走官方 feed）'),
        # ---- V8.1.2：ClawHub / OpenClaw 技能榜 ----
        ('skill_clawhub', 'ClawHub 技能市场', 'https://clawhub.ai/api/v1/skills?limit=25', 'clawhub',
         'ClawHub 全部 AI Agent Skills（OpenClaw 生态官方市场，官方 API）'),
        ('skill_clawhub_dl', 'ClawHub 下载量榜', 'https://clawhub.ai/api/v1/skills?sort=downloads&limit=25', 'clawhub',
         'ClawHub 按下载量排序的技能排行（官方 API）'),
        ('skill_clawhub_tr', 'ClawHub 热门趋势榜', 'https://clawhub.ai/api/v1/trending', 'clawhub',
         'ClawHub 热门技能趋势（24h 下载增长 + 生命周期安装量，官方 API）'),
        ('skill_topclawhub', 'Top ClawHub Skills', 'https://topclawhubskills.com/', 'topclaw',
         'Top ClawHub Skills：下载量、安装量、Star、每日增长的第三方周度盘点'),
        ('skill_clawtrends', 'ClawHub Rising Skills', 'https://clawhubtrends.com/rising.html', 'clawtrends',
         'ClawHub 上升技能榜：下载增量 / 日均下载 / 增速（静态页可直接解析）'),
    ]),
]



# 隐藏分类：侧边栏不显示、源默认关闭不抓取（用户 11-17 指定）
HIDDEN_CATS = ('公共卫生刊', '神经科学刊', '化学化工刊', '农林食品刊', '计算机理论刊', '法学与治理刊', '药学与药理刊', '材料科学刊', '环境生态刊', '医学顶刊')   # V8.1.11：按作者 EXE 当前隐藏清单（其余分类用户已恢复显示）

# ===== V8.1.8 一次性数据迁移常量（按用户 2026-12-01 文档要求）=====
# 宏观政策下的内置源 id（用户配置里被误归到「政策」，需恢复回「宏观政策」）
_MACRO_SRC_IDS = frozenset((
    "macro_gov", "macro_ndrc", "macro_pbc", "macro_mof", "macro_cctv",
    "macro_yicai", "macro_caixin", "ind_sasac", "macro_stats_read", "macro_mca"))
# 楼市基建专属源 id（删除分类时这些源随之删除；兼具「政策」的源只摘掉楼市基建标签）
_LOUSHI_SRC_IDS = frozenset((
    "real_mohurd", "real_mohurdic", "real_fangchan", "real_leju",
    "real_guandian", "real_constructiondive"))
_CAT_RENAME_818 = {"白嫖": "优惠白嫖"}   # 白嫖 → 优惠白嫖

# V8.1.9：历史版本反复 JSON 序列化把分类写成 '["[\'综合\']"]' 这种噪声串，
# 且遗留一批「旧名空分类」（物理天文刊/AI智能体Skill榜/政策…），它们的源早已归位到新名。
# 清洗时统一走这张别名表，保证「同中文名合并 + 纯文字分类名」。
_CAT_ALIAS_819 = {
    "物理天文刊": "天文", "AI智能体Skill榜": "Skill榜", "生物前沿": "生物",
    "能源电力": "能源", "城市规划刊": "城规刊", "白嫖": "优惠白嫖",
    "政策": "宏观政策",          # V8.1.8 已把宏观政策源从「政策」归位，残留空分类并入
    # 历史截断名（CAT_MAX 截断后再被拷贝产生的残次品）→ 归回完整名
    "前沿 A": "前沿 AI", "Skill": "Skill榜",
    "计算机理论": "计算机理论刊", "法学与治理": "法学与治理刊",
    "药学与药理": "药学与药理刊",
}


def clean_cat_tokens(raw):
    """把一个（可能被噪声污染的）分类字段拆成干净的纯文字分类名列表。"""
    out = []
    for name in split_cat(raw):
        name = _CAT_ALIAS_819.get(name, name)
        if name and name not in out and name not in DROP_CATS:
            out.append(name)
    return out

_NEW_SRC_IDS = set()
for _c, _rows in _NEW_CATS:
    if _c not in CATS:
        CATS.append(_c)
    for _row in _rows:
        _sid, _nm, _u, _p, _note = _row[:5]
        _off = len(_row) > 5 and _row[5] is False   # V8.1：第 6 位 False = 源本身不可用，强制关闭
        if _sid in _NEW_SRC_IDS or any(x['id'] == _sid for x in DEFAULT_SOURCES):
            continue
        _NEW_SRC_IDS.add(_sid)
        if _p.startswith('issn:'):
            _u, _p = CROSSREF_API % _p[5:], 'crossref'
        _hid = _c in HIDDEN_CATS      # 隐藏分类：不显示也不抓取
        if _hid:
            _note = _note + '·分类已隐藏，默认关闭'
        DEFAULT_SOURCES.append(S(_sid, _nm, _u, _p, count=20,
                                 enabled=(not _hid) and (not _off),
                                 note=_note, cat=_c))
# V8.0.22：源 id → 源定义（雷达 / 线索库的「经济期刊」通道按 id 复用主程序解析器）
_SRC_BY_ID = {s["id"]: s for s in DEFAULT_SOURCES}

# ===== V8.1.9：设计者本机 EXE 的 402 个新闻源 + 35 个分类，烘焙为内置默认 =====
# 全新安装即得到与作者 EXE 完全一致的源清单；老用户不触发（PRESET_VER 不随发版升级），
# 其自定义源/分类/隐藏与恢复显示状态一律保留。分类名已清洗为纯文字（无 [''] 噪声）。
_BAKED_819_B64 = (
    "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"
)


def _load_baked_819():
    import base64 as _b64, gzip as _gz
    try:
        return json.loads(_gz.decompress(_b64.b64decode("".join(_BAKED_819_B64))).decode("utf-8"))
    except Exception as _e:
        log("载入内置源清单失败: %r" % (_e,))
        return None


_EXAM_NAV_B64 = (
    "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"
)

def _load_exam_nav():
    """V8.1.12：内置「职业考试」导航数据（12 分类 199 条入口 + 分类详解），
    数据版本 2026-12-01。gzip+base64 烘焙，三端无需联网即可用。"""
    import base64 as _b64, gzip as _gz
    try:
        return json.loads(_gz.decompress(_b64.b64decode("".join(_EXAM_NAV_B64))).decode("utf-8"))
    except Exception as _e:
        log("载入职业考试导航数据失败: %r" % (_e,))
        return None


EXAM_NAV_DATA = _load_exam_nav()

_BAKED_SOURCES_819 = _load_baked_819()
if _BAKED_SOURCES_819:
    DEFAULT_SOURCES = _BAKED_SOURCES_819
    _SRC_BY_ID = {s["id"]: s for s in DEFAULT_SOURCES}
    CATS = ["综合", "科技", "财经", "小说", "经济期刊", "医学顶刊", "开源", "娱乐", "社区", "天文", "前沿 AI", "材料科学刊", "环境生态刊", "公共卫生刊", "神经科学刊", "化学化工刊", "农林食品刊", "计算机理论刊", "法学与治理刊", "药学与药理刊", "心理学刊", "历史深度", "创业投融资", "汽车产业", "Skill榜", "学术顶刊", "城规刊", "能源", "优惠白嫖", "推广", "游戏", "资源", "生物", "运动科学", "宏观政策"]
# V8.1.48：烘焙块会整体覆盖 CATS，必须在它之后补回「科研基金」分类（否则前端分类树里看不到）
if "科研基金" not in CATS:
    CATS.append("科研基金")
# V8.3.9 / V8.4.0：烘焙块之后补「github商店」「huggingface」独立一级分类
for _c in ("github商店", "huggingface"):
    if _c not in CATS:
        CATS.append(_c)
# V8.1.11：内置分类全集——_refresh_builtins 只在源分类全部属于此集合时才
# 跟随内置清单更新；用户改名后的自定义分类不在此集合 → 永不被覆盖
_BUILTIN_CAT_SET = frozenset(CATS)
# M5.6/V7.3：官方下架的源（用户点名去除）；任何旧配置里残留的都会在加载时被清掉
_REMOVED_SRC = frozenset(["smzdm", "xueqiu", "cls", "cls_news", "iqiyi", "youpin", "360hot",
                          "erj", "jryj", "cie",          # V7.9.3：这三个已换成 econ_* 专用解析源
                          # M8.1：用户要求三端移除
                          "zhihudaily", "36kr", "kr36_hot", "thepaper_rss",
                          "douban_group", "douban_movie",
                          # V8.1.17：用户点名移除（联合早报/Buzzing）；
                          # game_byrut/game_g520 按用户要求恢复回「游戏」分类，移出下架名单
                          "zaobao", "buzzing_zh",
                          # V8.1.20：用户点名移除（三端同步：APK/网页已隐藏这几个，EXE 侧栏也要删）
                          "nov_ao3", "epic-free", "gov_cn"])
# V8.1.16：烘焙清单也过一遍下架名单（老版本烘焙数据里仍带着已下架源）
if _BAKED_SOURCES_819:
    DEFAULT_SOURCES = [s for s in DEFAULT_SOURCES if s.get("id") not in _REMOVED_SRC]
    # V8.1.20：新智元换用户指定的文章列表页（旧首页 JS 渲染抓不到正文）
    for _s in DEFAULT_SOURCES:
        if _s.get("id") == "ai_aiera":
            _s["url"] = "https://aiera.com.cn/asi-articles.html"
            _s["note"] = "新智元·文章列表页"
    _SRC_BY_ID = {s["id"]: s for s in DEFAULT_SOURCES}

# V8.1.42：烘焙清单加载后再追加运动科学新增源（确保覆盖 DEFAULT_SOURCES 后仍生效）
# V8.1.42：按用户要求新增 25 个运动科学源（21 新增 + 4 已存在跳过）。
# 16 个 crossref 源走公开元数据；网页源走 auto 兜底；全部归入「运动科学」。
_SPORTS_EXTRA = [
    S("tykx", "体育科学", "https://tykx.xml-journal.net/", "auto", count=20, note="中国体育科学学会会刊，体育学最高刊，当期目录带DOI · ISSN 1000-677X", cat="运动科学"),
    S("zgty", "中国体育科技", "https://zgty.cbpt.cnki.net/WKH/WebPublication/index.aspx?mid=zgty", "auto", count=20, note="总局体科所主办，运动训练与运动医学 · ISSN 1002-9826 · 须完整路径，根路径为空壳", cat="运动科学"),
    S("shty", "上海体育大学学报", "https://shtyxyxb.xml-journal.net/", "auto", count=20, note="上海体育大学主办，体育人文与运动科学 · ISSN 2097-3799", cat="运动科学"),
    S("bsu", "北京体育大学学报", "https://journal.bsu.edu.cn/", "auto", count=20, note="北京体育大学学术期刊社聚合页", cat="运动科学"),
    S("ydyx", "中国运动医学杂志", "https://ydyx.cbpt.cnki.net/WKD/WebPublication/index.aspx?mid=YDYX", "auto", count=20, note="运动创伤/运动康复/医务监督/队医园地 · ISSN 1000-6710 · WKD版实测41KB真内容", cat="运动科学,运动康复"),
    S("ciss", "国家体育总局体育科学研究所", "https://www.ciss.cn/", "auto", count=20, note="科研与政策动态，非期刊", cat="运动科学"),
    S("sus_qk", "上海体育大学期刊中心", "https://qkzx.sus.edu.cn/", "auto", count=20, note="含《中国体育教练员》等三刊入口", cat="运动科学,运动康复"),
    S("jshs", "JSHS 运动与健康科学", "https://api.crossref.org/works?filter=issn:2095-2546&sort=published&order=desc&rows=20&select=title,container-title,DOI,published,author", "crossref", count=20, note="中国主办SCI Q1，运动医学与健康 · ISSN 2095-2546", cat="运动科学,运动康复"),
    S("smhs", "SMHS 运动医学与健康科学", "https://api.crossref.org/works?filter=issn:2666-3376&sort=published&order=desc&rows=20&select=title,container-title,DOI,published,author", "crossref", count=20, note="成都体院主办，运动康复与慢病运动干预 · ISSN 2666-3376", cat="运动科学,运动康复"),
    S("ssej", "SSEJ 体育运动科学", "https://api.crossref.org/works?filter=issn:2096-6709&sort=published&order=desc&rows=20&select=title,container-title,DOI,published,author", "crossref", count=20, note="北体大主办英文刊，CSCD核心 · ISSN 2096-6709", cat="运动科学"),
    S("bjsm", "BJSM 英国运动医学杂志", "https://api.crossref.org/works?filter=issn:0306-3674&sort=published&order=desc&rows=20&select=title,container-title,DOI,published,author", "crossref", count=20, note="运动医学与运动损伤国际顶刊 · ISSN 0306-3674", cat="运动科学,运动康复"),
    S("spmed", "Sports Medicine", "https://api.crossref.org/works?filter=issn:0112-1642&sort=published&order=desc&rows=20&select=title,container-title,DOI,published,author", "crossref", count=20, note="运动医学综述强刊 · ISSN 0112-1642", cat="运动科学,运动康复"),
    S("ptj", "Physical Therapy", "https://api.crossref.org/works?filter=issn:0031-9023&sort=published&order=desc&rows=20&select=title,container-title,DOI,published,author", "crossref", count=20, note="物理治疗权威刊 · ISSN 0031-9023", cat="运动科学,运动康复"),
    S("ptsp", "Physical Therapy in Sport", "https://api.crossref.org/works?filter=issn:1466-853X&sort=published&order=desc&rows=20&select=title,container-title,DOI,published,author", "crossref", count=20, note="运动物理治疗 · ISSN 1466-853X", cat="运动科学,运动康复"),
    S("jsr", "Journal of Sport Rehabilitation", "https://api.crossref.org/works?filter=issn:1056-6716&sort=published&order=desc&rows=20&select=title,container-title,DOI,published,author", "crossref", count=20, note="运动康复专刊 · ISSN 1056-6716", cat="运动科学,运动康复"),
    S("apmr", "Archives of Physical Medicine and Rehabilitation", "https://api.crossref.org/works?filter=issn:0003-9993&sort=published&order=desc&rows=20&select=title,container-title,DOI,published,author", "crossref", count=20, note="物理医学与康复 · ISSN 0003-9993", cat="运动科学,运动康复"),
    S("clinrehab", "Clinical Rehabilitation", "https://api.crossref.org/works?filter=issn:0269-2155&sort=published&order=desc&rows=20&select=title,container-title,DOI,published,author", "crossref", count=20, note="临床康复 · ISSN 0269-2155", cat="运动科学,运动康复"),
    S("scandj", "Scand J Med Sci Sports", "https://api.crossref.org/works?filter=issn:0905-7188&sort=published&order=desc&rows=20&select=title,container-title,DOI,published,author", "crossref", count=20, note="北欧运动医学 · ISSN 0905-7188", cat="运动科学,运动康复"),
    S("bmcsr", "BMC Sports Sci Med Rehabil", "https://api.crossref.org/works?filter=issn:2052-1847&sort=published&order=desc&rows=20&select=title,container-title,DOI,published,author", "crossref", count=20, note="开放获取运动科学康复 · ISSN 2052-1847", cat="运动科学,运动康复"),
    S("disrehab", "Disability and Rehabilitation", "https://api.crossref.org/works?filter=issn:0963-8288&sort=published&order=desc&rows=20&select=title,container-title,DOI,published,author", "crossref", count=20, note="残疾与康复 · ISSN 0963-8288", cat="运动科学,运动康复"),
    S("japa", "J Aging Phys Act", "https://api.crossref.org/works?filter=issn:1543-267X&sort=published&order=desc&rows=20&select=title,container-title,DOI,published,author", "crossref", count=20, note="老年与身体活动 · ISSN 1543-267X", cat="运动科学,运动康复"),
]
DEFAULT_SOURCES += _SPORTS_EXTRA
# 同步按 ID 索引，确保新源与内置源一样可被按 ID 查找
_SRC_BY_ID.update({s["id"]: s for s in _SPORTS_EXTRA})

# V8.1.48：新增「科研基金」新闻源分类——把独立审核器 fund_notice.SOURCES 里的全部官网通知源
# 动态镜像成新闻源（用户明确要求：把提到的所有网站都加进分类，含部委政策课题源）。
# 真正的抓取/规则抽取由 fund_notice 完成（parser='fundnotice' 仅作新闻流桥接展示）；
# 结构化字段（截止日/资助额度/待核）在「科研基金 → 项目通知」页展示。
# 前 4 个源沿用历史 ID（fn_nsfc/fn_nopss/fn_most/fn_moe），避免已部署 4 源版本的用户配置出现重复。
_FUND_LEGACY_ID = {
    "nsfc_notice": "fn_nsfc", "nopss_notice": "fn_nopss",
    "most_notice": "fn_most", "moe_notice": "fn_moe",
}
_FUND_EXTRA = []
if _FUNDNOTICE:
    for _fs in _FUNDNOTICE.SOURCES:
        _fid = _FUND_LEGACY_ID.get(_fs["id"], "fn_" + _fs["id"])
        _FNAME = _fs["name"]
        if not any(k in _FNAME for k in ("通知", "公告", "通告", "指南", "申报")):
            _FNAME += "·通知公告"
        _FUND_EXTRA.append(S(
            _fid, _FNAME, _fs["url"],
            "fundnotice", count=15,
            note=_fs.get("note", "") + " · 独立审核器抽截止日/资助额度（待核标注）",
            cat="科研基金"))
DEFAULT_SOURCES += _FUND_EXTRA
_SRC_BY_ID.update({s["id"]: s for s in _FUND_EXTRA})
# V8.2.5：GitHub Trending 变体 + 开发者榜 + 第三方 GitHub 榜，全部归入「开源」。
# 已有的 github(日榜)、skill_gh_week(周榜) 不重复加（用户要求"有重复的按前面的"）。
# 仓库榜复用 p_github（逐条 desc→中文小字），开发者榜走 p_gh_dev，第三方榜走 p_gh_rank。
_GH_EXTRA = [
    # GitHub 官方 trending：月榜
    S("gh_monthly", "GitHub月上升榜", "https://github.com/trending?since=monthly", "github",
      count=30, note="GitHub 本月新增 Star 最多的仓库（月榜）", search="https://github.com/search?q={q}", cat="开源"),
    # 按语言的日/周/月榜
    S("gh_py_daily", "GitHub Python日榜", "https://github.com/trending/python?since=daily", "github",
      count=25, note="Python 项目今日新增 Star 榜", search="https://github.com/search?q={q}", cat="开源"),
    S("gh_py_weekly", "GitHub Python周榜", "https://github.com/trending/python?since=weekly", "github",
      count=25, note="Python 项目本周新增 Star 榜", search="https://github.com/search?q={q}", cat="开源"),
    S("gh_py_monthly", "GitHub Python月榜", "https://github.com/trending/python?since=monthly", "github",
      count=25, note="Python 项目本月新增 Star 榜", search="https://github.com/search?q={q}", cat="开源"),
    S("gh_js_daily", "GitHub JS日榜", "https://github.com/trending/javascript?since=daily", "github",
      count=25, note="JavaScript 项目今日新增 Star 榜", search="https://github.com/search?q={q}", cat="开源"),
    S("gh_js_weekly", "GitHub JS周榜", "https://github.com/trending/javascript?since=weekly", "github",
      count=25, note="JavaScript 项目本周新增 Star 榜", search="https://github.com/search?q={q}", cat="开源"),
    S("gh_js_monthly", "GitHub JS月榜", "https://github.com/trending/javascript?since=monthly", "github",
      count=25, note="JavaScript 项目本月新增 Star 榜", search="https://github.com/search?q={q}", cat="开源"),
    S("gh_ts_monthly", "GitHub TS月榜", "https://github.com/trending/typescript?since=monthly", "github",
      count=25, note="TypeScript 项目本月新增 Star 榜", search="https://github.com/search?q={q}", cat="开源"),
    S("gh_rust_weekly", "GitHub Rust周榜", "https://github.com/trending/rust?since=weekly", "github",
      count=25, note="Rust 项目本周新增 Star 榜", search="https://github.com/search?q={q}", cat="开源"),
    S("gh_zh_weekly", "GitHub中文社区周榜", "https://github.com/trending?since=weekly&spoken_language_code=zh", "github",
      count=25, note="中文作者项目本周新增 Star 榜", search="https://github.com/search?q={q}", cat="开源"),
    # 开发者趋势榜（谁在涨，不是仓库榜）
    S("gh_dev", "GitHub开发者榜", "https://github.com/trending/developers", "gh_dev",
      count=25, note="GitHub 趋势开发者（按新增关注）", search="https://github.com/search?q={q}&type=users", cat="开源"),
    S("gh_dev_py", "GitHub Py开发者榜", "https://github.com/trending/developers/python", "gh_dev",
      count=25, note="Python 领域趋势开发者", search="https://github.com/search?q={q}&type=users", cat="开源"),
    # 第三方 GitHub 统计榜
    S("ghr_trendshift_d", "Trendshift日榜", "https://trendshift.io/", "gh_rank",
      count=25, note="Trendshift GitHub 项目日榜", search="https://github.com/search?q={q}", cat="开源"),
    S("ghr_trendshift_w", "Trendshift周榜", "https://trendshift.io/weekly", "gh_rank",
      count=25, note="Trendshift GitHub 项目周榜", search="https://github.com/search?q={q}", cat="开源"),
    S("ghr_trendshift_m", "Trendshift月榜", "https://trendshift.io/monthly", "gh_rank",
      count=25, note="Trendshift GitHub 项目月榜", search="https://github.com/search?q={q}", cat="开源"),
    S("ghr_trendshift_y", "Trendshift年榜", "https://trendshift.io/yearly", "gh_rank",
      count=25, note="Trendshift GitHub 项目年榜（官方 trending 没有年榜）", search="https://github.com/search?q={q}", cat="开源"),
    S("ghr_oss", "OSS Insight榜", "https://ossinsight.io/trending", "gh_rank",
      count=25, note="OSS Insight 基于 GitHub 事件的趋势榜（Star 类排名已暂停）", search="https://github.com/search?q={q}", cat="开源"),
    # gitstar-ranking.com 服务器/本机 DNS 均不可解析，改用等价的 git-stars.org（下一条）。
    S("ghr_gitstars", "GitStars榜", "https://git-stars.org/zh/repositories", "gh_rank",
      count=25, note="GitStars 中文仓库 Star 总榜（约 9 万仓库）", search="https://github.com/search?q={q}", cat="开源"),
    S("ghr_rankings", "GitHub Rankings榜", "https://githubrankings.io/", "gh_rank",
      count=25, note="GitHub Rankings 按名下仓库 Star 之和排名（每日刷新）", search="https://github.com/search?q={q}", cat="开源"),
]
DEFAULT_SOURCES += _GH_EXTRA
_SRC_BY_ID.update({s["id"]: s for s in _GH_EXTRA})
# V8.3.3：用户点名删除的失败/告警源——放在所有 _EXTRA 追加之后统一过滤，
# 确保烘焙清单、运动科学、科研基金、GitHub 扩展里的同 id 源全部移除。
_REMOVED_SRC_833 = frozenset([
    "econ_sci_yljr", "econ_sci_zfcf", "jr_cmjj", "zgty", "bsu", "sus_qk",
    "fn_nhc_notice", "fn_onsgep_notice", "fn_mohrss_notice", "fn_shaanxi_kjt",
    "ghr_gitstars", "dangdang", "nov_dangdang", "mwm",
    "econ_las", "econ_nstl", "econ_kd", "econ_kd_re",
    "ai_venturebeat", "agent_atease", "rss-lowendtalk",
    # V8.3.7：用户点名删除的两本经济期刊
    "jr_jeoa", "jr_popa",
])
_REMOVED_SRC = _REMOVED_SRC | _REMOVED_SRC_833
DEFAULT_SOURCES = [s for s in DEFAULT_SOURCES if s.get("id") not in _REMOVED_SRC_833]
# V8.3.5：删 Gitstar仓库榜（兼容旧配置残留）、补 16 本经济期刊源、加 JCR/中科院分区前缀、按分区排序
if _JMETA:
    DEFAULT_SOURCES = _JMETA.apply_sources(DEFAULT_SOURCES, _REMOVED_SRC)
# V8.3.9：GitHub商店独立一级分类——轴A 100 细分榜单 + 轴B 系统8/用途8，放在所有源之后
_GHSTORE_EXTRA = _GHSTORE.build_sources(S) if _GHSTORE else []
DEFAULT_SOURCES += _GHSTORE_EXTRA
# V8.4.0：Hugging Face 模型 16 源（8 主要分类 × 按星标/按下载）
_HFSTORE_EXTRA = _HFSTORE.build_sources(S) if _HFSTORE else []
DEFAULT_SOURCES += _HFSTORE_EXTRA
_SRC_BY_ID = {s["id"]: s for s in DEFAULT_SOURCES}
# M8.4：原来「抓不到但挂着」的那批源已被用户点名删除（见 REMOVED_SOURCES），
# 清单清空；保留这个集合给以后需要强制停用的源用。
_FORCE_OFF = frozenset()


def _norm_watchlists(raw):
    """V8.1：清洗「我的关注」清单配置（旧客户端/云同步塞进来的脏数据一律压平）。
    返回 (清洗后的清单, 是否有变化)。最多 20 个清单、每清单 200 个关键词。"""
    if not isinstance(raw, list):
        return [], True
    out, changed, used_ids = [], False, set()
    for l in raw:
        if not isinstance(l, dict):
            changed = True
            continue
        name = str(l.get("name") or "").strip()[:24]
        if not name:
            changed = True
            continue
        wid = str(l.get("id") or "").strip()[:40]
        if not wid or wid in used_ids or wid.startswith("@"):
            wid = "w%x%d" % (int(time.time() * 1000) % 0xffffffffff, len(out))
            changed = True
        used_ids.add(wid)
        mode = l.get("mode") if l.get("mode") in ("filter", "pin") else "filter"
        if l.get("mode") != mode:
            changed = True
        enabled = bool(l.get("enabled", True))
        if l.get("enabled") is not None and not isinstance(l.get("enabled"), bool):
            changed = True
        cats = []
        if isinstance(l.get("cats"), list):
            cats = [str(c).strip()[:24] for c in l["cats"]
                    if isinstance(c, str) and str(c).strip()][:12]
        kws = []
        if isinstance(l.get("kws"), list):
            for kw in l["kws"]:
                if isinstance(kw, dict):
                    k = str(kw.get("k") or "").strip()[:40]
                    if not k:
                        changed = True
                        continue
                    try:
                        w = max(1, min(9, int(kw.get("w") or 1)))
                    except Exception:
                        w, changed = 1, True
                    if kws.append({"k": k, "w": w}) and len(kws) >= 200:
                        break
                elif isinstance(kw, str) and kw.strip():
                    if kws.append({"k": kw.strip()[:40], "w": 1}) and len(kws) >= 200:
                        break
                else:
                    changed = True
        nl = {"id": wid, "name": name, "enabled": enabled,
              "mode": mode, "cats": cats, "kws": kws}
        if len(kws) < len(l.get("kws") or []):
            changed = True
        out.append(nl)
        if len(out) >= 20:
            changed = True
            break
    return out, changed or len(out) != len(raw)


# V8.1：主流大厂 LLM 接口预设（全部 OpenAI 兼容 chat/completions 协议，一个客户端通吃）。
# API Key 永远不硬编码、不进配置云同步，只存本机 llm_keys.json，由用户自己在设置里填。
LLM_PRESETS = {
    "zhipu":    {"name": "智谱 GLM",        "base": "https://open.bigmodel.cn/api/paas/v4",
                 "models": ["glm-4-flash", "glm-4-air", "glm-4-plus"],
                 "note": "open.bigmodel.cn 注册即送额度；glm-4-flash 免费，晨报任务够用"},
    "kimi":     {"name": "Kimi（月之暗面）", "base": "https://api.moonshot.cn/v1",
                 "models": ["moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"],
                 "note": "platform.moonshot.cn 注册（与 Kimi App 会员是两套账号）；按量计费，本任务每天几分钱"},
    "deepseek": {"name": "DeepSeek",        "base": "https://api.deepseek.com/v1",
                 "models": ["deepseek-chat", "deepseek-reasoner"],
                 "note": "platform.deepseek.com 注册；便宜量大"},
    "qwen":     {"name": "通义千问",        "base": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                 "models": ["qwen-turbo", "qwen-plus", "qwen-max"],
                 "note": "阿里云百炼 bailian.console.aliyun.com 开通"},
    "doubao":   {"name": "豆包（火山方舟）", "base": "https://ark.cn-beijing.volces.com/api/v3",
                 "models": ["doubao-1-5-pro-32k-250115"],
                 "note": "火山引擎控制台开通模型后，模型名填接入点 ID 或模型版本号"},
    "hunyuan":  {"name": "腾讯混元",        "base": "https://api.hunyuan.cloud.tencent.com/v1",
                 "models": ["hunyuan-turbos-latest", "hunyuan-lite"],
                 "note": "console.cloud.tencent.com/hunyuan 开通；hunyuan-lite 免费"},
    "openai":   {"name": "OpenAI GPT",      "base": "https://api.openai.com/v1",
                 "models": ["gpt-4o-mini", "gpt-4o"],
                 "note": "需海外网络与海外卡；国内环境建议优先用上面几家"},
    "custom":   {"name": "自定义（OpenAI 兼容）", "base": "",
                 "models": [],
                 "note": "任何兼容 OpenAI chat/completions 协议的服务（Ollama、vLLM、中转站等）"},
}


DEFAULT_SETTINGS = {
    "view": "image",         # image / text
    "theme": "light",        # light / dark
    "perSource": 20,         # 全局每源条数（源可单独覆盖）
    "autoRefresh": 10,       # 分钟，0=关闭
    "fontFamily": "",        # 空=系统默认
    "fontScale": 1.0,
    "bgImage": "",           # 背景图（本地文件路径或 data URL）
    "bgOpacity": 0.14,
    "closeAction": "tray",   # tray=关闭退到托盘, exit=直接退出
    "ttsRate": 1.25,
    "ttsEngine": "auto",     # V8.0.10：朗读音色 auto=智能 / piper=小雅离线女声 / sapi=系统 / edge=在线 / web=浏览器
    "sortAgg": "heat",
    "openMode": "app",
    # V8.0.6：浏览器选择——daily=日常浏览器（正常 profile，插件/书签全在，推荐）
    # sys=系统默认 / edge / chrome / custom（extBrowserPath）/ app=独立隔离小窗口（旧行为）
    "extBrowser": "daily",
    "extBrowserPath": "",    # 自定义浏览器 exe 完整路径
    "showOnlyOk": False,     # V8.0.8：默认关闭（开着会把暂时失败的源整条藏起来，侧栏就找不到）
    "_v809okoff": False,     # V8.0.9：一次性迁移标记（把老配置里的 showOnlyOk 关掉）
    "_v809tr": False,        # V8.0.9：一次性迁移标记（旧的「整页翻译显示」归零，统一走标题翻译）
    "startupCheck": True,    # 启动时强制刷新并自动隐藏失败源
    "accent": "",            # 主题配色：空=经典红 / blue / green / violet / cyan / rose / amber
    "translate": "off",      # V7.9.14：翻译默认关闭
    "region": "",            # 地区新闻：省份或「省份 城市」，空=关闭
    "boardCount": 15,        # 总览看板每源条数
    "boardCols": 4,          # 看板列数：0=自动，1~12
    "boardRows": 2,          # 看板行数：1~6
    "orderVer": 0,           # 源默认顺序迁移标记（内部用）
    "srcLocked": False,      # 锁定新闻源：开关不可改，失败源不自动隐藏
    "cats": list(CATS),      # 新闻源分类（用户可自行增删改）
    "hideCats": list(HIDDEN_CATS),  # 侧边栏隐藏的分类（源保留但关闭不抓取）
    "unhideCats": [],        # 用户手动「恢复显示」过的分类，后端不再自动压回 hideCats
    "srcDeleted": [],        # 用户主动删掉的内置源 id：版本升级不再自动补回
    "cookies": {},           # M5.8/V7.5：用户自供 Cookie（{"域名后缀": "k=v; ..."}，仅桌面注入）
    "notifySec": 0,          # 抓取失败通知条：0=不通知（默认关闭），可选 3~20 秒
    "titleTrans": True,      # V8.1.43：按用户要求英文标题默认翻译（前端 trTitleHTML 上原文下译文）
    "titleTransMode": "both",# V8.1.43：both=双语对照（上原文下译文）/ zh=仅译文
    "titleTransStyle": "none",   # V8.1.46：译文下划线样式默认「无」；需要时前端弹窗里再选 dotted/solid 等
    # V7.9.3：推广分类页（推荐页）——展示形式与文案都可定制
    "adStyle": "card",       # card 大卡片 / banner 横幅 / row 列表行
    "adWarm": "你的支持，是我一直更新下去的最大动力 ❤",
    "adWarmSub": "如果这里的内容帮到了你，也欢迎把这块位置留给值得被看见的产品。",
    "adTitle": "作者其他软件 · 美拍姿势库（安卓 APK）",
    "adDesc": "1700+ 宫格图片，拒绝拍照尴尬，记录每一份美好。仅供个人学习拍照使用，禁止商业推广及营收。",
    "adUrl": "https://pan.baidu.com/s/5gZ0hq4QQPHVSmFj_XYwnnA",
    "adContact": "Q&V：460275097",
    # V8.1.13：推广位多条化——除上面的主推广（兼容老字段）外，可挂更多推广卡片。
    # 每项 {"tag":"作者其他软件","title":...,"desc":...,"url":...,
    #       "extra":{"label":"素材资源网","url":"https://..."}}  extra 可空
    "adItems": [
        {"tag": "作者其他软件", "title": "美拍姿势库（安卓 APK）",
         "desc": "1700+ 宫格图片，拒绝拍照尴尬，记录每一份美好。仅供个人学习拍照使用，禁止商业推广及营收。",
         "url": "https://pan.baidu.com/s/5gZ0hq4QQPHVSmFj_XYwnnA", "extra": None},
        {"tag": "作者其他软件", "title": "中文朗读模型试听台（exe桌面端）",
         "desc": "粘贴仓库地址、等它自动下载并识别引擎、点试听。",
         "url": "https://pan.baidu.com/s/5TFZIR8ifAsQIIMlYcl2KWQ", "extra": None},
        {"tag": "推荐", "title": "行测真题图鉴软件（exe桌面端）",
         "desc": "2016 至 2026 年国考省考合集资料，附离线刷题软件。",
         "url": "https://pan.quark.cn/s/f10b5ec8081d#/list/share",
         "extra": {"label": "素材资源网", "url": "https://www.sucaizy.com/"}},
    ],
    # V8.0.5：题目缓存（AI 数据源）——每天一个文件夹，JSONL 逐行落盘，可被 AI/智能体直接读取分析
    "titlesDir": "",         # 题目缓存根目录，空=默认 data_dir()/titles
    "titlesKeep": 30,        # V8.0.8：历史保留天数，默认 30 天；0=永久保留（可选 30/90/365）
    # ---------------- V8.1：我的关注 + AI 研究台 ----------------
    # 我的关注：多清单关键词权重过滤。每条 {"id","name","enabled","mode","cats","kws"}
    #   mode: "filter"=只看命中条目 / "pin"=命中置顶、其余保留
    #   cats: 作用范围（分类清单，空=全部分类）；kws: [{"k":关键词,"w":权重1-5}]
    "watchLists": [],
    # LLM 接口（API Key 存本机 llm_keys.json，不进配置、不跟云同步、不进 /api/config）
    "llmProvider": "zhipu",  # 预设 id，见 LLM_PRESETS
    "llmBase": "",           # 接口地址（空=用预设默认；provider=custom 时必填）
    "llmModel": "",          # 模型名（空=用预设默认第一个）
    "llmTemp": 0.5,          # 温度 0~1（全局默认；任务级温度见 llmTasks）
    # V8.0.23：设置页六组信息架构（A 接口 / B 任务 / C 提示词 / D 质量 / E 隐私 / F 定时）
    "llmTasks": None,        # 8 个任务表 [{id,on,model,temp,maxN}]（None=首次取默认）
    "llmGates": None,        # 四道闸 {evidence,numbers,assertion,schema}
    "llmSend": None,         # 发送范围 {title,summary,fulltext,notes,theme}
    "llmPrompts": None,      # 提示词版本库 {task:{cur,ver,hist}}
    "llmDailyCap": 300,      # 每日调用上限；超限转「延后执行」而非失败
    "briefPick": "all",      # 三份简报只跑哪份：all / morning / daily / weekly
    "researchDir": "",       # 研究工作台根目录，空=默认 data_dir()/研究工作台
    # 定时任务（晨报 / 周综述）
    "reportEnabled": True,   # 定时自动生成开关
    "reportMorning": "07:30",        # 每日晨报生成时间 HH:MM
    "reportWeeklyDay": 6,            # 周综述星期：0=周一 … 6=周日（默认周六）
    "reportWeeklyTime": "08:00",     # 周综述生成时间 HH:MM
    # ---------------- V8.1.0：科研线索库（AI 研究台） ----------------
    "labEnabled": True,              # 后台自动挖掘/生成简报
    "labBriefTime": "20:00",         # 每日科研简报生成时间（晚间推送）
    "labPush": False,                # V8.4.2：三端仅 APK 默认开启启动提醒；EXE/网页默认不提醒
    "labPushEvery": 1,               # 推送频率：1=每天 / 2=隔天 / 3=每三天
    "labHarvest": True,              # V8.0.16：按词库核心词做定向检索（热榜源没有学术/政策内容时保底）
    "labHarvestN": 3,                # 每个词库每次检索几个核心词（1~4）
    "labJournals": True,             # V8.0.22：期刊库通道——经济期刊分类下的国内/国外期刊也进线索库
    "labJournalEvery": 7,            # V8.0.24 / V8.3.2：期刊通道默认每周一次，不每日自动检索；0=仅使用者手动检索
    # ---- V8.0.24：文献卡数据源（Crossref / OpenAlex）----
    "litMailto": "",                 # 礼貌池邮箱；空则两家直接跳过并在界面提示
    "litCacheDays": 90,              # 缓存有效期（被引数允许陈旧）
    "litWorkers": 2,                 # 并发上限 3，别跟新闻源抢
    "labWorkers": 6,                 # V8.1.49：AI科研定向检索/文献提取并发（6 线程）。
                                     # 实测 5方向×3词=15 请求，串行 1 线程约 20s；6 线程约 4s。
                                     # 不用 16：360/SciEngine 并发过高会 429/反爬，且抢 GIL 拖慢 UI
                                     # （新闻板块默认也只 4）。若上游变宽松可在设置里调高到 8~12。
    "litAbsFallback": "s2",          # 摘要为空时先问谁：s2 / none
    # ---- V8.0.25 [27] 默认值全表（md 4.8，写进代码；用户只改"每天几条"）----
    "labDailyTarget": 5,             # 每日目标条数（滑块值，阈值由它自动校准）
    "briefMorningCap": 12,           # 晨报上限：总计 12（每方向 ≤3）
    "litAbstractTtlDays": 730,       # 摘要缓存 24 个月
    "newsWorkers": 4,                # 并发：新闻 4
    "journalWorkers": 2,             # 并发：期刊 2
    "labFetchTime": "07:10",         # 期刊/新闻抓取时间
    # （晨报 07:30 / 周报周日 08:00 用上面的 reportMorning / reportWeeklyDay / reportWeeklyTime）
    "labWizardDone": False,          # 首启三步向导是否完成
}


# ---------------------------------------------------------------- 腾讯云 CloudBase（M8.0 账号与云同步）
# 纯标准库 HTTP 客户端：邮箱注册/登录/验证码/找回密码 + 配置 JSON 云同步
# 接口文档：https://docs.cloudbase.net/http-api/auth/*
CB_ENV = "quickest-ocelot-d9fti0mr03ae447f"
# V8.1.15：默认走自建服务器（用户配置/账号/反馈上云到自己的 VPS）。
# REBANG_CLOUD_BASE 可覆盖：①回滚到腾讯云 = https://%s.api.tcloudbasegateway.com ②本地调试。
CB_BASE = os.environ.get("REBANG_CLOUD_BASE") or "http://198.44.11.254/cb"
# 匿名访问（反馈提交/公开列表）用的 publishable key（公开性质，可随客户端分发）
CB_PUBKEY = (
    "eyJhbGciOiJSUzI1NiIsImtpZCI6IjNhNDAwMWE4LTEzMWItNDM4My1iZDY1LTQ2YmQ5OGM3N2UwZCJ9."
    "eyJpc3MiOiJodHRwczovL3F1aWNrZXN0LW9jZWxvdC1kOWZ0aTBtcjAzYWU0NDdmLmFwLXNoYW5naGFpLnRjYi1hcGkudGVuY2VudGNsb3VkYXBpLmNvbSIsInN1YiI6ImFub24iLCJhdWQiOiJxdWlja2VzdC1vY2Vsb3QtZDlmdGkwbXIwM2FlNDQ3ZiIsImV4cCI6NDA5ODEzODU5NSwiaWF0IjoxNzk0NDU1Mzk1LCJub25jZSI6ImxZQ2h3NTREU3BlRXJjTUthd1BMdEEiLCJhdF9oYXNoIjoibFlDaHc1NERTcGVFcmNNS2F3UEx0QSIsIm5hbWUiOiJBbm9ueW1vdXMiLCJzY29wZSI6ImFub255bW91cyIsInByb2plY3RfaWQiOiJxdWlja2VzdC1vY2Vsb3QtZDlmdGkwbXIwM2FlNDQ3ZiIsIm1ldGEiOnsicGxhdGZvcm0iOiJQdWJsaXNoYWJsZUtleSJ9LCJyb2xlIjoiYW5vbiIsImlzX2Fub255bW91cyI6dHJ1ZSwiYXBwX21ldGFkYXRhIjp7InByb3ZpZGVyIjoiYW5vbnltb3VzIiwicHJvdmlkZXJzIjpbImFub255bW91cyJdfSwidXNlcl9tZXRhZGF0YSI6eyJuYW1lIjoiQW5vbnltb3VzIn0sInVzZXJfdHlwZSI6IiIsImNsaWVudF90eXBlIjoiY2xpZW50X3VzZXIiLCJpc19zeXN0ZW1fYWRtaW4iOmZhbHNlfQ."
    "szuraJYjk8--IbESgWZLWM-GcmzOEhgs6MY8VH0MKnTptz8vACdygmc-20b-j52aQk9ptPyZTHIUK7eR0tO1hQcEWzWi46pA0bYUMnz_RYkykTuf5_rrgK1GeU7ybkoiTApmBB4L59hYkARQVjEetfqV_naajJQXCIpIsp3Ug8vVmt0JKj1WW7YsXIhd77tns19g-VFsHX2st7d_cF15e7Xg1G9CVz4-j7dUySOiahZe2gvKN014FE5KIciOaPBsWljm_2PUvoAl-ex6-elX5why5o7i47rPGlKNAmGjr2ulURjPxPqDyIlvdzODq79YVkuu5HtglipMJkc6tp2ncg"
)
AUTH_PATH = os.path.join(data_dir(), "热榜助手账号.json")
FEEDBACK_ADMIN_EMAIL = "460275097@qq.com"   # 管理员：登录此邮箱可审核建议/反馈、改推广位
# V7.9.4：推广位（推荐页广告）只允许作者改。这些字段存服务端，所有客户端只读。
AD_KEYS = ("adStyle", "adWarm", "adWarmSub", "adTitle", "adDesc", "adUrl", "adContact", "adItems")


def _clean_ad_items(raw):
    """V8.1.13：清洗推广位多条清单（脏数据压掉，最多 12 条）。"""
    if not isinstance(raw, list):
        return []
    out = []
    for it in raw[:12]:
        if not isinstance(it, dict):
            continue
        title = str(it.get("title") or "").strip()[:80]
        url = str(it.get("url") or "").strip()[:300]
        if not title or not url:
            continue
        extra = it.get("extra") if isinstance(it.get("extra"), dict) else None
        ex = None
        if extra:
            lab = str(extra.get("label") or "").strip()[:20]
            eurl = str(extra.get("url") or "").strip()[:300]
            if lab and eurl:
                ex = {"label": lab, "url": eurl}
        out.append({"tag": str(it.get("tag") or "").strip()[:20],
                    "title": title,
                    "desc": str(it.get("desc") or "").strip()[:200],
                    "url": url, "extra": ex})
    return out


_ADMIN_CACHE = {"ts": 0.0, "ok": False}


def is_admin():
    """当前进程是否处于「作者本人已登录」状态。
    必须是有效登录态（token 可用或能续期），不能只看残留的用户信息，
    否则作者登录过一次后服务端会一直以为是管理员，谁都能改推广位。"""
    now = time.time()
    if now - _ADMIN_CACHE["ts"] < 20:
        return bool(_ADMIN_CACHE["ok"])
    ok = False
    try:
        u = ACCOUNT.user or {}
        if (u.get("email") or "").strip().lower() == FEEDBACK_ADMIN_EMAIL.lower():
            if ACCOUNT.access_token and now < (ACCOUNT.expires_at or 0):
                ok = True
            else:
                ok = bool(ACCOUNT.resume())
    except Exception:
        ok = False
    _ADMIN_CACHE["ts"], _ADMIN_CACHE["ok"] = now, ok
    return ok


def ad_block():
    """推广位内容（作者在服务端设定，所有客户端拉取同一份）。
    V8.1.13：adItems 为多条推广卡片；为空时回退用主推广字段拼一条，老数据不丢。"""
    s = CFG.settings or {}
    out = {k: s.get(k, DEFAULT_SETTINGS.get(k, "")) for k in AD_KEYS}
    items = _clean_ad_items(out.get("adItems"))
    if not items:
        items = [{"tag": "作者其他软件", "title": out.get("adTitle") or "",
                  "desc": out.get("adDesc") or "", "url": out.get("adUrl") or "",
                  "extra": None}]
        items = [i for i in items if i["title"] and i["url"]]
    out["adItems"] = items
    return out


def _cb_headers(token=None, extra=None):
    h = {"Content-Type": "application/json", "Accept": "application/json",
         "User-Agent": UA, "x-device-id": _device_id()}
    if token:
        h["Authorization"] = "Bearer " + token
    elif CB_PUBKEY:
        h["Authorization"] = "Bearer " + CB_PUBKEY   # 匿名角色（anon）
    if extra:
        h.update(extra)
    return h


def _cb_request(method, path, body=None, token=None, extra=None, timeout=15):
    """CloudBase HTTP API 统一封装。返回 (ok, data_dict)；data_dict 含 error 描述。"""
    url = CB_BASE + path
    data = json.dumps(body or {}).encode("utf-8") if method in ("POST", "PATCH", "PUT") else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers=_cb_headers(token, extra))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            out = json.loads(raw.decode("utf-8") or "{}") if raw else {}
        return True, out
    except urllib.error.HTTPError as e:
        try:
            out = json.loads(e.read().decode("utf-8") or "{}")
        except Exception:
            out = {}
        desc = out.get("error_description") or out.get("error") or ("HTTP %s" % e.code)
        return False, {"error": desc, "code": e.code, "raw": out}
    except Exception as e:
        return False, {"error": str(e) or e.__class__.__name__, "code": 0}


def _device_id():
    """设备码：识别设备，让不同电脑/手机的本地设置互不影响。"""
    d = data_dir()
    p = os.path.join(d, "设备码.txt")
    try:
        with open(p, "r", encoding="utf-8") as f:
            did = f.read().strip()
        if did:
            return did
    except Exception:
        pass
    did = "dev_" + hashlib.md5((socket.gethostname() + str(time.time())).encode()).hexdigest()[:20]
    try:
        with open(p, "w", encoding="utf-8") as f:
            f.write(did)
    except Exception:
        pass
    return did


def _src_state_of(sources):
    """提取新闻源的用户可改状态（顺序、改名、分类、开关），用于云同步。
       只存轻量字段，404 个源约几十 KB，换来同账号三端侧边栏完全一致。"""
    out = []
    for i, s in enumerate(sources or []):
        if not isinstance(s, dict):
            continue
        sid = s.get("id")
        if not sid:
            continue
        out.append({"id": sid, "o": i,
                    "n": s.get("name"), "c": s.get("cat"),
                    "e": s.get("enabled", True)})
    return out

def _apply_src_state(sources, state):
    """把云端源状态应用到本地 sources：按 o 重排 + 覆盖改名/分类/开关。
       本地新增但云端没有的源保持原位追加。"""
    try:
        idx = {str(x.get("id")): x for x in state if isinstance(x, dict) and x.get("id")}
        if not idx:
            return sources
        # 用云端顺序重排：能匹配到的按 o 排，匹配不到的（本地新源）放最后
        def key(s):
            x = idx.get(str(s.get("id")))
            return (0, int(x.get("o", 0))) if x else (1, 0)
        sources.sort(key=key)
        for s in sources:
            x = idx.get(str(s.get("id")))
            if not x:
                continue
            if x.get("n") is not None:
                s["name"] = x["n"]
            if x.get("c") is not None:
                s["cat"] = x["c"]
            if x.get("e") is not None:
                s["enabled"] = bool(x["e"])
    except Exception:
        pass
    return sources


class Account:
    """登录态与云端配置同步。凭证存本地 auth 文件，重启自动续期（记住登录状态）。"""

    def __init__(self):
        self.user = None          # {sub, email, nickname}
        self.access_token = ""
        self.refresh_token = ""
        self.expires_at = 0
        self._load()

    # ---- 凭证持久化 ----
    def _load(self):
        try:
            with open(AUTH_PATH, "r", encoding="utf-8") as f:
                d = json.loads(f.read())
            self.user = d.get("user")
            self.access_token = d.get("access_token") or ""
            self.refresh_token = d.get("refresh_token") or ""
            self.expires_at = d.get("expires_at") or 0
        except Exception:
            pass

    def _save(self):
        try:
            with open(AUTH_PATH, "w", encoding="utf-8") as f:
                json.dump({"user": self.user, "access_token": self.access_token,
                           "refresh_token": self.refresh_token,
                           "expires_at": self.expires_at}, f, ensure_ascii=False)
        except Exception:
            pass

    def _clear(self):
        self.user, self.access_token, self.refresh_token, self.expires_at = None, "", "", 0
        try:
            os.remove(AUTH_PATH)
        except Exception:
            pass

    def _apply_token(self, r):
        """登录/注册/刷新响应 → 保存凭证。"""
        self.access_token = r.get("access_token") or ""
        self.refresh_token = r.get("refresh_token") or self.refresh_token
        self.expires_at = time.time() + int(r.get("expires_in") or 7200) - 120
        self._save()

    # ---- 静默续期（下次打开软件自动登录） ----
    def resume(self):
        if not self.refresh_token:
            return False
        if self.access_token and time.time() < self.expires_at:
            return bool(self.user)
        # 尝试两种官方刷新端点（以实际生效者为准，见 /auth/v1/* 文档）
        ok, r = _cb_request("POST", "/auth/v1/token",
                            {"grant_type": "refresh_token", "refresh_token": self.refresh_token})
        if not ok or not r.get("access_token"):
            ok, r = _cb_request("POST", "/auth/v1/refresh_access_token",
                                {"refresh_token": self.refresh_token})
        if ok and r.get("access_token"):
            self._apply_token(r)
            return bool(self.user)
        log("账号续期失败：%s" % (r.get("error") or "unknown"))
        return False

    # ---- 注册 / 登录 / 找回密码 ----
    def send_code(self, email, exist_only=False):
        """发送邮箱验证码。exist_only=True 用于找回密码（账号必须已注册）。"""
        ok, r = _cb_request("POST", "/auth/v1/verification",
                            {"email": email, "target": "USER" if exist_only else "ANY"})
        if not ok:
            return False, r.get("error") or "发送失败"
        return True, {"vid": r.get("verification_id"), "is_user": bool(r.get("is_user"))}

    def _verify_code(self, vid, code):
        ok, r = _cb_request("POST", "/auth/v1/verification/verify",
                            {"verification_id": vid, "verification_code": str(code)})
        if not ok or not r.get("verification_token"):
            return None, r.get("error") or "验证码错误"
        return r.get("verification_token"), None

    def register(self, email, code, vid, password, nickname):
        vt, err = self._verify_code(vid, code)
        if err:
            return False, err
        body = {"email": email, "verification_token": vt, "password": password}
        if nickname:
            body["username"] = nickname[:24]
        ok, r = _cb_request("POST", "/auth/v1/signup", body)
        if not ok:
            return False, r.get("error") or "注册失败"
        self._apply_token(r)
        self.user = {"sub": r.get("sub"), "email": email, "nickname": nickname}
        self._save()
        return True, {}

    def login(self, email, password):
        # 邮箱密码登录：官方 signin 的 username 位置接受邮箱
        ok, r = _cb_request("POST", "/auth/v1/signin", {"username": email, "password": password})
        if not ok or not r.get("access_token"):
            ok2, r2 = _cb_request("POST", "/auth/v1/signin", {"email": email, "password": password})
            if ok2 and r2.get("access_token"):
                ok, r = ok2, r2
        if not ok or not r.get("access_token"):
            return False, r.get("error") or "登录失败"
        self._apply_token(r)
        self.user = {"sub": r.get("sub"), "email": email}
        self._save()
        # 拉昵称（可选，失败不影响登录）
        ok2, me = _cb_request("GET", "/auth/v1/user/me", token=self.access_token)
        if ok2 and isinstance(me.get("user_metadata"), dict) and me["user_metadata"].get("name"):
            self.user["nickname"] = me["user_metadata"]["name"]
            self._save()
        return True, {}

    def logout(self):
        if self.access_token:
            _cb_request("POST", "/auth/v1/signout", {}, token=self.access_token)
        self._clear()

    def reset_password(self, email, code, vid, new_password):
        """找回密码：邮箱验证码校验通过 → 直接设置新密码。
        策略：① 先试专用重置端点；② 兜底用 verification_token 免密登录后改密。"""
        vt, err = self._verify_code(vid, code)
        if err:
            return False, err
        ok, r = _cb_request("POST", "/auth/v1/user/password/reset",
                            {"verification_token": vt, "new_password": new_password,
                             "confirm_password": new_password})
        if ok:
            return True, {}
        # 兜底：验证码免密登录（这本身也是官方登录方式），登录后修改密码
        ok2, r2 = _cb_request("POST", "/auth/v1/signin", {"verification_token": vt})
        if ok2 and r2.get("access_token"):
            self._apply_token(r2)
            self.user = {"sub": r2.get("sub"), "email": email}
            self._save()
            ok3, r3 = _cb_request("PATCH", "/auth/v1/user/password",
                                  {"new_password": new_password,
                                   "confirm_password": new_password},
                                  token=self.access_token)
            if ok3:
                return True, {}
            return False, r3.get("error") or "新密码设置失败"
        return False, r.get("error") or "重置失败"

    # ---- 配置云同步（绑定账号的配置 JSON） ----
    def _ensure_token(self):
        if not self.user:
            return False
        if self.access_token and time.time() < self.expires_at:
            return True
        return self.resume()

    def cloud_push(self, settings, favorites=None, custom_sources=None, src_state=None):
        """把该账号的设置习惯上传云端（user_config 表，RLS 按用户隔离）。
        节约云存储：自动同步只传 settings + favorites；只有手动「备份到云端」
        才额外上传新增（非内置）的新闻源。浏览记录只存本地，不上传。"""
        if not self._ensure_token():
            return False, "未登录或登录已过期"
        # V7.9.4：推广位不跟着账号云同步（作者在服务端唯一维护，避免账号配置把它覆盖掉）
        # V8.0.2：窗口形式（openMode）属于本机习惯，不进云端，避免换端登录后被改成浏览器模式
        # V8.0.6：extBrowser/extBrowserPath 同理（每台电脑装的浏览器不一样）
        settings = {k: v for k, v in (settings or {}).items()
                    if k not in AD_KEYS and k not in ("openMode", "extBrowser", "extBrowserPath")}
        payload = {"settings": settings, "favorites": favorites or [],
                   "ver": APP_VER, "ts": time.time(), "device": _device_id()}
        if custom_sources:
            payload["custom_sources"] = custom_sources
        # V8.1.24：把新闻源的顺序/改名/分类/开关状态一起上云，保证同账号三端侧边栏一致
        if src_state is not None:
            payload["src_state"] = src_state
        body = {"user_id": self.user.get("sub"), "config": payload,
                "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        # PostgREST 风格 upsert：user_id 主键冲突时更新
        ok, r = _cb_request("POST", "/v1/rdb/rest/user_config", body, token=self.access_token,
                            extra={"Prefer": "resolution=merge-duplicates"})
        if ok:
            return True, {}
        return False, r.get("error") or "上传失败"

    def cloud_pull(self):
        """拉取当前账号的云端配置 JSON；云端无配置时返回 (True, None)。"""
        if not self._ensure_token():
            return False, "未登录或登录已过期"
        uid = urllib.parse.quote(str(self.user.get("sub") or ""))
        ok, r = _cb_request("GET", "/v1/rdb/rest/user_config?user_id=eq.%s&select=config" % uid,
                            token=self.access_token)
        if not ok:
            return False, r.get("error") or "下载失败"
        rows = r if isinstance(r, list) else (r.get("data") or [])
        if not rows:
            return True, None
        cfg = rows[0].get("config") or {}
        return True, cfg


ACCOUNT = Account()


# 微信收款码（作者提供，内置默认；用户可在“关于”页替换或清除）
QR_B64 = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAYEBQYFBAYGBQYHBwYIChAKCgkJChQODwwQFxQYGBcUFhYaHSUfGhsjHBYWICwgIyYn"
    "KSopGR8tMC0oMCUoKSj/2wBDAQcHBwoIChMKChMoGhYaKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgoKCgo"
    "KCgoKCgoKCj/wAARCAJ9ApYDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUF"
    "BAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVW"
    "V1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi"
    "4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAEC"
    "AxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVm"
    "Z2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq"
    "8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD6pooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooo"
    "oAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKK"
    "KKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKAC"
    "iiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiig"
    "AooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooo"
    "oAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKK"
    "KKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKKAC"
    "iiigAooooAKKKKACiiigArwr9p/4l+Ifh3/wjX/CNy2yfb/tPnedCJM7PK249PvtXutfK37c/wDzJP8A2+/+29AHn/8Aw0t8Qv8A"
    "n403/wAAx/jR/wANL/EP/n50z/wEH+NeKUUAe1/8NL/EP/n50z/wEH+NH/DS/wAQ/wDn50z/AMBB/jXilFAHtf8Aw0v8Q/8An50z"
    "/wABB/jR/wANL/EP/n50z/wEH+NeKUUAe1/8NL/EP/n50z/wEH+NH/DS/wAQ/wDn50z/AMBB/jXilFAHtf8Aw0v8Q/8An50z/wAB"
    "B/jR/wANL/EP/n50z/wEH+NeKUUAe1/8NL/EP/n50z/wEH+NH/DS/wAQ/wDn50z/AMBB/jXilFAH3f8AszfELXfiFoWs3XiOS3ea"
    "1uUijMMQjG0rk59a9lr5r/Yh/wCRV8S/9fsf/ouvpSgD5Y+PPxs8X+DPiVqGiaJNZLYwxQsgltg7ZaMMefqa88/4aW+If/Pxpv8A"
    "4Br/AI1V/av/AOS2av8A9cbf/wBFLXj9AH6b+AtTuNa8DeHdVvipu77Tra5mKrgF3iVmwOwyTWzcMUgkcdVUkflXMfCX/klfg3/s"
    "DWf/AKJSulvP+PSb/cP8qAPhz/hpf4hf8/Om/wDgGP8AGj/hpf4hf8/Om/8AgGP8a8UooA9r/wCGl/iF/wA/Om/+AY/xo/4aX+IX"
    "/Pzpv/gGP8a8UooA9r/4aX+IX/Pzpv8A4Bj/ABo/4aX+IX/Pzpv/AIBj/GvFKKAPa/8Ahpf4hf8APzpv/gGP8aP+Gl/iF/z86b/4"
    "Bj/GvFKKAPa/+Gl/iF/z86b/AOAY/wAaP+Gl/iF/z86b/wCAY/xrxSigD2v/AIaX+IX/AD86b/4Bj/Gj/hpf4hf8/Om/+AY/xrxS"
    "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"
    "j4h/8+2m/wDgYP8ACvumigD5s/Zu+EHirwD46vNV8QxWaWkunSWymGcOd5kjYcemENfSdFFABRRRQB8yftD/AAa8WeOviCNX0CKz"
    "ez+xxQ5muAh3KWzx+IrzH/hmj4h/8++m/wDgYP8ACvumigD4W/4Zo+If/Pvpv/gYP8KP+GaPiH/z76b/AOBg/wAK+6aKAPhb/hmj"
    "4h/8++m/+Bg/wrd8B/s9+O9F8c+HdVvrfTxaWOo21zMUugSESVWbAxycA19mUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFA"
    "BRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRR"
    "QAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUU"
    "UUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAF"
    "FFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFABRRRQAUUUUAFFFFA"
    "BRRRQAUUUUAFFFFABRRRQAUUUUAFFFFAH//ZVfv0CQAAAABKMJcL0H4OS1B4Yv2fLETZ"
)
DEFAULT_SETTINGS["qrImage"] = "data:image/jpeg;base64," + QR_B64


def deep_copy(o):
    return json.loads(json.dumps(o, ensure_ascii=False))


# ===== V8.1.28：网页 / APK 的权威「公共基线」——任何人改源只影响自己 =====
# 根因：网页/APK 的 saveCfg() 把整个 settings+sources POST 到共享 /api/config，
# 于是某个用户隐藏/删除源、清空 hideCats 就会覆盖服务器全局配置，其他人跟着变少。
# 方案：服务端在「公网服务模式」下对 /api/config 只提供一份只读的公共基线
# （= 作者 EXE 的 404 源 / 270 启用 / 分类顺序 / 隐藏清单），并拒绝客户端写回
# sources / cats / hideCats / unhideCats / orderVer；个人改动由前端存 localStorage。
_PUBLIC_ENABLED_EXTRA = ["annintmed", "blood", "cellmed", "circulation", "gastro",
                         "jama", "lancet", "natmed", "nejm", "pubmed"]
PUBLIC_SOURCES = deep_copy(DEFAULT_SOURCES)
for _s in PUBLIC_SOURCES:
    if _s["id"] in _PUBLIC_ENABLED_EXTRA:
        _s["enabled"] = True
    # 与作者 EXE 已迁移的分类名保持一致（旧名会让「已隐藏」多出 2 个幽灵分类）
    _cs = [("学术刊" if c == "学术顶刊" else "创业" if c == "创业投融资" else c)
           for c in str(_s.get("cat") or "").split(",") if c]
    if _cs:
        _s["cat"] = ",".join(_cs)
PUBLIC_CATS = ["综合", "科技", "宏观政策", "财经", "小说", "经济期刊", "开源", "娱乐", "社区",
               "天文", "前沿 AI", "环境生态刊", "公共卫生刊", "神经科学刊", "化学化工刊",
               "农林食品刊", "计算机理论刊", "法学与治理刊", "药学与药理刊", "心理学刊",
               "汽车产业", "历史深度", "创业", "学术刊", "城规刊", "能源", "Skill榜",
               "优惠白嫖", "推广", "游戏", "资源", "生物", "运动科学", "医学顶刊", "材料科学刊", "科研基金", "github商店", "huggingface"]
PUBLIC_HIDE_CATS = ["公共卫生刊", "神经科学刊", "化学化工刊", "农林食品刊", "计算机理论刊",
                    "法学与治理刊", "药学与药理刊", "环境生态刊"]
PUBLIC_UNHIDE_CATS = ["前沿 AI", "天文", "生物", "心理学刊", "历史深度", "学术刊",
                      "汽车产业", "城规刊", "能源", "创业", "运动科学", "宏观政策",
                      "Skill榜", "医学顶刊", "材料科学刊", "科研基金", "github商店", "huggingface"]
PUBLIC_CFG_KEYS = ("cats", "hideCats", "unhideCats", "orderVer")


def public_config_payload():
    """公网 /api/config：返回只读公共基线，浏览器个人习惯由 localStorage 叠加。"""
    st = deep_copy(DEFAULT_SETTINGS)
    st["cats"] = deep_copy(PUBLIC_CATS)
    st["hideCats"] = deep_copy(PUBLIC_HIDE_CATS)
    st["unhideCats"] = deep_copy(PUBLIC_UNHIDE_CATS)
    st["orderVer"] = 1
    # 保留作者显式发布的推广位（走 /api/ad 维护，作者唯一来源）
    for k in AD_KEYS:
        if k in CFG.settings:
            st[k] = deep_copy(CFG.settings[k])
    return st


class Config:
    def __init__(self):
        self.is_new = False      # 本次启动前没有本地配置文件（全新安装）
        self.settings = deep_copy(DEFAULT_SETTINGS)
        self.sources = deep_copy(DEFAULT_SOURCES)
        self.favorites = []
        self.history = []
        self._lock = threading.Lock()
        self.load()

    def load(self):
        try:
            self.is_new = not os.path.exists(CONFIG_PATH)
        except Exception:
            self.is_new = False
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except FileNotFoundError:
            self.save()
            return
        except Exception as e:
            log("读取配置失败: %r" % (e,))
            return
        raw_st = raw.get("settings") or {}
        for k, v in raw_st.items():
            # V8.1.11：内部迁移标记（_v8110catfix/_v818mig/_v812hidden…）必须一起读回，
            # 否则每次启动标记丢失 → 一次性迁移每次重跑 → 用户改的分类名被强制回滚。
            if k in DEFAULT_SETTINGS or (isinstance(k, str) and k.startswith("_")):
                self.settings[k] = v
        if "qrImage" not in raw_st and DEFAULT_SETTINGS.get("qrImage"):
            # 旧配置升级：补上内置收款码（用户清除后不会恢复）
            self.settings["qrImage"] = DEFAULT_SETTINGS["qrImage"]
        # V7.9：通知条默认改为 10 秒；旧默认 4 秒不在可选项里 → 视为未设置，跟着升级
        try:
            _ns = int(self.settings.get("notifySec"))
        except Exception:
            _ns = 4
        if _ns not in (0, 3, 5, 8, 10, 15, 20):
            self.settings["notifySec"] = 10
            self.save()
        # V8.0.5：题目缓存配置清洗（目录长度限制 / 保留天数只认 0/30/90/365）
        _td = str(self.settings.get("titlesDir") or "").strip()
        if _td != str(self.settings.get("titlesDir") or ""):
            self.settings["titlesDir"] = _td
        try:
            _tkv = self.settings.get("titlesKeep")
            _tk = 30 if _tkv is None else int(_tkv)
        except Exception:
            _tk = 30
        if _tk not in (0, 30, 90, 365):
            _tk = 30
        # V8.0.9：翻译显示方式改成只看「英文标题翻译显示」，旧的 pageTrans（关/全中文/中英双显）归零
        if not self.settings.get("_v809tr"):
            self.settings["pageTrans"] = ""
            self.settings["_v809tr"] = True
            self.save()
        # V8.1.43：按用户要求默认翻译。老配置 titleTrans=False 恢复为 True，
        # 并补齐新字段 mode/style；用户之后主动关/改的会被尊重（独立标记只跑一次）。
        if not self.settings.get("_v8143tr"):
            if self.settings.get("titleTrans") is False:
                self.settings["titleTrans"] = True
            if not self.settings.get("titleTransMode"):
                self.settings["titleTransMode"] = "both"
            if not self.settings.get("titleTransStyle"):
                self.settings["titleTransStyle"] = "dotted"
            self.settings["_v8143tr"] = True
            self.save()
        # V8.1.46：按用户要求译文默认不带下划线。只把仍是旧默认值 dotted 的归一为 none，
        # 用户主动选过其它样式（solid/wavy/dashed/box…）的照旧保留；一次性只跑一遍。
        if not self.settings.get("_v8146trnone"):
            if self.settings.get("titleTransStyle") == "dotted":
                self.settings["titleTransStyle"] = "none"
            self.settings["_v8146trnone"] = True
            self.save()
        # V8.0.9：老配置里 showOnlyOk 往往是开启的，导致抓取失败的源在侧栏彻底消失、没法去修。
        # 升级后一次性关掉（只关这一次，之后用户自己想开就开）。
        if not self.settings.get("_v809okoff"):
            self.settings["showOnlyOk"] = False
            self.settings["_v809okoff"] = True
            self.save()
        if _tk != self.settings.get("titlesKeep") or _td != self.settings.get("titlesDir"):
            self.settings["titlesKeep"] = _tk
            self.settings["titlesDir"] = _td
            self.save()
        if isinstance(raw.get("sources"), list) and raw["sources"]:
            self.sources = self._norm_sources(raw["sources"])
            # M8.1：下线源无条件从旧配置里删除（不依赖 presetVer 是否变化）
            _keep = [s for s in self.sources if s.get("id") not in REMOVED_SOURCES]
            if len(_keep) != len(self.sources):
                self.sources = _keep
                _gone = list(self.settings.get("srcDeleted") or [])
                for _sid in REMOVED_SOURCES:
                    if _sid not in _gone:
                        _gone.append(_sid)
                self.settings["srcDeleted"] = _gone
                self.save()
            if raw.get("presetVer") != PRESET_VER:
                # 版本升级：内置源的抓取规则随程序更新，用户的开关/顺序/条数保持不变
                self._refresh_builtins()
                self.save()
        else:
            self.sources = deep_copy(DEFAULT_SOURCES)
        self.favorites = raw.get("favorites") or []
        self.history = raw.get("history") or []
        # V8.1.9：分类数据自愈——在一切分类相关清洗之前先归一，避免下游用脏串判断。
        # 无条件、幂等（不挂版本号），只改分类字符串，不动用户开关/隐藏/恢复/自建配置。
        self._sanitize_cats_819()
        # V8.1.10：一次性分类找回迁移——历史配置被反复序列化污染后，很多源的 cat
        # 已被剥成纯「综合」（无噪声字符），常规自愈识别不出来。首次升级时按内置
        # 干净映射全量恢复所有已知源的分类，只改 cat 字符串，不碰任何开关/隐藏/
        # 恢复显示/收藏/校准。独立标记，只跑一次（不挂 PRESET_VER）。
        if not self.settings.get("_v8110catfix"):
            self._catfix_8110()
            self.settings["_v8110catfix"] = 1
            self.save()
        # V8.1.11：一次性把源清单/顺序/分类对齐到作者 EXE 的内置清单。
        # 老配置（含线上历史配置）源少、顺序乱、缺新源——按内置 409 源整体重建，
        # 并按 id 保留用户的 enabled/top/calib/count/note 等个人改动；只跑一次。
        if not self.settings.get("_v8111sync"):
            self._sync_sources_8111()
            self.settings["_v8111sync"] = 1
            self.save()
        # V8.1.43：把新增的 25 个运动科学源补进已存在的本机配置（作者 EXE / 网页服务器）。
        # 老配置的 _v8111sync 早已打过，不会再整体重建；这里按 id 单独补齐缺失的新源，
        # 不碰用户已有的开关/顺序/条数/分类。只跑一次，独立标记 _v8143sports。
        if not self.settings.get("_v8143sports"):
            self._sync_sports_8143()
            self.settings["_v8143sports"] = 1
            self.save()
        # V8.1.48：补齐新增的「科研基金」官网通知源 + 分类（作者 EXE / 网页服务器）。
        # 按 id 幂等补齐缺失项，不碰用户已有源；分类加入 cats（若缺失）。独立标记 _v8148fund。
        if not self.settings.get("_v8148fund"):
            self._sync_fund_8148()
            self.settings["_v8148fund"] = 1
            self.save()
        # V8.1.50：修复老用户 EXE 科研基金分类长期只有历史 4 源的问题。
        # 根因：_v8148fund 标记在 V8.1.48 首启就打过（那时 _FUND_EXTRA 仅 4 源），
        # 之后 V8.1.48 把 _FUND_EXTRA 扩到 20 源、V8.1.49 继续，标记已存在→永不重跑，
        # 本地 config 永远停在 4 源（网页版走 PUBLIC_SOURCES 动态 20 源所以正常）。
        # 这里换新标记再幂等跑一次：只补 id 缺失的源、不覆盖用户开关/顺序/删除，
        # 并把「科研基金」分类补进 cats/unhideCats，确保侧栏可见。
        if not self.settings.get("_v8150fund20"):
            self._sync_fund_8148()
            cats = self.settings.get("cats")
            if isinstance(cats, list) and "科研基金" not in cats:
                cats.append("科研基金")
            unh = self.settings.get("unhideCats")
            if isinstance(unh, list) and "科研基金" not in unh:
                unh.append("科研基金")
            self.settings["_v8150fund20"] = 1
            self.save()
        # V8.1.50：全量源清单对齐（终极修复「新源/新分类迭代后不显示」）。
        # 根因：线上真实 data_dir（/var/lib/rebang）老配置只有 72 源，且 _v8111sync /
        # _v8143sports / _v8148fund 三个一次性标记早已打过，导致后续新增的 aa_index、
        # 20 个科研基金源等永远补不进来；网页版前端走 PUBLIC_SOURCES 看着正常，
        # 但 /api/hot 用 CFG.sources 抓不到（ai_aa 缺失→AA 榜停在旧缓存、基金只剩 4 源）。
        # 这里用 V8.1.11 的同款全量对齐按 DEFAULT_SOURCES 重建一次，按 id 保留用户
        # 个人改动（开关/置顶/条数/校准/备注），删除用户已删源，尊重 srcDeleted，
        # 用户自建源保留。独立标记 _v8150fullsync，只跑一次，之后新增源走各版本迁移。
        if not self.settings.get("_v8150fullsync"):
            self._sync_sources_8111()
            # 再补一次基金源（_sync_sources_8111 已按 DEFAULT_SOURCES 全量重建，
            # 这里确保分类在 cats/unhideCats 里可见，双保险）
            self._sync_fund_8148()
            cats = self.settings.get("cats")
            if isinstance(cats, list) and "科研基金" not in cats:
                cats.append("科研基金")
            unh = self.settings.get("unhideCats")
            if isinstance(unh, list) and "科研基金" not in unh:
                unh.append("科研基金")
            self.settings["_v8150fullsync"] = 1
            self.save()
            log("V8.1.50 全量源对齐：%d 源 / 基金 %d 源" % (
                len(self.sources),
                sum(1 for s in self.sources if "科研基金" in str(s.get("cat", "")))))
        # V8.2.5：补齐 GitHub Trending 变体/开发者榜/第三方榜到「开源」分类。
        # 一次性标记，按 id 幂等追加，不碰用户已有源；重复运行无害。
        if not self.settings.get("_v825ghsync"):
            self._sync_gh_825()
            self.settings["_v825ghsync"] = 1
            self.save()
        # V8.3.9：幂等补齐 GitHub商店 116 源 + 一级分类（不依赖一次性标记，老配置必补齐）
        if self._sync_ghstore_839():
            self.save()
        # M8.2：一次性摘掉「国际新闻」「币圈」两个分类（含隐藏清单里的记录）
        # 每次加载都无条件剔除（旧客户端保存设置时会把它们塞回来，所以不能只做一次）
        _c = strip_drop_cats(self.settings.get("cats"))
        if _c != list(self.settings.get("cats") or []):
            self.settings["cats"] = _c
            self.save()
        if not self.settings.get("catDropVer"):
            self.settings["hideCats"] = strip_drop_cats(self.settings.get("hideCats"))
            self.settings["catDropVer"] = 1
            self.save()
        # V8.0.6：浏览器选择清洗（脏值回退 daily）
        if self.settings.get("extBrowser") not in ("daily", "sys", "edge", "chrome", "custom", "app"):
            self.settings["extBrowser"] = "daily"
            self.save()
        # V8.1：我的关注清单 / LLM 配置 / 定时报告清洗
        _wl, _wch = _norm_watchlists(self.settings.get("watchLists"))
        if self.settings.get("llmProvider") not in LLM_PRESETS:
            self.settings["llmProvider"] = "zhipu"
            _wch = True
        try:
            _lt = float(self.settings.get("llmTemp"))
        except Exception:
            _lt, _wch = 0.5, True
        if not (0 <= _lt <= 1.5):
            _lt, _wch = 0.5, True
        self.settings["llmTemp"] = _lt
        try:
            _rd_i = int(self.settings.get("reportWeeklyDay"))
        except Exception:
            _rd_i, _wch = 6, True
        if not (0 <= _rd_i <= 6):
            _rd_i, _wch = 6, True
        self.settings["reportWeeklyDay"] = _rd_i
        for _rk, _rdef in (("reportMorning", "07:30"), ("reportWeeklyTime", "08:00")):
            _rv = str(self.settings.get(_rk) or "")
            if not re.fullmatch(r"\d{1,2}:\d{2}", _rv.strip()):
                self.settings[_rk] = _rdef
                _wch = True
            else:
                _hh, _mm = _rv.strip().split(":")
                if not (0 <= int(_hh) <= 23 and 0 <= int(_mm) <= 59):
                    self.settings[_rk] = _rdef
                    _wch = True
        if _wch:
            self.settings["watchLists"] = _wl
            self.save()
        _ebp = str(self.settings.get("extBrowserPath") or "").strip()
        if _ebp != str(self.settings.get("extBrowserPath") or ""):
            self.settings["extBrowserPath"] = _ebp
            self.save()
        # M9.1：隐藏分类每次加载都强制生效——旧客户端/云同步把它们塞回来也照样压下去
        #       （侧边栏不显示 + 源关闭不抓取；用户想用某个隐藏分类需在设置里重新开启）
        _h = list(self.settings.get("hideCats") or [])
        _unh = [c for c in (self.settings.get("unhideCats") or []) if isinstance(c, str)]
        _m = [c for c in HIDDEN_CATS if c not in _h and c not in _unh]
        if _m:
            self.settings["hideCats"] = _h + _m
            self.save()
        # 按 hideCats 实际内容关闭源：用户点「恢复显示」把分类移出 hideCats 后，源不再被强关
        _hs = set(self.settings.get("hideCats") or []) - {"推广"}   # 推广分类不可隐藏
        if _hs != set(self.settings.get("hideCats") or []):
            self.settings["hideCats"] = [c for c in (self.settings.get("hideCats") or []) if c != "推广"]
            self.save()
        _hc = False
        for _s2 in self.sources:
            # V8.0.2：一个源可以有多个分类，只要还有一个分类是显示的就不关
            _sc = split_cat(_s2.get("cat"))
            if _sc and all(c in _hs for c in _sc) and _s2.get("enabled"):
                _s2["enabled"] = False
                _hc = True
        if _hc:
            self.save()
        # 老配置升级：源用到的分类若不在清单里（如新增「Agent」），自动纳入并持久化
        cats = list(self.settings.get("cats") or [])
        changed = False
        # V8.0.2：「GitHub今日上升」同时属于「开源」「资源」
        for s in self.sources:
            if s.get("id") == "github":
                _gc = split_cat(s.get("cat"))
                for c in ("开源", "资源"):
                    if c not in _gc:
                        _gc.append(c)
                _gj = ",".join(_gc)
                if _gj != (s.get("cat") or ""):
                    s["cat"] = _gj
                    changed = True
        for s in self.sources:
            for c in split_cat(s.get("cat")):
                if c and c not in cats:
                    cats.append(c)
                    changed = True
        cats = strip_drop_cats(cats)
        if changed or cats != list(self.settings.get("cats") or []):
            self.settings["cats"] = cats
            self.save()
        # V7.9.3：「推广」分类是推荐页，不挂在任何源上，老配置升级时单独补进来
        if "推广" not in (self.settings.get("cats") or []):
            c2 = list(self.settings.get("cats") or [])
            c2.append("推广")
            self.settings["cats"] = c2
            self.save()
        # M8.1：源默认顺序一次性迁移（按用户指定顺序；之后手动拖动仍保留）
        if not self.settings.get("orderVer"):
            _ord = {sid: i for i, sid in enumerate(SOURCE_ORDER)}
            self.sources.sort(key=lambda s: _ord.get(s.get("id"), len(SOURCE_ORDER)))
            self.settings["orderVer"] = 1
            self.save()
        # V8.1.8：一次性数据迁移（宏观政策源归位 / 白嫖改名 / 楼市基建删除）
        if not self.settings.get("_v818mig"):
            self._v818_migrate()
            self.settings["_v818mig"] = 1
            self.save()

    def _sync_sources_8111(self):
        """V8.1.11 一次性把源清单/顺序对齐到作者 EXE 内置清单（409 源）。
        老配置（含线上历史配置）源少、顺序乱、缺新源——按内置清单整体重建，
        按 id 保留用户个人改动（开关/置顶/条数/校准/备注），删除用户已删的源；
        分类清单也对齐到内置 CATS（保留用户隐藏/恢复显示状态）。
        只跑一次，独立标记 _v8111sync，不挂 PRESET_VER。"""
        gone = set(self.settings.get("srcDeleted") or [])
        old = {s.get("id"): s for s in self.sources if isinstance(s, dict)}
        keep_fields = ("enabled", "top", "calib", "search_sel", "count", "note")
        rebuilt = []
        for d in DEFAULT_SOURCES:
            sid = d.get("id")
            if sid in gone:
                continue
            src = deep_copy(d)
            o = old.get(sid)
            if o:  # 保留用户对内置源的个人改动
                for k in keep_fields:
                    if k in o:
                        src[k] = deep_copy(o[k])
            rebuilt.append(src)
        # 用户自建源（不在内置清单里）保留，追加到末尾
        for sid, o in old.items():
            if sid not in {s["id"] for s in rebuilt} and o.get("url"):
                rebuilt.append(o)
        self.sources = rebuilt
        # 分类清单对齐内置 CATS（保留用户自建/隐藏/恢复）
        base_cats = list(CATS)
        extra = [c for c in (self.settings.get("cats") or [])
                 if c not in base_cats and c not in DROP_CATS]
        self.settings["cats"] = [c for c in base_cats if c not in DROP_CATS] + extra
        log("V8.1.11 源清单对齐 EXE：%d 源 / %d 分类" % (len(self.sources), len(self.settings["cats"])))

    def _sync_sports_8143(self):
        """V8.1.43 一次性补齐新增的运动科学源（取 _SPORTS_EXTRA 的定义）。
        按 id 追加缺失项到现有配置末尾，保留用户已有源的一切改动；不改顺序、不改开关。
        已被用户删除（srcDeleted）的源不补回。只跑一次，独立标记 _v8143sports。"""
        gone = set(self.settings.get("srcDeleted") or [])
        have = {s.get("id") for s in self.sources if isinstance(s, dict)}
        added = []
        for d in _SPORTS_EXTRA:
            sid = d.get("id")
            if sid in have or sid in gone or sid in _REMOVED_SRC_833:
                continue
            self.sources.append(deep_copy(d))
            added.append(sid)
        if added:
            log("V8.1.43 补齐运动科学源 %d 个：%s" % (len(added), ",".join(added)))

    def _sync_fund_8148(self):
        """V8.1.48 幂等补齐「科研基金」官网通知源（全部 20 个，含部委政策课题）+ 分类。
        按 id 追加缺失项，保留用户已有源的一切改动；不改顺序/开关。
        被用户删除（srcDeleted）的源不补回；分类「科研基金」缺失时追加。"""
        gone = set(self.settings.get("srcDeleted") or [])
        have = {s.get("id") for s in self.sources if isinstance(s, dict)}
        added = []
        for d in _FUND_EXTRA:
            sid = d.get("id")
            if sid in have or sid in gone or sid in _REMOVED_SRC_833:
                continue
            self.sources.append(deep_copy(d))
            added.append(sid)
        cats = self.settings.get("cats")
        if isinstance(cats, list) and "科研基金" not in cats:
            cats.append("科研基金")
        if added:
            log("V8.1.48 补齐科研基金通知源 %d 个：%s" % (len(added), ",".join(added)))

    def _sync_gh_825(self):
        """V8.2.5 幂等补齐 GitHub Trending 变体/开发者榜/第三方榜（按 id 追加，
        不碰用户已有源的开关/顺序/条数；被用户删除 srcDeleted 的不补回）。"""
        gone = set(self.settings.get("srcDeleted") or [])
        have = {s.get("id") for s in self.sources if isinstance(s, dict)}
        added = []
        for d in _GH_EXTRA:
            sid = d.get("id")
            if sid in have or sid in gone or sid in _REMOVED_SRC_833:
                continue
            self.sources.append(deep_copy(d))
            added.append(sid)
        if added:
            log("V8.2.5 补齐 GitHub 开源榜 %d 个：%s" % (len(added), ",".join(added)))

    def _sync_ghstore_839(self):
        """V8.3.9 幂等补齐「github商店」一级分类（轴A 100 + 轴B 16 = 116 源）。
        按 id 追加缺失项，不碰用户已有源的开关/顺序/条数；分类补进 cats/unhideCats。"""
        gone = set(self.settings.get("srcDeleted") or [])
        have = {s.get("id") for s in self.sources if isinstance(s, dict)}
        added = []
        changed = False
        # V8.4.0：去掉「轴A·」「轴B·」前缀，同步迁移已存在客户端配置
        for s in self.sources:
            if not isinstance(s, dict):
                continue
            ax = str(s.get("ghaxis") or "")
            if ax.startswith("轴A·"):
                s["ghaxis"] = _GHSTORE.AXIS_A if _GHSTORE else "细分"
                changed = True
            elif ax.startswith("轴B·"):
                s["ghaxis"] = _GHSTORE.AXIS_B if _GHSTORE else "系统/用途"
                changed = True
            nt = str(s.get("note") or "")
            if "轴A·细分榜单" in nt:
                s["note"] = nt.replace("轴A·细分榜单", "细分")
                changed = True
            elif "轴B·系统/用途" in nt:
                s["note"] = nt.replace("轴B·系统/用途", "系统/用途")
                changed = True
        for d in list(_GHSTORE_EXTRA) + list(_HFSTORE_EXTRA):
            sid = d.get("id")
            if sid in have or sid in gone:
                continue
            self.sources.append(deep_copy(d))
            added.append(sid)
        cats = self.settings.get("cats")
        unh = self.settings.get("unhideCats")
        for c in ([_GHSTORE.CAT if _GHSTORE else "github商店"]
                  + ([_HFSTORE.CAT] if _HFSTORE else [])):
            if isinstance(cats, list) and c not in cats:
                cats.append(c)
                changed = True
            if isinstance(unh, list) and c not in unh:
                unh.append(c)
                changed = True
        if added:
            log("V8.4.0 补齐 GitHub商店/HuggingFace 源 %d 个（每周更新一次）" % len(added))
        return bool(added or changed)

    def _catfix_8110(self):
        """V8.1.10 一次性分类找回：把被污染成「综合」的源恢复成内置干净清单里的分类。
        V8.1.11 双保险：只恢复 cat 为空或纯「综合」的源——用户已改成自定义分类名
        （如「游乐园」）或改过多分类的源一律不碰，改名永远不被迁移覆盖。"""
        fixed = 0
        for s in self.sources:
            cur = str(s.get("cat") or "").strip()
            if cur and cur != "综合":       # 用户已改名/改过分组 → 不动
                continue
            ref = _SRC_BY_ID.get(s.get("id"))
            if not ref or not ref.get("cat"):
                continue
            toks = clean_cat_tokens(ref["cat"]) or ["综合"]
            newcat = ",".join(toks)
            if newcat != cur:
                s["cat"] = newcat
                fixed += 1
        log("V8.1.10 分类找回：按内置清单恢复 %d 个源的分类" % fixed)

    def _sanitize_cats_819(self):
        """清洗被反复 JSON 序列化污染的分类：把所有 cat 字段归一成纯文字分类名，
        旧名空分类并入新名，同中文名去重合并。仅改分类字符串，不动任何开关。"""
        st = self.settings
        changed = False
        # 1) 源上的 cat
        # V8.1.9.1：被反复序列化污染的 cat（如 "['[\'..."）清洗后只剩空/综合，
        # 这类必须回查内置干净映射 _SRC_BY_ID 恢复真实分类，否则会把几百个源
        # 全挤进「综合」，表现为「其它分类内容消失」。查表只补被污染的源，
        # 用户手工改过的干净分类一律不碰。
        for s in self.sources:
            raw = str(s.get("cat") or "")
            toks = clean_cat_tokens(raw)
            noisy = any(ch in raw for ch in "[]'\"\\")   # 原始串是否含序列化噪声
            if noisy and (not toks or toks == ["综合"]):
                ref = _SRC_BY_ID.get(s.get("id"))
                if ref and ref.get("cat"):
                    toks = clean_cat_tokens(ref.get("cat")) or ["综合"]
            newcat = ",".join(toks) if toks else "综合"
            if newcat != (s.get("cat") or ""):
                s["cat"] = newcat
                changed = True
        # 2) 分类清单 / 隐藏 / 恢复：逐项拆噪声、别名归一、去重合并（保序）
        for key in ("cats", "hideCats", "unhideCats"):
            arr = st.get(key)
            if not isinstance(arr, list):
                continue
            out = []
            for c in arr:
                for name in clean_cat_tokens(c):
                    if name not in out:
                        out.append(name)
            if out != arr:
                st[key] = out
                changed = True
        # 3) 关注清单的分类引用
        wls = st.get("watchLists")
        if isinstance(wls, list):
            for w in wls:
                if isinstance(w, dict) and isinstance(w.get("cats"), list):
                    out = []
                    for c in w["cats"]:
                        for name in clean_cat_tokens(c):
                            if name not in out:
                                out.append(name)
                    if out != w["cats"]:
                        w["cats"] = out
                        changed = True
        # 4) 分类清单保底：综合 / 推广 必须在
        cats = st.get("cats") or []
        for base in ("综合", "推广"):
            if base not in cats:
                cats.append(base)
                changed = True
        if changed:
            log("V8.1.9 分类清洗：噪声串归一 + 旧名空分类合并完成")
            self.save()

    def _v818_migrate(self):
        """V8.1.8 一次性迁移（用户 2026-12-01 文档）：
        1) 宏观政策内置源被误归到「政策」→ 改回「宏观政策」（恢复该分类下的源）
        2) 分类「白嫖」→「优惠白嫖」（cats/hideCats/unhideCats/watchLists/sources.cat 全量同步）
        3) 删除「楼市基建」分类：专属源删除，兼具其它分类的源只摘掉楼市基建标签
        只跑一次；用独立标记 _v818mig，与 presetVer 解耦。"""
        changed = False
        st = self.settings

        def _rename_in_list(key):
            nonlocal changed
            arr = st.get(key)
            if not isinstance(arr, list):
                return
            out = []
            for c in arr:
                if c in _CAT_RENAME_818:
                    out.append(_CAT_RENAME_818[c])
                    changed = True
                elif c in DROP_CATS:
                    changed = True
                else:
                    out.append(c)
            st[key] = out

        # 1) 宏观政策源归位（只动这批内置 id，绝不超过用户其它「政策」源）
        for s in self.sources:
            sid = s.get("id")
            if sid in _MACRO_SRC_IDS:
                cs = split_cat(s.get("cat"))
                if "宏观政策" not in cs:
                    cs = [c for c in cs if c != "政策"] + ["宏观政策"]
                    s["cat"] = join_cat(cs)
                    changed = True

        # 2) 白嫖 → 优惠白嫖（分类清单与各类隐藏/恢复记录）
        for key in ("cats", "hideCats", "unhideCats"):
            _rename_in_list(key)
        # 关注清单里的分类引用
        wls = st.get("watchLists")
        if isinstance(wls, list):
            for w in wls:
                if isinstance(w, dict) and isinstance(w.get("cats"), list):
                    wc = []
                    for c in w["cats"]:
                        if c in _CAT_RENAME_818:
                            wc.append(_CAT_RENAME_818[c]); changed = True
                        elif c in DROP_CATS:
                            changed = True
                        else:
                            wc.append(c)
                    w["cats"] = wc

        # 3) 楼市基建：删专属源 / 摘标签；源级分类做改名+去下线分类
        keep = []
        for s in self.sources:
            sid = s.get("id")
            cs = split_cat(s.get("cat"))
            # 白嫖改名（源级）
            cs = [_CAT_RENAME_818.get(c, c) for c in cs]
            if sid in _LOUSHI_SRC_IDS and all(c in DROP_CATS for c in cs if c):
                changed = True          # 专属源：删掉
                continue
            cs = [c for c in cs if c not in DROP_CATS]
            newcat = join_cat(cs)
            if newcat != (s.get("cat") or ""):
                s["cat"] = newcat
                changed = True
            keep.append(s)
        self.sources = keep

        if changed:
            log("V8.1.8 迁移完成：宏观政策源归位 / 白嫖→优惠白嫖 / 删除楼市基建")

    @staticmethod
    def _norm_sources(srcs):
        # V8.0.0：国资委随「产业赛道」一起下线时迁入宏观政策，别跟着整类清掉
        srcs = [s for s in (srcs or [])]
        for _s in srcs:
            if isinstance(_s, dict) and _s.get("id") == "ind_sasac":
                _c = [c for c in split_cat(_s.get("cat")) if c not in DROP_CATS]
                if _c != split_cat(_s.get("cat")):
                    _s["cat"] = join_cat(_c + ["宏观政策"]) if _c else "宏观政策"
        # M8.2：整类下线的分类（国际新闻/币圈）连源带分类一起清掉
        srcs = [s for s in (srcs or [])
                if isinstance(s, dict)
                and s.get("id") not in _REMOVED_SRC
                and not any(c in DROP_CATS for c in split_cat(s.get("cat")))]
        out, used = [], set()
        for s in srcs:
            if not isinstance(s, dict) or not s.get("url"):
                continue
            sid = str(s.get("id") or "").strip() or "s%d" % int(time.time() * 1000)
            if sid in used:
                sid += "_1"
            used.add(sid)
            # V8.1.9.1：源 cat 被反复序列化污染（含 []'"\ 噪声）时，
            # 先按 id 回查内置干净映射恢复真实分类，再 join_cat；
            # 否则深度噪声串会被剥成空→兜底「综合」，导致几百源挤进综合、
            # 其它分类内容消失。干净分类（用户手工改过）一律不查表。
            _raw_cat = str(s.get("cat") or "")
            if any(ch in _raw_cat for ch in "[]'\"\\"):
                _ref = _SRC_BY_ID.get(sid)
                if _ref and _ref.get("cat"):
                    s = dict(s)
                    s["cat"] = _ref["cat"]
            out.append({
                "id": sid, "name": str(s.get("name") or "未命名")[:64],
                "url": str(s["url"]).strip(), "parser": str(s.get("parser") or "auto"),
                "sel": s.get("sel") or {},
                # V8.1：校准元数据（校准地址/时间/样例哈希），随配置保存与云同步
                "calib": s.get("calib") or {},
                # V8.1：检索结果页选择器（校准向导对含 {q} 的地址校准后保存）
                "search_sel": s.get("search_sel") or {},
                "count": max(1, min(50, int(s.get("count") or 30))),
                "enabled": bool(s.get("enabled", True)),
                "note": str(s.get("note") or "")[:80],
                "search": str(s.get("search") or ""),
                # M5.8/V7.5：备用通道（主地址失败依次尝试），如 RSSHub 公共实例
                "alt": [str(a).strip()[:300] for a in (s.get("alt") or []) if str(a or "").strip()][:5],
                # V6.2：分类不再限定内置清单，用户可自定义任意分类
                # V8.0.2：支持一个源多个分类（逗号分隔，最多 4 个）
                "cat": join_cat(s.get("cat")),
                # V8.3.5：期刊分区参考 / 适配方向 / Latest Articles 入口
               "jcr": int(s.get("jcr") or 0), "cas": int(s.get("cas") or 0),
               "fit": str(s.get("fit") or "")[:120], "brief": str(s.get("brief") or "")[:240],
               "latest": str(s.get("latest") or "")[:400],
               # V8.3.9：GitHub商店轴A/轴B层级标记（随配置保存与云同步）
               "ghaxis": str(s.get("ghaxis") or "")[:40],
               "ghgroup": str(s.get("ghgroup") or "")[:40],
            })
        if _JMETA:
            out = _JMETA.apply_sources(out, _REMOVED_SRC)
        return out

    @staticmethod
    def _merge_new(srcs):
        return srcs

    def _refresh_builtins(self):
        preset = {s["id"]: s for s in DEFAULT_SOURCES}
        have = {s["id"] for s in self.sources}
        gone = set(self.settings.get("srcDeleted") or [])
        # M8.1：下线源从用户配置里彻底删除，并记入 srcDeleted 防止被补回
        keep = [s for s in self.sources if s.get("id") not in REMOVED_SOURCES
                and not any(c in DROP_CATS for c in split_cat(s.get("cat")))]
        if len(keep) != len(self.sources):
            self.sources = keep
        for sid in REMOVED_SOURCES:
            gone.add(sid)
        self.settings["srcDeleted"] = sorted(gone)
        # M8.1：首次升级按新的默认顺序重排（用户之后手动拖动仍会保留）
        if not self.settings.get("orderVer"):
            self.sources.sort(key=lambda s: _SRC_RANK.get(s.get("id"), len(SOURCE_ORDER)))
            self.settings["orderVer"] = 1
        for s in self.sources:
            d = preset.get(s["id"])
            if not d:
                continue
            # V8.0.5：用户用「校」锁定的源（calib 有记录）不再被内置清单覆盖，
            # 否则每次版本升级都会把校准好的地址和提取规则重置回默认。
            _cb = s.get("calib") if isinstance(s.get("calib"), dict) else {}
            if _cb.get("url") or _cb.get("at") or (_cb.get("sample") or 0) > 1:
                if s["id"] in _FORCE_OFF:
                    s["enabled"] = False
                if not s.get("name"):
                    s["name"] = d["name"]
                continue
            s["url"], s["parser"] = d["url"], d["parser"]
            if s["id"] in _FORCE_OFF:      # M5.7/V7.4：需登录态的源，启动时强制关闭
                s["enabled"] = False
            s["sel"], s["note"] = deep_copy(d["sel"]), d["note"]
            s["search"] = d["search"]
            s["name"] = d["name"]
            # 分类跟内置清单走——但仅当用户没有自定义过：源当前分类名全部是
            # 内置清单里的分类才覆盖；用户改名后的自定义分类（不在内置集合）
            # 一律保留（V8.1.11：改名不能被版本升级回滚）
            _cur_toks = split_cat(s.get("cat"))
            if not _cur_toks or all(c in _BUILTIN_CAT_SET for c in _cur_toks):
                s["cat"] = d.get("cat") or "综合"
            if not s.get("count"):
                s["count"] = d["count"]
        # 版本升级时自动补上新增的内置源（用户删除过的不再补回）
        # V8.1.4.1：新增源若其分类已被用户恢复显示（unhideCats），默认开启——
        #           不能因为分类「名义上」在隐藏清单里就一律关掉（前沿 AI 就是用户恢复显示的）
        _cat_ren_m = {"能源电力": "能源", "物理天文刊": "天文", "生物前沿": "生物", "城市规划刊": "城规刊"}
        _hid_eff = set(self.settings.get("hideCats") or [])
        for _c in (self.settings.get("unhideCats") or []):
            if isinstance(_c, str):
                _hid_eff.discard(_cat_ren_m.get(_c, _c))
        for _c in HIDDEN_CATS:
            if _c not in (self.settings.get("unhideCats") or []):
                _hid_eff.add(_c)
        for d in DEFAULT_SOURCES:
            if d["id"] not in have and d["id"] not in gone:
                _nd = deep_copy(d)
                _dc = split_cat(_nd.get("cat"))
                if _dc and not all(c in _hid_eff for c in _dc):
                    _nd["enabled"] = True
                self.sources.append(_nd)
        # V8.1.4.1：ai_aa 在 8.1.4 首发时被「隐藏分类默认关闭」误关（用户的前沿 AI 是恢复显示的）；
        #           此时还没有任何用户手动的开关动作，分类可见就补开一次
        for _s in self.sources:
            if _s.get("id") == "ai_aa":
                _dc = split_cat(_s.get("cat"))
                if _dc and not all(c in _hid_eff for c in _dc) and not _s.get("enabled"):
                    _s["enabled"] = True
        # V8.0.27：分类「AI智能体Skill榜」改名「Skill榜」——老配置的分类清单同步改名
        cats = self.settings.get("cats")
        if isinstance(cats, list) and "AI智能体Skill榜" in cats:
            self.settings["cats"] = [c for c in cats if c != "AI智能体Skill榜"]
            if "Skill榜" not in self.settings["cats"]:
                self.settings["cats"].append("Skill榜")
        # V8.1.2：分类改名 + Agent 分类删除 + 三个分类隐藏（用户 11-28 指定）
        _cat_ren = {"能源电力": "能源", "物理天文刊": "天文", "生物前沿": "生物",
                    "城市规划刊": "城规刊"}
        cats = self.settings.get("cats")
        if isinstance(cats, list):
            _c2 = [_cat_ren.get(c, c) for c in strip_drop_cats(cats)]
            self.settings["cats"] = []
            for _c in _c2:                    # 改名后可能撞名，去重保序
                if _c not in self.settings["cats"]:
                    self.settings["cats"].append(_c)
        for _s in self.sources:               # 源上的分类名同步改名；Agent 并入 Skill榜
            _cs = split_cat(_s.get("cat"))
            if not _cs:
                continue
            _cs2 = [_cat_ren.get(c, "Skill榜" if c == "Agent" else c) for c in _cs]
            _seen2 = []
            for _c in _cs2:
                if _c not in _seen2:
                    _seen2.append(_c)
            _s["cat"] = ",".join(_seen2)
        # Agent 分类随源一并消失；「Skill榜」保底存在（内置清单里一定有源）
        if "Skill榜" not in self.settings["cats"]:
            self.settings["cats"].append("Skill榜")
        # V8.1.2 隐藏指令改为「一次性」：V8.1.8 起 PRESET_VER 不随发版递增，
        # 且加独立标记，保证即使将来实现级升级需要重跑 _refresh_builtins，
        # 也不会再次清掉用户「恢复显示」的记录（用户要求：更新后保留习惯配置，有记忆）。
        if not self.settings.get("_v812hidden"):
            _unh = list(self.settings.get("unhideCats") or [])
            _ren = {"能源电力": "能源", "物理天文刊": "天文", "生物前沿": "生物", "城市规划刊": "城规刊"}
            _unh = [_ren.get(c, c) for c in _unh if c != "Agent"]
            for _c in ("能源", "创业投融资"):   # V8.1.8：楼市基建分类已删除，不再处理
                if _c in _unh:
                    _unh.remove(_c)
            self.settings["unhideCats"] = _unh
            _hid = list(self.settings.get("hideCats") or [])
            for _c in ("能源", "创业投融资"):
                if _c not in _hid:
                    _hid.append(_c)
            self.settings["hideCats"] = _hid
            self.settings["_v812hidden"] = 1

    def save(self):
        with self._lock:
            payload = {"version": 2, "app": APP_VER, "presetVer": PRESET_VER,
                       "settings": self.settings,
                       "sources": self.sources, "favorites": self.favorites,
                       "history": self.history}
            try:
                tmp = CONFIG_PATH + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(payload, f, ensure_ascii=False, indent=1)
                os.replace(tmp, CONFIG_PATH)
            except Exception as e:
                log("保存配置失败: %r" % (e,))

    def update(self, data):
        if isinstance(data.get("settings"), dict):
            for k, v in data["settings"].items():
                # V8.1.11：内部迁移标记随提交保留（与 load() 同理），防止改名被迁移回滚
                if k in DEFAULT_SETTINGS or (isinstance(k, str) and k.startswith("_")):
                    self.settings[k] = v
            # V8.1.8：旧客户端提交的「白嫖」统一改成「优惠白嫖」，防止改名回退
            for _key in ("cats", "hideCats", "unhideCats"):
                _arr = self.settings.get(_key)
                if isinstance(_arr, list):
                    self.settings[_key] = [_CAT_RENAME_818.get(c, c) for c in _arr]
            _wls = self.settings.get("watchLists")
            if isinstance(_wls, list):
                for _w in _wls:
                    if isinstance(_w, dict) and isinstance(_w.get("cats"), list):
                        _w["cats"] = [_CAT_RENAME_818.get(c, c) for c in _w["cats"]]
            self.settings["cats"] = strip_drop_cats(norm_cats(self.settings.get("cats")))
            # V7.9.14：「推广」是广告位分类，不允许隐藏/删除（只能调整排序）
            if "推广" not in self.settings["cats"]:
                self.settings["cats"].append("推广")
            _uh = self.settings.get("unhideCats")
            self.settings["unhideCats"] = [str(x)[:24] for x in _uh if isinstance(x, str)] if isinstance(_uh, list) else []
            _hh = self.settings.get("hideCats")
            self.settings["hideCats"] = ([str(x)[:24] for x in _hh if isinstance(x, str)]
                                         if isinstance(_hh, list) else [])
            self.settings["hideCats"] = [c for c in self.settings["hideCats"] if c != "推广"]
            # V8.0.1：旧客户端 / 旧本机副本提交上来的清单，不能把「版本默认隐藏」的分类弄丢
            _cats = set(self.settings.get("cats") or [])
            _lost = [c for c in HIDDEN_CATS
                     if c not in self.settings["hideCats"]
                     and c not in self.settings["unhideCats"]
                     and (not _cats or c in _cats)]
            if _lost:
                self.settings["hideCats"] = list(self.settings["hideCats"]) + _lost
            _ck = self.settings.get("cookies")          # M5.8/V7.5：Cookie 只收 str->str，最多 10 项
            if not isinstance(_ck, dict):
                _ck = {}
            self.settings["cookies"] = {str(k)[:64]: str(v)[:2000]
                                        for k, v in list(_ck.items())[:10] if str(v or "").strip()}
            # V8.1：我的关注清单 / LLM 配置随设置提交一并清洗
            _wl, _ = _norm_watchlists(self.settings.get("watchLists"))
            self.settings["watchLists"] = _wl
            if self.settings.get("llmProvider") not in LLM_PRESETS:
                self.settings["llmProvider"] = "zhipu"
            try:
                _lt2 = float(self.settings.get("llmTemp"))
            except Exception:
                _lt2 = 0.5
            self.settings["llmTemp"] = max(0.0, min(1.5, _lt2))
        if isinstance(data.get("sources"), list):
            old = {s["id"] for s in self.sources}
            builtin = {s["id"] for s in DEFAULT_SOURCES}
            self.sources = self._norm_sources(data["sources"])
            # V8.1.8：源分类做白嫖改名 + 去下线分类（楼市基建等），兼容旧客户端提交
            for s in self.sources:
                cs = [_CAT_RENAME_818.get(c, c) for c in split_cat(s.get("cat"))]
                cs = [c for c in cs if c not in DROP_CATS]
                s["cat"] = join_cat(cs)
            new_ids = {s["id"] for s in self.sources}
            gone = list(self.settings.get("srcDeleted") or [])
            for sid in (old & builtin) - new_ids:      # 用户主动删掉的内置源
                if sid not in gone:
                    gone.append(sid)
            for sid in list(gone):                      # 又被加回来就取消记录
                if sid in new_ids:
                    gone.remove(sid)
            self.settings["srcDeleted"] = gone
            cats = self.settings["cats"]                # 源用到的自定义分类自动纳入清单
            for s in self.sources:
                for c in split_cat(s.get("cat")):
                    if c not in cats and len(cats) < CAT_MAXN:
                        cats.append(c)
            self.settings["cats"] = strip_drop_cats(cats)
        # V8.1.9：提交上来的配置同样自愈（旧客户端/云同步可能带回 [''] 噪声串）
        self._sanitize_cats_819()
        self.save()
        return {"settings": self.settings, "sources": self.sources}

    # ---- 收藏 / 历史 ----
    def fav_toggle(self, item, action=None):
        key = (item.get("url") or "") + "|" + (item.get("title") or "")
        exists = next((i for i, f in enumerate(self.favorites)
                       if (f.get("url") or "") + "|" + (f.get("title") or "") == key), None)
        if action == "remove" or (action is None and exists is not None):
            if exists is not None:
                self.favorites.pop(exists)
        else:
            if exists is None:
                self.favorites.insert(0, {
                    "title": (item.get("title") or "")[:160],
                    "url": item.get("url") or "",
                    "img": item.get("img") or "",
                    "src": item.get("src") or item.get("srcName") or "",
                    "heatText": item.get("heatText") or "",
                    "ts": time.time(),
                })
        self.favorites = self.favorites[:600]
        self.save()
        return self.favorites

    def add_history(self, items):
        if not isinstance(items, list):
            return
        for it in items[:20]:
            if not isinstance(it, dict) or not it.get("title"):
                continue
            self.history.insert(0, {
                "title": it.get("title")[:160], "url": it.get("url") or "",
                "src": it.get("srcName") or it.get("src") or "", "ts": time.time()})
        # 去重（同标题只留最近一条）
        seen, out = set(), []
        for h in self.history:
            k = h["title"] + h["url"]
            if k in seen:
                continue
            seen.add(k)
            out.append(h)
        self.history = out[:400]
        self.save()


CFG = Config()

# ---------------------------------------------------------------- 简易 DOM

VOID_TAGS = set("area base br col embed hr img input link meta param source track wbr".split())


class Node:
    __slots__ = ("tag", "attrs", "parent", "children")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag = tag
        self.attrs = attrs or {}
        self.parent = parent
        self.children = []

    def get(self, key, default=""):
        return self.attrs.get(key, default) or default

    @property
    def cls(self):
        return (self.attrs.get("class") or "").lower()

    def has_cls(self, name):
        return name.lower() in self.cls.split()

    def text(self, limit=1000):
        buf = []
        self._collect(buf)
        return re.sub(r"\s+", " ", "".join(buf)).strip()[:limit]

    def _collect(self, buf):
        for c in self.children:
            if len(buf) > 400:
                return
            if isinstance(c, str):
                buf.append(c)
            elif c.tag not in ("script", "style", "noscript"):
                c._collect(buf)

    def walk(self):
        for c in self.children:
            if not isinstance(c, str):
                yield c
                for x in c.walk():
                    yield x

    def find_all(self, tag=None, cls=None):
        for n in self.walk():
            if tag and n.tag != tag:
                continue
            if cls and not n.has_cls(cls):
                continue
            yield n

    def first(self, tag=None, cls=None):
        for n in self.find_all(tag, cls):
            return n
        return None


def parse_html(text):
    # 这些标签在真实网页里经常省略结束标签，必须隐式闭合，否则整页会退化成一个巨型节点
    IMPLIED = {"li": ("li",), "p": ("p",), "tr": ("tr", "td", "th"),
               "td": ("td", "th"), "th": ("td", "th"),
               "dt": ("dt", "dd"), "dd": ("dt", "dd"), "option": ("option",)}

    class P(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.root = Node("#root")
            self.stack = [self.root]

        def _close_implied(self, tag):
            closes = IMPLIED.get(tag)
            if not closes:
                return
            for i in range(len(self.stack) - 1, 0, -1):
                if self.stack[i].tag in closes:
                    del self.stack[i:]
                    break

        def handle_starttag(self, tag, attrs):
            self._close_implied(tag)
            n = Node(tag, {k: (v or "") for k, v in attrs}, self.stack[-1])
            self.stack[-1].children.append(n)
            if tag not in VOID_TAGS:
                self.stack.append(n)

        def handle_startendtag(self, tag, attrs):
            n = Node(tag, {k: (v or "") for k, v in attrs}, self.stack[-1])
            self.stack[-1].children.append(n)

        def handle_endtag(self, tag):
            for i in range(len(self.stack) - 1, 0, -1):
                if self.stack[i].tag == tag:
                    del self.stack[i:]
                    break

        def handle_data(self, data):
            self.stack[-1].children.append(data)

    p = P()
    try:
        p.feed(text)
        p.close()
    except Exception:
        pass
    return p.root


# ---------------------------------------------------------------- 选择器

_SEL_RE = re.compile(r"^([a-zA-Z0-9*]+)?((?:\.[\w-]+)*)((?:\[[^\]]*\])*)$")
_ATTR_RE = re.compile(r"\[([\w-]+)(?:([~*^$|]?=)\s*[\"']?([^\"'\]]*)[\"']?)?\]")


def _sel_step(step):
    m = _SEL_RE.match(step.strip())
    if not m:
        return None
    tag = (m.group(1) or "").lower() or None
    classes = [c for c in (m.group(2) or "").split(".") if c]
    attrs = re.findall(r"\[([\w-]+)(?:\s*=\s*[\"']?([^\"'\]]*)[\"']?)?\]", m.group(3) or "")
    return tag, classes, attrs


def _match(node, step):
    tag, classes, attrs = step
    if tag and tag != "*" and node.tag != tag:
        return False
    if classes and not all(node.has_cls(c) for c in classes):
        return False
    for k, op, v in attrs:
        if k not in node.attrs:
            return False
        val = node.attrs.get(k) or ""
        if op in ("*=", "~="):        # 包含
            if v and v not in val:
                return False
        elif op in ("^=",):           # 前缀
            if v and not val.startswith(v):
                return False
        elif op in ("$=",):           # 后缀
            if v and not val.endswith(v):
                return False
        elif op in ("=", "|="):
            if v and v != val and not val.startswith(v + "-"):
                return False
        elif v and v not in val:
            return False
    return True


def select_all(root, path):
    steps = [s for s in re.split(r"\s*>\s*|\s+", (path or "").strip()) if s]
    parsed = []
    for s in steps:
        p = _sel_step(s)
        if not p:
            return []
        parsed.append(p)
    cur = [root]
    for step in parsed:
        nxt = []
        for n in cur:
            kids = [c for c in n.children if not isinstance(c, str) and _match(c, step)]
            if kids:
                nxt.extend(kids)
            else:
                nxt.extend([d for d in n.walk() if _match(d, step)])
        cur = nxt
        if not cur:
            break
    return cur


def select_one(root, path):
    r = select_all(root, path)
    return r[0] if r else None


def node_img(node):
    for im in node.find_all("img"):
        for k in ("src", "data-src", "data-original", "data-lazy-src", "data-echo"):
            v = im.get(k)
            if v and not v.startswith("data:") and "placeholder" not in v and "lazyload" not in v:
                return v
    return ""


# ---------------------------------------------------------------- 抓取

_OPENERS = {}


_TLS = threading.local()   # 线程级 UA 覆盖（V8.0.12：混淆重试时换手机UA）


def _opener(referer=None, no_verify=False):
    _ua = getattr(_TLS, "ua", None)
    key = (referer or "") + ("|nv" if no_verify else "") + ("|m" if _ua else "")
    if key in _OPENERS:
        return _OPENERS[key]
    import http.cookiejar
    jar = http.cookiejar.CookieJar()
    handlers = [urllib.request.HTTPCookieProcessor(jar)]
    if no_verify:
        # 证书链不完整的站点（大量 .gov.cn / 期刊官网）：跳过证书校验重试
        try:
            import ssl as _ssl
            ctx = _ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = _ssl.CERT_NONE
            handlers.append(urllib.request.HTTPSHandler(context=ctx))
        except Exception:
            pass
    op = urllib.request.build_opener(*handlers)
    op.addheaders = [
        ("User-Agent", _ua or UA),
        ("Accept", "text/html,application/json,application/xhtml+xml,*/*;q=0.8"),
        ("Accept-Language", "zh-CN,zh;q=0.9,en;q=0.8"),
        ("Accept-Encoding", "gzip, deflate"),
    ]
    if referer:
        op.addheaders.append(("Referer", referer))
    _OPENERS[key] = op
    return op




def _user_cookie_for(url):
    """M5.8/V7.5：用户自供 Cookie（仅桌面版）。settings.cookies = {"域名后缀": "k=v; ..."}，
    按域名后缀最长匹配注入到抓取请求。"""
    try:
        ck = CFG.settings.get("cookies")
    except Exception:
        return ""
    if not isinstance(ck, dict) or not ck:
        return ""
    host = (urllib.parse.urlsplit(url).netloc or "").lower()
    best = ""
    for dom, v in ck.items():
        d = str(dom or "").lower().lstrip(".").strip()
        if not d:
            continue
        if (host == d or host.endswith("." + d)) and len(d) > len(best):
            best = str(v or "").strip()
    return best

# M5.8/V7.5：域名级限速（礼貌抓取）——同一站点两次请求至少间隔 _DOM_GAP 秒
_DOM_LK = threading.Lock()
_DOM_LAST = {}
_DOM_GAP = 0.6


def _domain_throttle(url):
    """学 tophub：按域名排队限速，避免 Crossref/百度这类一并发就 429 的站点被限流。"""
    try:
        netloc = urllib.parse.urlsplit(url).netloc
    except Exception:
        return
    if not netloc:
        return
    while True:
        with _DOM_LK:
            now = time.time()
            wait = _DOM_GAP - (now - _DOM_LAST.get(netloc, 0))
            if wait <= 0:
                _DOM_LAST[netloc] = now
                return
        time.sleep(min(wait, 1.0))


def _is_cert_error(e):
    """V7.8：识别 SSL 证书类错误（证书链不完整 / 自签名），触发免校验重试"""
    while e is not None:
        if isinstance(e, ssl.SSLError) or type(e).__name__ in (
                "SSLCertVerificationError", "CertificateError"):
            return True
        reason = getattr(e, "reason", None)
        if reason is e:
            break
        e = reason
        if not isinstance(e, Exception):
            break
    return False


def fetch_bytes(url, referer=None, timeout=14):
    _domain_throttle(url)     # M5.8/V7.5：域名级限速
    req = urllib.request.Request(url)
    if referer:
        req.add_header("Referer", referer)
    _ck = _user_cookie_for(url)      # M5.8/V7.5：用户自供 Cookie（按域名后缀匹配）
    if _ck:
        req.add_header("Cookie", _ck)
    try:
        op = _opener(referer)
        with op.open(req, timeout=timeout) as r:
            raw = r.read()
            enc = (r.headers.get("Content-Encoding") or "").lower()
            ctype = (r.headers.get("Content-Type") or "").lower()
            m = re.search(r"charset=([\w-]+)", ctype)
            charset = m.group(1) if m else None
    except Exception as e:
        if not _is_cert_error(e):
            # V8.0.9：429/503 是「请求太快被限流」，等一下再试通常就过；
            # V8.1.22：DNS 临时失败 / 连接超时 / 403 也纳入阶梯重试 —— 服务器上偶发抖动很常见
            raw = None
            _retry_kind = ('throttle' if _is_throttle_err(e) else
                           'dns' if _is_dns_or_timeout_err(e) else
                           '403' if _is_http403(e) else '')
            if _retry_kind:
                for _i, _wait in enumerate((1.2, 2.6, 4.0)):
                    time.sleep(_retry_after(e, _wait) if _retry_kind == 'throttle' else _wait)
                    try:
                        # 403 第 2 次起换手机 UA（部分站点只放行移动端）；DNS/超时保持原 UA
                        if _retry_kind == '403' and _i >= 1:
                            _TLS.ua = _MOBILE_UA if not getattr(_TLS, "ua", None) else UA
                        with _opener(referer, no_verify=False).open(req, timeout=max(timeout, 22)) as r:
                            raw = r.read()
                            enc = (r.headers.get("Content-Encoding") or "").lower()
                            ctype = (r.headers.get("Content-Type") or "").lower()
                            m = re.search(r"charset=([\w-]+)", ctype)
                            charset = m.group(1) if m else None
                        _TLS.ua = None
                        break
                    except Exception as e2:
                        e = e2
                _TLS.ua = None
            if raw is None:
                raise e
        else:
            _record_cert_issue(url, e)   # V7.8.1：记录证书问题站点，供「设置 → 证书修复」展示
            # V7.8：证书验证失败 → 免校验重试（救活 .gov.cn、期刊官网等自签/断链证书站点）
            op = _opener(referer, no_verify=True)
            with op.open(req, timeout=timeout) as r:
                raw = r.read()
                enc = (r.headers.get("Content-Encoding") or "").lower()
                ctype = (r.headers.get("Content-Type") or "").lower()
                m = re.search(r"charset=([\w-]+)", ctype)
                charset = m.group(1) if m else None
    if enc == "gzip":
        try:
            raw = gzip.decompress(raw)
        except Exception:
            pass
    elif enc == "deflate":
        try:
            raw = zlib.decompress(raw, -zlib.MAX_WBITS)
        except Exception:
            pass
    return raw, charset


def decode_bytes(raw, charset=None):
    if charset:
        try:
            return raw.decode(charset, errors="ignore")
        except Exception:
            pass
    m = re.search(rb'charset=["\']?\s*([\w-]{3,12})', raw[:3000], re.I)
    if m:
        try:
            return raw.decode(m.group(1).decode("ascii", "ignore"), errors="ignore")
        except Exception:
            pass
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", errors="ignore")


def http_text(url, referer=None, timeout=14):
    raw, cs = fetch_bytes(url, referer, timeout)
    return decode_bytes(raw, cs)


_MOBILE_UA = ("Mozilla/5.0 (Linux; Android 13; M2102J2SC) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36")


def fetch_page_robust(url, timeout=12):
    """V8.0.6：校准/测试用韧性抓取——一次失败不放弃，按策略阶梯重试，
    并把每一步失败原因带回去（前端能显示「为什么失败」而不是笼统的网络错误）。
    阶梯：默认 UA → 免证书校验 → 手机 UA → https 降级 http（仅 TLS 类错误）。
    返回 (html, err)；html 为空串表示全部失败，err 是给人看的失败原因串。"""
    errs = []
    # ① 默认（带 Cookie/UA/gzip 的常规通道）
    try:
        return http_text(url, timeout=timeout), ""
    except Exception as e:
        errs.append(_net_err_desc(e))
    # ② 证书链问题（.gov.cn、期刊官网常见）：免校验重试
    try:
        op = _opener(None, no_verify=True)
        req = urllib.request.Request(url)
        with op.open(req, timeout=timeout) as r:
            raw = r.read()
            enc = (r.headers.get("Content-Encoding") or "").lower()
            if "gzip" in enc:
                raw = gzip.decompress(raw)
        return decode_bytes(raw), ""
    except Exception as e:
        errs.append("免证书校验: " + _net_err_desc(e))
    # ③ 手机 UA（部分站对桌面 UA 返回 403/空壳）
    try:
        return _get_html(url, extra={"User-Agent": _MOBILE_UA}, timeout=timeout), ""
    except Exception as e:
        errs.append("手机UA: " + _net_err_desc(e))
    # ④ https 打不通（TLS 握手失败/老加密套件）→ 试 http
    if url.lower().startswith("https://"):
        try:
            u2 = "http://" + url[len("https://"):]
            return http_text(u2, timeout=timeout), ""
        except Exception as e:
            errs.append("http降级: " + _net_err_desc(e))
    return "", "；".join(errs)


def _is_throttle_err(e):
    """V8.0.9：429 / 503 这类「稍后再试」的错误"""
    code = getattr(e, "code", 0)
    if code in (429, 503):
        return True
    s = str(e)
    return " 429" in s or "Too Many Requests" in s or " 503" in s


def _is_dns_or_timeout_err(e):
    """V8.1.22：DNS 临时失败（Errno -3 / Name or service not known）和连接超时。
    服务器上这两类瞬时故障很常见（用户截图：国家自然科学基金/NSTL 的 Errno -3），
    原实现只重试 429/503，导致一次 DNS 抖动就永久显示抓取失败。"""
    code = getattr(e, "code", 0)
    if code in (403, 401, 404):
        return False
    s = str(e)
    return bool(re.search(
        r"Errno\s*-3|temporary failure in name resolution|name or service not known|"
        r"getaddrinfo|timed?\s*out|timeout|超时|ConnectionReset|RemoteDisconnected|"
        r"ConnectionAborted|连接被重置", s, re.I))


def _is_http403(e):
    """V8.1.22：403 Forbidden —— 换手机 UA / Referer / Cookie 有时能救回（财新、LowEndTalk）"""
    code = getattr(e, "code", 0)
    return code == 403 or " 403" in str(e) or "Forbidden" in str(e)


def _retry_after(e, default):
    """优先尊重站点给的 Retry-After，最长等 5 秒"""
    try:
        h = getattr(e, "headers", None)
        v = h.get("Retry-After") if h else None
        if v:
            return max(0.3, min(5.0, float(str(v).strip())))
    except Exception:
        pass
    return default


def _net_err_desc(e):
    """把网络异常翻译成人话（前端直接显示）"""
    s = str(e) or e.__class__.__name__
    low = s.lower()
    if isinstance(e, socket.timeout) or "timed out" in low or "timeout" in low:
        return "连接超时（网站响应太慢或被墙）"
    if "ssl" in low or "certificate" in low or "cert" in low:
        return "HTTPS 证书异常"
    if "getaddrinfo failed" in low or "name or service not known" in low:
        return "域名解析失败（地址拼错或站点已下线）"
    if "429" in s or "Too Many Requests" in s:
        return "请求太频繁（429，稍后会自动重试）"
    if "403" in s:
        return "网站拒绝访问（403，可能反爬）"
    if "404" in s:
        return "页面不存在（404）"
    if "reset" in low:
        return "连接被重置（网站或网络中断）"
    return e.__class__.__name__ + ": " + s[:80]


# ------------------------------------------------------------ 证书修复（V7.8.1）
# 抓取层已用「免校验重试」兜底，这里额外给用户一个可视化面板：
# 记录哪些站点证书链有问题、各自需要哪一级证书、下载/安装状态如何。

CERT_ISSUES = {}
CERT_PATH = os.path.join(data_dir(), "cert_fix.json")
CERT_DIR = os.path.join(data_dir(), "certs")


def _cert_load():
    global CERT_ISSUES
    try:
        with open(CERT_PATH, "r", encoding="utf-8") as f:
            CERT_ISSUES = json.load(f) or {}
    except Exception:
        CERT_ISSUES = {}


def _cert_save():
    try:
        with open(CERT_PATH, "w", encoding="utf-8") as f:
            json.dump(CERT_ISSUES, f, ensure_ascii=False, indent=1)
    except Exception as e:
        log("写 cert_fix.json 失败: %r" % (e,))


def _record_cert_issue(url, err):
    try:
        host = (urllib.parse.urlparse(url).netloc or "").split(":")[0].lower()
        if not host:
            return
        e = CERT_ISSUES.get(host) or {}
        e["err"] = str(err)[:200]
        e["ts"] = time.time()
        CERT_ISSUES[host] = e
        _cert_save()
    except Exception:
        pass


def _ps_b64(script):
    import base64 as _b
    return _b.b64encode(script.encode("utf-16-le")).decode("ascii")


def cert_chain_probe(host):
    """用 Windows 自身加密栈探测站点证书链（PowerShell SslStream + X509Chain），
    返回 {ok, chain:[{subject,issuer,notAfter,thumb,der,selfSigned}]} 或 {ok:False,err}。
    不做任何系统修改，只读。"""
    ps = r'''
$hn = '%HOST%'
try {
  $tcp = New-Object Net.Sockets.TcpClient($hn, 443)
  $ss = New-Object Net.Security.SslStream($tcp.GetStream(), $false, ({ $true }))
  $ss.AuthenticateAsClient($hn)
  $leaf = New-Object Security.Cryptography.X509Certificates.X509Certificate2($ss.RemoteCertificate)
  $ch = New-Object Security.Cryptography.X509Certificates.X509Chain
  $ch.ChainPolicy.VerificationFlags = [Security.Cryptography.X509Certificates.X509VerificationFlags]::AllowUnknownCertificateAuthority
  $ch.ChainPolicy.RevocationMode = [Security.Cryptography.X509Certificates.X509RevocationMode]::NoCheck
  [void]$ch.Build($leaf)
  $list = @()
  foreach ($el in $ch.ChainElements) {
    $c = $el.Certificate
    $list += @{ subject=$c.Subject; issuer=$c.Issuer; notAfter=$c.NotAfter.ToString('yyyy-MM-dd'); thumb=$c.Thumbprint; der=[Convert]::ToBase64String($c.RawData); selfSigned=($c.Subject -eq $c.Issuer) }
  }
  $ss.Dispose(); $tcp.Dispose()
  Write-Output (@{ ok=$true; chain=@($list) } | ConvertTo-Json -Depth 4 -Compress)
} catch {
  Write-Output (@{ ok=$false; err=$_.Exception.Message } | ConvertTo-Json -Depth 3 -Compress)
}
'''.replace("%HOST%", host)
    try:
        import subprocess
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive",
                            "-EncodedCommand", _ps_b64(ps)],
                           capture_output=True, timeout=30, **_sub_hidden())
        out = r.stdout.decode("utf-8", errors="ignore").strip()
        if not out:
            return {"ok": False, "err": (r.stderr.decode("utf-8", errors="ignore")[:120] or "无输出")}
        d = json.loads(out)
        if d.get("ok") and isinstance(d.get("chain"), dict):   # 单元素链 ConvertTo-Json 会变对象
            d["chain"] = [d["chain"]]
        return d
    except Exception as e:
        return {"ok": False, "err": str(e)[:160]}


def cert_chain_install(host):
    """把探测到的证书链逐级导出为 .cer（记录下载状态），再用 certutil 装入当前用户的
    中级证书颁发机构（CA）存储，让浏览器等其它软件也能正常访问这些站点。"""
    import subprocess
    e = CERT_ISSUES.get(host)
    if not e or not e.get("chain"):
        return False, "请先点「检测证书链」"
    os.makedirs(CERT_DIR, exist_ok=True)
    installed, saved = 0, 0
    for i, c in enumerate(e["chain"]):
        if c.get("selfSigned"):
            c["saved"] = c.get("saved", False)
            continue   # 根证书由系统自带，不覆盖安装
        try:
            import base64 as _b
            der = _b.b64decode(c["der"])
            path = os.path.join(CERT_DIR, "%s_%d.cer" % (re.sub(r"[^\w.-]", "_", host), i))
            with open(path, "wb") as f:
                f.write(der)
            c["saved"] = True
            c["file"] = path
            saved += 1
        except Exception:
            c["saved"] = c.get("saved", False)
    for i, c in enumerate(e["chain"]):
        if c.get("selfSigned") or not c.get("file"):
            continue
        try:
            r = subprocess.run(["certutil", "-addstore", "-user", "CA", c["file"]],
                               capture_output=True, timeout=30, **_sub_hidden())
            if r.returncode == 0:
                c["installed"] = True
                installed += 1
        except Exception:
            pass
    e["downloaded"] = saved > 0
    e["installedTs"] = time.time() if installed else e.get("installedTs", 0)
    _cert_save()
    need = sum(1 for c in e["chain"] if not c.get("selfSigned"))
    return True, "已下载 %d/%d 级证书，安装成功 %d 级（装入当前用户「中级证书颁发机构」）" % (
        saved, need, installed)


def cert_issues_payload():
    items = []
    for host, e in CERT_ISSUES.items():
        chain = [{k: c.get(k) for k in ("subject", "issuer", "notAfter", "selfSigned", "saved", "installed")}
                 for c in (e.get("chain") or [])]
        items.append({"host": host, "err": e.get("err", ""), "ts": e.get("ts", 0),
                      "downloaded": e.get("downloaded", False), "installedTs": e.get("installedTs", 0),
                      "chain": chain})
    items.sort(key=lambda x: -x["ts"])
    return items


_cert_load()   # 启动时恢复已记录的证书问题站点


def http_json(url, referer=None, timeout=14, data=None):
    if data is not None:
        req = urllib.request.Request(url, data=json.dumps(data).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        with _opener(referer).open(req, timeout=timeout) as r:
            return json.loads(decode_bytes(r.read()))
    return json.loads(http_text(url, referer, timeout))


# ---------------------------------------------------------------- 工具

NUM_RE = re.compile(r"(\d+(?:\.\d+)?)\s*([万亿wWkK])?")


def to_heat(s):
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return int(s)
    m = NUM_RE.search(str(s).replace(",", ""))
    if not m:
        return None
    v = float(m.group(1))
    unit = (m.group(2) or "").lower()
    if unit in ("万", "w"):
        v *= 10000
    elif unit == "亿":
        v *= 100000000
    elif unit == "k":
        v *= 1000
    return int(v)


def fmt_heat(n):
    if not n:
        return ""
    n = int(n)
    if n >= 100000000:
        return ("%.1f亿" % (n / 100000000.0)).replace(".0亿", "亿")
    if n >= 10000:
        return ("%.1f万" % (n / 10000.0)).replace(".0万", "万")
    return str(n)


def abs_url(base, href):
    if not href:
        return ""
    if href.startswith("//"):
        return "https:" + href
    return urllib.parse.urljoin(base, href)


TITLE_KEYS = ["word", "title", "Title", "name", "name_cn", "query", "hot_word", "keyword",
              "index_title", "queryWord", "text", "desc"]
URL_KEYS = ["url", "Url", "URL", "link", "href", "mobil_url", "wapUrl", "rawUrl",
            "indexUrl", "short_link_v2", "share_url", "detail_url"]
HEAT_KEYS = ["hotScore", "hotValue", "HotValue", "hot", "heat", "score", "hot_num", "num",
             "view", "stat.view", "hotness", "popularity", "count", "read"]
IMG_KEYS = ["img", "pic", "image", "Image", "thumbnail", "cover", "picUrl", "pic_url",
            "thumb", "avatar", "imgsrc"]


def pick(d, keys):
    for k in keys:
        if isinstance(d, dict) and k in d and d[k] not in (None, "", [], {}):
            return d[k]
    for k in keys:
        if "." in k and isinstance(d, dict):
            cur = d
            ok = True
            for part in k.split("."):
                if isinstance(cur, dict) and part in cur:
                    cur = cur[part]
                else:
                    ok = False
                    break
            if ok and cur not in (None, ""):
                return cur
    return None


def clean_text(s):
    if s is None:
        return ""
    if isinstance(s, dict):
        s = pick(s, IMG_KEYS) or pick(s, URL_KEYS) or ""
    if not isinstance(s, str):
        s = str(s)
    s = re.sub(r"<[^>]{1,200}>", "", s)
    s = (s.replace("&nbsp;", " ").replace("&amp;", "&").replace("&quot;", '"')
         .replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">"))
    return re.sub(r"\s+", " ", s).strip()


def img_url(u, referer=""):
    if not u:
        return ""
    if u.startswith("//"):
        u = "https:" + u
    if not u.startswith("http"):
        return ""
    q = "/img?u=" + urllib.parse.quote(u, safe="")
    if referer:
        q += "&r=" + urllib.parse.quote(referer, safe="")
    return q


def _clean_rep_title(t):
    """V8.0.27：原始标题里「同一段连续重复 ≥3 次」的折叠成 2 次（斯反斯反斯反…、
    丙基-丙基-丙基-…这类源站/解析产生的重复串），段长 1~16 从长到短逐级压，循环到稳定。"""
    if not t or len(t) < 6:
        return t
    prev = None
    while prev != t:
        prev = t
        n = len(t)
        for L in range(min(16, n // 3), 0, -1):
            hit = False
            i = 0
            while i + 3 * L <= n:
                seg = t[i:i + L]
                if seg.strip() and t[i + L:i + 2 * L] == seg and t[i + 2 * L:i + 3 * L] == seg:
                    j = i + 3 * L
                    while t[j:j + L] == seg:
                        j += L
                    t = t[:i + 2 * L] + t[j:]
                    hit = True
                    n = len(t)
                    i = 0
                    continue
                i += 1
            if hit:
                break
    # 末趟：分隔符容忍的重复（丙基-丙基-丙基、AB·AB·AB 这类带间隔符的连续重复）
    t = re.sub(r"(.{1,8}?)(?:[-·•—_/|\s]*\1){2,}", r"\1\1", t)
    return t


def mk_item(title, url, heat=None, img="", extra="", base=""):
    title = _clean_rep_title(clean_text(title))
    if not title:
        return None
    url = clean_text(url)
    # V8.1.16：通用防线——原始数据文件（raw.githubusercontent / .csv/.tsv/.json/.xml）
    # 当条目链接，浏览器打开就是满屏逗号"乱码"。换算成对应的 GitHub 仓库页面（可读）。
    try:
        _u = url.split("?")[0].lower()
        _m = re.match(r"^https?://raw\.githubusercontent\.com/([^/]+)/([^/]+)/", url, re.I)
        if _m:
            url = "https://github.com/%s/%s" % (_m.group(1), _m.group(2))
        elif _u.endswith((".csv", ".tsv")):
            url = "https://github.com/LinklyAI/best-skills"
    except Exception:
        pass
    img = clean_text(img)
    return {"title": title[:160], "url": abs_url(base, url) if base else url,
            "heat": int(heat) if heat else None,
            "img": img_url(img, base) if img else "",
            "extra": clean_text(extra)[:70]}


def finish(items, sort_by_heat=True):
    seen, out = set(), []
    for it in items:
        if not it:
            continue
        key = re.sub(r"[\s\W]+", "", it["title"])[:40]
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(it)
    if sort_by_heat and sum(1 for i in out if i.get("heat")) >= max(3, len(out) // 2):
        out.sort(key=lambda x: x.get("heat") or 0, reverse=True)
    for i, it in enumerate(out, 1):
        it["rank"] = i
        it["heatText"] = fmt_heat(it.get("heat"))
    return out


# ---------------------------------------------------------------- V8.2.3：逐条真实简介
# 背景：旧版把「源级说明 note」在每行标题后重复显示（同一个源每行都一模一样），
# 且很多解析器只把简介塞进 extra 混在指标里、desc 为空。这里统一给条目挂「逐条简介」：
#   desc   = 原文（英文交给前端翻译；中文直接可读）
#   descZh = 源站自带的中文简介（无需翻译、前端直接显示，不进翻译队列）
# 前端只显示 descZh / desc 的译文，不再用 note 兜底，杜绝逐行重复。
def _zh_desc(d):
    """判断字符串是否已是中文简介（是则返回自身，供 descZh 使用）"""
    s = str(d or "").strip()
    if not s:
        return ""
    n = len(re.findall(r"[\u3400-\u9fff]", s))
    return s if n >= 2 and n / max(len(s), 1) >= 0.12 else ""


def _attach_desc(it, desc, zh=None):
    """给条目挂逐条简介；不影响 extra（指标仍走 extra）。desc 为空时不改动。"""
    if not it:
        return it
    d = clean_text(desc).strip()
    d = re.sub(r"\s+", " ", d)[:150]
    if not d:
        return it
    it["desc"] = d
    z = (zh if zh is not None else _zh_desc(d))
    if z:
        it["descZh"] = clean_text(z).strip()[:110]
    return it


_BRAND_ZH = (
    ("anthropic", "Anthropic Claude 系列"), ("claude", "Anthropic Claude 系列"),
    ("openai", "OpenAI GPT 系列"), ("gpt-", "OpenAI GPT 系列"), ("gpt ", "OpenAI GPT 系列"),
    ("google", "Google Gemini 系列"), ("gemini", "Google Gemini 系列"),
    ("deepseek", "深度求索 DeepSeek 系列"),
    ("qwen", "阿里通义千问系列"), ("llama", "Meta Llama 系列"),
    ("mistral", "Mistral 系列"), ("grok", "xAI Grok 系列"),
    ("kimi", "月之暗面 Kimi 系列"), ("glm", "智谱 GLM 系列"),
)
_MODEL_TIER = (("xhigh", "超高档"), ("max", "最高档"), ("high", "高档"),
               ("medium", "中档"), ("low", "低档"), ("mini", "轻量版"))

# HuggingFace pipeline_tag → 中文任务名（逐条简介用）
_HF_TASK_ZH = {
    "text-generation": "文本生成", "text-classification": "文本分类", "token-classification": "序列标注",
    "question-answering": "问答", "summarization": "文本摘要", "translation": "机器翻译",
    "fill-mask": "完形填空", "sentence-similarity": "句向量相似度", "text2text-generation": "文本到文本生成",
    "image-classification": "图像分类", "image-to-text": "图像描述", "text-to-image": "文生图",
    "image-segmentation": "图像分割", "object-detection": "目标检测", "depth-estimation": "深度估计",
    "automatic-speech-recognition": "语音识别", "text-to-speech": "语音合成", "audio-classification": "音频分类",
    "feature-extraction": "特征提取", "embedding": "向量嵌入", "zero-shot-classification": "零样本分类",
    "conversational": "对话", "reinforcement-learning": "强化学习", "robotics": "机器人",
    "video-classification": "视频分类", "text-to-video": "文生视频", "image-to-image": "图生图",
    "table-question-answering": "表格问答", "document-question-answering": "文档问答",
    "time-series-forecasting": "时间序列预测", "time series forecasting": "时间序列预测",
    "text-ranking": "文本排序", "text ranking": "文本排序", "image-text-to-text": "图文对话",
    "image text to text": "图文对话", "text-to-3d": "文本生成三维", "any-to-any": "多模态互转",
    "fill-mask": "完形填空", "sentence-similarity": "句向量相似度", "text-retrieval": "文本检索",
    "object-detection": "目标检测", "unconditional-image-generation": "无条件图像生成",
    "visual-question-answering": "视觉问答", "text-to-speech": "语音合成",
    "audio-text-to-text": "语音对话", "video-text-to-text": "视频对话",
}


def _model_intro(title, url=""):
    """从模型名/链接生成逐条不同的中文介绍（竞技榜无源站简介时的兜底）。
    带上模型型号本身，避免同一厂商多行都显示同一句。"""
    ttl = str(title or "").strip()
    t = (ttl + " " + str(url or "")).lower()
    brand = ""
    for key, zh in _BRAND_ZH:
        if key in t:
            brand = zh
            break
    tier = ""
    for key, zh in _MODEL_TIER:
        if re.search(r"[\(\[]\s*%s\s*[\)\]]" % re.escape(key), ttl, re.I):
            tier = zh
            break
    # 取型号主体：去掉档位括号，作为逐条区分的核心
    model = re.sub(r"\s*[\(\[][^)\]]*[\)\]]", "", ttl).strip()
    if brand:
        head = brand
        if model and model.lower() not in ("claude", "gpt", "gemini"):
            head = brand + " " + model
        return head + ("（%s）" % tier if tier else "") + " · 竞技场参评模型"
    if model:
        return model + ("（%s）" % tier if tier else "") + " · 竞技场参评模型"
    return ""


# 竞技场（Agent 模型榜）专用：按品牌/档位生成介绍——这些源用 _model_intro 是对的
_AGENT_SIDS = frozenset(("agent_atease", "agent_aiclub", "agent_aitnt"))

# V8.2.4：常见 Agent 技能名 → 中文功能一句话（这些技能榜源站没有简介，靠内置词典给真实功能介绍）
_SKILL_ZH = {
    "find-skills": "查找并安装适合的 Agent 技能", "frontend-design": "生成专业的前端界面设计",
    "code-review": "自动审查代码、指出缺陷与改进建议", "grill-with-docs": "结合文档对方案进行深度质询",
    "browser-use": "让 AI 智能体自动浏览和操作网页", "ai-image-generation": "用 AI 生成图片素材",
    "desktop-control": "让 AI 控制桌面应用与鼠标键盘", "grill-me": "对你的方案反复追问直到没有歧义",
    "agent-browser": "为智能体提供网页浏览与交互能力", "self-improving": "让智能体从反馈中持续自我改进",
    "writing-plans": "为任务编写详尽的分步实施计划", "accessibility": "检查并改进产品的无障碍可用性",
    "n8n": "编排 n8n 自动化工作流", "karpathy-guidelines": "按 Karpathy 的经验准则写高质量代码",
    "template-skill": "创建新技能的标准模板", "qa": "对产物做系统化质量检查",
    "shadcn": "使用 shadcn/ui 组件库搭建界面", "gemini-cli": "在命令行使用 Gemini 模型",
    "banner-design": "设计网站横幅与 Banner 图", "airbnb": "参考 Airbnb 风格做产品设计",
    "servers": "管理 MCP 服务器与工具接入", "cavecrew": "管理洞穴探险式开发任务",
    "public": "发布和共享公开技能", "graphify": "把内容整理成知识图谱",
    "8-bit-orbit-video-template": "生成 8-bit 轨道风格视频模板", "jq": "用 jq 处理和查询 JSON 数据",
    "idea-refine": "打磨和细化创意想法", "vercel-optimize": "优化 Vercel 部署与性能",
    "defuddle": "从网页提取干净正文内容", "hf-mem": "管理 HuggingFace 相关记忆与资料",
    "ai-insurance-advisor": "提供 AI 保险咨询与顾问服务", "tavily-search": "用 Tavily 做联网实时搜索",
    "tavily-ai-search": "用 Tavily 做 AI 增强联网搜索", "pollyreach": "自动化外联与潜客触达",
    "clawcall": "通过 ClawHub 发起语音通话", "xdrop": "跨平台内容投放与分发",
    "prismfy-web-search": "用 Prismfy 做网页搜索", "feishu-evolver-wrapper": "封装飞书增强功能",
    "agent-phone-call": "让智能体自动拨打电话", "news-summary": "汇总和摘要最新新闻",
    "self-improving-agent": "让智能体自我迭代改进", "atpx": "执行 ATPX 任务流程",
    "planning-with-files": "基于文件做任务规划", "playwright-mcp": "用 Playwright 做浏览器自动化",
    "playwright": "浏览器自动化测试与操作", "superdesign": "一站式生成完整 UI 设计方案",
    "ui-ux-pro-max": "UI/UX 专业设计增强", "proactive-agent-lite": "轻量化主动式智能体",
    "skill-finder-cn": "查找中文 Agent 技能", "clawsec": "ClawHub 安全防护技能",
    "prompt-guard": "检测并防御提示词注入攻击", "safe-exec": "安全地执行命令与代码",
    "openclaw-self-healing-system": "OpenClaw 系统自愈与修复", "research-vault": "管理与检索研究资料库",
    "telegram-office-voice": "通过 Telegram 处理办公语音", "skilliv": "管理和安装 Agent 技能",
    "openclaw-skill": "OpenClaw 生态的通用技能", "memory-tools": "为智能体提供长期记忆工具",
    "office-quotes": "生成办公报价单", "zoho-email-integration": "集成 Zoho 邮件收发",
    "polyrank": "多平台内容排名分析", "agentreach-skill": "智能体外联触达技能",
    "clickup-skill": "操作 ClickUp 项目管理", "phoenix-shield": "Phoenix 安全防护",
    "openclaw-whisper": "OpenClaw 语音转写", "voice-ai-tts": "AI 语音合成朗读",
    "grill-me-skill": "深度质询打磨方案", "clawseek": "在 ClawHub 搜索技能",
    "improve-codebase-architecture": "改进代码库整体架构", "pptx": "生成 PowerPoint 演示文稿",
    "impeccable": "追求极致-quality 的设计审查", "media-use": "为视频添加音乐/图片等媒体素材",
    "hyperframes-cli": "用 HyperFrames 制作与渲染视频", "hyperframes": "HyperFrames 视频创作工具",
    "caveman-compress": "用洞穴人风格精简内容", "caveman-commit": "生成简洁的 Git 提交信息",
    "ponyfill": "为环境补充缺失的 API 实现", "brainstorming": "头脑风暴产生创意",
    "systematic-debugging": "系统化定位与修复 Bug", "taste-skill": "培养设计品味与审美判断",
    "caveman": "用洞穴人风格简洁表达", "skill-creator": "创建自定义 Agent 技能",
    "grill-with-docs-skill": "基于文档深度质询方案", "writing-plans-skill": "编写实施计划",
}
# 通用英文词 → 中文（技能名由多个英文单词拼成时，逐词翻译拼出可读介绍）
_SKILL_WORD_ZH = {
    "skill": "技能", "skills": "技能", "agent": "智能体", "ai": "AI", "auto": "自动",
    "web": "网页", "browser": "浏览器", "search": "搜索", "design": "设计", "code": "代码",
    "review": "审查", "write": "编写", "writing": "编写", "plan": "计划", "plans": "计划",
    "image": "图片", "video": "视频", "voice": "语音", "audio": "音频", "data": "数据",
    "file": "文件", "files": "文件", "memory": "记忆", "news": "新闻", "summary": "摘要",
    "guard": "防护", "safe": "安全", "security": "安全", "test": "测试", "qa": "质量检查",
    "deploy": "部署", "git": "Git", "github": "GitHub", "email": "邮件", "pdf": "PDF",
    "pptx": "PPT", "json": "JSON", "cli": "命令行", "mcp": "MCP", "workflow": "工作流",
    "designer": "设计", "creator": "创建", "finder": "查找", "tools": "工具", "tool": "工具",
    "pro": "专业版", "max": "增强版", "lite": "轻量版", "cn": "中文", "api": "接口",
}


def _skill_intro(title):
    """V8.2.4：把技能名（英文 slug / 中文名）转成中文功能介绍。
    优先内置词典，其次按英文单词拼译，最后原样返回标题。绝不写「竞技场参评模型」。"""
    raw = str(title or "").strip()
    key = re.sub(r"[^a-z0-9]+", "-", raw.lower()).strip("-")
    if key in _SKILL_ZH:
        return _SKILL_ZH[key]
    if key.endswith("-skill"):
        k2 = key[:-6]
        if k2 in _SKILL_ZH:
            return _SKILL_ZH[k2]
    segs = [s for s in re.split(r"[-_\s]+", key) if s]
    words = [_SKILL_WORD_ZH.get(s) for s in segs]
    if words and sum(1 for w in words if w) >= max(1, len(words) // 2):
        return "".join(w or s for w, s in zip(words, segs)) + " · Agent 技能"
    return ""


def _ensure_desc_zh(src, items):
    """V8.2.4：把英文 desc 批量预翻译成 descZh（后端完成，前端无需等待、三端一致）。
    用 translate_many 的磁盘缓存，翻过一次后几乎 0 秒。只处理目标源，避免拖慢全站。"""
    sid = str((src or {}).get("id") or "")
    cat = str((src or {}).get("cat") or "")
    is_skill = sid.startswith("skill_") or "Skill榜" in cat
    is_target = (sid in _ZH_TARGET_SIDS or "Skill榜" in cat or sid.startswith("agent_"))
    if not is_target:
        return items
    pairs = [(it, str(it.get("desc") or "").strip()) for it in (items or [])
             if it and it.get("desc") and not it.get("descZh")]
    todo = [(it, d) for it, d in pairs if len(re.findall(r"[\u3400-\u9fff]", d)) < 2]
    if not todo:
        return items
    # V8.2.4：技能榜优先用内置词典按技能名给中文介绍（离线可用、无需联网翻译），
    # 只有词典没覆盖的才走联网翻译。这样新装 EXE 无网也能显示中文小字。
    if is_skill:
        _left = []
        for it, d in todo:
            z = _skill_intro(str(it.get("title") or ""))
            if z:
                it["descZh"] = z[:110]
            else:
                _left.append((it, d))
        todo = _left
    if not todo:
        return items
    # 模块加载早期 Store() 会调用本函数，此时 translate_many 尚未定义——跳过（缓存里已有 descZh）
    if "translate_many" not in globals():
        return items
    texts = [d for _, d in todo]
    uniq = []
    for t in texts:
        if t not in uniq:
            uniq.append(t)
    try:
        got = translate_many(uniq[:60], engine="auto")
    except Exception:
        got = {}
    for it, d in todo:
        z = got.get(d, "")
        if z and z != d and str(z).strip():
            it["descZh"] = z[:110]
    return items


# V8.2.4：需要逐条中文简介的源（用户点名 + Skill榜分类 + Agent 竞技榜）
_ZH_TARGET_SIDS = frozenset((
    "github", "skill_gh_week", "hf_models", "hf_trending", "github_blog", "phoronix", "gitea_blog",
    "skill_best_all", "skill_best_repos", "skill_best_installs", "skill_best_trending", "skill_best_buzz",
    "skill_openskills", "skill_skillsnav", "skill_topclawhub", "skill_clawtrends",
    "skill_skillssh", "skill_skillssh_tr", "skill_devsly", "skill_clawhub", "skill_clawhub_dl", "skill_clawhub_tr",
    "skill_skillhub_home", "skill_skillhub_stars", "skill_skillhubnews",
    # V8.2.5：GitHub Trending 变体 + 开发者榜 + 第三方 GitHub 榜（标题后逐条中文小字）
    "gh_monthly", "gh_py_daily", "gh_py_weekly", "gh_py_monthly",
    "gh_js_daily", "gh_js_weekly", "gh_js_monthly", "gh_ts_monthly", "gh_rust_weekly", "gh_zh_weekly",
    "gh_dev", "gh_dev_py", "ghr_trendshift_d", "ghr_trendshift_w", "ghr_trendshift_m", "ghr_trendshift_y",
    "ghr_oss", "ghr_gitstars", "ghr_rankings",
))


def _enrich_desc(src, items):
    """V8.2.4：补齐逐条中文简介（顺序：源站简介 → 内置技能词典 → 竞技场品牌/档位）。
    绝不写源级 note 到 desc（那是逐行重复的根源）。"""
    sid = str((src or {}).get("id") or "")
    is_skill = sid.startswith("skill_") or "Skill榜" in str((src or {}).get("cat") or "")
    for it in items or []:
        if not it:
            continue
        # V8.2.4：清理 V8.2.3 旧缓存里错误的「竞技场参评模型」兜底文案（技能榜不该叫竞技场）
        old = str(it.get("descZh") or "")
        if is_skill and "竞技场参评模型" in old:
            title0 = str(it.get("title") or "")
            fix = _skill_intro(title0)
            if "提交：" in title0 or "/commit/" in str(it.get("url") or ""):
                fix = "LinklyAI 技能数据仓每日提交：" + title0.split("提交：")[-1][:50]
            if fix:
                it["descZh"] = fix[:110]
                it["desc"] = fix[:110]
            else:
                it.pop("descZh", None)
                it.pop("desc", None)
        if it.get("desc") or it.get("descZh"):
            continue
        title = str(it.get("title") or "")
        url = str(it.get("url") or "")
        extra = str(it.get("extra") or "")
        if is_skill:
            zh = _skill_intro(title)
            if not zh:
                m = re.search(r"([\w.-]+\/[\w.-]+)", extra)
                zh = ("来自 %s 仓库的 Agent 技能" % m.group(1)) if m else ""
        else:
            zh = _model_intro(title, url)
            if not zh and sid.startswith("agent_"):
                zh = "竞技场参评 Agent 模型"
        if zh:
            it["descZh"] = zh[:110]
            it["desc"] = zh[:110]
    # 英文简介预翻译（后端完成，前端直接显示中文）
    _ensure_desc_zh(src, items)
    return items


# ---------------------------------------------------------------- 专用解析

def p_baidu(url):
    html = http_text(url, referer="https://top.baidu.com/")
    m = re.search(r"<!--s-data:(.*?)-->", html, re.S)
    items = []
    if m:
        data = json.loads(m.group(1))
        for card in (data.get("data", {}).get("cards") or []):
            for it in (card.get("content") or []):
                items.append(mk_item(it.get("word") or it.get("query"),
                                     it.get("rawUrl") or it.get("url"),
                                     to_heat(it.get("hotScore")), it.get("img") or "",
                                     (it.get("desc") or "")[:50]))
    if not items:
        data = http_json("https://top.baidu.com/api/board?platform=wise&tab=realtime",
                         referer="https://top.baidu.com/")
        for card in (data.get("data", {}).get("cards") or []):
            for it in (card.get("content") or []):
                items.append(mk_item(it.get("word"), it.get("url")))
    return finish(items)


def _weibo_official(url):
    try:
        fetch_bytes("https://weibo.com/", timeout=10)
    except Exception:
        pass
    data = http_json(url, referer="https://weibo.com/", timeout=12)
    arr = (data.get("data") or {}).get("realtime") or []
    out = []
    for it in arr:
        word = it.get("word") or it.get("note") or ""
        if not word or it.get("is_ad"):
            continue
        q = it.get("word_scheme") or ("#%s#" % word if it.get("is_band") else word)
        out.append(mk_item(word, "https://s.weibo.com/weibo?q=" + urllib.parse.quote(q),
                           to_heat(it.get("num") or it.get("raw_hot")), "",
                           it.get("label_name") or ""))
    return finish(out)


def _weibo_mobile():
    u = ("https://m.weibo.cn/api/container/getIndex?containerid="
         "106003type%3D25%26t%3D3%26disable_hot%3D1%26filter_type%3Drealtimehot")
    data = http_json(u, referer="https://m.weibo.cn/", timeout=12)
    out = []
    for c in ((data.get("data") or {}).get("cards") or []):
        for it in (c.get("card_group") or []):
            word = it.get("desc")
            if not word:
                continue
            out.append(mk_item(word, "https://s.weibo.com/weibo?q=" + urllib.parse.quote(word),
                               to_heat(it.get("desc_extr")), ""))
    return finish(out)


def _weibo_tophub():
    return p_tophub("https://tophub.today/n/KqndgxeLl9")


def p_weibo(url):
    errs = []
    for fn in (lambda: _weibo_official(url), _weibo_mobile, _weibo_tophub):
        try:
            items = fn()
            if items:
                return items
        except Exception as e:
            errs.append(repr(e))
    raise RuntimeError("微博接口全部失败: " + "; ".join(errs[:2]))


def p_bilibili(url):
    try:
        fetch_bytes("https://www.bilibili.com/", timeout=10)
    except Exception:
        pass
    data = http_json(url, referer="https://www.bilibili.com/v/popular/rank/all", timeout=14)
    lst = (data.get("data") or {}).get("list")
    if not lst:
        data = http_json("https://api.bilibili.com/x/web-interface/popular?ps=50&pn=1",
                         referer="https://www.bilibili.com/")
        lst = (data.get("data") or {}).get("list") or []
    out = []
    for it in lst:
        st = it.get("stat") or {}
        out.append(mk_item(it.get("title"),
                           it.get("short_link_v2") or ("https://www.bilibili.com/video/" + str(it.get("bvid") or "")),
                           to_heat(st.get("view")), it.get("pic"),
                           " · ".join(x for x in [(it.get("owner") or {}).get("name") or "",
                                                  it.get("tname") or ""] if x)))
    return finish(out)


def p_github(url):
    html, last = "", None
    for tmo in (28, 38):
        try:
            html = http_text(url, referer="https://github.com/", timeout=tmo)
            break
        except Exception as e:
            last = e
            time.sleep(1)
    if not html:
        raise last or RuntimeError("GitHub 抓取失败")
    root = parse_html(html)
    out = []
    for art in root.find_all("article", cls="Box-row"):
        h2 = art.first("h2")
        a = h2.first("a") if h2 else None
        if not a:
            continue
        repo = a.text().replace(" ", "")
        if "/" not in repo:
            continue
        owner = repo.split("/")[0]
        body = art.text(600)
        m = re.search(r"([\d,]+)\s*stars?\s*today", body, re.I)
        lang = ""
        for sp in art.find_all("span"):
            if sp.get("itemprop") == "programmingLanguage":
                lang = sp.text(24)
                break
        p = art.first("p")
        desc = p.text(120) if p else ""
        extra = " · ".join(x for x in [lang, desc] if x)
        it = mk_item(repo, "https://github.com/" + a.get("href").strip("/"),
                     to_heat(m.group(1)) if m else None,
                     "https://github.com/%s.png?size=96" % owner, extra,
                     "https://github.com/")
        if it and desc:
            _attach_desc(it, desc)   # V8.2.3：逐条真实简介
        out.append(it)
    return finish(out)


def p_gh_dev(url):
    """V8.2.5：GitHub Trending 开发者榜（/trending/developers[/lang]）。
    卡片结构不同于仓库榜：h1[0]=开发者名、h1[1]=热门仓库名，头像=开发者。
    标题用「开发者名 (@用户名)」，中文小字给「趋势开发者 · 热门仓库 xxx」。"""
    html, last = "", None
    for tmo in (28, 38):
        try:
            html = http_text(url, referer="https://github.com/", timeout=tmo)
            break
        except Exception as e:
            last = e
            time.sleep(1)
    if not html:
        raise last or RuntimeError("GitHub 开发者榜抓取失败")
    root = parse_html(html)
    out = []
    for art in root.find_all("article", cls="Box-row"):
        h1s = list(art.find_all("h1"))
        if not h1s:
            continue
        name = clean_text(h1s[0].text(60))
        uname = ""
        for a in art.find_all("a"):
            href = str(a.get("href") or "")
            if re.match(r"^/[A-Za-z0-9_.-]+/?$", href):
                uname = href.strip("/")
                break
        if not name:
            continue
        repo = clean_text(h1s[1].text(60)) if len(h1s) > 1 else ""
        p = art.first("p")
        desc = clean_text(p.text(160)) if p else ""
        title = ("%s (@%s)" % (name, uname)) if uname else name
        it = mk_item(title, "https://github.com/" + (uname or ""), None, "",
                     ("热门仓库 " + repo) if repo else "", "https://github.com/")
        if it:
            zh = ("趋势开发者 · 热门仓库 " + repo) if repo else "GitHub 趋势开发者"
            if desc:
                _attach_desc(it, desc, zh=zh + "：" + clean_text(desc)[:60])
            else:
                _attach_desc(it, zh, zh=zh)
        out.append(it)
    return finish(out)


def p_ghstore(url):
    """V8.3.9：GitHub 商店（git.hiwiki.org）精简解析——仅 4 字段 title/url/desc/stars，按星标降序。"""
    if not _GHSTORE:
        raise RuntimeError("ghstore 模块未加载")
    return _GHSTORE.parse(url)


def p_hfstore(url):
    """V8.4.0：Hugging Face 模型精简解析——标题/链接/中文简介 + likes 或 downloads 降序，无图片。"""
    if not _HFSTORE:
        raise RuntimeError("hfstore 模块未加载")
    return _HFSTORE.parse(url)


def p_gh_rank(url):
    """V8.2.5：第三方 GitHub 榜单通用解析器（Trendshift / GitHub Rankings /
    git-star-ranking 等）。从原始 HTML 正则抽 github.com/owner/repo（很多是 JS
    渲染，轻量 DOM 只拿到少数几个 <a>，必须回退原文正则），去重；标题用仓库名，
    中文小字给「开源仓库 owner/repo」。GitHub Rankings 等用户榜用 /u/xxx 相对
    链接，单独抽用户名。过滤 GitHub 站点自身导航链接，避免混入非项目。"""
    html, last = "", None
    for tmo in (20, 30):
        try:
            html = http_text(url, referer="https://github.com/", timeout=tmo)
            break
        except Exception as e:
            last = e
            time.sleep(1)
    if not html:
        raise last or RuntimeError("榜单抓取失败")
    skip = ("features/", "security/", "docs.", "sponsors/", "topics/", "collections/",
            "about/", "pricing", "login", "settings/", "apps/", "marketplace",
            "orgs/", "events/", "explore", "readme", "contact", "enterprise")
    out, seen = [], set()

    def _add_repo(owner, repo):
        key = owner + "/" + repo
        kl = key.lower()
        if kl in seen or any(s in kl for s in skip):
            return
        seen.add(kl)
        it = mk_item(repo, "https://github.com/" + key, None, "", key, "https://github.com/")
        if it:
            _attach_desc(it, key, zh="开源仓库 " + key)
        out.append(it)

    # 1) 原文正则抽完整仓库链接（覆盖 JS 渲染站）
    for m in re.finditer(r"https?://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", html):
        _add_repo(m.group(1), m.group(2))
    # 2) 用户榜：GitHub Rankings / git-star-ranking 的 /u/xxx 或 /xxx 相对链接
    #    仓库链接很少时（用户榜页面）才补充，避免仓库榜混入用户导航链接。
    if len(out) < 5:
        seen_u = set()
        bad = {"orgs", "users", "repositories", "about", "login", "methodology", "embed",
               "sponsors", "topics", "collections", "explore", "features", "pricing",
               "organizations", "star", "signup", "search", "help", "api", "docs"}
        for m in re.finditer(r'href=["\']/(?:u/)?([A-Za-z0-9][A-Za-z0-9_-]{1,38})["\']', html):
            u = m.group(1)
            if u.lower() in seen_u or u.lower() in bad:
                continue
            seen_u.add(u.lower())
            it = mk_item(u, "https://github.com/" + u, None, "", "GitHub 用户", "https://github.com/")
            if it:
                _attach_desc(it, u, zh="GitHub 用户 " + u)
            out.append(it)
    return finish(out)


def _crossref_json(url, tries=3):
    """V8.0.22：Crossref 并发一高就 429；退避重试，别把整本刊判成失败。
    V8.1.29：串行节流(_crossref_throttle)已消除并发 429 根因，故缩短单次超时 25→15s、
    退避 3+2i→1.5+1i——实测 429 多是慢响应拖累，缩短后整轮快一大截，失败走「只重试失败」。"""
    for i in range(max(1, tries)):
        try:
            return http_json(url, timeout=15)
        except Exception as e:
            if i >= tries - 1 or "429" not in str(e):
                raise
            time.sleep(1.5 + i * 1.0)
    return {}


_CROSSREF_LOCK = threading.Lock()
_CROSSREF_LAST = [0.0]


def _crossref_throttle(min_gap=0.4):
    """V8.1.3：24 本英文刊同一时间并发打 api.crossref.org → 429 Too Many Requests
    + SSL UNEXPECTED_EOF（限流服务端直接掐连接），抓取大面积失败 → 雷达四天 0 新增。
    现在所有 crossref 请求过同一把锁 + 最小间隔（礼貌池速率），彻底去掉并发限流。"""
    with _CROSSREF_LOCK:
        gap = min_gap - (time.time() - _CROSSREF_LAST[0])
        if gap > 0:
            time.sleep(gap)
        _CROSSREF_LAST[0] = time.time()


def _date_back(s, days):
    """把 YYYY-MM-DD 回退 days 天（用于水位线重叠窗口，防回溯更新漏抓）。"""
    try:
        t = time.mktime(time.strptime(str(s)[:10], "%Y-%m-%d"))
        return time.strftime("%Y-%m-%d", time.localtime(t - int(days) * 86400))
    except Exception:
        return str(s or "")


def _radar_crossref_deep(issn, years=10, cap=0, seen=None, wm_sink=None):
    """V8.2.9：按刊深抓近 N 年论文 + 【前置去重 + 增量水位线】。
    - seen：radar_seen 已见指纹集合；命中的 DOI 解析后立即跳过（省打分/匹配/写库）。
    - wm_sink：list，函数把本轮抓到的最新 deposited 日期写入，供外层落 radar_wm。
    水位线：有 last_deposited 时加 from-deposit-date=水位-30天，只抓增量；
    回退 30 天窗口兜住 Crossref 回溯更新，不漏新记录。首次无水位线仍全量翻 15 年。
    仍翻页到无 next-cursor（提取完毕），cap<=0 不限条数；60 页仅死循环护栏。"""
    from_date = "%s-01-01" % (int(time.strftime("%Y")) - max(1, int(years)) + 1)
    wm_date = ""
    if wm_sink is not None and isinstance(wm_sink, dict):
        wm_date = str(wm_sink.get("date") or "")
    filters = ["from-pub-date:" + from_date]
    if wm_date:
        filters.append("from-deposit-date:" + _date_back(wm_date, 30))
    base = ("https://api.crossref.org/journals/" + str(issn) + "/works"
            "?rows=100&order=desc&sort=deposited"
            "&select=title,DOI,published,published-online,issued,abstract,deposited"
            "&filter=" + ",".join(filters) +
            "&mailto=rebang-helper@outlook.com&cursor=")
    # 注：sort=published 与 cursor 深分页组合会返回 400（Crossref 限制），用 deposited
    cursor = "*"
    out, seen_doi = [], set()
    max_dep = wm_date
    seen = seen or {}
    max_pages = 60
    for _page in range(max_pages):
        try:
            data = _crossref_json(base + urllib.parse.quote(cursor, safe=""))
        except Exception:
            break
        msg = (data or {}).get("message") or {}
        items = msg.get("items") or []
        for it in items:
            t = it.get("title")
            title = (t[0] if t else "") if isinstance(t, list) else (t or "")
            title = re.sub(r"<[^>]+>", "", str(title))       # JATS 残留（<sup>/<i>…）
            title = re.sub(r"\s+", " ", title).strip()
            doi = str(it.get("DOI") or "").strip()
            if not title or not doi or doi in seen_doi:
                continue
            if re.match(r"(?i)^(back ?matter|front ?matter|issue information|correction|erratum)", title):
                continue
            seen_doi.add(doi)
            # 记录 deposited（水位线）——即使该条已见也推进水位，避免卡在旧日期反复抓
            dep = ""
            dp = (it.get("deposited") or {}).get("date-parts") or []
            if dp and dp[0] and dp[0][0]:
                seq = dp[0]
                dep = "-".join("%04d" % seq[0] if i == 0 else "%02d" % int(x)
                               for i, x in enumerate(seq[:3]) if x)
            if dep > max_dep:
                max_dep = dep
            # 前置去重：已抓过的 DOI 直接跳过，不做打分/匹配/写库（省无用功）
            fk = _fp_norm(doi, "https://doi.org/" + doi)
            if fk in seen:
                continue
            day = ""
            for kk in ("published", "published-online", "issued"):
                parts = (it.get(kk) or {}).get("date-parts") or []
                if parts and parts[0] and parts[0][0]:
                    seq = parts[0]
                    day = "-".join("%04d" % seq[0] if i == 0 else "%02d" % int(x)
                                   for i, x in enumerate(seq[:3]) if x)
                    break
            out.append({"title": title, "url": "https://doi.org/" + doi, "doi": doi,
                        "pub": day,
                        "abstract": re.sub(r"<[^>]+>", " ", str(it.get("abstract") or "")).strip()})
        nc = msg.get("next-cursor") or ""
        if not items or not nc or (cap > 0 and len(out) >= cap):
            break
        cursor = nc
        time.sleep(0.25)
    if wm_sink is not None and isinstance(wm_sink, dict):
        wm_sink["date"] = max_dep
    return out


def p_crossref(url):
    """Crossref 期刊最新论文：/journals/<ISSN>/works?rows=N&sort=published&order=desc

    NEJM / Lancet / JAMA / Nature 系 / Elsevier 系这些期刊站几乎都挡爬虫（Cloudflare 403），
    但 Crossref 是公开的元数据 API，能稳定拿到「该刊最新发表的论文标题 + DOI」。
    坑：Crossref 的 title 是**数组**，直接 str() 会带上方括号（云端实测出现过
    "['TAVR in Patients ...']" 这种标题），这里必须取首元素。"""
    _crossref_throttle()                     # V8.1.3：全局串行节流（429 根因）
    data = _crossref_json(url)
    items = ((data or {}).get("message") or {}).get("items") or []
    out = []
    for it in items:
        t = it.get("title")
        title = (t[0] if t else "") if isinstance(t, list) else (t or "")
        title = re.sub(r"\s+", " ", str(title)).strip()
        doi = str(it.get("DOI") or "").strip()
        if not title or not doi:
            continue
        # 过滤非论文条目：卷首、勘误、编委会名单等
        if re.match(r"(?i)^(back ?matter|front ?matter|issue information|correction|erratum)", title):
            continue
        day = ""
        for k in ("published", "published-online", "issued"):
            parts = (it.get(k) or {}).get("date-parts")
            if parts and parts[0] and parts[0][0]:
                seq = parts[0]
                day = "-".join("%04d" % seq[0] if i == 0 else "%02d" % int(x)
                               for i, x in enumerate(seq) if x)
                break
        out.append(mk_item(title, "https://doi.org/" + doi, None, "", day))
    if not out:
        raise RuntimeError("Crossref 未返回论文条目")
    return finish(out, sort_by_heat=False)


def p_cambridge_listing(url):
    """V8.3.5：Cambridge Core「Latest articles / FirstView」按最新发布日期取文章标题。
    用于《Journal of Pension Economics & Finance》(jr_jpef) 等 Cambridge 刊。"""
    base = "https://www.cambridge.org"
    html = http_text(url, timeout=22)
    if len(html) < 5000:
        raise RuntimeError("Cambridge 页面内容过短")
    out, seen = [], set()
    pat = re.compile(r'<a[^>]+href="(/core/journals/[^"]+/article/[^"]+)"[^>]*>(.*?)</a>', re.S | re.I)
    for m in pat.finditer(html):
        t = re.sub(r"<[^>]+>", " ", m.group(2))
        t = re.sub(r"\s+", " ", clean_text(t)).strip()
        link = base + m.group(1)
        if len(t) < 18 or link in seen:
            continue
        if re.match(r"(?i)^(front matter|back matter|issue information|editorial board|corrigendum)", t):
            continue
        seen.add(link)
        it = mk_item(t, link, None, "", "", base)
        if it:
            out.append(it)
        if len(out) >= 30:
            break
    if not out:
        raise RuntimeError("Cambridge 未解析到文章条目")
    return finish(out, sort_by_heat=False)


def p_pubmed(url):
    """PubMed E-utilities：esearch 拿 PMID 列表，esummary 拿标题。

    PubMed 本身没有可解析的列表页（前端是 JS），必须走两步 JSON 接口。
    url 里带 esearch 的查询串（term / retmax / sort），解析器自己补第二步。"""
    data = http_json(url, timeout=20)
    ids = ((data or {}).get("esearchresult") or {}).get("idlist") or []
    ids = [str(i) for i in ids if i][:20]
    if not ids:
        raise RuntimeError("PubMed 未返回 PMID")
    s = http_json("https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
                  "?db=pubmed&retmode=json&id=" + ",".join(ids), timeout=20)
    res = (s or {}).get("result") or {}
    out = []
    for pid in ids:
        it = res.get(pid) or {}
        title = re.sub(r"\s+", " ", str(it.get("title") or "")).strip().rstrip(".")
        if not title:
            continue
        src = str(it.get("fulljournalname") or it.get("source") or "")
        day = str(it.get("pubdate") or "")
        out.append(mk_item(title, "https://pubmed.ncbi.nlm.nih.gov/%s/" % pid,
                           None, "", " · ".join(x for x in [src, day] if x)))
    if not out:
        raise RuntimeError("PubMed 未解析到条目")
    return finish(out, sort_by_heat=False)


def p_gitea(url):
    """Gitea/Forgejo 公开 API：/api/v1/repos/search?sort=stars|updated&order=desc

    用途：Codeberg 这类实例的页面上没有服务端渲染的热门榜，只有 API 支持
    「按标星 / 最近更新」排序 —— 正好满足「按星标或上升量排行」这个要求。"""
    data = http_json(url, timeout=20)
    rows = (data or {}).get("data") or []
    out = []
    for r in rows:
        name = str(r.get("full_name") or "").strip()
        if not name:
            continue
        stars = r.get("stars_count") or 0
        desc = str(r.get("description") or "").strip()
        it = mk_item(name, str(r.get("html_url") or ("https://codeberg.org/" + name)),
                     int(stars) if stars else None, "", "")
        _attach_desc(it, desc)   # V8.2.3：逐条真实仓库简介
        out.append(it)
    if not out:
        raise RuntimeError("Gitea API 未返回仓库")
    return finish(out, sort_by_heat=False)



def p_tophub(url):
    html = http_text(url, referer="https://tophub.today/", timeout=18)
    root = parse_html(html)
    out = []
    for tr in root.find_all("tr"):
        tds = [c for c in tr.children if not isinstance(c, str) and c.tag == "td"]
        if len(tds) < 3:
            continue
        a, best = None, 0
        for td in tds[1:]:
            for x in td.find_all("a"):
                ln = len(x.text(80))
                if ln > best:
                    a, best = x, ln
        if not a or best < 2:
            continue
        heat_txt = ""
        for td in tds:
            t = td.text(24)
            if re.search(r"(热度|万|亿)", t) and not re.fullmatch(r"\d+\.", t):
                heat_txt = t
                break
        out.append(mk_item(a.text(120), a.get("href"), to_heat(heat_txt),
                           node_img(tr), heat_txt, "https://tophub.today/"))
    if len(out) < 3:
        raise RuntimeError("镜像页没有解析到榜单（可能改版或限流）")
    return finish(out)


def p_qqnews(url):
    data = http_json(url, referer="https://news.qq.com/", timeout=14)
    nl = []
    for blk in (data.get("idlist") or []):
        nl.extend(blk.get("newslist") or [])
    out = []
    for it in nl:
        he = it.get("hotEvent") or {}
        if not it.get("url"):
            continue
        thumb = (it.get("thumbnails") or [None])[0] or ""
        out.append(mk_item(it.get("title") or he.get("title"), it.get("url"),
                           to_heat(he.get("hotScore")) or to_heat(it.get("readCount")),
                           thumb, it.get("source") or ""))
    return finish(out)


def p_ithome(url):
    data = http_json(url, referer="https://www.ithome.com/", timeout=14)
    out = []
    for it in (data.get("newslist") or []):
        out.append(mk_item(it.get("title"), it.get("url"),
                           to_heat(it.get("hitcount")), it.get("image") or "",
                           (it.get("description") or "")[:40]))
    return finish(out)


def p_sspai(url):
    data = http_json(url, referer="https://sspai.com/", timeout=14)
    out = []
    for it in (data.get("data") or []):
        banner = it.get("banner") or ""
        if banner and not banner.startswith("http"):
            banner = "https://cdn.sspai.com/" + banner.lstrip("/")
        out.append(mk_item(it.get("title"), "https://sspai.com/post/%s" % it.get("id"),
                           to_heat(it.get("like_count")) or to_heat(it.get("view_count")),
                           banner, (it.get("summary") or "")[:40]))
    return finish(out)


def _rss_unescape(txt):
    """RSS 文本清理：去 CDATA、解实体、去标签"""
    if not txt:
        return ""
    txt = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", txt, flags=re.S)
    txt = re.sub(r"<[^>]+>", "", txt)
    txt = (txt.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
              .replace("&apos;", "'").replace("&#39;", "'").replace("&nbsp;", " ")
              .replace("&amp;", "&"))
    # V8.1：数字实体（&#8216; 等）也解掉——TechCrunch 等站的标题全是数字实体
    txt = re.sub(r"&#x([0-9a-fA-F]+);", lambda m: chr(int(m.group(1), 16)) if int(m.group(1), 16) < 0x110000 else "", txt)
    txt = re.sub(r"&#(\d+);", lambda m: chr(int(m.group(1))) if int(m.group(1)) < 0x110000 else "", txt)
    return re.sub(r"\s+", " ", txt).strip()


def p_rss(url):
    """通用 RSS/Atom 解析：适配各站官方 feed"""
    xml = http_text(url, timeout=18)
    if len(xml) < 200:
        raise RuntimeError("RSS 内容过短（%d 字节）" % len(xml))
    out = []
    # RSS 2.0
    for blk in re.findall(r"<item\b[^>]*>(.*?)</item>", xml, re.S):
        def g(tag):
            m = re.search(r"<%s\b[^>]*>(.*?)</%s>" % (tag, tag), blk, re.S)
            return m.group(1) if m else ""
        title = _rss_unescape(g("title"))
        link = _rss_unescape(g("link")) or _rss_unescape(
            (re.search(r'<guid[^>]*isPermaLink="true"[^>]*>(.*?)</guid>', blk, re.S) or [None, ""])[1])
        if not title or not link.startswith("http"):
            continue
        img = ""
        m = re.search(r'<enclosure[^>]+url="([^"]+)"', blk) or re.search(r'<media:content[^>]+url="([^"]+)"', blk)
        if m:
            img = m.group(1)
        elif re.search(r'<img[^>]+src="([^"]+)"', g("description")):
            img = re.search(r'<img[^>]+src="([^"]+)"', g("description")).group(1)
        it = mk_item(title, link, None, img, "")
        # V8.2.3：RSS 简介作为逐条 desc 带出（GitHub Blog/Phoronix/Gitea 等）；
        # 中文源 feed 直接写 descZh，前端无需等待翻译，且与英文源一样都是逐条真实简介。
        if it:
            ds = _rss_unescape(g("description") or g("summary"))
            if ds and len(ds) > 8:
                _attach_desc(it, ds)
        out.append(it)
    # Atom
    if not out:
        for blk in re.findall(r"<entry\b[^>]*>(.*?)</entry>", xml, re.S):
            t = re.search(r"<title\b[^>]*>(.*?)</title>", blk, re.S)
            l = re.search(r'<link[^>]+href="([^"]+)"', blk)
            if t and l:
                it = mk_item(_rss_unescape(t.group(1)), l.group(1), None, "", "")
                if it:
                    sm = re.search(r"<summary\b[^>]*>(.*?)</summary>", blk, re.S)
                    ds = _rss_unescape(sm.group(1)) if sm else ""
                    if ds and len(ds) > 8:
                        _attach_desc(it, ds)
                out.append(it)
    if not out:
        raise RuntimeError("RSS 中未找到条目")
    return finish(out)[:60]     # V8.0.27：RSS 全量归档源（如 openai news）截到 60 条，别撑爆存储


def p_skillhub(url):
    """V8.0.27：SkillHub（skillhub.cn）技能榜——站点是 SPA，直接走它的官方 API。
    支持 query：sortBy=stars|score|downloads|trending，paid=paid / pricing_type=paid（只看收费技能）。
    V8.1.2：URL 直接指向 api.skillhub.cn（如 /api/skills/top 或带 pageSize=50）时原样调用。
    标题=技能名；小字=★Star/↓安装量 + 中文一句话简介（description_zh）。"""
    if "api.skillhub.cn" in url:
        api = url
        if "page=" not in api:
            api += ("&" if "?" in api else "?") + "page=1"
    else:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        g = lambda k, d="": (q.get(k, [d])[0] or d)
        sort_by = g("sortBy", "stars")
        if sort_by not in ("stars", "score", "downloads", "trending", "updated_at"):
            sort_by = "stars"
        paid = g("paid") or g("pricing_type")
        try:
            page_size = min(50, max(10, int(g("pageSize", "25"))))
        except Exception:
            page_size = 25
        api = ("https://api.skillhub.cn/api/skills?page=1&pageSize=%d&sortBy=%s&order=desc"
               % (page_size, sort_by))
        if paid and paid not in ("0", "false"):
            api += "&pricing_type=paid"
    data = http_json(api, timeout=18)
    if (data.get("code") or 0) != 0:
        raise RuntimeError("SkillHub 接口返回错误：%s" % (data.get("message") or data.get("code")))
    sk = (data.get("data") or {}).get("skills") or []
    out = []
    for s in sk:
        name = str(s.get("name") or "").strip()
        if not name:
            continue
        slug = s.get("slug") or ""
        link = "https://skillhub.cn/skills/%s" % slug if slug else url
        desc = str(s.get("description_zh") or s.get("description") or "").strip()
        star = s.get("stars") or 0
        dl = s.get("downloads") or 0
        bits = []
        if star:
            bits.append("★%s" % star)
        if dl:
            bits.append("↓%s" % dl)
        extra = " · ".join(bits)
        it = mk_item(name, link, (to_heat(int(star)) if star else None), s.get("iconUrl") or "", extra, "")
        _attach_desc(it, desc)   # V8.2.3：逐条中文简介挂 desc/descZh，不再混进 extra
        out.append(it)
    if not out:
        raise RuntimeError("SkillHub 接口没有返回技能")
    return finish(out)


def p_deepseek_news(url):
    """V8.0.27：DeepSeek 官方新闻——官网没有新闻索引页和 RSS（/news/ 直接 404），
    但 sitemap.xml 实时列出全部 /news/newsXXXX/ 页面（文件名即日期）。
    取最新 6 篇逐篇抓 og:description 当标题。"""
    xml = http_text(url, timeout=18)
    urls = [u for u in re.findall(r"<loc>\s*(https?://[^<\s]+/news/news[^<\s]*?)\s*</loc>", xml)]
    if not urls:
        raise RuntimeError("DeepSeek sitemap 中没有 news 页面")
    urls = sorted(set(urls), reverse=True)[:6]
    out = []
    for u in urls:
        try:
            t = http_text(u, timeout=12)
        except Exception:
            continue
        m = re.search(r'property="og:description"\s+content="(.*?)"', t, re.S) or \
            re.search(r'name="description"\s+content="(.*?)"', t, re.S)
        title = _html.unescape(m.group(1)).strip() if m else ""
        if not title:
            continue
        out.append(mk_item(title, u, None, "", "", ""))
    if not out:
        raise RuntimeError("DeepSeek 新闻页解析失败")
    return finish(out)


def p_gh_releases(url):
    """V8.0.27：GitHub releases.atom——标题只有版本号，这里补上仓库名与 release notes
    首条亮点，让「Continue.dev 版本发布 / OpenCode 版本发布」这种源一眼能看懂。"""
    xml = http_text(url, timeout=18)
    m = re.search(r"<link[^>]*href=\"https://github\.com/([\w.-]+/[\w.-]+)/releases", xml)
    repo = m.group(1).split("/")[1] if m else ""
    disp = {"opencode": "OpenCode", "continue": "Continue.dev"}.get(repo.lower(),
            repo[:1].upper() + repo[1:] if repo else "")
    out = []
    for blk in re.findall(r"<entry\b[^>]*>(.*?)</entry>", xml, re.S):
        def g(tag):
            mm = re.search(r"<%s[^>]*>(.*?)</%s>" % (tag, tag), blk, re.S)
            return mm.group(1) if mm else ""
        ver = _html.unescape(g("title")).strip()
        lm = re.search(r"<link[^>]*href=\"(https://github\.com/[^\"]+)\"", blk)
        if not ver or not lm:
            continue
        content = re.sub(r"<[^>]+>", " ", _html.unescape(g("content")))
        content = re.sub(r"\s+", " ", content).strip()
        line = ""
        for seg in re.split(r"\s{2,}|: ", content):
            seg = seg.strip()
            if len(seg) >= 12 and not re.match(r"(?i)co-authored|^(vscode|vscode-)", seg):
                line = seg
                break
        extra = (line[:120] + "…") if len(line) > 120 else line
        out.append(mk_item("%s %s 更新" % (disp, ver), lm.group(1), None, "", extra, ""))
    if not out:
        raise RuntimeError("releases atom 中没有条目")
    return finish(out)


def p_gh_commits(url):
    """V8.1.2：GitHub 仓库页 → commits.atom。用于「全量数据 / Open API 文档」这类
    以仓库为载体的源：标题=仓库 提交说明首行，小字=提交时间。"""
    m = re.match(r"https://github\.com/([\w.-]+/[\w.-]+)/?$", url.rstrip("/"))
    repo_disp = (m.group(1).split("/")[1] if m else "") or "仓库"
    xml = http_text(url.rstrip("/") + "/commits.atom", timeout=18)
    entries = re.findall(r"<entry\b[^>]*>(.*?)</entry>", xml, re.S)
    out = []
    for blk in entries[:30]:
        tm = re.search(r"<title[^>]*>(.*?)</title>", blk, re.S)
        um = re.search(r"<link[^>]*href=\"(https://github\.com/[^\"]+/commit/[^\"]+)\"", blk)
        dm = re.search(r"<updated>([^<]{10})[^<]*</updated>", blk)
        if not tm or not um:
            continue
        msg = _html.unescape(tm.group(1)).strip()
        if not msg:
            continue
        it = mk_item("%s 提交：%s" % (repo_disp, msg[:60]),
                    um.group(1), None, "",
                    ("提交于 " + dm.group(1)) if dm else "", "")
        # V8.2.4：数据仓提交流——给真实中文介绍，不再显示「竞技场参评模型」
        if repo_disp == "best-skills" or "best-skills" in url:
            d = "LinklyAI 技能数据仓每日提交：" + msg[:50]
            it["desc"] = d[:110]
            it["descZh"] = d[:110]
        out.append(it)
    if not out:
        raise RuntimeError("commits.atom 中没有条目")
    return finish(out)


def p_linkly_csv(url):
    """V8.1.2：LinklyAI best-skills 官方数据仓的 rankings CSV（每日更新）。
    两种表形：
    - skill 型（best-100 / top-installs / trending-7d / rising-stars / social-buzz / official-100）：
      列含 rank,skill,url,repo_url,description_zh 与各平台口径指标；
    - repo 型（top-repos）：rank,repo,stars,stars_1d,pushed_at,skills_tracked,topics,rank_change_7d。
    标题=技能名/仓库名；小字=各口径指标 + 中文一句话简介。"""
    import csv as _csv
    txt = http_text(url, timeout=20)
    rows = list(_csv.reader(io.StringIO(txt)))
    if len(rows) < 2:
        raise RuntimeError("CSV 没有数据行")
    head = [h.strip().lstrip("\ufeff") for h in rows[0]]
    idx = {h: i for i, h in enumerate(head)}
    gv = lambda row, k: (row[idx[k]].strip() if k in idx and idx[k] < len(row) else "")
    out = []
    if "repo" in idx and "stars" in idx:                     # repo 型（top-repos）
        for r in rows[1:]:
            if len(r) < len(head) - 3 or not gv(r, "repo"):
                continue
            repo = gv(r, "repo")
            try:
                st = int(float(gv(r, "stars") or 0))
                heat = to_heat(st)
            except Exception:
                st, heat = 0, None
            bits = ["★%s" % (gv(r, "stars") or "—")]
            if gv(r, "stars_1d"):
                bits.append("+%s/日" % gv(r, "stars_1d"))
            if gv(r, "skills_tracked") and gv(r, "skills_tracked") not in ("0", ""):
                bits.append("%s 个 skill" % gv(r, "skills_tracked"))
            rc = gv(r, "rank_change_7d")
            if rc not in ("", "0"):
                bits.append(("↑" if rc.lstrip("+-").isdigit() and int(rc) > 0 else "↓") + "7日")
            out.append(mk_item(repo, "https://github.com/" + repo, heat, "", " · ".join(bits), ""))
    else:                                                    # skill 型
        num_cols = [c for c in ("installs_skillssh", "downloads_clawhub", "downloads_skillhub_cn",
                                "installs", "weekly_recent", "growth_pct", "x_mentions_7d",
                                "hn_hits_7d", "buzz_score", "pop_score", "first_seen_days",
                                "trending_rank_skillssh", "rank_change_7d") if c in idx]
        for r in rows[1:]:
            name = gv(r, "skill")
            if not name:
                continue
            # V8.1.16：url/repo_url 都为空时绝不回退到原始 CSV（浏览器打开是一堆乱码），
            # 回退到数据仓 README 页（可读，且说明榜单口径）
            link = gv(r, "url") or gv(r, "repo_url") or "https://github.com/LinklyAI/best-skills"
            bits = []
            for c in num_cols:
                v = gv(r, c)
                if v and v not in ("0", "0.0"):
                    bits.append("%s=%s" % (c.replace("_skillssh", "").replace("_clawhub", "")
                                           .replace("_skillhub_cn", "@SkillHub").replace("_cn", ""), v))
            desc = gv(r, "description_zh") or gv(r, "description")
            it = mk_item(name, link, None, "", " · ".join(bits), "")
            _attach_desc(it, desc)   # V8.2.3：逐条中文简介
            out.append(it)
    if not out:
        raise RuntimeError("CSV 解析出 0 条")
    return finish(out)


def p_skillssh(url):
    """V8.1.2：skills.sh（SSR 页面）——锚点 href 为 /owner/repo/skill，条目文本
    「排名 技能名 owner/repo 安装量」。标题=技能名；小字=仓库 + 安装量。"""
    html = http_text(url, timeout=20)
    out, seen, pairs = [], set(), []
    for m in re.finditer(r'<a\b[^>]*href="(/[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+)"[^>]*>(.*?)</a>',
                         html, re.S):
        href, inner = m.group(1), m.group(2)
        if href in seen:   # V8.1.2 注：/a/b/c 共 3 个斜杠（含开头），别用 count 判段数
            continue
        txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", inner)).strip()
        parts = txt.split(" ")
        if len(parts) < 3:
            continue
        name = parts[1]
        repo = parts[2] if "/" in parts[2] else ""
        installs = parts[3] if len(parts) > 3 else ""
        seen.add(href)
        extra = " · ".join(x for x in (repo, installs) if x)
        it = mk_item(name, "https://skills.sh" + href, None, "", extra, "")
        out.append(it)
        pairs.append((it, href))
        if len(out) >= 30:
            break
    if not out:
        raise RuntimeError("skills.sh 页面没有解析到条目")
    # V8.2.3：列表页无简介——并发抓各技能详情页 og:description 作为逐条真实简介（带缓存，失败静默跳过）
    _fetch_skillssh_descs(pairs)
    return finish(out)


_SKILLSSH_DESC = {}   # key=href → 英文简介（进程内缓存，避免每次刷新重复抓详情页）


def _fetch_skillssh_descs(pairs, workers=6):
    """并发抓 skills.sh 详情页 og:description，逐条写入 it['desc']（英文，前端翻中文）。
    只在缓存缺失时抓；单条失败静默跳过（不影响榜单主体）。"""
    from concurrent.futures import ThreadPoolExecutor as _TPE
    todo = [(it, href) for it, href in pairs if href not in _SKILLSSH_DESC]
    if not todo:
        for it, href in pairs:
            if _SKILLSSH_DESC.get(href):
                _attach_desc(it, _SKILLSSH_DESC[href])
        return

    def _one(pair):
        it, href = pair
        try:
            h = http_text("https://skills.sh" + href, timeout=9)
            m = re.search(r'<meta[^>]+(?:property="og:description"|name="description")[^>]*content="([^"]+)"', h, re.I)
            if not m:
                m = re.search(r'<meta[^>]+content="([^"]+)"[^>]+(?:property="og:description"|name="description")', h, re.I)
            if m:
                d = _html.unescape(m.group(1)).strip()
                if len(d) > 8:
                    _SKILLSSH_DESC[href] = d[:150]
        except Exception:
            pass

    try:
        with _TPE(max_workers=workers) as ex:
            list(ex.map(_one, todo))
    except Exception:
        pass
    for it, href in pairs:
        d = _SKILLSSH_DESC.get(href)
        if d:
            _attach_desc(it, d)
        else:
            # 兜底：详情页也拿不到时，用「仓库 + 技能名」生成逐条不同的中文介绍（不写源级 note）
            repo = str(it.get("extra") or "").split(" · ")[0]
            it["descZh"] = ("安装 %s、来自 %s 的 Agent 技能" % (repo, it.get("title")))[:100]
            it["desc"] = it["descZh"]


def p_openskills(url):
    """V8.1.2：openskills.app（SPA）——SSR 侧的 SEO ld+json ItemList 带 24 条
    （name + canonical 链接）。标题=技能名；小字=排名。"""
    html = http_text(url, timeout=20)
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
    if not m:
        raise RuntimeError("Open Skills 页面没有 ld+json 数据")
    try:
        d = json.loads(m.group(1))
    except Exception:
        raise RuntimeError("Open Skills ld+json 解析失败")
    out = []
    for it in (d.get("itemListElement") or [])[:30]:
        name = str(it.get("name") or "").strip()
        link = str(it.get("url") or "").strip()
        if not name or not link:
            continue
        pos = it.get("position")
        out.append(mk_item(name, link, None, "",
                           ("第 %s 名" % pos) if pos else "", ""))
    if not out:
        raise RuntimeError("Open Skills ItemList 为空")
    return finish(out)


def p_devsly(url):
    """V8.1.2：devsly.io/best-skills（SSR）——两种块：
    1) bsk-board-link（增长榜前 5，带 +28.5k Star/30天）；
    2) bsk-shelf-track 的 bsk-tile 列表（名称 + 简介 + Star 数）。
    board 在前，tiles 在后，合计约 40 条。"""
    html = http_text(url, timeout=20)
    out, seen = [], set()
    for m in re.finditer(r'<a class="bsk-board-link" href="/git/([\w.-]+/[\w.-]+)"[^>]*>(.*?)</a>', html, re.S):
        repo, inner = m.group(1), m.group(2)
        if repo in seen:
            continue
        seen.add(repo)
        tm = re.search(r'bsk-board-val[^>]*>\s*<strong[^>]*>([^<]+)</strong>', inner)
        val = tm.group(1).strip() if tm else ""
        rm = re.search(r'bsk-board-rank[^>]*>(\d+)', inner)
        rk = rm.group(1) if rm else ""
        extra = " · ".join(x for x in ((("第 %s 名" % rk) if rk else ""),
                                       (val + " Star/30天") if val else "") if x)
        out.append(mk_item(repo.split("/")[1], "https://devsly.io/git/" + repo, None, "", extra, ""))
    for m in re.finditer(r'<li class="bsk-tile"[^>]*>(.*?)</li>', html, re.S):
        inner = m.group(1)
        nm = re.search(r'<a class="bsk-name-link" href="/git/([\w.-]+/[\w.-]+)"', inner)
        if not nm:
            continue
        repo = nm.group(1)
        if repo in seen:
            continue
        seen.add(repo)
        nmm = re.search(r'bsk-repo">([^<]+)<', inner)
        name = nmm.group(1).strip() if nmm else repo.split("/")[1]
        dm = re.search(r'bsk-desc">(.*?)</p>', inner, re.S)
        desc = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", dm.group(1))).strip() if dm else ""
        sm = re.search(r'bsk-tile-stars[^>]*>.*?<strong>([^<]+)</strong>', inner, re.S)
        bits = []
        if sm: bits.append("★%s" % sm.group(1).strip())
        it = mk_item(name, "https://devsly.io/git/" + repo, None, "", " · ".join(bits), "")
        _attach_desc(it, desc)   # V8.2.3
        out.append(it)
        if len(out) >= 40:
            break
    if not out:
        raise RuntimeError("DevSly 页面没有解析到条目")
    return finish(out)


def p_skillsnav(url):
    """V8.1.2：skillsnav.net（SSR）——leaderboard-item 锚点：
    rank + h3 技能名 + skill-source owner/repo + stars-badge。"""
    html = http_text(url, timeout=20)
    out, seen = [], set()
    for m in re.finditer(r'<a href="(/skills/[^"#?]+)" class="leaderboard-item"[^>]*>(.*?)</a>', html, re.S):
        href, inner = m.group(1), m.group(2)
        nm = re.search(r"<h3>(.*?)</h3>", inner, re.S)
        sm = re.search(r'class="skill-source">([^<]+)<', inner)
        tm = re.search(r'rank rank-\d+[^>]*>(\d+)', inner)
        stm = re.search(r'stars-badge[^>]*title="([^"]*)"|stars-badge[^>]*>([^<]{1,24})<', inner)
        name = _html.unescape(nm.group(1)).strip() if nm else ""
        if not name:
            continue
        key = (sm.group(1).strip() if sm else "") + "|" + name
        if key in seen:
            continue
        seen.add(key)
        bits = []
        if tm: bits.append("第 %s 名" % tm.group(1))
        if sm: bits.append(sm.group(1).strip())
        if stm: bits.append((stm.group(1) or stm.group(2) or "").strip())
        out.append(mk_item(name, "https://skillsnav.net" + href, None, "", " · ".join(bits), ""))
        if len(out) >= 30:
            break
    if not out:
        raise RuntimeError("SkillsNav 页面没有解析到条目")
    return finish(out)


def p_skillhubnews(url):
    """V8.1.2：skillhub.news 的数据来自 skillhub.gold/data/registry.json 公开目录
    （1313 条，字段 n=名称 d=简介 a=作者 u=链接 hi=热度 hw=标签）。
    按热度排序取前 30。"""
    data = http_json("https://skillhub.gold/data/registry.json", timeout=25)
    items = data.get("items") or []
    if not items:
        raise RuntimeError("SkillHub.news 目录为空")
    items = sorted(items, key=lambda x: -(int(x.get("hi") or 0)))
    out = []
    for x in items[:30]:
        name = str(x.get("n") or "").strip()
        if not name:
            continue
        link = str(x.get("u") or "").strip() or "https://www.skillhub.news/"
        bits = []
        if x.get("a"): bits.append(str(x["a"]))
        if x.get("hw"): bits.append(str(x["hw"]))
        if x.get("hi"): bits.append("热度 %s" % x["hi"])
        d = str(x.get("d") or "").strip()
        it = mk_item(name, link, None, "", " · ".join(bits), "")
        _attach_desc(it, d)   # V8.2.3
        out.append(it)
    if not out:
        raise RuntimeError("SkillHub.news 解析出 0 条")
    return finish(out)


def p_clawhub(url):
    """V8.1.2：ClawHub 官方 API——/api/v1/skills（可带 sort=downloads&limit=N）与
    /api/v1/trending。标题=displayName；小字=下载/安装/Star + 简介。"""
    data = http_json(url, timeout=20)
    items = data.get("items") or data.get("results") or []
    if not items:
        raise RuntimeError("ClawHub API 返回 0 条")
    out = []
    for x in items[:30]:
        name = str(x.get("displayName") or "").strip()
        if not name:
            continue
        link = "https://clawhub.ai" + str(x.get("canonicalUrl") or x.get("slug") or "")
        st = x.get("stats") or {}
        mt = x.get("metrics") or {}
        bits = []
        if st.get("downloads") is not None:
            bits.append("↓%s" % st["downloads"])
        if st.get("installs"):
            bits.append("装%s" % st["installs"])
        if st.get("stars"):
            bits.append("★%s" % st["stars"])
        if mt.get("trending24hDownloads"):
            bits.append("24h+%s" % mt["trending24hDownloads"])
        if mt.get("lifetimeInstalls"):
            bits.append("累计%s" % mt["lifetimeInstalls"])
        desc = str(x.get("summary") or x.get("description") or "").strip()
        it = mk_item(name, link, None, "", " · ".join(bits), "")
        _attach_desc(it, desc)   # V8.2.3
        out.append(it)
    if not out:
        raise RuntimeError("ClawHub API 解析出 0 条")
    return finish(out)


def p_topclaw(url):
    """V8.1.2：topclawhubskills.com（SSR 周度盘点）——winner-card 块：
    标题链接到 clawhub.ai/<owner>/skills/<slug>，带作者、简介、下载增长等。"""
    html = http_text(url, timeout=20)
    out, seen = [], set()
    for m in re.finditer(r'<a href="(https://clawhub\.ai/[\w.-]+/skills/[\w.-]+)"[^>]*>([^<]{2,80})</a>', html):
        link, name = m.group(1), m.group(2).strip()
        if link in seen or not name:
            continue
        seen.add(link)
        out.append(mk_item(name, link, None, "", "", ""))
        if len(out) >= 30:
            break
    if not out:
        raise RuntimeError("Top ClawHub 页面没有解析到条目")
    return finish(out)


def p_clawtrends(url):
    """V8.1.2：clawhubtrends.com/rising.html（静态表）——行含 rank / skill 链接 /
    Owner / Delta / % Change / Downloads / DL/day。"""
    html = http_text(url, timeout=20)
    out, seen = [], set()
    for m in re.finditer(r'<tr[^>]*>\s*<td class="row-rank">(\d+)</td>\s*<td>\s*'
                         r'<a href="(skills/[^"]+)">([^<]{4,140})</a>(.*?)(?:</tr>)', html, re.S):
        rk, href, name, rest = m.group(1), m.group(2), m.group(3).strip(), m.group(4)
        tds = re.findall(r"<td[^>]*>(.*?)</td>", rest, re.S)
        plain = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).strip() for t in tds]
        # 行内tds顺序：Owner, Delta, %Change, Downloads, DL/day, Velocity, Age（Approx）
        nums = [p for p in plain if p][:6]
        key = href.split("/")[-1]
        if key in seen:
            continue
        seen.add(key)
        bits = [("第 %s 名" % rk)]
        bits += nums[:4]
        out.append(mk_item(name[:100], "https://clawhubtrends.com/" + href, None, "",
                           " · ".join(bits), ""))
        if len(out) >= 30:
            break
    if not out:
        raise RuntimeError("ClawHub Trends 页面没有解析到条目")
    return finish(out)


def p_juejin(url):
    """掘金热榜"""
    data = http_json(url, referer="https://juejin.cn/", timeout=14)
    out = []
    for it in (data.get("data") or []):
        c = it.get("content") or {}
        cid = c.get("content_id") or it.get("content_id")
        if not c.get("title"):
            continue
        cnt = it.get("content_counter") or {}
        heat = to_heat(cnt.get("hot_rank")) or to_heat(cnt.get("view"))
        out.append(mk_item(c.get("title"), "https://juejin.cn/post/%s" % cid, heat, "", ""))
    return finish(out)


def p_douban_movie(url):
    """豆瓣热门电影（JSON）"""
    data = http_json(url, referer="https://movie.douban.com/", timeout=14)
    out = []
    for it in (data.get("subjects") or []):
        t = (it.get("title") or "").strip()
        if not t:
            continue
        rate = it.get("rate") or ""
        out.append(mk_item("%s%s" % (t, ("  豆瓣 %s 分" % rate) if rate and rate != "0" else ""),
                           it.get("url"), None, it.get("cover") or "", ""))
    return finish(out)


def p_yicai(url):
    """第一财经最新资讯（JSON 数组）"""
    data = http_json(url, referer="https://www.yicai.com/", timeout=14)
    arr = data if isinstance(data, list) else (data.get("data") or [])
    out = []
    for it in arr:
        t = (it.get("NewsTitle") or it.get("Title") or "").strip()
        nid = it.get("NewsID") or it.get("ID")
        if not t or not nid:
            continue
        out.append(mk_item(t, "https://www.yicai.com/news/%s.html" % nid,
                           to_heat(it.get("CommentCount")), it.get("NewsImage") or "", ""))
    return finish(out)


def p_zhihudaily(url):
    data = http_json(url, referer="https://daily.zhihu.com/", timeout=14)
    out = []
    for it in (data.get("stories") or []):
        imgs = it.get("images") or []
        out.append(mk_item(it.get("title"), it.get("url") or
                           ("https://daily.zhihu.com/story/%s" % it.get("id")),
                           None, imgs[0] if imgs else "", it.get("hint") or ""))
    return finish(out, sort_by_heat=False)


def p_toutiao(url):
    data = http_json(url, referer="https://www.toutiao.com/", timeout=14)
    out = []
    for it in (data.get("data") or []):
        out.append(mk_item(it.get("Title") or it.get("QueryWord"), it.get("Url"),
                           to_heat(it.get("HotValue")), it.get("Image") or ""))
    return finish(out)


def p_d423(url):
    html = http_text(url, referer="https://www.423down.com/", timeout=16)
    root = parse_html(html)
    holders = []
    for ul in root.find_all("ul", cls="excerpt"):
        holders += [c for c in ul.children if not isinstance(c, str) and c.tag == "li"]
    if not holders:
        holders = [li for li in root.find_all("li") if "post-" in li.cls]
    out = []
    for li in holders:
        h2 = li.first("h2")
        a = h2.first("a") if h2 else None
        if not a:
            continue
        img = ""
        pic = li.first("a", cls="pic")
        if pic:
            im = pic.first("img")
            if im:
                img = im.get("src") or im.get("data-src") or ""
        tm = li.first("span", cls="time")
        note = li.first("div", cls="note")
        out.append(mk_item(a.get("title") or a.text(120), a.get("href"), None, img,
                           " · ".join(x for x in [(tm.text(20) if tm else ""),
                                                  (note.text(40) if note else "")] if x),
                           "https://www.423down.com/"))
    return finish(out, sort_by_heat=False)


def p_ypojie(url):
    html = http_text(url, referer="https://www.ypojie.com/", timeout=16)
    root = parse_html(html)
    out = []
    for art in root.find_all("article"):
        if "excerpt" not in art.cls:
            continue
        h2 = art.first("h2")
        a = h2.first("a") if h2 else None
        if not a or not re.search(r"/\d+\.html", a.get("href") or ""):
            continue
        img = ""
        for im in art.find_all("img"):
            cand = im.get("data-src") or im.get("src") or ""
            if cand and "thumbnail.png" not in cand:
                img = cand
                break
        note = art.first("p", cls="note")
        tm = art.first("time") or art.first("span", cls="time")
        out.append(mk_item(a.get("title") or a.text(120), a.get("href"), None, img,
                           " · ".join(x for x in [(tm.text(20) if tm else ""),
                                                  (note.text(40) if note else "")] if x),
                           "https://www.ypojie.com/"))
    return finish(out, sort_by_heat=False)


def p_cr173(url):
    html = http_text(url, referer="https://www.cr173.com/", timeout=16)
    root = parse_html(html)
    out = []
    for a in root.find_all("a"):
        if not a.has_cls("a_tit"):
            continue
        href = a.get("href") or ""
        if "/soft/" not in href:
            continue
        li = a.parent
        img, extra = "", ""
        if li:
            for im in li.find_all("img"):
                src = im.get("src") or ""
                if "qr.612.com" in src:
                    continue
                img = src
                break
            sp = li.first("span")
            if sp:
                extra = sp.text(30)
        out.append(mk_item(a.text(120), href, None, img, extra, "https://www.cr173.com/"))
    return finish(out, sort_by_heat=False)


def p_baicaio(url):
    html = http_text(url, referer="https://www.baicaio.com/", timeout=16)
    root = parse_html(html)
    out = []
    for li in root.find_all("li"):
        if "transverse" not in li.cls:
            continue
        a = None
        for cand in li.find_all("a"):
            if "/item/" in (cand.get("href") or ""):
                a = cand
                break
        if not a:
            continue
        img = ""
        for im in li.find_all("img"):
            src = im.get("src") or im.get("data-src") or ""
            if src and "lazy" not in src:
                img = src
                break
        extra = ""
        for sp in li.find_all("span"):
            t = sp.text(24)
            if "值" in t or "评论" in t or "元" in t:
                extra = t
                break
        out.append(mk_item(a.get("title") or a.text(120), a.get("href"), None, img, extra,
                           "https://www.baicaio.com/"))
    return finish(out, sort_by_heat=False)


# ---------------------------------------------------------------- 通用解析

def _json_lists(obj, path="", depth=0, acc=None):
    acc = [] if acc is None else acc
    if depth > 6:
        return acc
    if isinstance(obj, list):
        if obj and all(isinstance(x, dict) for x in obj):
            acc.append((path, obj))
        for i, v in enumerate(obj[:3]):
            _json_lists(v, path + "[%d]" % i, depth + 1, acc)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _json_lists(v, path + "/" + k if path else k, depth + 1, acc)
    return acc


def _json_extract(data, base):
    """从任意 JSON（含裸数组/嵌套）里挑最像榜单的数组并转成条目。"""
    best, best_score = None, -1
    for path, arr in _json_lists(data):
        sample, score = arr[0], 0
        if pick(sample, TITLE_KEYS):
            score += 3
        if pick(sample, URL_KEYS):
            score += 2
        if pick(sample, HEAT_KEYS):
            score += 2
        score += min(len(arr), 30) / 10.0
        if score > best_score:
            best, best_score = arr, score
    if not best:
        raise RuntimeError("JSON 中没找到榜单数组")
    out = []
    for it in best:
        title = pick(it, TITLE_KEYS)
        if not title:
            continue
        out.append(mk_item(str(title), pick(it, URL_KEYS) or "", to_heat(pick(it, HEAT_KEYS)),
                           pick(it, IMG_KEYS) or "", "", base))
    return finish(out)


def generic_json(url, base):
    data = http_json(url)
    return _json_extract(data, base)


def p_jsonp(url):
    """JSONP 接口：callback(...) 包裹的 JSON，如央视新闻 news(...)。"""
    txt = http_text(url)
    i, j = txt.find("("), txt.rindex(")")
    if i < 0 or j <= i:
        raise RuntimeError("不是 JSONP 格式")
    data = json.loads(txt[i + 1:j])
    return _json_extract(data, "%s://%s" % (urllib.parse.urlparse(url).scheme,
                                            urllib.parse.urlparse(url).netloc))


def p_autohome(url):
    """汽车之家销量榜：data-rank-num 区块内 img alt=车系名、span 为月销量。"""
    html = http_text(url)
    base = "https://www.autohome.com.cn"
    out = []
    for m in re.finditer(r'data-rank-num="(\d+)"(.*?)(?=data-rank-num="|\Z)', html, re.S):
        rank, blk = m.group(1), m.group(2)
        nm = re.search(r'alt="([^"]{2,30})"', blk)
        if not nm:
            continue
        sal = re.search(r'tw-font-medium">(\d{2,})</span>', blk)
        out.append(mk_item(nm.group(1), "", to_heat(sal.group(1)) if sal else None, "", "", base))
        out[-1]["rank"] = int(rank) if str(rank).isdigit() else len(out)
    if len(out) < 3:
        raise RuntimeError("页面里没找到榜单结构")
    return finish(out)


# 奥斯卡最佳影片历届得主（第1届 1927/28 至第98届 2025），内置静态数据，三端离线可用。
# 格式：届数|颁奖年份|中文译名|英文原名
_OSCAR_WINNERS = """1|1927/28|翼|Wings
2|1928/29|百老汇的旋律|The Broadway Melody
3|1929/30|西线无战事|All Quiet on the Western Front
4|1930/31|壮志千秋|Cimarron
5|1931/32|大饭店|Grand Hotel
6|1932/33|乱世春秋|Cavalcade
7|1934|一夜风流|It Happened One Night
8|1935|叛舰喋血记|Mutiny on the Bounty
9|1936|歌舞大王齐格飞|The Great Ziegfeld
10|1937|左拉传|The Life of Emile Zola
11|1938|浮生若梦|You Can't Take It with You
12|1939|乱世佳人|Gone with the Wind
13|1940|蝴蝶梦|Rebecca
14|1941|青山翠谷|How Green Was My Valley
15|1942|忠勇之家|Mrs. Miniver
16|1943|卡萨布兰卡|Casablanca
17|1944|与我同行|Going My Way
18|1945|失去的周末|The Lost Weekend
19|1946|黄金时代|The Best Years of Our Lives
20|1947|君子协定|Gentleman's Agreement
21|1948|王子复仇记|Hamlet
22|1949|当代奸雄|All the King's Men
23|1950|彗星美人|All About Eve
24|1951|花都舞影|An American in Paris
25|1952|戏王之王|The Greatest Show on Earth
26|1953|乱世忠魂|From Here to Eternity
27|1954|码头风云|On the Waterfront
28|1955|马蒂|Marty
29|1956|八十天环游地球|Around the World in 80 Days
30|1957|桂河大桥|The Bridge on the River Kwai
31|1958|金粉世界|Gigi
32|1959|宾虚|Ben-Hur
33|1960|桃色公寓|The Apartment
34|1961|西区故事|West Side Story
35|1962|阿拉伯的劳伦斯|Lawrence of Arabia
36|1963|汤姆·琼斯|Tom Jones
37|1964|窈窕淑女|My Fair Lady
38|1965|音乐之声|The Sound of Music
39|1966|四季之人|A Man for All Seasons
40|1967|炎热的夜晚|In the Heat of the Night
41|1968|雾都孤儿|Oliver!
42|1969|午夜牛郎|Midnight Cowboy
43|1970|巴顿将军|Patton
44|1971|法国贩毒网|The French Connection
45|1972|教父|The Godfather
46|1973|骗中骗|The Sting
47|1974|教父2|The Godfather Part II
48|1975|飞越疯人院|One Flew Over the Cuckoo's Nest
49|1976|洛奇|Rocky
50|1977|安妮·霍尔|Annie Hall
51|1978|猎鹿人|The Deer Hunter
52|1979|克莱默夫妇|Kramer vs. Kramer
53|1980|普通人|Ordinary People
54|1981|烈火战车|Chariots of Fire
55|1982|甘地传|Gandhi
56|1983|母女情深|Terms of Endearment
57|1984|莫扎特传|Amadeus
58|1985|走出非洲|Out of Africa
59|1986|野战排|Platoon
60|1987|末代皇帝|The Last Emperor
61|1988|雨人|Rain Man
62|1989|为黛西小姐开车|Driving Miss Daisy
63|1990|与狼共舞|Dances with Wolves
64|1991|沉默的羔羊|The Silence of the Lambs
65|1992|杀无赦|Unforgiven
66|1993|辛德勒的名单|Schindler's List
67|1994|阿甘正传|Forrest Gump
68|1995|勇敢的心|Braveheart
69|1996|英国病人|The English Patient
70|1997|泰坦尼克号|Titanic
71|1998|莎翁情史|Shakespeare in Love
72|1999|美国丽人|American Beauty
73|2000|角斗士|Gladiator
74|2001|美丽心灵|A Beautiful Mind
75|2002|芝加哥|Chicago
76|2003|指环王3：王者归来|The Lord of the Rings: The Return of the King
77|2004|百万美元宝贝|Million Dollar Baby
78|2005|撞车|Crash
79|2006|无间行者|The Departed
80|2007|老无所依|No Country for Old Men
81|2008|贫民窟的百万富翁|Slumdog Millionaire
82|2009|拆弹部队|The Hurt Locker
83|2010|国王的演讲|The King's Speech
84|2011|艺术家|The Artist
85|2012|逃离德黑兰|Argo
86|2013|为奴十二年|12 Years a Slave
87|2014|鸟人|Birdman
88|2015|聚焦|Spotlight
89|2016|月光男孩|Moonlight
90|2017|水形物语|The Shape of Water
91|2018|绿皮书|Green Book
92|2019|寄生虫|Parasite
93|2020|无依之地|Nomadland
94|2021|健听女孩|CODA
95|2022|瞬息全宇宙|Everything Everywhere All at Once
96|2023|奥本海默|Oppenheimer
97|2024|阿诺拉|Anora
98|2025|一战再战|One Battle After Another"""


def p_oscar(url=None):
    """奥斯卡·历届最佳影片（内置静态数据）。"""
    base = "https://movie.douban.com"
    out = []
    for line in _OSCAR_WINNERS.splitlines():
        parts = (line.split("|") + ["", "", ""])[:4]
        n, yr, cn, en = parts
        q = urllib.parse.quote(cn or en)
        out.append(mk_item("第%s届(%s)《%s》" % (n, yr, cn),
                           "https://www.douban.com/search?q=" + q, None, "", en, base))
        out[-1]["rank"] = int(n) if n.isdigit() else len(out)
    return finish(out)


NAV_WORDS = set("""首页 主页 更多 查看更多 登录 注册 退出 上一页 下一页 下载 详情 评论
关于我们 联系我们 网站地图 返回顶部 广告 投稿 客户端 排行榜 全部 搜索 立即下载 查看详情
新闻 体育 娱乐 财经 科技 汽车 房产 旅游 教育 时尚 健康 军事 图片 视频 论坛 博客 专题""".split())
# V8.1：英文导航词补充（打辅助用，主力是结构排除+统计评分）
NAV_WORDS.update("""about home more login sign register search contact privacy terms faq help
archive subscribe advertise careers jobs feedback sitemap english chinese mobile app
read comments share tweet facebook next prev back submit editors picks newest popular
trending latest archive articles videos podcasts newsletters magazine webinars members""".split())
NAV_WORDS.update("""服务协议 隐私政策 法律声明 免责声明 使用条款 用户协议 注册协议
关于我们 联系方式 加入我们 网站声明 版权声明 网站导航""".split())


def _nav_word(t):
    """导航词判断：去掉书名号/引号后再比对（《用户注册服务协议》→ 用户注册服务协议）"""
    t = re.sub(r"[《》「」『』\"'“”]", "", t).strip()
    if t in NAV_WORDS:
        return True
    # V8.1：中文站点信息页短链接（关于/用户/隐私…开头的协议声明类，≤14 字）
    if len(t) <= 14 and re.match(r"^(关于|用户|隐私|法律|免责|使用|网站|版权|服务|注册|登录|投稿|广告)", t) \
            and re.search(r"(协议|声明|条款|须知|公约|规则|指南)$", t):
        return True
    # V8.1：ICP 备案号/版权页脚（京ICP证040089号-1、ICP备xxxxx号 等）
    return bool(re.search(r"(ICP ?[证备]|备案号|版权所有|©|Copyright)", t, re.I))


def _heat_from(text, title=""):
    """从区块文本中提取热度。
    title 传入条目标题：先把标题从文本中剔除，再校验匹配片段不是标题的一部分——
    否则标题里的「150亿人民币」「2026.1万」等数字会被误判成阅读量。"""
    t = clean_text(title) if title else ""
    if t and t in text:
        text = text.replace(t, " ")
    patterns = (r"(\d+(?:\.\d+)?)\s*(万|亿)\s*(?:热度|浏览|点击|次|阅读|评论)?",
                r"(\d[\d,]{3,})\s*(?:条评论|浏览|阅读|次|\s*热度)?")
    for pat in patterns:
        for m in re.finditer(pat, text):
            frag = m.group(0).strip()
            if t and (frag in t or m.group(1) in t):
                continue  # 片段出自标题（如「150亿人民币」），跳过
            return to_heat(m.group(1))
    return None


def parse_by_sel(root, url, sel):
    base = "%s://%s" % (urllib.parse.urlparse(url).scheme, urllib.parse.urlparse(url).netloc)
    out = []
    block = sel.get("block")
    link_sel = sel.get("link") or "a"
    heat_sel = sel.get("heat")
    desc_sel = sel.get("desc")
    if block:
        for b in select_all(root, block)[:120]:
            a = select_one(b, link_sel)
            if a is None:
                for cand in b.find_all("a"):
                    if len(cand.text(60)) >= 6:
                        a = cand
                        break
            if a is None:
                continue
            title = a.get("title") or a.text(120)
            if len(clean_text(title)) < 5:
                continue
            heat = None
            if heat_sel:
                h = select_one(b, heat_sel)
                if h:
                    heat = _heat_from(h.text(40), title)
            if heat is None:
                heat = _heat_from(b.text(200), title)
            desc = select_one(b, desc_sel).text(60) if desc_sel and select_one(b, desc_sel) else ""
            out.append(mk_item(title, a.get("href"), heat, node_img(b), desc, base))
    else:
        for a in select_all(root, link_sel)[:150]:
            title = a.get("title") or a.text(120)
            if len(clean_text(title)) < 5:
                continue
            holder, img, heat, desc = a.parent, "", None, ""
            for _ in range(3):
                if holder is None:
                    break
                if not img:
                    img = node_img(holder)
                if not desc:
                    t = holder.text(120)
                    if len(t) > len(clean_text(title)) + 8:
                        desc = t.replace(clean_text(title), "", 1).strip()[:60]
                if heat is None:
                    heat = _heat_from(holder.text(160), title)
                if img and heat:
                    break
                holder = holder.parent
            out.append(mk_item(title, a.get("href"), heat, img, desc, base))
    return finish(out)


# ---------------- V8.1 识别机制：让通用解析提取「新闻题目」而不是导航/分类目录 ----------------
# 四层防线：①DOM 结构排除 ②导航词/URL 形态过滤 ③组级统计评分（替代最大组取胜）④菜单自检宁报错

_NAV_ZONE_RE = re.compile(
    r"(^|[^a-z0-9])(nav|navbar|topbar|menu|submenu|dropdown|sidebar|aside|breadcrumb|crumbs|"
    r"footer|pager|pagination|site-header|page-header|main-header|masthead|toolbar|"
    r"social|share|widget|banner|advert|advertise|copyright|sitemap|skip-link|site-info)([^a-z0-9]|$)")
_NAV_TAGS = ("nav", "footer", "aside")


def _eff_len(t):
    """有效长度：中日韩字符按 2 计，便于中英文站统一判「标题够不够长」"""
    return sum(2 if ord(c) > 0x2E80 else 1 for c in t)


def _in_nav_zone(a, up=5):
    """①结构排除：锚点若在 nav/footer/aside 标签或导航样式容器内（向上最多 5 层），判为导航区"""
    n, d = a.parent, 0
    while n is not None and d < up:
        if n.tag in _NAV_TAGS:
            return True
        ident = (n.cls + " " + (n.get("id") or "").lower())
        if ident.strip() and _NAV_ZONE_RE.search(ident):
            return True
        n, d = n.parent, d + 1
    return False


def _grp_stats(texts):
    eff = [_eff_len(t) for t in texts]
    n = len(eff)
    med = sorted(eff)[n // 2]
    mean = sum(eff) / n
    sd = (sum((x - mean) ** 2 for x in eff) / n) ** 0.5
    return med, sd


def _common_words(texts):
    """组内所有标题共享的词（菜单高度模板化：如都带 Newest / 都是栏目名）"""
    sets = [set(w.lower() for w in re.findall(r"[a-zA-Z\u4e00-\u9fff]{2,}", t)) for t in texts]
    if not sets:
        return set()
    com = set(sets[0])
    for s in sets[1:]:
        com &= s
    return com


def _headline_score(anchors, texts, kind):
    """③组级评分：越像「新闻标题列表」分越高；越像菜单/栏目目录分越低"""
    n = len(texts)
    if n < 3:
        return -999.0
    med, sd = _grp_stats(texts)
    score = min(med, 60.0) / 10.0          # 标题偏长加分（0~6）
    score += min(sd, 30.0) / 10.0          # 长短差异：菜单高度均匀，标题参差（0~3）
    rich = sum(1 for t in texts if re.search(r"[\d【】「」《》！？?\"“”「：:，,|]|…|——", t)) / n
    score += rich * 2.0                    # 标题常含数字/标点（0~2）
    com = _common_words(texts)
    if n >= 4 and com:
        score -= min(len(com), 8) * 0.8    # 全组共享同一批词 → 模板化菜单，重罚
    hrefs = [a.get("href") or "" for a in anchors]
    uniq = len(set(hrefs)) / n
    score += uniq * 2.0                    # 重复链接惩罚
    if kind == "cls" and n >= 5:
        score += 1.0                       # 同 class 签名的重复标记 = 列表条目，加分
    if med < 12 and sd < 4:
        score -= 4.0                       # 又短又整齐：典型导航/栏目
    return score


_MENU_MIN_SCORE = 3.0


def _looks_like_menu(texts):
    med, sd = _grp_stats(texts)
    return med < 14 and sd < 4 and len(texts) >= 5


def _html_candidate_groups(root):
    """收集页面候选列表组。kind='cls' 按锚点 class 签名分组（解决每卡片唯一父元素被拆散），
    kind='parent' 按父元素分组（兼容旧逻辑）。返回 [(score, kind, key, anchors, texts)]"""
    cls_g, par_g = {}, {}
    for a in root.find_all("a"):
        href = a.get("href") or ""
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
        if href.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".webp", ".zip",
                                  ".exe", ".apk", ".mp4", ".pdf", ".rar")):
            continue
        t = clean_text(a.text(120))
        if len(t) < 5 or _nav_word(t):
            continue
        if _in_nav_zone(a):          # ①结构排除
            continue
        p = a.parent
        if p is None:
            continue
        ckey = (a.cls or "")[:70] or "nocls"
        pkey = p.tag + "|" + " ".join(sorted(p.cls.split()))[:40]
        cls_g.setdefault(ckey, []).append(a)
        par_g.setdefault(pkey, []).append(a)
    groups = []
    for kind, g in (("cls", cls_g), ("par", par_g)):
        for key, anchors in g.items():
            # 去重（同页图片+标题双链接指向同一 URL 的情况）
            seen, ua, ut = set(), [], []
            for a in anchors:
                sig = (clean_text(a.text(120)), a.get("href") or "")
                if sig in seen:
                    continue
                seen.add(sig)
                ua.append(a)
                ut.append(re.sub(r"^\d+[\.、\s]*", "", clean_text(a.text(120))).strip())
            if len(ua) < 3:
                continue
            groups.append((_headline_score(ua, ut, kind), kind, key, ua, ut))
    groups.sort(key=lambda x: -x[0])
    groups = [(sc, kind, key, a[:150], t[:150]) for sc, kind, key, a, t in groups]
    return groups


def _extract_from_group(anchors, texts, base, url):
    out = []
    for a, t in zip(anchors, texts):
        if not t:
            continue
        p = a.parent
        block = p.text(400) if p is not None else ""
        out.append(mk_item(t, a.get("href"), _heat_from(block, t), node_img(p), "", base or url))
    return finish(out)


def generic_html(url, base):
    html, ferr = fetch_page_robust(url)
    if not html:
        raise RuntimeError("页面抓取失败：" + (ferr or "网络异常"))
    root = parse_html(html)
    groups = _html_candidate_groups(root)
    if not groups:
        raise RuntimeError("页面里没找到列表结构")
    best = groups[0]
    # ④自检：最高分组太像菜单时，尝试次优分组；全都不像 → 宁可报错不显示假数据
    chosen = None
    for sc, kind, key, ua, ut in groups[:5]:
        if sc >= _MENU_MIN_SCORE and not _looks_like_menu(ut):
            chosen = (kind, key, ua, ut)
            break
    if chosen is None:
        raise RuntimeError("未能识别新闻列表：页面内容疑似导航栏/分类目录"
                           "（条目过短且雷同），请用「校准」选择正确列表或改用子页面地址")
    kind, key, ua, ut = chosen
    return _extract_from_group(ua, ut, base, url)


def _sel_from_group(kind, anchor, parent):
    """把候选组换算成 parse_by_sel 可用的选择器（锁定用，保证预览即所得）"""
    if kind == "cls":
        cl = " ".join((anchor.cls or "").split())
        if not cl:
            return None
        sel_str = "a" + "".join("." + c for c in cl.split())
        return {"link": sel_str}
    cl = " ".join((parent.cls or "").split())
    if not cl:
        return None
    sel_str = parent.tag + "".join("." + c for c in cl.split())
    return {"block": sel_str, "link": "a"}


def html_candidates(url, limit=6):
    """V8.1 校准向导后端：返回页面上最像新闻列表的候选组（含选择器提案+10 条预览）"""
    if "{q}" in url:
        # 检索地址校准：用样例关键词实际请求搜索结果页
        url = url.replace("{q}", urllib.parse.quote("新闻"))
    html, ferr = fetch_page_robust(url)
    if not html:
        raise RuntimeError("页面抓取失败：" + (ferr or "网络异常"))
    root = parse_html(html)
    groups = _html_candidate_groups(root)
    base = "%s://%s" % (urllib.parse.urlparse(url).scheme, urllib.parse.urlparse(url).netloc)
    out, used = [], set()
    for sc, kind, key, ua, ut in groups:
        if len(out) >= limit:
            break
        sel = _sel_from_group(kind, ua[0], ua[0].parent)
        if sel is None:
            continue
        sig = json.dumps(sel, sort_keys=True)
        if sig in used:
            continue
        try:
            preview = parse_by_sel(root, url, sel)[:10]
        except Exception:
            continue
        if len(preview) < 3:
            continue
        used.add(sig)
        out.append({"kind": kind, "count": len(ua), "score": round(sc, 1),
                    "menu": bool(_looks_like_menu(ut)), "sel": sel,
                    "sample": [t[:60] for t in ut[:5]],
                    "preview": [{"title": clean_text(i.get("title", ""))[:60],
                                 "url": i.get("url", "")} for i in preview]})
    return out


def p_360news(url):
    """360 新闻搜索结果页（news.so.com/ns?q=关键词）——地区新闻用"""
    html = http_text(url, timeout=18)
    if len(html) < 3000:
        raise RuntimeError("360 新闻页内容过短")
    out = []
    for m in re.finditer(
            r'<li[^>]*class="[^"]*res-list[^"]*"[^>]*data-url="([^"]+)"([\s\S]*?)</li>', html):
        link = m.group(1).replace("&amp;", "&")
        blk = m.group(2)
        tm = re.search(r'title="([^"]+)"', blk)
        if not tm:
            continue
        title = tm.group(1)
        # title 属性反转义
        title = (title.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
                      .replace("&#39;", "'").replace("&nbsp;", " ").replace("&amp;", "&"))
        sm = re.search(r'<cite class="sitename">([^<]+)</cite>', blk)
        site = sm.group(1).strip() if sm else ""
        if len(clean_text(title)) < 5 or not link.startswith("http"):
            continue
        out.append(mk_item(title, link, None, "", site))
    out = [it for it in out if it]
    if not out:
        raise RuntimeError("360 新闻页未解析到条目")
    return finish(out)


def p_sse(url):
    """上交所：首页新闻发布会/新闻内容页"""
    html = http_text(url, timeout=18)
    out, seen = [], set()
    for m in re.finditer(r'<a[^>]+href="([^"]*mediacenter[^"]*/c/[^"]+)"[^>]*title="([^"]{8,90})"', html):
        link, title = m.group(1), m.group(2)
        if link in seen:
            continue
        seen.add(link)
        out.append(mk_item(_rss_unescape(title), urllib.parse.urljoin("http://www.sse.com.cn/", link),
                           None, "", "上交所"))
    if not out:
        for m in re.finditer(r'<a[^>]+href="([^"]*mediacenter[^"]*/c/[^"]+)"[^>]*>\s*([^<]{8,90})\s*</a>', html):
            link, title = m.group(1), clean_text(m.group(2))
            if link in seen or not title:
                continue
            seen.add(link)
            out.append(mk_item(title, urllib.parse.urljoin("http://www.sse.com.cn/", link), None, "", "上交所"))
    if not out:
        raise RuntimeError("上交所首页未解析到新闻")
    return finish(out)


def p_weread(url):
    """微信读书·读书榜：https://weread.qq.com/#rank 服务端渲染页面，
    从「大家都在读 / 近期热读」卡片里提取 书名/作者/链接（无需登录）。"""
    html = http_text(url or "https://weread.qq.com/#rank", timeout=18)
    if len(html) < 3000:
        raise RuntimeError("微信读书页面加载不完整（%d 字节）" % len(html))
    out = []
    seen = set()
    # ① 榜单行：<a class="wr_index_page_mini_bookInfo" href="…"> → 序号 / 书名 / 作者 / 推荐值
    pat_rank = re.compile(
        r'href="(https://weread\.qq\.com/web/reader/[0-9a-f]+)"[\s\S]{0,1500}?'
        r'wr_index_page_mini_bookInfo_content_idx">(\d{1,2})</div>'
        r'[\s\S]{0,600}?wr_index_page_mini_bookInfo_content_title_name">([^<]{2,60})</span>')
    for m in pat_rank.finditer(html):
        link, idx, title = m.group(1), m.group(2), clean_text(m.group(3))
        if not title or title in seen:
            continue
        seen.add(title)
        win = html[m.start():m.start() + 2600]
        am = re.search(r'wr_index_page_mini_bookInfo_content_author"[^>]*>([\s\S]{0,80}?)</div>', win)
        author = clean_text(re.sub(r"<!--[\s\S]*?-->", "", am.group(1))) if am else ""
        rm = re.search(r"推荐值\s*([\d.]+)%", win)
        it = mk_item(title, link, int(float(rm.group(1)) * 100) if rm else None, "",
                     (author + (" · 推荐值 " + rm.group(1) + "%" if rm else "")).strip(" ·"),
                     "https://weread.qq.com")
        if idx.isdigit():
            it["rank"] = int(idx)
        out.append(it)
    # ② 推荐卡片：<a class="wr_suggestion_card_wrapper" href="…"> → 书名 / 作者
    pat = re.compile(
        r'href="(https://weread\.qq\.com/web/reader/[0-9a-f]+)"[\s\S]{0,900}?'
        r'wr_suggestion_card_content_title"[^>]*>([^<]{2,60})</div>'
        r'[\s\S]{0,400}?wr_suggestion_card_content_author"[^>]*>([^<]{0,40})<')
    for m in pat.finditer(html):
        link, title, author = m.group(1).strip(), clean_text(m.group(2)), clean_text(m.group(3))
        if not title or title in seen:
            continue
        seen.add(title)
        out.append(mk_item(title, link, None, "", author, "https://weread.qq.com"))
    if not out:
        # 兜底：抓不到卡片时退回通用解析
        return parse_by_sel(parse_html(html), url or "https://weread.qq.com/#rank", {})
    return finish(out)


def p_modelscope(url):
    """ModelScope 魔搭社区：热门模型榜（PUT 接口）"""
    body = json.dumps({"PageSize": 30, "PageNumber": 1, "SortBy": "Default"}).encode("utf-8")
    req = urllib.request.Request(
        url or "https://modelscope.cn/api/v1/dolphin/models", data=body,
        headers={"Content-Type": "application/json",
                 "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                               "AppleWebKit/537.36 Chrome/126 Safari/537.36"},
        method="PUT")
    with urllib.request.urlopen(req, timeout=18) as r:
        raw = r.read()
        enc = (r.headers.get("Content-Encoding") or "").lower()
    if "gzip" in enc:
        raw = gzip.decompress(raw)
    data = json.loads(decode_bytes(raw))
    models = ((data.get("Data") or {}).get("Model") or {}).get("Models") or []
    out = []
    for m in models:
        path = (m.get("Path") or "").strip()
        if not path:
            continue
        name = clean_text(m.get("ChineseName") or m.get("Name") or path)[:80]
        dl, lk = m.get("Downloads"), m.get("Likes")
        heat = to_heat(dl) or to_heat(lk)
        extra = "下载 %s · 收藏 %s" % (format(dl or 0, ","), format(lk or 0, ","))
        out.append(mk_item(name, "https://modelscope.cn/models/" + path, heat, "", extra))
    if not out:
        raise RuntimeError("ModelScope 未解析到模型")
    return finish(out)


# ---------------------------------------------------------------- HuggingFace（V8.0.22）
# 官方无 Key JSON API：/api/models?sort=downloads（下载量榜）与 sort=trendingScore（上升榜）。
# HF 国内直连不通，需要用户本机已配代理；抓不到就报「失败」，不影响其他开源/资源源。

def _hf_fetch(url, sort_key):
    u = str(url or "").strip()
    if "huggingface.co/api/" not in u:
        u = ("https://huggingface.co/api/models?sort=" + sort_key
             + "&direction=-1&limit=30")
    data = http_json(u, timeout=18)
    rows = data if isinstance(data, list) else (data.get("models") or [])
    out = []
    for m in rows[:40]:
        mid = (m.get("id") or "").strip()
        if not mid:
            continue
        try:
            dl, lk = int(m.get("downloads") or 0), int(m.get("likes") or 0)
        except Exception:
            dl, lk = 0, 0
        ts = m.get("trendingScore")
        task = (m.get("pipeline_tag") or "").strip()
        heat = to_heat(dl) or to_heat(lk)
        bits = []
        if sort_key == "trendingScore" and ts:
            bits.append("↑" + str(ts))
        if dl:
            bits.append("下载 " + format(dl, ","))
        if lk:
            bits.append("收藏 " + format(lk, ","))
        if task:
            bits.append(task)
        it = mk_item(mid, "https://huggingface.co/" + mid, heat, "",
                     " · ".join(bits))
        # V8.2.3：HuggingFace 模型逐条中文简介（任务类型中文映射 + 作者 + 框架），
        # 每条按模型真实元数据生成，互不重复；直接写 descZh，前端无需翻译。
        if it:
            tags = m.get("tags") or []
            lib = str(m.get("library_name") or "").strip()
            task_zh = _HF_TASK_ZH.get(task, "") if task else ""
            parts = []
            if task_zh:
                parts.append(task_zh + "模型")
            elif task:
                parts.append(str(task).replace("-", " ") + " 模型")
            if lib:
                parts.append(lib + " 框架")
            if mid and "/" in mid:
                parts.append("作者 " + mid.split("/")[0])
            elif tags:
                parts.append(", ".join(str(x) for x in tags[:2]))
            zh = " · ".join(parts) if parts else "HuggingFace 开源模型"
            it["desc"] = zh[:150]
            it["descZh"] = zh[:110]
        out.append(it)
    if not out:
        raise RuntimeError("HuggingFace 未解析到模型（可能需要代理）")
    return finish(out, sort_by_heat=(sort_key != "trendingScore"))


def p_hf_models(url):
    """HuggingFace 模型榜：按下载量排行（开源模型社区）"""
    return _hf_fetch(url, "downloads")


def p_hf_trending(url):
    """HuggingFace 上升榜：按 trendingScore 排序，保持官方榜序"""
    return _hf_fetch(url, "trendingScore")


# ---------------------------------------------------------------- V8.1.4：Artificial Analysis 智力指数榜
# artificialanalysis.ai 首页的 Intelligence Index 榜单图（用户指定要的「28 of 767 models」默认图）
# 数据直接 SSR 在页面的 Next.js flight 载荷里：第一个 initialData 数组就是智力指数图的
# 28 个默认模型（含 slug/name/intelligenceIndex/releaseDate，按分数降序）。
# 官方免费 API 强制要求 key，故走「直读 SSR 载荷 → 浏览器渲染兜底」两通道。

def _aa_index_parse(html, base):
    """从 AA 页面 HTML 里提取智力指数榜（优先第一个 initialData 数组，失败再全文锚点扫描）"""
    u = str(html or "").replace('\\"', '"')   # flight 载荷是转义 JSON，先反转义
    rows, seen = [], set()

    _cr_re = re.compile(r'"creator":\{"id":"[^"]*","slug":"[^"]*","name":"([^"]*)"[^}]*?"color":"([^"]*)"')

    def _mk(slug, name, score, w):
        bits = ["智力指数 " + ("%.1f" % score).rstrip("0").rstrip(".")]
        rd = re.search(r'"releaseDate":"(\d{4}-\d{2}-\d{2})"', w)
        if rd:
            bits.append("发布 " + rd.group(1))
        if re.search(r'"isOpenWeights":true', w):
            bits.append("开源权重")
        slug = (slug or "").strip() or "model"
        name = (name or "").strip() or slug
        link = base.rstrip("/") + "/models/" + slug
        it = mk_item(name, link, to_heat(round(score)), "", " · ".join(bits))
        if it:
            # V8.1.5：官网载荷里 creator 自带 name + color，前端据此给柱子上色（比手写映射表更准）
            cm = _cr_re.search(w)
            if not cm:
                # 通道1的模型片段会在 creator 内部的 UUID 处被切断，回全文按 slug 定位
                p = u.find('"slug":"%s"' % slug)
                if p >= 0:
                    cm = _cr_re.search(u[p:p + 12000])
            it["creator"] = cm.group(1) if cm else ""
            it["color"] = cm.group(2) if cm else ""
        return it

    # 通道 1：第一个 initialData 数组 = 智力指数图的默认 28 模型
    chunk = u.split('"initialData":')
    if len(chunk) > 1:
        seg = chunk[1][:300000]
        objs = re.split(r'(?=\{"id":"[0-9a-f-]{36}")', seg)
        for o in objs[1:]:
            g = re.match(r'\{"id":"[0-9a-f-]{36}","slug":"([^"]*)","name":"([^"]*)"', o)
            if not g:
                continue
            ii = re.search(r'"intelligenceIndex":([\d.]+|null)', o)
            if not ii or ii.group(1) == "null":
                continue
            slug = g.group(1)
            if slug in seen:
                continue
            seen.add(slug)
            it = _mk(slug, g.group(2), float(ii.group(1)), o)
            if it:
                rows.append(it)
    # 通道 2（兜底）：全文按 shortName 锚点扫模型对象
    if len(rows) < 8:
        seen.clear()
        rows = []
        ms = list(re.finditer(r'"slug":"([^"]+)","name":"([^"]+)","shortName":"[^"]*"', u))
        for k, m in enumerate(ms):
            end = ms[k + 1].start() if k + 1 < len(ms) else m.end() + 20000
            w = u[m.end():end]
            ii = re.search(r'"intelligenceIndex":([\d.]+|null)', w)
            if not ii or ii.group(1) == "null":
                continue
            slug = m.group(1)
            if slug in seen:
                continue
            seen.add(slug)
            it = _mk(slug, m.group(2), float(ii.group(1)), w)
            if it:
                rows.append(it)
    rows.sort(key=lambda x: -(x["heat"] or 0))
    return rows


def p_aa_index(url):
    """Artificial Analysis 智力指数榜：直读 SSR 数据载荷，拿不到再浏览器渲染兜底"""
    base = "https://artificialanalysis.ai/"
    target = str(url or "").strip() or base
    if "artificialanalysis" not in target:
        target = base
    items = []
    try:
        html = _get_html(target, timeout=25)
        items = _aa_index_parse(html, base)
    except Exception:
        items = []
    if len(items) < 8:
        try:
            items = _aa_index_parse(_render_dom(target, 20000, timeout=60), base) or items
        except Exception:
            pass
    if len(items) < 8:
        raise RuntimeError("AA 智力指数榜没解析到条目（站点改版或网络不通）")
    return finish(items[:30], sort_by_heat=False)


# ---------------------------------------------------------------- 学术期刊官网（V7.9.3）
# 这一批不是"热榜"站：要的是「当期目录 / 最新论文 / 通知公告」里的文章题目，
# 按网站自己的发布时间排序（不加热度、不按点击量），所以统一 finish(sort_by_heat=False)。

def _strip_tags(s):
    return clean_text(_html.unescape(re.sub(r"<[^>]+>", " ", s or "")))


def _get_html(url, extra=None, timeout=18):
    """少数站点按 Accept 头返回不同版本（不带 Accept 会拿到被转义的空壳），这里可自定义头"""
    hdrs = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
    if extra:
        hdrs.update(extra)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        enc = (r.headers.get("Content-Encoding") or "").lower()
    if "gzip" in enc:
        raw = gzip.decompress(raw)
    return decode_bytes(raw)


def _cn_cut(s):
    """「中文标题English Title」→ 只留中文标题（中文后紧跟英文字母处截断）"""
    s = _strip_tags(s).replace("*", " ").strip()
    m = re.search(r"[\u4e00-\u9fff][，。、；：？！）】”’]?\s*[A-Za-z]", s)
    if m and m.start() >= 4:
        return s[:m.start() + 1].strip()
    return s


def p_iwep(url):
    """世界经济与政治研究所（社科经济）：最新文章，日期在链接里 t20221226"""
    html = http_text(url, timeout=18)
    rows = re.findall(r'href="(\./qkjj/[^"]*?t(\d{8})[^"]*)"[^>]*>(.*?)</a>', html, re.S)
    got, seen = [], set()
    for href, d, raw in rows:
        t = _strip_tags(raw)
        if len(t) < 8 or t.startswith(("摘要", "【内容提要", "关键词", "作者")):
            continue
        if ("目录" in t) or ("征稿" in t) or ("启事" in t) or t.startswith("《"):
            continue
        if t in seen:
            continue
        seen.add(t)
        date = "%s-%s-%s" % (d[:4], d[4:6], d[6:])
        it = mk_item(t, abs_url(url, href), None, "", date, base=url)
        if it:
            got.append((date, it))
    if not got:
        raise RuntimeError("世界经济与政治研究所 未解析到文章")
    got.sort(key=lambda x: x[0], reverse=True)
    return finish([x[1] for x in got], sort_by_heat=False)


def p_ajcass(url):
    """ajcass 平台（经济研究）：官方 JSON 接口返回当期目录"""
    data = http_json(url, referer="https://erj.ajcass.com/", timeout=18)
    lst = ((data or {}).get("data") or {}).get("issueInfoList") or []
    out = []
    for a in lst:
        t = clean_text(a.get("title") or "")
        if len(t) < 6:
            continue
        yvi = clean_text(a.get("yearVolumeIssue") or "")
        authors = clean_text(a.get("authors") or "")
        extra = " · ".join([x for x in (yvi, authors) if x])[:70]
        out.append(mk_item(t, "https://erj.ajcass.com/", None, "", extra))
    if not out:
        raise RuntimeError("经济研究 当期目录为空")
    return finish(out, sort_by_heat=False)


def p_ajcass2(url):
    """ajcass 平台通用当期目录：URL 上带 JournalID（可选 ref=刊物站点，用于 Referer）。

    V8.0.18：选题雷达的 26 本刊里，《财贸经济》《经济学动态》《劳动经济研究》都在
    ajcass 平台，接口形状与经济研究一致，只是 JournalID 不同 —— 抽出来做通用解析器。
    """
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    jid = (q.get("JournalID") or [""])[0].strip()
    ref = urllib.parse.unquote((q.get("ref") or [""])[0]) or "https://www.ajcass.com/"
    if not jid:
        raise RuntimeError("缺少 JournalID")
    data = http_json("https://api.ajcass.com/api/SiteWebApi/GetCurrentPeriod?JournalID=" + jid,
                     referer=ref, timeout=20)
    lst = ((data or {}).get("data") or {}).get("issueInfoList") or []
    out = []
    for a in lst:
        t = clean_text(a.get("title") or "")
        if len(t) < 6:
            continue
        yvi = clean_text(a.get("yearVolumeIssue") or "")
        authors = clean_text(a.get("authors") or "")
        extra = " · ".join([x for x in (yvi, authors) if x])[:70]
        out.append(mk_item(t, ref, None, "", extra))
    if not out:
        raise RuntimeError("当期目录为空")
    return finish(out, sort_by_heat=False)


def p_ajcassmag(url):
    """ajcass 站点首页/栏目页的「文章链接」（/Magazine/Show?id=xxx）。

    首页标题是截断的，但 <a title="完整标题"> 里带全文，优先用 title 属性。
    """
    html = http_text(url, timeout=20)
    rows = re.findall(r'<a[^>]+href="(/Magazine/Show\?id=\d+)"[^>]*?title="([^"]{4,200})"',
                      html)
    if not rows:
        rows = [(h, _strip_tags(x)) for h, x in re.findall(
            r'<a[^>]+href="(/Magazine/Show\?id=\d+)"[^>]*>(.*?)</a>', html, re.S)]
    out, seen = [], set()
    for href, raw in rows:
        t = clean_text(raw)
        if len(t) < 6 or t in seen:
            continue
        seen.add(t)
        out.append(mk_item(t, abs_url(url, href), None, "", "当期文章", base=url))
    if not out:
        raise RuntimeError("未解析到文章")
    return finish(out, sort_by_heat=False)


def p_cnki_portal(url):
    """CNKI 期刊门户（*.cbpt.cnki.net/portal）：首页侧栏列出最新文章。

    V8.0.18：《统计研究》《社会保障评论》都是这个平台，结构一致：
    <a href=".../client/paper/<hash>">文章标题</a>，第一条常是「本期导读」需跳过。
    """
    html = http_text(url, timeout=22)
    rows = re.findall(
        r'<a[^>]+href="(https?://[^"]*/client/paper/[^"]+)"[^>]*>([^<]{6,160})</a>', html)
    out, seen = [], set()
    for href, raw in rows:
        t = clean_text(raw)
        if not t or t in seen or t.startswith(("本期导读", "过刊浏览", "更多", "查看更多")):
            continue
        if len(t) < 6:
            continue
        seen.add(t)
        out.append(mk_item(t, href, None, "", "当期文章"))
    if not out:
        raise RuntimeError("CNKI 门户未解析到文章")
    return finish(out, sort_by_heat=False)


def p_magtech_toc(url):
    """勤云（Magtech）系期刊当期目录：两种链接形态都认。

    - 人口研究：/CN/Y2026/V50/I5/3
    - 数量经济技术经济研究：view_abstract.aspx?file_no=20261006&flag=1
    """
    html = http_text(url, timeout=22)
    pat = (r'<a[^>]+href="([^"]*(?:/CN/Y\d{4}/V\d+/I\d+/\d+|view_abstract\.aspx\?file_no=\w+)[^"]*)"'
           r'[^>]*>(.*?)</a>')
    out, seen = [], set()
    for href, raw in re.findall(pat, html, re.S):
        t = clean_text(_strip_tags(raw))
        if len(t) < 6 or t in seen:
            continue
        if re.match(r"^(首页|本刊简介|投稿须知|编委会|过刊浏览|下载|上一篇|下一篇)", t):
            continue
        seen.add(t)
        out.append(mk_item(t, abs_url(url, href), None, "", "当期目录", base=url))
    if not out:
        raise RuntimeError("当期目录未解析到文章")
    return finish(out, sort_by_heat=False)


def p_isc_qk(url):
    """中国保险学会期刊页：《保险研究》20260501-《标题》(作者) 日期 的条目流。"""
    html = http_text(url, timeout=20)
    out, seen = [], set()
    for m in re.finditer(r"《保险研究》\d{8}-《(.+?)》\s*(?:\(([^)]{0,90})\))?\s*"
                         r"(\d{4}-\d{2}-\d{2})?", html):
        t = clean_text(m.group(1))
        authors = clean_text(m.group(2) or "")
        day = (m.group(3) or "").strip()
        if len(t) < 6 or t in seen:
            continue
        seen.add(t)
        extra = " · ".join([x for x in (authors, day) if x])[:70]
        out.append(mk_item(t, url, None, "", extra))
    if not out:
        raise RuntimeError("未解析到《保险研究》条目")
    return finish(out, sort_by_heat=False)


def p_jryj(url):
    """金融研究：当期目录（附出版日期），文章标题 + 作者"""
    html = http_text(url, timeout=18)
    m = re.search(r"(\d{4})年\s*,\s*第\s*(\d+)\s*期.*?出版日期[：:]\s*(\d{4}-\d{2}-\d{2})", html, re.S)
    issue = ("%s年第%s期" % (m.group(1), m.group(2))) if m else ""
    pubdate = m.group(3) if m else ""
    extra = " · ".join([x for x in (issue, pubdate) if x])
    rows = re.findall(
        r'href="(?:(?:https?:)?//www\.jryj\.org\.cn)?(/CN/abstract/abstract\d+\.shtml)"[^>]*>(.*?)</a>',
        html, re.S)
    out, seen = [], set()
    for href, raw in rows:
        t = _strip_tags(raw)
        if len(t) < 6 or t in seen or t.startswith(("摘要", "正文", "参考文献")):
            continue
        seen.add(t)
        out.append(mk_item(t, abs_url(url, href), None, "", extra, base=url))
    if not out:
        raise RuntimeError("金融研究 当期目录未解析到文章")
    return finish(out, sort_by_heat=False)


def p_cie(url):
    """中国工业经济：当期目录（/Magazine/Show?id=xxx 为单篇文章）"""
    html = http_text(url, timeout=18)
    extra = "当期目录"
    rows = re.findall(r'href="(/Magazine/Show\?id=\d+)"[^>]*>(.*?)</a>', html, re.S)
    out, seen = [], set()
    for href, raw in rows:
        t = _strip_tags(raw)
        if len(t) < 6 or t.startswith(("【", "下载全文", "摘要")) or t in seen:
            continue
        seen.add(t)
        out.append(mk_item(t, abs_url(url, href), None, "", extra, base=url))
    if not out:
        raise RuntimeError("中国工业经济 当期目录未解析到文章")
    return finish(out, sort_by_heat=False)


def p_cfrn(url):
    """金融学术（CFRN）：最新论文列表（/lw/17021.html）"""
    html = _get_html(url)
    rows = re.findall(r"""href=['"](/lw/\d{4,6}\.html?)['"][^>]*>(.*?)</a>""", html, re.S)
    out, seen = [], set()
    for href, raw in rows:
        t = _strip_tags(raw)
        t = re.sub(r"\s{2,}", " ", t).strip()
        if len(t) < 8 or t in seen:
            continue
        seen.add(t)
        out.append(mk_item(t, abs_url(url, href), None, "", "最新论文", base=url))
    if not out:
        raise RuntimeError("金融学术 最新论文未解析到文章")
    return finish(out, sort_by_heat=False)


def p_nopss(url):
    """全国哲学社会科学工作办公室：通知公告（标题 + [发布时间]）"""
    html = http_text(url, timeout=18)
    rows = re.findall(
        r"<li>\s*<a[^>]+href=['\"]([^'\"]+)['\"][^>]*>(.*?)</a>\s*<em>\[([^\]]+)\]</em>",
        html, re.S)
    out, seen = [], set()
    junk = ("网站首页", "本办概况", "政策制度", "基金管理", "基金专刊", "成果集萃",
            "资助期刊", "高端智库", "社团工作", "资料下载", "京ICP", "更多")
    for href, raw, dt in rows:
        t = _strip_tags(raw)
        if len(t) < 6 or t in seen or any(j in t for j in junk):
            continue
        seen.add(t)
        out.append((clean_text(dt), mk_item(t, abs_url(url, href), None, "", clean_text(dt), base=url)))
    if not out:
        raise RuntimeError("哲学社会科学 通知公告未解析到内容")
    out.sort(key=lambda x: x[0], reverse=True)
    return finish([x[1] for x in out], sort_by_heat=False)


def p_fundnotice(url, newsrc=None):
    """V8.1.48 科研基金·官网通知（新闻流桥接）。
    真正的抓取与规则抽取在独立审核器 fund_notice.py；这里只取列表（标题/日期/链接）转成新闻条目，
    结构化字段（截止日/资助额度/待核）在「科研基金 → 项目通知」页展示。不重复造轮子。
    V8.2.1：优先按新闻源 id 反查——老用户持久化的 config 里基金源 URL 还是 V8.1.48 旧值，
    而 fund_notice.SOURCES 的 URL 已升级（postdoc 走 prod-api、csc 走镜像、most_keyproj 换栏目），
    全量对齐按 id 保留用户旧 url，导致按 URL 匹配失败。按 id 反查可无视旧 URL 直接命中新源。"""
    if not _FUNDNOTICE:
        raise RuntimeError("fund_notice 审核器未加载")
    src = None
    # ① 按新闻源 id 反查（最可靠，兼容旧 URL）——fn_nsfc→nsfc_notice，fn_<id>→<id>
    _sid = (newsrc or {}).get("id", "") if isinstance(newsrc, dict) else ""
    if _sid:
        _rev = {v: k for k, v in _FUND_LEGACY_ID.items()}
        _raw = _rev.get(_sid) or (_sid[3:] if _sid.startswith("fn_") else _sid)
        for s in _FUNDNOTICE.SOURCES:
            if s["id"] == _raw:
                src = s
                break
    # ② 按 URL 精确匹配（新 config / 直接 URL 调用）
    if not src:
        for s in _FUNDNOTICE.SOURCES:
            if s["url"].rstrip("/") == url.rstrip("/") or s["id"] == url:
                src = s
                break
    # ③ 老 URL 兜底：把 V8.1.48 固化过的旧地址映射到新源
    if not src:
        _OLDURL = {
            "service.most.gov.cn/kjjh_tztg_all": "most_keyproj",
            "www.chinapostdoctor.org.cn/": "postdoc_notice",
            "www.csc.edu.cn/chuguo": "csc_notice",
        }
        for frag, _raw in _OLDURL.items():
            if frag in url:
                for s in _FUNDNOTICE.SOURCES:
                    if s["id"] == _raw:
                        src = s
                        break
                break
    if not src:
        raise RuntimeError("未匹配到科研基金通知源：%s" % url[:80])
    rows, err = _FUNDNOTICE.fetch_source(src, with_detail=False, max_items=20)
    if err:
        raise RuntimeError(err)
    if not rows:
        raise RuntimeError("该通知页本次未解析到条目")
    items = []
    for r in rows:
        it = mk_item(r["title"], r["url"], None, "", r.get("date", ""), base=url)
        if it:
            items.append(it)
    if not items:
        raise RuntimeError("通知条目清洗后为空")
    return finish(items, sort_by_heat=False)


def p_gjjryj(url):
    """国际金融研究：当期目录（URL 里带年/卷/期）"""
    html = http_text(url, timeout=18)
    rows = re.findall(
        r'href="(http://www\.gjjryj\.org\.cn/CN/Y(\d{4})/V\d+/I(\d+)/\d+)"[^>]*>(.*?)</a>',
        html, re.S)
    out, seen = [], set()
    for href, yr, iss, raw in rows:
        t = _cn_cut(raw)
        if len(t) < 6 or t in seen:
            continue
        seen.add(t)
        extra = "%s年第%s期" % (yr, iss)
        out.append(mk_item(t, href, None, "", extra, base=url))
    if not out:
        raise RuntimeError("国际金融研究 当期目录未解析到文章")
    return finish(out, sort_by_heat=False)


# ---------------------------------------------------------------- 前端渲染站点：直接调站点自己的接口
# V7.9.6：SciEngine / 国家自然科学基金成果库 这类站，浏览器里能看到内容，但 HTML 里是空的
# （页面由 JS 渲染）。它们的内部接口其实是公开的，直接调接口就能拿到和浏览器一样的题目。

_DES_KEY = b"IFROMC86"          # kd.nsfc.cn 前端硬编码的 DES 密钥（ECB / PKCS5）


def _des_json(b64txt):
    """kd.nsfc.cn 的检索结果是 base64(DES-ECB) 密文，用它自己的密钥解开"""
    try:
        import _des                                  # 随程序分发的纯 Python DES（无需装库）
    except Exception:
        import pyDes as _des                          # 兜底：环境里装了 pyDes 也行
    d = _des.des(_DES_KEY, _des.ECB, padmode=_des.PAD_PKCS5)
    txt = d.decrypt(base64.b64decode(b64txt)).decode("utf-8", "replace")
    return json.loads(txt)


def _post_multipart(api, fields, referer, timeout=30):
    """按站点前端的方式发 multipart/form-data（SciEngine 检索只认这种）"""
    bd = "----WebKitFormBoundary" + os.urandom(8).hex()
    lines = []
    for k, v in fields.items():
        lines.append("--" + bd)
        lines.append('Content-Disposition: form-data; name="%s"' % k)
        lines.append("")
        lines.append(str(v))
    lines.append("--" + bd + "--")
    lines.append("")
    body = "\r\n".join(lines).encode("utf-8")
    origin = "/".join(referer.split("/")[:3])
    req = urllib.request.Request(api, data=body, headers={
        "User-Agent": UA, "Accept": "application/json, text/plain, */*",
        "Content-Type": "multipart/form-data; boundary=" + bd,
        "Origin": origin, "Referer": referer})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return decode_bytes(r.read())


_BROWSER_CACHE = {"path": None, "tried": False}


def _find_browser():
    """找一个能用的 Chromium 内核浏览器（Chrome / Edge / Chromium），用于渲染纯前端站点"""
    if _BROWSER_CACHE["tried"]:
        return _BROWSER_CACHE["path"]
    _BROWSER_CACHE["tried"] = True
    cands = [os.environ.get("REBANG_CHROME") or ""]
    if os.name == "nt":
        for base in (os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"),
                     os.environ.get("LOCALAPPDATA")):
            if not base:
                continue
            cands += [os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"),
                      os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")]
    else:
        cands += ["/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome",
                  "/usr/bin/google-chrome-stable", "/snap/bin/chromium"]
    for p in cands:
        try:
            if p and os.path.isfile(p):
                _BROWSER_CACHE["path"] = p
                break
        except Exception:
            pass
    return _BROWSER_CACHE["path"]


def _render_dom(url, wait_ms=15000, timeout=45):
    """用无头浏览器把页面跑一遍，再把渲染后的 HTML 拿回来（对付 JS 渲染 + JS 人机校验的站）"""
    exe = _find_browser()
    if not exe:
        raise RuntimeError("这个站需要浏览器渲染才能抓到（当前服务端无 Chrome/Edge；电脑客户端装了浏览器就能抓）")
    import tempfile, shutil
    prof = tempfile.mkdtemp(prefix="rbdom_")
    cmd = [exe, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
           "--disable-extensions", "--mute-audio", "--no-sandbox",
           "--user-data-dir=" + prof,
           "--user-agent=" + UA,
           "--disable-blink-features=AutomationControlled",
           "--lang=zh-CN", "--virtual-time-budget=%d" % wait_ms,
           "--dump-dom", url]
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=timeout, **_sub_hidden())
        out = decode_bytes(r.stdout or b"")
    except subprocess.TimeoutExpired:
        raise RuntimeError("浏览器渲染超时（%s）" % url)
    finally:
        try:
            shutil.rmtree(prof, ignore_errors=True)
        except Exception:
            pass
    if len(out) < 500:
        raise RuntimeError("浏览器没取到页面内容")
    return out


def p_las(url):
    """中科院文献情报中心「智库报告」：站点有 JS 人机校验，普通请求返回 468，只能渲染后取 DOM"""
    html = _render_dom(url, 15000)
    rows = re.findall(
        r'<em class="title-time">([\d-]{8,10})</em>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', html, re.S)
    out, seen = [], set()
    for date, href, raw in rows:
        t = _strip_tags(raw)
        t = re.sub(r"\s{2,}", " ", t).strip()
        if len(t) < 6 or t in seen:
            continue
        seen.add(t)
        out.append((date, mk_item(t, _html.unescape(href), None, "", date[:7], base=url)))
    if not out:
        raise RuntimeError("智库报告页没解析到条目（站点可能改了结构）")
    out.sort(key=lambda x: x[0], reverse=True)
    return finish([x[1] for x in out], sort_by_heat=False)


def p_nstl(url):
    """NSTL 产业统计数据库：React 前端，首页「资源推荐」是馆藏报告卡片"""
    html = _render_dom(url, 12000)
    arts = re.findall(r'<article>(.*?)</article>', html, re.S)
    out, seen = [], set()
    for a in arts:
        m1 = re.search(r'<h3[^>]*>(.*?)</h3>', a, re.S)
        if not m1:
            continue
        t = _strip_tags(m1.group(1))
        if len(t) < 4 or t in seen:
            continue
        seen.add(t)
        m2 = re.search(r'class="resource-search"[^>]*href="([^"]+)"', a) or \
            re.search(r'href="([^"]+)"[^>]*class="resource-search"', a)
        link = _html.unescape(m2.group(1)) if m2 else url
        m3 = re.search(r"出版来源：\s*([^<]+)", a)
        m4 = re.search(r"出版年份：\s*([^<]+)", a)
        if not (m3 or m4):
            continue                      # 介绍性 section 也会用 <article>，这里只留真正的资源卡片
        extra = " · ".join([x for x in ((m3.group(1).strip() if m3 else ""),
                                        (m4.group(1).strip() if m4 else "")) if x])
        out.append(mk_item(t, link, None, "", extra))
    if not out:
        raise RuntimeError("NSTL 首页没解析到资源条目")
    return finish(out, sort_by_heat=False)


SCI_API = "https://www.sciengine.com/sci-open/api/v1/open/SciSearch/searchNew"


def p_sci(url):
    """SciEngine 检索：POST /sci-open/api/v1/open/SciSearch/searchNew（返回 JSON，按出版日期倒序）"""
    m = re.search(r"[?&]queryField_a=([^&#]+)", url)
    kw = urllib.parse.unquote(m.group(1)) if m else "经济"
    kw = (kw or "经济").strip() or "经济"
    ref = "https://www.sciengine.com/plat/search?queryField_a=" + urllib.parse.quote(kw)
    txt = _post_multipart(SCI_API, {"queryField_a": kw, "page": "1", "size": "30"}, ref)
    try:
        j = json.loads(txt)
    except Exception:
        raise RuntimeError("SciEngine 接口返回格式异常")
    recs = ((j.get("data") or {}).get("records") or [])
    if not recs:
        raise RuntimeError("SciEngine 检索「%s」没有结果" % kw)
    rows = []
    for r in recs:
        title = _cn_cut(r.get("titleZh") or "") or clean_text(r.get("titleEn") or "")
        doi = (r.get("doi") or "").strip()
        if len(title) < 4 or not doi:
            continue
        date = ""
        try:
            date = time.strftime("%Y-%m-%d", time.localtime(int(r.get("pubDate") or 0) / 1000))
        except Exception:
            date = ""
        extra = " · ".join([x for x in ((r.get("journalTitleZh") or "").strip(), date[:7]) if x])
        rows.append((date, mk_item(title, "https://www.sciengine.com/doi/" + doi, None, "", extra)))
    if not rows:
        raise RuntimeError("SciEngine 检索「%s」未解析到文章" % kw)
    rows.sort(key=lambda x: x[0], reverse=True)          # 按发布时间倒序，不按热度
    return finish([x[1] for x in rows], sort_by_heat=False)


KD_API = "https://kd.nsfc.cn/api/baseQuery/search"


def p_kd(url):
    """国家自然科学基金·成果检索：POST /api/baseQuery/search，响应为 DES 密文，解出来就是题录"""
    m = re.search(r"[?&]s=([^&#]+)", url)
    kw = urllib.parse.unquote(m.group(1)) if m else "经济"
    kw = (kw or "经济").strip() or "经济"
    body = {"authors": "", "baseSearchSign": "", "bookName": "", "fuzzyKeyword": kw,
            "grantCode": "", "issuedBy": "", "journalName": "", "length": 30,
            "orderBy": "paperVisits", "orderType": "desc", "orgCode": "", "patentNo": "",
            "patentType": "", "prjZhTitle": "", "proceedingName": "", "publishYear": "",
            "publisher": "", "rewardRank": "", "rewardTypeName": "", "startPoint": 0,
            "subjectCode1": "", "zhTitle": "", "hasFullText": False, "issuedByScreenin": ""}
    ref = "https://kd.nsfc.cn/resultSearchList?s=" + urllib.parse.quote(kw)
    arr = []
    for start in (0, 10):                      # 接口一页只回 10 条，翻两页凑够 20
        body["startPoint"] = start
        try:
            req = urllib.request.Request(KD_API, data=json.dumps(body).encode("utf-8"), headers={
                "User-Agent": UA, "Content-Type": "application/json",
                "Accept": "application/json, text/plain, */*",
                "Origin": "https://kd.nsfc.cn", "Referer": ref})
            with urllib.request.urlopen(req, timeout=25) as r:
                raw = decode_bytes(r.read()).strip()
            if raw.startswith("{"):
                j = json.loads(raw)            # 偶尔不加密，兼容一下
            else:
                j = _des_json(raw)
            page = ((j.get("data") or {}).get("all_achievement") or [])
        except Exception:
            if start == 0:
                raise
            break                              # 第二页拿不到不影响第一页
        if not page:
            break
        arr += page
        if len(page) < 10:
            break
    if not arr:
        raise RuntimeError("基金成果检索「%s」没有结果" % kw)
    rows = []
    for r in arr:
        title = _cn_cut(r.get("zhTitle") or "") or clean_text(r.get("enTitle") or "")
        if len(title) < 4:
            continue
        rid = (r.get("id") or "").strip()
        link = ("https://kd.nsfc.cn/resultDetails?id=" + urllib.parse.quote(rid)) if rid else ref
        extra = " · ".join([x for x in ((r.get("publishYear") or "").strip(),
                                        (r.get("journalName") or "").strip()) if x])
        rows.append(((r.get("publishYear") or ""), mk_item(title, link, None, "", extra)))
    if not rows:
        raise RuntimeError("基金成果检索「%s」未解析到题录" % kw)
    rows.sort(key=lambda x: x[0], reverse=True)           # 按发表年份倒序
    return finish([x[1] for x in rows], sort_by_heat=False)


# ---------------- V7.9.14：权威站点专用解析（只取栏目里的新闻题目，别把导航/目录当新闻） ----------------
def p_pbc(url):
    """中国人民银行·沟通交流>新闻：表格列表，题目 + span.hui12 日期"""
    html = http_text(url, referer="https://www.pbc.gov.cn/", timeout=20)
    out = []
    for m in re.finditer(r'<a href="(/[^"]+)"[^>]*\btitle="([^"]+)"[^>]*>[^<]*</a>\s*'
                         r'</font>\s*<span class="hui12">([\d-]{8,10})</span>', html):
        out.append(mk_item(_rss_unescape(m.group(2)), m.group(1), None, "",
                           m.group(3), "https://www.pbc.gov.cn/"))
    if not out:
        raise RuntimeError("央行新闻栏目未解析到条目")
    return finish(out, sort_by_heat=False)


def p_mof(url):
    """财政部·新闻报道>政策发布：ul.xwfb_listbox 的 li>a[title]+span 日期"""
    html = http_text(url, referer="http://www.mof.gov.cn/", timeout=20)
    out = []
    for m in re.finditer(r'<li>\s*<a href="([^"]+)"[^>]*\btitle=[\'"]([^\'"]+)[\'"][^>]*>'
                         r'[^<]*</a>\s*<span>([\d-]{8,10})</span>\s*</li>', html):
        out.append(mk_item(_rss_unescape(m.group(2)), m.group(1), None, "",
                           m.group(3), "http://www.mof.gov.cn/"))
    if not out:
        raise RuntimeError("财政部政策发布栏目未解析到条目")
    return finish(out, sort_by_heat=False)


def p_caixin_econ(url):
    """财新·经济频道：h3/h4 里的正文标题（头条 + 要闻列表），带发布时间与配图"""
    html = http_text(url, referer="https://www.caixin.com/", timeout=20)
    out, seen = [], set()
    for m in re.finditer(r'<h[34]><a href="(https://economy\.caixin\.com/[^"]+)"[^>]*>(.*?)</a>', html):
        link = m.group(1)
        if link in seen:
            continue
        seen.add(link)
        t = _rss_unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
        win = html[m.end():m.end() + 500]
        dm = re.search(r"(\d{4}年\d{1,2}月\d{1,2}日\s*\d{1,2}:\d{2})", win)
        imgs = re.findall(r'src="(https://img\.caixin\.com/[^"]+)"', html[max(0, m.start() - 900):m.start()])
        out.append(mk_item(t, link, None, imgs[-1] if imgs else "",
                           dm.group(1) if dm else ""))
    if not out:
        raise RuntimeError("财新经济频道未解析到条目")
    return finish(out, sort_by_heat=False)


def p_cctv_econ(url):
    """央视经济频道：走站点自己的经济资讯 JSONP（页面正文是 JS 加载的）"""
    txt = http_text(url, referer="https://jingji.cctv.com/", timeout=20)
    i, j = txt.find("("), txt.rindex(")")
    if i < 0 or j <= i:
        raise RuntimeError("不是 JSONP 格式")
    data = json.loads(txt[i + 1:j])
    rows = (data.get("data") or {}).get("list") or []
    out = []
    for it in rows:
        out.append(mk_item(it.get("title"), it.get("url"), None, it.get("image") or "",
                           (it.get("focus_date") or "")[:16]))
    if not out:
        raise RuntimeError("央视经济资讯接口未返回条目")
    return finish(out, sort_by_heat=False)


def p_fangchan(url):
    """中房网·新闻：只取 /news/<栏目>/<日期>/<id>.html 这类正文链接，按日期倒序"""
    html = http_text(url, referer="http://www.fangchan.com/", timeout=20)
    out, seen = [], set()
    for m in re.finditer(r"<a href='(/news/\d+/(\d{4}-\d{2}-\d{2})/[^']+\.html)'"
                         r"(?:[^>]*title='([^']*)')?[^>]*>([^<]*)</a>", html):
        link, day = m.group(1), m.group(2)
        if link in seen:
            continue
        title = _rss_unescape((m.group(3) or m.group(4) or "").strip())
        if len(title) < 6:
            continue
        seen.add(link)
        out.append((day, mk_item(title, link, None, "", day, "http://www.fangchan.com")))
    if not out:
        raise RuntimeError("中房网新闻页未解析到条目")
    out.sort(key=lambda x: x[0], reverse=True)
    return finish([x[1] for x in out], sort_by_heat=False)


def p_mur(url):
    """现代城市研究·检索浏览（土地与房地产）：条目为 <b>题目</b> [作者] + >>详细内容 链接"""
    html = http_text(url, referer="http://www.mur.cn/", timeout=20)
    out = []
    for m in re.finditer(r'<label>\s*·\s*<b>(.*?)</b>(?:\s*\[<span class="author">(.*?)</span>\])?'
                         r'[\s\S]{0,4000}?<div class="more"><a href="([^"]+)"', html):
        out.append(mk_item(_rss_unescape(m.group(1)).strip(), m.group(3), None, "",
                           (m.group(2) or "").strip(), "http://www.mur.cn"))
    if not out:
        raise RuntimeError("现代城市研究检索页未解析到条目")
    return finish(out, sort_by_heat=False)


def p_planners(url):
    """规划师：首页/杂志页找最新一期 → 打开该期「杂志目录导读」取栏目下的文章题目"""
    idx = http_text(url, referer="http://www.planners.com.cn/", timeout=20)
    s = re.search(r"/magazine/show/(\d+)\.html", idx)
    if not s:
        raise RuntimeError("规划师杂志页没找到最新一期")
    lab = re.search(r'title="(\d{4}年第\d+期)"', idx)
    issue = lab.group(1) if lab else ""
    page = http_text("http://www.planners.com.cn/magazine/show/%s.html" % s.group(1),
                     referer=url, timeout=20)
    out, sec = [], ""
    for m in re.finditer(r'<h4[^>]*>&middot;(.*?)</h4>|<a href="/magazine/article/(\d+)\.html">(.*?)</a>', page):
        if m.group(1):
            sec = m.group(1).strip()
            continue
        extra = " · ".join(x for x in (issue, sec) if x)
        out.append(mk_item(_rss_unescape(m.group(3)).strip(),
                           "/magazine/article/%s.html" % m.group(2), None, "", extra,
                           "http://www.planners.com.cn"))
    if not out:
        raise RuntimeError("规划师本期目录导读未解析到条目")
    return finish(out, sort_by_heat=False)


def p_stats(url):
    """国家统计局「数据发布」栏目：列表 li > a[title] + span 日期（相对链接按当前页解析）"""
    html = http_text(url, referer="https://www.stats.gov.cn/", timeout=20)
    out, seen = [], set()
    for m in re.finditer(r"<li>\s*<a[^>]+href=\"([^\"]+)\"[^>]*title='([^']{4,120})'", html):
        href, title = m.group(1), _rss_unescape(m.group(2)).strip()
        if not title or title in seen:
            continue
        seen.add(title)
        tail = html[m.end():m.end() + 600]
        dm = re.search(r"(\d{4}-\d{2}-\d{2})", tail)
        out.append(mk_item(title, href, None, "", dm.group(1) if dm else "", url))
    if not out:
        raise RuntimeError("统计局数据发布页未解析到条目")
    return finish(out, sort_by_heat=False)


def p_52pojie(url):
    """吾爱破解版块列表（Discuz）：每帖一个 tbody，标题在 a.s.xst，回复数在 td.num"""
    html = http_text(url, referer="https://www.52pojie.cn/", timeout=20)
    out = []
    for m in re.finditer(r'<tbody id="normalthread_(\d+)">([\s\S]*?)</tbody>', html):
        blk = m.group(2)
        tm = re.search(r'class="s xst"[^>]*>([^<]{4,120})</a>', blk)
        if not tm:
            continue
        title = _rss_unescape(clean_text(tm.group(1)))
        hm = re.search(r'<td class="num">[\s\S]*?<em>(\d+)</em>', blk)
        heat = int(hm.group(1)) if hm else None
        dm = re.search(r"<em><span>(\d{4}-\d{2}-\d{2})", blk)
        out.append(mk_item(title, "thread-%s-1-1.html" % m.group(1), heat, "",
                           dm.group(1) if dm else "", url))
    if not out:
        raise RuntimeError("吾爱破解列表未解析到帖子")
    return finish(out, sort_by_heat=False)


def p_fanqie(url):
    """V8.0.8 番茄小说：网页版标题是字体加密（私有区字符），改装官方排行接口的明文 JSON"""
    raw = http_text(url, referer="https://fanqienovel.com/rank", timeout=20)
    try:
        data = json.loads(raw)
    except Exception:
        raise RuntimeError("番茄排行接口返回的不是 JSON（可能改版）")
    lst = ((data.get("data") or {}).get("list")) or []
    out = []
    for b in lst[:60]:
        name = b.get("bookName") or b.get("title") or ""
        bid = str(b.get("bookId") or "")
        if not name:
            continue
        it = mk_item(name, ("https://fanqienovel.com/page/" + bid) if bid else "https://fanqienovel.com/",
                     None, b.get("thumbUri") or "", b.get("author") or "")
        if it:
            out.append(it)
    if not out:
        raise RuntimeError("番茄排行接口没有解析到书名")
    return finish(out, sort_by_heat=False)


def p_sucaizy(url):
    """素材资源：首页「最新发布」列表（posts.posts-item 里的 h2 标题）"""
    html = http_text(url, referer="https://www.sucaizy.com/", timeout=20)
    root = parse_html(html)
    out = []
    for b in select_all(root, "posts.posts-item")[:60]:
        a = select_one(b, "h2.item-heading a") or select_one(b, "h2 a")
        if a is None:
            continue
        title = a.get("title") or a.text(120)
        if len(clean_text(title)) < 5:
            continue
        heat = _heat_from(b.text(300), title)
        out.append(mk_item(title, a.get("href"), heat, node_img(b), "", url))
    if not out:
        raise RuntimeError("素材资源最新发布未解析到条目")
    return finish(out, sort_by_heat=False)


def p_cnautonews(url):
    """V8.0.14：中国汽车报网（mi4 模板站，正文 JS 渲染）——
    文章数据在 /js/mi4_page_articles_guide.js 的 PAGE_INDEX_MAP 指向
    /js/mi4_page_articles_日期.js（var MI4_PAGE_ARTICLE=[...]），直接取 JSON。"""
    base = "http://www.cnautonews.com"
    guide = http_text(base + "/js/mi4_page_articles_guide.js", timeout=15)
    if len(guide) < 100:
        raise RuntimeError("站点数据索引为空")
    files = []
    for m in re.finditer(r'"(mi4_page_articles_\d+)(?:\.js)?"', guide):
        if m.group(1) not in files:
            files.append(m.group(1))
    if not files:
        raise RuntimeError("站点数据索引里没有文章分页")
    items, seen = [], set()
    for name in files[:4]:
        try:
            data = http_text("%s/js/%s.js" % (base, name), timeout=15)
        except Exception:
            continue
        m = re.search(r"MI4_PAGE_ARTICLE\s*=\s*(\[.*\])\s*;?\s*$", data, re.S)
        if not m:
            continue
        try:
            arr = json.loads(m.group(1))
        except Exception:
            continue
        for a in arr:
            if not isinstance(a, dict):
                continue
            t = clean_text(str(a.get("title") or ""))
            u = str(a.get("url") or "").strip()
            if not t or len(t) < 6 or not u or u in seen:
                continue
            seen.add(u)
            items.append({"title": t, "url": u, "ts": str(a.get("pub_date") or "")})
        if len(items) >= 30:
            break
    if not items:
        raise RuntimeError("未提取到文章（站点数据接口可能已变更）")
    return finish(items, sort_by_heat=False)


def p_buzzing(url):
    """V8.1.0：Buzzing 中文导读（buzzing.cc）——
    页面是纯前端渲染，直接读官方 JSON Feed（feed.json），标题即新闻标题，
    天然没有导航/分类目录文字，正好解决「抓到 Editor's Picks 这类目录」的问题。"""
    txt = http_text(url, timeout=20)
    try:
        data = json.loads(txt)
    except Exception:
        raise RuntimeError("Buzzing Feed 不是合法 JSON（可能被拦截）")
    items, seen = [], set()
    for i, it in enumerate(data.get("items") or []):
        if not isinstance(it, dict):
            continue
        t = clean_text(str(it.get("title") or ""))
        u = str(it.get("url") or "").strip()
        if not t or len(t) < 8 or not u.startswith("http") or u in seen:
            continue
        seen.add(u)
        ts = str(it.get("date_published") or "").replace("T", " ")[:19]
        items.append({"title": t, "url": u, "ts": ts, "heat": max(1, 2000 - i)})
        if len(items) >= 60:
            break
    if not items:
        raise RuntimeError("Buzzing Feed 里没有条目")
    return finish(items, sort_by_heat=False)


PARSERS = {
    "baidu": p_baidu, "weibo": p_weibo, "bilibili": p_bilibili, "github": p_github,    "crossref": p_crossref, "pubmed": p_pubmed, "gitea": p_gitea,
    "cambridge": p_cambridge_listing,   # V8.3.5：Cambridge Core Latest articles
    # V8.2.5：GitHub Trending 变体（开发者榜 / 第三方 GitHub 榜）
    "gh_dev": p_gh_dev, "gh_rank": p_gh_rank,
    "ghstore": p_ghstore,   # V8.3.9：GitHub商店独立一级分类（每周提取一次）
    "hfstore": p_hfstore,   # V8.4.0：Hugging Face 模型独立一级分类（每周提取一次）
    "skillhub": p_skillhub, "skillhub_top": p_skillhub, "deepseek_news": p_deepseek_news,
    "gh_releases": p_gh_releases, "gh_commits": p_gh_commits, "linkly_csv": p_linkly_csv,
    "skillssh": p_skillssh, "openskills": p_openskills, "devsly": p_devsly,
    "skillsnav": p_skillsnav, "skillhubnews": p_skillhubnews, "clawhub": p_clawhub,
    "topclaw": p_topclaw, "clawtrends": p_clawtrends,
    "d423": p_d423, "ypojie": p_ypojie, "cr173": p_cr173, "baicaio": p_baicaio,
    "toutiao": p_toutiao, "tophub": p_tophub, "qqnews": p_qqnews, "ithome": p_ithome,
    "sspai": p_sspai, "zhihudaily": p_zhihudaily,
    "rss": p_rss, "juejin": p_juejin, "douban_movie": p_douban_movie, "yicai": p_yicai,
    "jsonp": p_jsonp, "autohome": p_autohome, "oscar": p_oscar,
    "360news": p_360news, "sse": p_sse, "modelscope": p_modelscope,
    "weread": p_weread,
    # V8.0.22：HuggingFace 官方 JSON API（下载量榜 / 上升榜）
    "hf_models": p_hf_models, "hf_trending": p_hf_trending,
    # V8.1.4：Artificial Analysis 智力指数榜（SSR 载荷直读 + 渲染兜底）
    "aa_index": p_aa_index,
    # V7.9.3：学术期刊官网（当期目录 / 最新论文 / 通知公告 —— 取文章题目，按发布时间排序）
    "iwep": p_iwep, "ajcass": p_ajcass, "jryj": p_jryj, "cie": p_cie,
    "cfrn": p_cfrn, "nopss": p_nopss, "gjjryj": p_gjjryj,
    # V7.9.6：前端渲染站改走官方接口（SciEngine 检索 / 基金成果检索）
    "sci": p_sci, "kd": p_kd,
    # V7.9.6：只能渲染的站（JS 人机校验 / React 前端）——用本机浏览器内核跑完再取 DOM
    "las": p_las, "nstl": p_nstl,
    # V7.9.14：权威站点专用解析（央行/财政部/财新/央视经济/中房网/现代城市研究/规划师）
    "pbc": p_pbc, "mof": p_mof, "caixin": p_caixin_econ, "cctv_econ": p_cctv_econ,
    "fangchan": p_fangchan, "mur": p_mur, "planners": p_planners,
    # V8.0.2：国家统计局数据发布 / 吾爱破解（Discuz 版块列表）
    "stats": p_stats, "52pojie": p_52pojie, "sucaizy": p_sucaizy, "fanqie": p_fanqie,
    # V8.0.14：中国汽车报网（mi4 模板站，正文 JS 渲染 → 官方数据 JS）
    "cnautonews": p_cnautonews,
    # V8.1.0：Buzzing 中文导读（JSON Feed，绕开前端渲染与导航目录）
    "buzzing": p_buzzing,
    # V8.0.18：选题雷达 26 本期刊源（ajcass 通用 / CNKI 门户 / 勤云目录 / 保险学会）
    "ajcass2": p_ajcass2, "ajcassmag": p_ajcassmag, "cnki_portal": p_cnki_portal,
    "magtech": p_magtech_toc, "isc_qk": p_isc_qk,
    # V8.1.48：科研基金官网通知（新闻流桥接，真正抽取在独立审核器 fund_notice.py）
    "fundnotice": p_fundnotice,
}


# ---------------------------------------------------------------- 反爬混淆拦截（V8.0.12）
# 部分站对疑似爬虫返回「字符混淆」版内容：汉字被换成 ? + = 等符号（需要它家的字体才能显示
# 正常）。这种数据既不是 PUA 字符、也不报错，一旦写进缓存用户会连着几天看到一堆问号。
_GARB_RE = re.compile(r'(?:[?+=]\s*){6,}')


def _looks_garbled(t):
    """单条标题疑似混淆数据（V8.0.13：补上 ??、单字重复、等号堆等形态）"""
    t = str(t or "").strip()
    if not t:
        return False
    q = t.count("?")
    plus = t.count("+")
    eq = t.count("=")
    cjk = len(re.findall(r"[\u3400-\u9fff]", t))
    words = len(re.findall(r"[A-Za-z]{3,}", t))
    # 1) 整条只有问号/空格/标点（如「??」「???」）
    if q >= 1 and not re.sub(r"[?\s,，.。、:：;；!！~～\-—…'\"“”‘’()（）\[\]【】]", "", t):
        return True
    # 2) 问号扎堆
    if q >= 3:
        return True
    # 3) 加号/等号堆（有正常英文单词的不算，避免误伤统计类标题）
    if (plus >= 3 or eq >= 3) and words == 0:
        return True
    # 4) 单字/单符号重复（「树树树树树…」）
    if len(t) >= 8 and len(set(t)) <= 2:
        return True
    # 5) 纯符号+数字碎片（既无汉字也无英文单词）
    if cjk == 0 and words == 0 and (q >= 1 or plus >= 2 or eq >= 2) and len(t) >= 6:
        return True
    return False


def _source_garbled(items):
    """整源混淆判定：至少 2 条且占比超过两成，才拦（V8.0.13 收紧）"""
    its = [it for it in (items or []) if str(it.get("title") or "").strip()]
    if not its:
        return False
    bad = sum(1 for it in its if _looks_garbled(it.get("title")))
    return bad >= 2 and bad / float(len(its)) > 0.2


def run_parser(src, url=None):
    url = url or src.get("url") or ""
    pid = (src.get("parser") or "auto").lower()
    if not url and pid != "oscar":   # 静态数据源可无地址
        raise RuntimeError("未填写地址")
    base = "%s://%s" % (urllib.parse.urlparse(url).scheme, urllib.parse.urlparse(url).netloc)
    sel = src.get("sel") or {}

    def _try_fetch(u, p, sl):
        """M5.8/V7.5：参数化单次抓取（主地址/备用通道共用），失败先预热首页再重试一次"""
        b = "%s://%s" % (urllib.parse.urlsplit(u).scheme, urllib.parse.urlsplit(u).netloc)

        def _once():
            if sl:
                # 有些站点（如值得买）带上 Referer 反而会被风控，先裸请求再带来源重试
                html = http_text(u, timeout=18)
                if len(html) < 2500:
                    html = http_text(u, referer=b + "/", timeout=18)
                if len(html) < 2500:
                    raise RuntimeError("页面被拦截或内容过短（%d 字节）" % len(html))
                return parse_by_sel(parse_html(html), u, sl)
            if p in PARSERS:
                # V8.2.1：fundnotice 桥接需要完整 src（按新闻源 id 反查，兼容老 config 旧 URL）
                if p == "fundnotice":
                    return PARSERS[p](u, src)
                return PARSERS[p](u)
            if p == "json":
                return generic_json(u, b)
            if p == "html":
                return generic_html(u, b)
            try:
                return generic_json(u, b)
            except Exception:
                return generic_html(u, b)

        try:
            return _once()
        except Exception as first:
            # 部分站点校验 Referer/Cookie：先访问首页预热，再重试一次
            try:
                fetch_bytes(b + "/", timeout=10)
                return _once()
            except Exception:
                raise first

    # M5.8/V7.5：多通道降级——主地址失败后依次尝试 alt 备用通道（"备用地址" 或 "备用地址|解析器"）
    cands = [(url, pid, sel)]
    for _a in (src.get("alt") or []):
        _a = str(_a or "").strip()
        if not _a:
            continue
        _u, _, _p = _a.partition("|")
        cands.append((_u.strip(), _p.strip() or pid, {}))

    def _loop():
        _err = None
        for _cu, _cp, _cs in cands:
            try:
                return _try_fetch(_cu, _cp, _cs)
            except Exception as _e:
                _err = _e
        raise _err if _err else RuntimeError("全部通道失败")

    items = _loop()
    # V8.0.12：标题混淆拦截——换手机 UA 整源重抓一次；仍乱就报错，绝不把乱码写进缓存
    if _source_garbled(items):
        log("源 %s 返回混淆标题，换手机UA重试" % (src.get("id") or url))
        _TLS.ua = _MOBILE_UA
        try:
            items2 = _loop()
        except Exception:
            items2 = None
        finally:
            _TLS.ua = None
        if items2 and not _source_garbled(items2):
            items = items2
        else:
            raise RuntimeError("该源返回了反爬混淆数据（标题变成问号/符号），已拦截不显示，稍后自动重试")
    if not items:
        raise RuntimeError("解析结果为空")
    # V8.0.13：逐个剔除混淆条目（部分站只混淆其中几条，整源判定拦不住）
    _clean = [it for it in items if not _looks_garbled(it.get("title"))]
    # V8.0.14：剔除导航垃圾条目（「更多 >>」「查看更多」「浏览更多→」这类不是新闻标题）
    _junk_re = re.compile(
        r"^(更多|查看更多|浏览更多|点击更多|更多资讯|全部新闻|进入专题|点击查看|查看详情|"
        r"详细内容|阅读更多|展开全部|返回顶部|首页|上一页|下一页|尾页|more)[\s>＞»→…。.]*$", re.I)
    _n_junk = 0
    _c2 = []
    for _it in items:
        _t = clean_text(_it.get("title"))
        if _looks_garbled(_t) or _junk_re.match(_t):
            _n_junk += 1
            continue
        _c2.append(_it)
    if _n_junk:
        log("源 %s 剔除混淆/垃圾条目 %d/%d" % (src.get("id") or url, _n_junk, len(items)))
    items = _c2
    if len(items) < 2:
        raise RuntimeError("该源大量标题被反爬混淆，可用条目不足；稍后自动重试")
    # V8.0.8：字体加密检测——有的站（番茄小说等）把汉字换成私有区字符（U+E000~U+F8FF），
    # 读出来全是方框。这种情况下宁可报「需要校对」，也不要给用户一堆 □□□□。
    _pua = 0
    _tot = 0
    for _it in items[:30]:
        _t = str(_it.get("title") or "")
        _tot += len(_t)
        _pua += sum(1 for _ch in _t if 0xE000 <= ord(_ch) <= 0xF8FF)
    if _tot and _pua / float(_tot) > 0.15:
        raise RuntimeError("该站标题用了字体加密（显示为方框），页面文字读不出来；可点「校对」换别的页面或地址")
    # V8.2.3：无源站简介的 Skill榜/Agent榜源，按条目真实数据补逐条中文简介（不写源级 note）
    items = _enrich_desc(src, items)
    return items


# ---------------------------------------------------------------- 缓存

class Store:
    def __init__(self):
        self.lock = threading.Lock()
        self.data = {}
        self.load()

    def load(self):
        try:
            with open(CACHE_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
            for k, v in (raw.get("data") or {}).items():
                if isinstance(v, dict) and v.get("items"):
                    # V8.0.13：逐条剔除缓存里的混淆标题；剔完不够 2 条就整源丢弃重抓
                    _its = [it for it in v["items"]
                            if not _looks_garbled((it or {}).get("title"))]
                    if len(_its) < 2:
                        log("缓存源 %s 全是混淆数据，已清除待重抓" % k)
                        continue
                    if len(_its) < len(v["items"]):
                        log("缓存源 %s 剔除混淆条目 %d 条" % (k, len(v["items"]) - len(_its)))
                    # V8.2.3：缓存命中但无逐条简介的源（如反爬站点重抓失败），按条目真实数据补 descZh，
                    # 避免旧缓存在前端回退到「源级说明」造成每行重复同一句。
                    _enrich_desc({"id": k}, _its)
                    self.data[k] = {"items": _its, "ts": v.get("ts", 0), "error": ""}
        except Exception:
            pass

    def save(self):
        try:
            with self.lock:
                payload = {"ts": time.time(), "data": self.data}
                # 写入也必须在锁内：多线程共用同一个 .tmp 文件会互相冲突
                tmp = CACHE_PATH + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(payload, f, ensure_ascii=False)
                os.replace(tmp, CACHE_PATH)
        except Exception as e:
            log("写缓存失败: %r" % (e,))

    def get(self, sid):
        with self.lock:
            return self.data.get(sid)

    def put(self, sid, items, error=""):
        with self.lock:
            self.data[sid] = {"items": items, "ts": time.time(), "error": error}


STORE = Store()
# V8.3.5：首次启用「新.」标识时把当前已有缓存的期刊题目全部记为历史（firstSeen=0），
# 避免升级瞬间把旧题全标成新；之后新抓到的题才带「新.」。
if NEW_MARKS and not NEW_MARKS.state.get("seeded"):
    try:
        with STORE.lock:
            for _sid, _d in list(STORE.data.items()):
                _s = _SRC_BY_ID.get(_sid)
                if _s and _JMETA and _JMETA.is_journal_src(_s):
                    _its = _d.get("items") or []
                    for _it in _its:
                        NEW_MARKS.state["seen"].setdefault(_NMARKS.key_of(_sid, _it), 0)
                    if _its:
                        NEW_MARKS.state.setdefault("inited", {})[_sid] = True
        NEW_MARKS.state["seeded"] = True
        NEW_MARKS._dirty = True
        NEW_MARKS.save()
    except Exception as _e:
        print("new_marks 初始化失败: %r" % (_e,))
# V8.3.7：历史基线（firstSeen=0）重置为 7 天前，让「仅查看新提取到的文献」列出近 30 天已抓题目
if NEW_MARKS:
    try:
        NEW_MARKS.reseed_recent(7)
    except Exception as _e:
        print("new_marks reseed 失败: %r" % (_e,))
REFRESH_GAP = 150


# ---------------------------------------------------------------- V8.0.5 题目缓存（AI 数据源）
# 每天一个文件夹 titles/YYYY-MM-DD/，每个分类一个 .jsonl + 当天合并 _all.jsonl。
# 每行一条 JSON：{"ts","cat","src","sid","title","url","heat"}，
# 供 AI / 智能体（WorkBuddy 等）直接按行流式读取做趋势分析、每日推送、标的关联等。
# 写盘走后台队列线程（2 秒一批），绝不阻塞抓取与页面显示。

_TL_LOCK = threading.Lock()
_TL_SEEN = {"day": "", "dir": "", "urls": set()}   # 当天已记录 url（重启后从磁盘补齐，跨天/换目录自动重置）
_TL_QUEUE = []                          # 待写缓冲：[(day, ts_str, cats, sname, sid, title, url, heat)]
_TL_CLEAN = {"day": ""}                 # 每天清理一次过期文件夹


def titles_dir():
    d = str(CFG.settings.get("titlesDir") or "").strip()
    if not d:
        d = os.path.join(data_dir(), "titles")
    return d


def _tl_safe_name(cat):
    name = re.sub(r'[\\/:*?"<>|\r\n]', "_", str(cat or "未分类")).strip()
    return (name or "未分类")[:40]


def _tl_load_seen(day):
    """重启后把当天已有记录的 url 读进内存，避免重复落盘"""
    urls = set()
    d = os.path.join(titles_dir(), day)
    try:
        for fn in os.listdir(d):
            if not fn.endswith(".jsonl"):
                continue
            with open(os.path.join(d, fn), "r", encoding="utf-8") as f:
                for line in f:
                    try:
                        urls.add(json.loads(line).get("url"))
                    except Exception:
                        pass
    except Exception:
        pass
    return urls


def titles_log(src, items):
    """把一个源刚抓到的题目排入写盘队列（去重：同一天同一条 url 只记一次）"""
    try:
        if not items or not isinstance(items, list):
            return
        now = time.time()
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
        cats = split_cat(src.get("cat")) or ["未分类"]
        sname = str(src.get("name") or src.get("id") or "")[:40]
        sid = str(src.get("id") or "")[:40]
        with _TL_LOCK:
            _cur_dir = titles_dir()
            if _TL_SEEN["day"] != day or _TL_SEEN.get("dir") != _cur_dir:
                # V8.0.6：换目录也要重新补齐去重集合，否则切目录后同一天会重复落盘
                _TL_SEEN["day"] = day
                _TL_SEEN["dir"] = _cur_dir
                _TL_SEEN["urls"] = _tl_load_seen(day)
            seen = _TL_SEEN["urls"]
            rows = []
            for it in items:
                if not isinstance(it, dict):
                    continue
                u = str(it.get("url") or "").strip()
                if not u or u in seen:
                    continue
                seen.add(u)
                rows.append((day, ts, cats, sname, sid,
                             str(it.get("title") or "")[:160], u, it.get("heat")))
            if rows:
                _TL_QUEUE.extend(rows)
    except Exception:
        pass


def titles_ensure_readme():
    """缓存根目录放一份给 AI 看的数据说明，智能体读到它就知道字段怎么用"""
    try:
        root = titles_dir()
        os.makedirs(root, exist_ok=True)
        p = os.path.join(root, "README-AI.txt")
        if os.path.exists(p):
            return
        txt = (
            "热榜助手 · 题目缓存数据说明（给 AI / 智能体）\n"
            "=============================================\n"
            "目录结构：titles/YYYY-MM-DD/<分类>.jsonl（每天一个文件夹，按分类分文件）\n"
            "          titles/YYYY-MM-DD/_all.jsonl（当天全部分类合并流，一次读一天）\n"
            "文件格式：JSONL，每行一条独立的 JSON 对象，可直接按行流式解析。\n"
            "字段说明：\n"
            '  ts    抓取时间，如 "2026-11-20 09:31:05"\n'
            '  cat   新闻源所属分类（多分类用 / 连接），如 "财经"\n'
            '  src   新闻源名称，如 "华尔街见闻"\n'
            '  sid   新闻源内部 id\n'
            '  title 标题（最长 160 字）\n'
            '  url   原文链接（同一天内 url 唯一，可做主键去重）\n'
            '  heat  热度数值（可能为 null）\n'
            "使用建议：\n"
            "  · 分析某天热点：读当天 _all.jsonl 即可。\n"
            "  · 趋势分析：按日期文件夹顺序读多天，统计关键词/标的出现频率变化。\n"
            "  · 标的关联：维护关注词表（公司名/股票简称），每日扫描 title 命中情况。\n"
            "  · 提醒：标题是二手信号，分析结论适合做研究线索参考，不构成投资建议。\n"
        )
        with open(p, "w", encoding="utf-8") as f:
            f.write(txt)
    except Exception:
        pass


def titles_cleanup():
    """按 titlesKeep 清理过期日期文件夹（0=永久保留；每天最多执行一次）"""
    try:
        keep = CFG.settings.get("titlesKeep")
        try:
            keep = 30 if keep is None else int(keep)
        except Exception:
            keep = 30
        if keep <= 0:
            return
        root = titles_dir()
        if not os.path.isdir(root):
            return
        cutoff = time.time() - keep * 86400
        for fn in os.listdir(root):
            d = os.path.join(root, fn)
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", fn) or not os.path.isdir(d):
                continue
            try:
                if os.path.getmtime(d) < cutoff:
                    import shutil
                    shutil.rmtree(d, ignore_errors=True)
                    log("题目缓存清理：%s（超过 %d 天）" % (fn, keep))
            except Exception:
                pass
    except Exception:
        pass


def _tl_flush_loop():
    """后台落盘线程：2 秒一批把队列写进 JSONL，写失败只记日志不影响主流程"""
    while True:
        time.sleep(2)
        try:
            with _TL_LOCK:
                if not _TL_QUEUE:
                    continue
                batch, _TL_QUEUE[:] = list(_TL_QUEUE), []
            by_file = {}
            for day, ts, cats, sname, sid, title, url, heat in batch:
                rec = {"ts": ts, "cat": "/".join(cats), "src": sname, "sid": sid,
                       "title": title, "url": url, "heat": heat}
                line = json.dumps(rec, ensure_ascii=False)
                for c in cats:
                    by_file.setdefault((day, _tl_safe_name(c)), []).append(line)
                by_file.setdefault((day, "_all"), []).append(line)
            root = titles_dir()
            for (day, fn), lines in by_file.items():
                d = os.path.join(root, day)
                os.makedirs(d, exist_ok=True)
                with open(os.path.join(d, fn + ".jsonl"), "a", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
            today = time.strftime("%Y-%m-%d")
            if _TL_CLEAN["day"] != today:
                _TL_CLEAN["day"] = today
                titles_ensure_readme()
                titles_cleanup()
        except Exception as e:
            log("题目缓存写入失败: %r" % (e,))


if os.environ.get("REBANG_JOB_WORKER") != "1":   # V8.0.25：job 子进程不跑定时任务
    threading.Thread(target=_tl_flush_loop, daemon=True).start()


# ================================================================ V8.1.6 期刊题目缓存（全量，不管入没入池）
# 与新闻题目缓存（titles）分开：这里存的是选题雷达从期刊抓到的**所有**题录，
# 含未通过打分阈值、没有入池的题，供用户以后做别的分析用。落盘到用户可配置目录。
_RT_LOCK = threading.Lock()
_RT_QUEUE = []                                  # [(ts, jid, jname, cat, title, url, doi, pub, pooled, score, lang, themes)]
_RT_SEEN = {"day": "", "dir": "", "urls": set()}


def radar_titles_dir():
    """期刊题目缓存目录：可配置，默认 <研究工作台>/期刊题目缓存"""
    d = str(CFG.settings.get("radarTitlesDir") or "").strip()
    if not d:
        d = os.path.join(research_dir(), "期刊题目缓存")
    return d


def _rt_safe_name(cat):
    name = re.sub(r'[\\/:*?"<>|\r\n]', "_", str(cat or "未分类")).strip()
    return (name or "未分类")[:40]


def _rt_load_seen(day):
    urls = set()
    d = os.path.join(radar_titles_dir(), day)
    try:
        for fn in os.listdir(d):
            if not fn.endswith(".jsonl"):
                continue
            with open(os.path.join(d, fn), "r", encoding="utf-8") as f:
                for line in f:
                    try:
                        urls.add(json.loads(line).get("url"))
                    except Exception:
                        pass
    except Exception:
        pass
    return urls


def radar_titles_log(j, cat_id, items, pooled_flags=None, scores=None, langs=None, themes=None):
    """把一个期刊本轮抓到的**所有**题录排入写盘队列（含未入池的）。
    pooled_flags[i]=True 表示该条通过了打分阈值并入 radar_items。"""
    try:
        if not items or not isinstance(items, list):
            return
        now = time.time()
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        ts = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
        jid = str(j.get("id") or "")[:60]
        jname = str(j.get("name") or jid)[:60]
        cat = str(cat_id or "")[:40]
        with _RT_LOCK:
            cur = radar_titles_dir()
            if _RT_SEEN["day"] != day or _RT_SEEN.get("dir") != cur:
                _RT_SEEN["day"], _RT_SEEN["dir"] = day, cur
                _RT_SEEN["urls"] = _rt_load_seen(day)
            seen = _RT_SEEN["urls"]
            rows = []
            for i, it in enumerate(items):
                if not isinstance(it, dict):
                    continue
                u = str(it.get("url") or "").strip()
                title = str(it.get("title") or "").strip()
                if not title or (u and u in seen):
                    continue
                if u:
                    seen.add(u)
                pooled = bool(pooled_flags[i]) if pooled_flags and i < len(pooled_flags) else False
                sc = scores[i] if scores and i < len(scores) else None
                lg = langs[i] if langs and i < len(langs) else ""
                th = themes[i] if themes and i < len(themes) else ""
                rows.append((day, ts, jid, jname, cat, title[:200], u,
                             str(it.get("doi") or ""), str(it.get("pub") or ""),
                             pooled, sc, lg, th))
            if rows:
                _RT_QUEUE.extend(rows)
    except Exception:
        pass


def _rt_load_seen_all():
    """V8.2.9：跨天去重——扫描题录缓存根目录下所有日期目录的 jsonl，汇总已落盘 url。
    只在目录内容变化时重载（用目录 mtime 粗判），避免每次抓取全量扫盘。"""
    root = radar_titles_dir()
    try:
        stamps = 0
        for dn in os.listdir(root):
            dp = os.path.join(root, dn)
            if os.path.isdir(dp):
                stamps += int(os.path.getmtime(dp))
    except Exception:
        stamps = 0
    if _RT_SEEN.get("all_stamp") == stamps and _RT_SEEN.get("all_dir") == root:
        return _RT_SEEN.get("all_urls") or set()
    urls = set()
    try:
        for dn in os.listdir(root):
            dp = os.path.join(root, dn)
            if not os.path.isdir(dp):
                continue
            for fn in os.listdir(dp):
                if not fn.endswith(".jsonl"):
                    continue
                with open(os.path.join(dp, fn), "r", encoding="utf-8") as f:
                    for line in f:
                        try:
                            u = json.loads(line).get("url")
                            if u:
                                urls.add(u)
                        except Exception:
                            pass
    except Exception:
        pass
    _RT_SEEN["all_stamp"], _RT_SEEN["all_dir"], _RT_SEEN["all_urls"] = stamps, root, urls
    return urls


def _rt_write_rows_direct(rows):
    """V8.2.9：题录直接落盘 + 【跨天去重】（扫描所有历史日期目录的 url，不只当天）。
    rows 每项为 14 元组：(day, ts, jid, jname, cat, title, url, doi, pub, pooled, score, lang, themes, detail)。"""
    if not rows:
        return
    try:
        root = radar_titles_dir()
        seen = _rt_load_seen_all()      # V8.2.9：跨天已见 url
        by_file = {}
        for row in rows:
            (day, ts, jid, jname, cat, title, url, doi, pub, pooled, sc, lg, th) = row[:13]
            if url and url in seen:
                continue
            if url:
                seen.add(url)
            detail = row[13] if len(row) > 13 and isinstance(row[13], dict) else {}
            rec = {"ts": ts, "jid": jid, "jname": jname, "cat": cat,
                   "title": title, "url": url, "doi": doi, "pub": pub,
                   "pooled": pooled, "score": sc, "lang": lg, "themes": th,
                   "abstract": str(detail.get("abstract") or "")[:1500]}
            line = json.dumps(rec, ensure_ascii=False)
            by_file.setdefault((day, "_all"), []).append(line)
            by_file.setdefault((day, _rt_safe_name(jname)), []).append(line)
        for (day, fn), lines in by_file.items():
            d = os.path.join(root, day)
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, fn + ".jsonl"), "a", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
    except Exception as e:
        log("期刊题录直接落盘失败: %r" % (e,))


def radar_titles_ensure_readme():
    try:
        root = radar_titles_dir()
        os.makedirs(root, exist_ok=True)
        p = os.path.join(root, "README-AI.txt")
        if os.path.exists(p):
            return
        txt = (
            "热榜助手 · 期刊题目缓存数据说明（给 AI / 智能体）\n"
            "=============================================\n"
            "这里保存选题雷达从期刊抓到的**全部题目**，包括没通过打分阈值、未入池的题，\n"
            "供你以后做别的分析（选题趋势、变量频次、题名录入等）使用。\n"
            "目录结构：期刊题目缓存/YYYY-MM-DD/_all.jsonl（当天全部期刊合并，一行一条）\n"
            "          期刊题目缓存/YYYY-MM-DD/<期刊名>.jsonl（按期刊分文件）\n"
            "文件格式：JSONL，每行一条独立 JSON，可直接按行流式解析。\n"
            "字段说明：\n"
            '  ts      抓取时间，如 "2026-11-30 09:31:05"\n'
            '  jid     期刊内部 id\n'
            '  jname   期刊名称\n'
            '  cat     雷达分类 id\n'
            '  title   论文题目\n'
            '  url     原文链接（同一天 url 唯一，可做主键去重）\n'
            '  doi     DOI（可能为空）\n'
            '  pub     发表信息（卷期/页码，可能为空）\n'
            '  pooled  是否已入池（True=通过打分阈值进 radar_items；False=未入池也照样缓存）\n'
            '  score   打分（未入池的题也可能有分，>=阈值才 pooled）\n'
            '  lang    语言\n'
            '  themes  命中的主题\n'
            "使用建议：\n"
            "  · 看某天全部题目：读当天 _all.jsonl。\n"
            "  · 只要入池的：过滤 pooled=true。\n"
            "  · 找漏网选题：过滤 pooled=false，人工复查是否值得入库。\n"
        )
        with open(p, "w", encoding="utf-8") as f:
            f.write(txt)
    except Exception:
        pass


def radar_titles_preview(limit=40):
    """返回最近若干条缓存记录的精简预览（前端「预览」按钮用）"""
    out = []
    try:
        root = radar_titles_dir()
        days = sorted([d for d in os.listdir(root) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d)],
                      reverse=True)[:3]
        for day in days:
            f = os.path.join(root, day, "_all.jsonl")
            if not os.path.exists(f):
                continue
            with open(f, "r", encoding="utf-8") as fh:
                lines = [x for x in fh if x.strip()][-limit:]
            for line in reversed(lines):
                try:
                    r = json.loads(line)
                    out.append({"ts": r.get("ts"), "title": r.get("title"),
                                "jname": r.get("jname"), "pooled": bool(r.get("pooled")),
                                "day": day})
                except Exception:
                    pass
            if len(out) >= limit:
                break
    except Exception:
        pass
    return out[:limit]


def _rt_flush_loop():
    """后台落盘线程：2 秒一批把期刊题录写进 JSONL。"""
    while True:
        time.sleep(2)
        try:
            with _RT_LOCK:
                if not _RT_QUEUE:
                    continue
                batch, _RT_QUEUE[:] = list(_RT_QUEUE), []
            by_file = {}
            for (day, ts, jid, jname, cat, title, url, doi, pub, pooled, sc, lg, th) in batch:
                rec = {"ts": ts, "jid": jid, "jname": jname, "cat": cat,
                       "title": title, "url": url, "doi": doi, "pub": pub,
                       "pooled": pooled, "score": sc, "lang": lg, "themes": th}
                line = json.dumps(rec, ensure_ascii=False)
                by_file.setdefault((day, "_all"), []).append(line)
                by_file.setdefault((day, _rt_safe_name(jname)), []).append(line)
            root = radar_titles_dir()
            for (day, fn), lines in by_file.items():
                d = os.path.join(root, day)
                os.makedirs(d, exist_ok=True)
                with open(os.path.join(d, fn + ".jsonl"), "a", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
            radar_titles_ensure_readme()
        except Exception as e:
            log("期刊题目缓存写入失败: %r" % (e,))


if os.environ.get("REBANG_JOB_WORKER") != "1":
    threading.Thread(target=_rt_flush_loop, daemon=True).start()


# ================================================================ V8.1 研究工作台
# 面向「没时间看新闻的科研用户」的三层产出（目录都在 研究工作台/ 下，可自定义根目录）：
#   日报/  每日晨报（HTML 可点链接 + 同名 .json 数据）
#   周报/  每周综述（高频议题 Top10 + 趋势 + LLM 选题提示）
#   线索库/YYYY-MM.jsonl  命中关注词的标题按月归档（科研线索沉淀，字段齐全可二次分析）
# 定时任务由后台线程执行，绝不阻塞抓取与页面显示；也提供 API 手动触发。

_LLM_KEY_FILE = os.path.join(data_dir(), "llm_keys.json")   # LLM API Key（仅本机，不上云）


def research_dir():
    d = str(CFG.settings.get("researchDir") or "").strip()
    if not d:
        d = os.path.join(data_dir(), "研究工作台")
    return d


def _rsub(kind):
    return os.path.join(research_dir(), kind)


def _research_ensure_readme():
    try:
        root = research_dir()
        os.makedirs(root, exist_ok=True)
        p = os.path.join(root, "README.txt")
        extra = (
            "\n\n科研线索库（V8.1.0，AI 研究台）\n"
            "---------------------------------------------\n"
            "科研线索库/lab.db        SQLite：topics（匹配词库）/ leads（线索）/ pools（专题池）\n"
            "                        与热榜 titles 缓存物理隔离，删掉这个目录 = 清空科研线索\n"
            "日报/lab-YYYY-MM-DD.*    每日科研简报（HTML 可直接点标题跳原文 + 同名 JSON）\n"
            "周报/lab-YYYY-Www.*      每周主题综述（含主线议题，可选 AI 选题提示）\n"
            "线索字段：title/url/src/day/last_day/score/hits/core_hits/star/kind/region/\n"
            "          inds（指标）/summary/note/fav/pool/links（同题多来源）/dup/invalid\n"
            "入池规则：核心词 10 分 / 拓展词 4 分 / 阈值 6 分；全局排除词直接拦截（房价特例放行）\n"
        )
        if os.path.exists(p):
            try:
                old_txt = open(p, "r", encoding="utf-8").read()
            except Exception:
                old_txt = ""
            if "科研线索库（V8.1.0" not in old_txt:
                with open(p, "a", encoding="utf-8") as f:
                    f.write(extra)
            return
        txt = (
            "热榜助手 · 研究工作台数据说明\n"
            "=============================================\n"
            "日报/YYYY-MM-DD.html   每日晨报（浏览器直接打开，标题可点击跳原文）\n"
            "日报/YYYY-MM-DD.json   同日晨报数据（结构化，程序可读）\n"
            "周报/YYYY-Www.html     每周综述（高频议题、趋势、AI 选题提示）\n"
            "周报/YYYY-Www.json     同周综述数据\n"
            "线索库/YYYY-MM.jsonl   命中关注词的标题按月归档，每行一条 JSON：\n"
            '  {"ts","day","type","title","url","src","cat","watch","score","hits"}\n'
            "字段：ts 抓取时间 / day 日期 / type=news|weekly / title 标题 / url 原文链接 /\n"
            "      src 来源 / cat 分类 / watch 命中的关注清单名 / score 权重得分 / hits 命中词\n"
            "使用建议：写论文查政策时间线、事件日期时按月翻线索库；\n"
            "定时生成时间在软件 设置 → AI 研究台 里调整。\n"
        ) + extra
        with open(p, "w", encoding="utf-8") as f:
            f.write(txt)
    except Exception:
        pass


# ---------------- LLM 接口（OpenAI 兼容协议，标准库实现，无第三方依赖） ----------------

def llm_key_get():
    try:
        with open(_LLM_KEY_FILE, "r", encoding="utf-8") as f:
            return str(json.load(f).get("key") or "")
    except Exception:
        return ""


def llm_key_set(key):
    key = str(key or "").strip()
    try:
        if not key:
            try:
                os.remove(_LLM_KEY_FILE)
            except OSError:
                pass
            return ""
        tmp = _LLM_KEY_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"key": key[:2000]}, f)
        os.replace(tmp, _LLM_KEY_FILE)
        return key
    except Exception as e:
        log("保存 LLM Key 失败: %r" % (e,))
        return ""


def llm_key_masked():
    k = llm_key_get()
    if not k:
        return ""
    return (k[:4] + "****" + k[-4:]) if len(k) > 12 else "****"


def _llm_resolve(provider=None, base=None, model=None, key=None):
    """按预设 id 解析出 (base, model, key, err)；body 传值优先，其次配置，最后预设默认"""
    pid = str(provider or CFG.settings.get("llmProvider") or "zhipu")
    preset = LLM_PRESETS.get(pid)
    if preset is None:
        return "", "", "", "未知接口预设：%s" % pid
    b = str(base or CFG.settings.get("llmBase") or "").strip() or preset["base"]
    if pid == "custom" and not str(base or "").strip():
        b = str(CFG.settings.get("llmBase") or "").strip()
        if not b:
            return "", "", "", "自定义接口需要填写接口地址"
    m = str(model or CFG.settings.get("llmModel") or "").strip()
    if not m:
        m = preset["models"][0] if preset["models"] else ""
    if not m:
        return "", "", "", "未填写模型名"
    k = str(key or "").strip() or llm_key_get()
    if not k and pid != "custom":
        return b, m, k, "还没有保存 API Key（设置 → AI 研究台）"
    return b, m, k, ""


def llm_chat(messages, provider=None, base=None, model=None, key=None,
             temperature=None, max_tokens=None, timeout=60):
    """调用 OpenAI 兼容 chat/completions。返回 (ok, 正文, 错误信息)。"""
    b, m, k, err = _llm_resolve(provider, base, model, key)
    if err:
        return False, "", err
    if not b.rstrip("/").endswith("/chat/completions"):
        url = b.rstrip("/") + "/chat/completions"
    else:
        url = b.rstrip("/")
    try:
        try:
            temp = float(temperature if temperature is not None
                         else CFG.settings.get("llmTemp") or 0.5)
        except Exception:
            temp = 0.5
        payload = {"model": m, "messages": messages, "temperature": max(0, min(1.5, temp)),
                   "stream": False}
        mt = max_tokens or 1400
        if mt:
            payload["max_tokens"] = int(mt)
        req = urllib.request.Request(
            url, data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + k})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        txt = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        txt = str(txt).strip()
        if not txt:
            _llm_usage_add(fail=True)
            return False, "", "接口返回了空内容"
        # V8.0.23：tokens 与用量统计（响应里的 usage.total_tokens，缺省按字符数/2 粗估）
        try:
            tk = int(((data.get("usage") or {}).get("total_tokens")) or 0)
        except Exception:
            tk = 0
        if not tk:
            tk = (len(json.dumps(messages, ensure_ascii=False)) + len(txt)) // 2
        _llm_last_tokens["total"] = tk
        _llm_usage_add(tokens=tk)
        return True, txt, ""
    except Exception as e:
        _llm_usage_add(fail=True)
        return False, "", _net_err_desc(e) or (e.__class__.__name__ + ": " + str(e)[:160])


# ---------------- V8.0.23：LLM 任务表 / 提示词版本 / 四道闸 / 用量（设置页六组信息架构） ----------------
# 分工原则：LLM 负责「意思」，规则负责「数字」。相关度打分、去重聚类、统计曲线全部不走模型。

LLM_THEMES = ["家庭金融", "行为经济学与行为金融学", "养老金融与家庭养老储蓄",
              "住房财富与家庭跨期资产配置", "养老保障体系"]   # 受控词表：theme 5 选 1 🔒
LLM_CLAIM_TYPES = ["实证", "政策文件", "评论", "报道"]          # 受控词表：claim_type 4 选 1 🔒

LLM_TASKS_DEF = [
    {"id": "event", "name": "① 事件与机制句", "temp": 0.2, "maxN": 200,
     "desc": "每条内容一次，事件句纯事实 + 机制句因果链（缺环留 ？），永久缓存",
     "prompt": "你是家庭金融/养老金融/住房财富方向的研究助理。给定一条内容（新闻或期刊文献）的标题与摘要，只输出 JSON，不要任何解释文字：\n"
               "{\"event\":\"≤40字，纯事实，无评价\",\"mechanism\":\"≤50字因果链 A→B→C，无证据的环节末尾加 ？\",\"evidence\":\"≤60字原文逐字摘录，没有合适句则 null\",\"claim_type\":\"实证|政策文件|评论|报道\"}\n"
               "铁律：1.抽不到就填 null，禁止推测补全。2.不得使用「表明/证明/说明/显示」等强断言，除非 evidence 有对应原句。3.claim_type=评论或报道时 mechanism 结尾加「（评论，非实证）」或「（报道，待核）」。"},
    {"id": "trio", "name": "② 三元组抽取", "temp": 0.2, "maxN": 200,
     "desc": "变量对 × 数据 × 情境，缺口雷达的数据来源；抽不出就 null",
     "prompt": "你是实证研究助理。从给定标题与摘要中抽取三元组，只输出 JSON：\n"
               "{\"variables\":{\"x\":\"解释变量\",\"y\":\"被解释变量\",\"dataset\":\"数据集如 CHFS/CFPS/CHARLS，没提就 null\",\"method\":\"方法，没提就 null\",\"context\":\"≤20字情境\"},\"evidence\":\"支撑抽取的原文逐字句，没有则 null\"}\n"
               "铁律：1.五项必须来自原文明确表述，只提「研究」没提数据的 dataset=null。2.三元组任一缺失时 variables 整体输出 null，caveat 写「三元组不全」。3.变量名英文保留英文并括注中文。"},
    {"id": "rel", "name": "③ 个性化归类", "temp": 0.3, "maxN": 200,
     "desc": "归属主题 + 理由（不打分——分数由规则算）",
     "prompt": "你是研究助理。判断给定内容与哪个研究主题相关，只输出 JSON：\n"
               "{\"theme\":\"家庭金融|行为经济学与行为金融学|养老金融与家庭养老储蓄|住房财富与家庭跨期资产配置|养老保障体系\",\"secondary\":\"次要主题，可 null\",\"why_relevant\":\"≤30字理由\",\"confidence\":0-100}\n"
               "铁律：theme 只能从给定 5 个里选 1 个，禁止自造分类；跨两个选最主要的，另一个写进 secondary。摘要不足 80 字 confidence 上限 70。"},
    {"id": "revsent", "name": "④ 综述句", "temp": 0.6, "maxN": 60,
     "desc": "三套模板（事实型/机制型/张力型），价值最高；默认标「待核」",
     "prompt": "你是学术写作助手。只依据给定材料生成句子，不得引入材料外的任何信息。输出 JSON：\n"
               "{\"sentence_type\":\"事实型|机制型|张力型\",\"sentence\":\"1-3句中文书面语\",\"risk\":\"≤20字最易被质疑处，无则 null\"}\n"
               "规则：1.每个断言都要能在 evidence 中找到对应原文片段，给不出就不许写。2.数字必须与原文完全一致，不得换算。3.一句只引一个来源。4.没有 method 时不许出现「估计/检验/回归」。5.张力型必须真的包含「一方面…另一方面…」。6.输出统一标「待核」。"},
    {"id": "gap", "name": "⑤ 缺口解释", "temp": 0.4, "maxN": 30,
     "desc": "缺口雷达每行一条：为什么值得做 + 选题草案（草案仅供选题参考）",
     "prompt": "你是选题评审。给定一个「变量对 × 情境」空白及其证据（篇数/撞车数/覆盖源数/政策命中/顶刊篇数/可用数据集），只输出 JSON：\n"
               "{\"verdict\":\"可做实证选题|需补数据或改口径|仅理论空白\",\"why\":\"≤60字，必须引用给定证据中的数字\",\"data_check\":\"≤40字可用数据集，无则写「需自建数据」\",\"topic_draft\":\"≤40字选题草案\",\"caveat\":\"≤30字最不确定处\"}\n"
               "铁律：1.why 里每个数字必须来自输入，禁止新增。2.数据集不匹配主流微观调查时 verdict 直接给「需自建数据」。3.topic_draft 不得出现具体系数、显著性等未验证结论。"},
    {"id": "eventname", "name": "⑥ 同事件识别", "temp": 0.2, "maxN": 100,
     "desc": "跨源合并同一事件并给事件名（作热度曲线标签）",
     "prompt": "你是新闻分析助手。给定两条标题，判断是否同一事件，只输出 JSON：\n"
               "{\"same\":true|false,\"event_name\":\"≤12字事件名，如「个人养老金缴费上限调整」，不同事件则 null\"}\n"
               "铁律：拿不准就 same=false；事件名必须是中性名词短语，不带评价。"},
    {"id": "weeklyline", "name": "⑦ 周主线判定", "temp": 0.6, "maxN": 4,
     "desc": "每周一次：区分「政策发布型脉冲」与「持续议题」",
     "prompt": "你是研究周评助理。给定本周各议题的覆盖天数/源数/条数/层级分布，只输出 JSON：\n"
               "{\"mainline\":\"≤50字主线判断，必须区分「脉冲」与「持续」\",\"pulse\":true|false,\"why\":\"≤40字，引用给定数字\"}\n"
               "铁律：覆盖 1 天的议题不得写成趋势；why 中的数字必须来自输入。"},
    {"id": "term", "name": "⑧ 概念辨析", "temp": 0.3, "maxN": 10,
     "desc": "右键动作：术语对照与辨析（低频高价值，不进信息流）",
     "prompt": "你是经济学词典助手。给定两个概念，输出 JSON：\n"
               "{\"diff\":\"≤80字辨析\",\"en\":\"两个概念的标准英文术语\",\"note\":\"≤30字常见混用点\"}\n"
               "铁律：不编造文献出处；辨析基于学科通识。"},
]

DEFAULT_SETTINGS_TASKS = [{"id": t["id"], "on": False, "model": "", "temp": t["temp"],
                           "maxN": t["maxN"]} for t in LLM_TASKS_DEF]
# 默认只开价值最高的三个（对应方案 8.8 第 1 周），其余待用户逐个打开
for _t in DEFAULT_SETTINGS_TASKS:
    if _t["id"] in ("event", "trio", "revsent"):
        _t["on"] = True

_LLM_GATES_DEF = {"evidence": True, "numbers": True, "assertion": True, "schema": True}
_LLM_SEND_DEF = {"title": True, "summary": True, "fulltext": False, "notes": False, "theme": False}

_LLM_PROMPT_VER = 3   # 初始版本号（对应方案文档提示词 v3）

_LLM_ASSERT_WORDS = ("表明", "证明", "说明", "显示", "显著")


def _llm_tasks_norm(raw):
    """把配置里的任务表规范化为 8 条（新增任务自动补默认，多余丢弃）"""
    by = {}
    if isinstance(raw, list):
        for x in raw:
            if isinstance(x, dict) and x.get("id"):
                by[str(x["id"])] = x
    out = []
    for d in LLM_TASKS_DEF:
        x = by.get(d["id"]) or {}
        try:
            temp = float(x.get("temp", d["temp"]))
        except Exception:
            temp = d["temp"]
        try:
            maxN = int(x.get("maxN", d["maxN"]))
        except Exception:
            maxN = d["maxN"]
        out.append({"id": d["id"], "on": bool(x.get("on", d["id"] in ("event", "trio", "revsent"))),
                    "model": str(x.get("model") or "")[:60], "temp": max(0.0, min(1.5, temp)),
                    "maxN": max(1, min(500, maxN))})
    return out


def _llm_gates_norm(raw):
    g = dict(_LLM_GATES_DEF)
    if isinstance(raw, dict):
        for k in g:
            if k in raw:
                g[k] = bool(raw.get(k))
    return g


def _llm_send_norm(raw):
    s = dict(_LLM_SEND_DEF)
    if isinstance(raw, dict):
        for k in s:
            if k in raw:
                s[k] = bool(raw.get(k))
    return s


def _llm_gates_off(gates):
    """关了哪些闸（界面要提示「输出可能含未验证数字」）"""
    return [k for k, v in (gates or {}).items() if not v]


# ---- 用量统计（llm_usage.json：本月调用 / tokens / 缓存命中 / 今日调用） ----
_LLM_USAGE = {"month": "", "calls": 0, "tokens": 0, "cacheHits": 0,
              "today": "", "todayCalls": 0, "fail": 0}
_LLM_USAGE_LK = threading.Lock()


def _llm_usage_load():
    try:
        with open(os.path.join(data_dir(), "llm_usage.json"), "r", encoding="utf-8") as f:
            d = json.loads(f.read() or "{}")
        if isinstance(d, dict):
            _LLM_USAGE.update({k: d.get(k, v) for k, v in _LLM_USAGE.items()})
    except Exception:
        pass


def _llm_usage_save():
    try:
        tmp = os.path.join(data_dir(), "llm_usage.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_LLM_USAGE, f, ensure_ascii=False)
        os.replace(tmp, os.path.join(data_dir(), "llm_usage.json"))
    except Exception:
        pass


def _llm_usage_add(tokens=0, cached=False, fail=False):
    with _LLM_USAGE_LK:
        month = time.strftime("%Y-%m")
        today = time.strftime("%Y-%m-%d")
        if _LLM_USAGE.get("month") != month:
            _LLM_USAGE.update({"month": month, "calls": 0, "tokens": 0, "cacheHits": 0})
        if _LLM_USAGE.get("today") != today:
            _LLM_USAGE.update({"today": today, "todayCalls": 0})
        if fail:
            _LLM_USAGE["fail"] = _LLM_USAGE.get("fail", 0) + 1
            _LLM_USAGE["todayCalls"] += 1   # 失败调用也占每日上限（防抖动拖垮整批）
        else:
            _LLM_USAGE["calls"] += 1
            _LLM_USAGE["todayCalls"] += 1
            _LLM_USAGE["tokens"] += max(0, int(tokens or 0))
            if cached:
                _LLM_USAGE["cacheHits"] += 1
        _llm_usage_save()


def _llm_usage_snapshot():
    with _LLM_USAGE_LK:
        u = dict(_LLM_USAGE)
    calls = max(1, u.get("calls", 0))
    u["cacheRate"] = round((u.get("cacheHits", 0) or 0) * 100.0 / calls) if u.get("cacheHits") else 0
    u["costYuan"] = round(u.get("tokens", 0) * 2.0 / 1000000.0, 2)  # 按 ¥2/百万 tokens 混合估算
    return u


# ---- 响应缓存：同 (模型,温度,输入) 6 小时内直接复用（同簇只对代表条生成的兜底） ----
_LLM_CACHE = {}
_LLM_CACHE_LK = threading.Lock()
_LLM_CACHE_TTL = 6 * 3600


def _llm_cache_key(model, temp, messages):
    try:
        raw = json.dumps({"m": model, "t": temp, "msg": messages}, ensure_ascii=False, sort_keys=True)
        return hashlib.md5(raw.encode("utf-8")).hexdigest()
    except Exception:
        return ""


def _llm_cache_get(key):
    if not key:
        return None
    with _LLM_CACHE_LK:
        hit = _LLM_CACHE.get(key)
        if not hit:
            return None
        ts, txt = hit
        if time.time() - ts > _LLM_CACHE_TTL:
            _LLM_CACHE.pop(key, None)
            return None
        return txt


def _llm_cache_put(key, txt):
    if not key or not txt:
        return
    with _LLM_CACHE_LK:
        if len(_LLM_CACHE) > 400:
            for k in list(_LLM_CACHE)[:100]:
                _LLM_CACHE.pop(k, None)
        _LLM_CACHE[key] = (time.time(), txt)


_llm_usage_load()


# ---- 提示词版本库（存配置 llmPrompts：{task: {cur, ver, hist:[{v,text,ts}]}}） ----
def _llm_prompts_norm(raw):
    by = {}
    if isinstance(raw, dict):
        by = raw
    out = {}
    for d in LLM_TASKS_DEF:
        x = by.get(d["id"]) or {}
        cur = str(x.get("cur") or d["prompt"])
        ver = int(x.get("ver") or _LLM_PROMPT_VER)
        hist = x.get("hist") if isinstance(x.get("hist"), list) else []
        hist = [h for h in hist if isinstance(h, dict) and h.get("text")][:5]
        out[d["id"]] = {"cur": cur, "ver": ver, "hist": hist,
                        "default": d["prompt"], "name": d["name"]}
    return out


def _llm_prompt_text(task_id):
    ps = _llm_prompts_norm(CFG.settings.get("llmPrompts"))
    return (ps.get(task_id) or {}).get("cur") or ""


def llm_task_run(task_id, user_content, model=None, temperature=None, max_tokens=None):
    """按任务跑一次 LLM：继承任务级模型/温度，走缓存与用量统计，返回 (ok, 文本, 错误)"""
    task = next((t for t in LLM_TASKS_DEF if t["id"] == task_id), None)
    if task is None:
        return False, "", "未知任务：" + str(task_id)
    tasks = _llm_tasks_norm(CFG.settings.get("llmTasks"))
    row = next((x for x in tasks if x["id"] == task_id), {})
    cap = int(CFG.settings.get("llmDailyCap") or 300)
    u = _llm_usage_snapshot()
    if cap > 0 and u.get("todayCalls", 0) >= cap:
        return False, "", "已达每日调用上限 %d 次，任务转「延后执行」（明天自动继续）" % cap
    temp = temperature if temperature is not None else row.get("temp", task["temp"])
    model = model or row.get("model") or ""
    key = _llm_cache_key(model or (CFG.settings.get("llmModel") or ""), temp, user_content)
    cached = _llm_cache_get(key)
    if cached is not None:
        _llm_usage_add(0, cached=True)
        return True, cached, "（缓存）"
    ok, txt, err = llm_chat([{"role": "user", "content": user_content}],
                            model=model, temperature=temp, max_tokens=max_tokens)
    if not ok:
        # 失败降级：任务不报错中断，由调用方回退到规则结果（用量已在 llm_chat 里记 fail）
        return False, "", err
    _llm_cache_put(key, txt)
    return True, txt, ""


_llm_last_tokens = {"total": 0}   # llm_chat 最近一次响应的 tokens（用量统计用）


def _llm_gate_checks(parsed, source_text, gates):
    """四道闸逐项校验，返回 (通过数, [失败项说明])；gates 为 None 表示全开"""
    g = gates or _LLM_GATES_DEF
    fails = []
    if not isinstance(parsed, dict):
        return 0, ["JSON 解析失败（输出不是合法 JSON 对象）"]
    total = 0
    body = json.dumps(parsed, ensure_ascii=False)
    if g.get("evidence", True):
        total += 1
        ev = str(parsed.get("evidence") or "")
        if ev and ev.strip("…") and source_text and ev.strip("…") not in source_text:
            fails.append("证据闸：evidence 不是原文子串（疑似编造）")
    if g.get("numbers", True):
        total += 1
        for num in re.findall(r"\d+(?:\.\d+)?(?:%|万|亿|元|人|篇|条)?", body):
            if len(num) >= 2 and source_text and num not in source_text:
                fails.append("数字闸：输出含原文没有的数字 %s" % num)
                break
    if g.get("assertion", True):
        total += 1
        ev = str(parsed.get("evidence") or "")
        for w in _LLM_ASSERT_WORDS:
            if w in body and ev and w not in ev:
                fails.append("强断言闸：出现「%s」但 evidence 无对应原句" % w)
                break
    if g.get("schema", True):
        total += 1
        th = parsed.get("theme")
        if th is not None and th not in LLM_THEMES:
            fails.append("Schema 闸：theme=%s 不在受控词表（5 选 1）" % th)
        ct = parsed.get("claim_type")
        if ct is not None and ct not in LLM_CLAIM_TYPES:
            fails.append("Schema 闸：claim_type=%s 不在受控词表（4 选 1）" % ct)
    return (total - len(fails), fails)


def llm_preview(task_id, n=3):
    """用当前 n 条真实线索跑一遍任务提示词：返回输入/输出/耗时/闸门结果"""
    task = next((t for t in LLM_TASKS_DEF if t["id"] == task_id), None)
    if task is None:
        return {"ok": False, "error": "未知任务"}
    prompt = _llm_prompt_text(task_id)
    if not prompt:
        return {"ok": False, "error": "提示词为空"}
    n = max(1, min(5, int(n or 3)))
    _lab_init()
    names = {t["id"]: t["name"] for t in lab_topic_list(False)}
    c = _lab_conn()
    try:
        rows = c.execute(
            "SELECT * FROM leads ORDER BY created DESC LIMIT ?", (n,)).fetchall()
    finally:
        c.close()
    if not rows:
        return {"ok": False, "error": "线索库还没有数据，先跑一次「立即匹配」"}
    send = _llm_send_norm(CFG.settings.get("llmSend"))
    theme_list = "、".join(LLM_THEMES)
    items = []
    for r in rows:
        d = _lab_row_out(r, names)
        parts = ["【条目 %d】" % (len(items) + 1)]
        if send.get("title", True):
            parts.append("标题：" + str(d.get("title") or ""))
        if send.get("summary", True):
            sm = str(d.get("summary") or d.get("pre") or "")
            if sm:
                parts.append("摘要：" + sm[:200])
        if send.get("theme", False):
            parts.append("所属主题：" + str(d.get("topicName") or ""))
        items.append("\n".join(parts))
    user_content = prompt + "\n\n以下是 %d 条真实数据：\n%s\n\n只输出 JSON。" % (
        len(items), "\n\n".join(items))
    t0 = time.time()
    ok, txt, err = llm_task_run(task_id, user_content, max_tokens=900)
    ms = int((time.time() - t0) * 1000)
    out = {"ok": ok, "task": task_id, "ms": ms,
           "input": user_content[-600:], "sentScope": send,
           "cache": bool(err == "（缓存）")}
    if not ok:
        out["error"] = err
        return out
    parsed = None
    try:
        m = re.search(r"\{[\s\S]*\}", txt)
        parsed = json.loads(m.group(0)) if m else None
    except Exception:
        parsed = None
    out["output"] = txt[:1200]
    out["parsed"] = parsed
    src_text = "\n".join(str(r["title"]) + " " + str(r["summary"] or r["pre"] or "")
                         for r in rows)
    pass_n, fails = _llm_gate_checks(parsed, src_text, CFG.settings.get("llmGates"))
    out["checks"] = {"pass": pass_n, "fails": fails,
                     "schemaPass": parsed is not None}
    return out


# ---------------- 我的关注：匹配与打分（后端供晨报/周综述/线索库用） ----------------

def watch_active_lists():
    out, _ = _norm_watchlists(CFG.settings.get("watchLists"))
    return [l for l in out if l.get("enabled") and l.get("kws")]


def watch_score_title(title, kws):
    score, hits = 0, []
    tl = str(title or "").lower()
    for kw in (kws or []):
        k = str(kw.get("k") or "").strip().lower()
        if k and k in tl:
            score += int(kw.get("w") or 1)
            hits.append(kw.get("k"))
    return score, hits


def _tl_read_days(n_days, end_day=None):
    """读最近 n_days 天的题目缓存（含 end_day 当天），返回 [(day, row), ...]"""
    root = titles_dir()
    days = []
    if os.path.isdir(root):
        for fn in os.listdir(root):
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", fn):
                days.append(fn)
    days.sort()
    if end_day:
        days = [d for d in days if d <= end_day]
    days = days[-n_days:]
    rows = []
    for day in days:
        p = os.path.join(root, day, "_all.jsonl")
        if not os.path.isfile(p):
            continue
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rows.append((day, json.loads(line)))
                    except Exception:
                        continue
        except Exception:
            pass
    return rows


def collect_watch_rows(days=1, seen_urls=None):
    """把最近 days 天的缓存按当前关注清单打分。返回 {list_name: [row,...]}，按得分降序。"""
    lists = watch_active_lists()
    if not lists:
        return {}
    out = {l["name"]: [] for l in lists}
    seen = seen_urls if seen_urls is not None else set()
    for day, row in _tl_read_days(days):
        title = str(row.get("title") or "")
        url = str(row.get("url") or "")
        if not title or not url:
            continue
        for l in lists:
            score, hits = watch_score_title(title, l["kws"])
            if score <= 0:
                continue
            key = url + "|" + l["name"]
            if key in seen:
                continue
            seen.add(key)
            out[l["name"]].append({
                "ts": row.get("ts", ""), "day": day, "type": "news",
                "title": title[:160], "url": url,
                "src": str(row.get("src") or "")[:40],
                "cat": str(row.get("cat") or "")[:40],
                "watch": l["name"], "score": score, "hits": hits})
    for name in out:
        out[name].sort(key=lambda r: -r["score"])
    return out


# ---------------- 晨报 / 周综述生成 ----------------

_REPORT_CSS = (
    "body{font-family:-apple-system,'Segoe UI','Microsoft YaHei',sans-serif;max-width:860px;"
    "margin:0 auto;padding:24px 18px;color:#222;background:#fafafa;line-height:1.6}"
    "h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:22px 0 8px;"
    "border-left:4px solid #c0392b;padding-left:10px}"
    ".sub{color:#888;font-size:12.5px;margin-bottom:18px}"
    ".item{padding:7px 4px;border-bottom:1px dashed #e3e3e3;font-size:14px}"
    ".item a{color:#1a4b8f;text-decoration:none}a:hover{text-decoration:underline}"
    ".meta{color:#999;font-size:12px;margin-left:6px}"
    ".score{display:inline-block;background:#fdf0e3;color:#b05c0e;border-radius:8px;"
    "padding:0 8px;font-size:12px;margin-right:6px}"
    ".hits{color:#b05c0e;font-size:12px}"
    ".box{background:#fff;border:1px solid #eee;border-radius:10px;padding:6px 12px;margin-bottom:14px}"
    ".tip{background:#eef4ff;border:1px solid #d5e3f7;border-radius:10px;padding:10px 14px;"
    "font-size:13.5px;white-space:pre-wrap}"
    ".empty{color:#999;font-size:13px;padding:14px 4px}"
)


def _report_html(title, sub, body):
    return ("<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
            "<title>%s</title><style>%s</style></head><body>"
            "<h1>%s</h1><div class='sub'>%s</div>%s"
            "</body></html>" % (esc_html(title), _REPORT_CSS,
                                esc_html(title), sub, body))


def esc_html(s):
    return (str(s or "").replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def _items_html(items):
    if not items:
        return "<div class='empty'>这一天没有命中任何关注词。</div>"
    rows = []
    for r in items[:80]:
        # V8.0.25 P0-4：命中词按原始词条输出、顿号分隔，禁止空格拼接（行为 金融 → 行为金融）
        hits = "、".join(esc_html(h) for h in (r.get("hits") or []))
        rows.append(
            "<div class='item'><span class='score'>权重 %s</span>"
            "<a href='%s' target='_blank' rel='noopener'>%s</a>"
            "<span class='meta'>%s · %s · %s</span>%s</div>"
            % (r.get("score", 0), esc_html(r.get("url") or "#"),
               esc_html(r.get("title") or ""), esc_html(r.get("src") or ""),
               esc_html(r.get("cat") or ""), esc_html(r.get("ts") or ""),
               ("<div class='hits'>命中：" + hits + "</div>") if hits else ""))
    return "<div class='box'>" + "".join(rows) + "</div>"


def _clue_append(rows):
    """命中记录按月追加进线索库（jsonl，逐行可被 AI/Excel 直接读）"""
    try:
        if not rows:
            return
        months = {}
        for r in rows:
            months.setdefault(str(r.get("day") or "")[:7], []).append(r)
        d = _rsub("线索库")
        os.makedirs(d, exist_ok=True)
        for mon, rs in months.items():
            mon = mon or time.strftime("%Y-%m")
            with open(os.path.join(d, mon + ".jsonl"), "a", encoding="utf-8") as f:
                for r in rs:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
    except Exception as e:
        log("线索库写入失败: %r" % (e,))


def _sched_state():
    try:
        with open(os.path.join(research_dir(), ".sched.json"), "r", encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def _sched_state_save(v):
    try:
        os.makedirs(research_dir(), exist_ok=True)
        tmp = os.path.join(research_dir(), ".sched.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(v, f)
        os.replace(tmp, os.path.join(research_dir(), ".sched.json"))
    except Exception:
        pass


def gen_morning_report(force=False, day=None):
    """生成当日晨报：默认统计「昨天 + 今天」48 小时窗口内命中关注词的标题"""
    try:
        _research_ensure_readme()
        day = day or time.strftime("%Y-%m-%d")
        done = _sched_state().get("morning")
        if done == day and not force:
            return {"ok": True, "skip": True, "msg": "今天已经生成过晨报"}
        groups = collect_watch_rows(days=2)
        items_all = []
        body = []
        for name, items in groups.items():
            body.append("<h2>&#x2B50; %s（%d 条）</h2>" % (esc_html(name), len(items)))
            body.append(_items_html(items))
            items_all.extend(items)
        if not groups:
            body.append("<div class='empty'>还没有启用的「我的关注」清单，"
                        "去软件 设置 → 我的关注 建一个（关键词权重表）。</div>")
        sub = "生成时间 %s · 统计窗口：近 48 小时 · 共命中 %d 条 · 点击标题可跳原文" % (
            time.strftime("%Y-%m-%d %H:%M"), len(items_all))
        html = _report_html("每日晨报 · %s" % day, sub, "".join(body))
        d = _rsub("日报")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, day + ".html"), "w", encoding="utf-8") as f:
            f.write(html)
        with open(os.path.join(d, day + ".json"), "w", encoding="utf-8") as f:
            json.dump({"day": day, "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
                       "groups": groups}, f, ensure_ascii=False, indent=1)
        _clue_append(items_all)
        st = _sched_state()
        st["morning"] = day
        _sched_state_save(st)
        log("晨报已生成：%s（命中 %d 条）" % (day, len(items_all)))
        return {"ok": True, "day": day, "count": len(items_all),
                "path": os.path.join(d, day + ".html")}
    except Exception as e:
        log("生成晨报失败: %r" % (e,))
        return {"ok": False, "error": str(e)[:160]}


def _week_label(dt=None):
    dt = dt or time.localtime()
    return time.strftime("%Y-W%W", dt)


def gen_weekly_report(force=False):
    """生成本周综述：近 7 天高频议题 Top10 + 逐日趋势 + LLM 选题提示（配置了才调）"""
    try:
        _research_ensure_readme()
        wk = _week_label()
        done = _sched_state().get("weekly")
        if done == wk and not force:
            return {"ok": True, "skip": True, "msg": "本周已经生成过综述"}
        lists = watch_active_lists()
        rows = _tl_read_days(7)
        if not rows:
            return {"ok": False, "error": "题目缓存还没有数据，先让软件抓取一天再看"}
        day_cnt = {}
        for day, _ in rows:
            day_cnt.setdefault(day, 0)
        days_sorted = sorted(day_cnt)
        # 议题频次：所有清单的全部关键词 × 每天命中标题数
        all_kws = {}
        for l in lists:
            for kw in l["kws"]:
                k = str(kw.get("k") or "").strip()
                if k and k not in all_kws:
                    all_kws[k] = {"k": k, "per_day": {d: 0 for d in days_sorted},
                                  "titles": []}
        seen_url = set()
        total_titles = 0
        for day, row in rows:
            t = str(row.get("title") or "")
            u = str(row.get("url") or "")
            if not t or not u:
                continue
            total_titles += 1
            tl = t.lower()
            for k, o in all_kws.items():
                if k.lower() in tl:
                    o["per_day"][day] += 1
                    seen_url.add(u)
                    if len(o["titles"]) < 8:
                        o["titles"].append({"day": day, "title": t[:120],
                                            "url": u,
                                            "src": str(row.get("src") or "")[:40]})
        topics = sorted(all_kws.values(),
                        key=lambda o: -sum(o["per_day"].values()))[:10]
        # 连续出现的天数 = 趋势信号
        for o in topics:
            o["total"] = sum(o["per_day"].values())
            streak = 0
            for d in reversed(days_sorted):
                if o["per_day"].get(d, 0) > 0:
                    streak += 1
                else:
                    break
            o["streak"] = streak
        tb = ["<table class='box' style='border-collapse:collapse;width:100%'>"
              "<tr style='color:#666'><th style='text-align:left;padding:6px'>议题/关键词</th>"
              "<th style='padding:6px'>7 天合计</th><th style='padding:6px'>连续天数</th>"
              "<th style='text-align:left;padding:6px'>逐日出现次数</th></tr>"]
        for i, o in enumerate(topics):
            per = " ".join("<span style='color:%s;font-size:11.5px;margin-right:6px'>%s:%d</span>"
                           % ("#c0392b" if v else "#bbb", d[5:], v)
                           for d, v in sorted(o["per_day"].items()))
            hot = " &#x1F525;" if o["streak"] >= 3 else ""
            tb.append("<tr style='border-top:1px dashed #e3e3e3'>"
                      "<td style='padding:6px'><b>%d. %s</b>%s</td>"
                      "<td style='text-align:center;padding:6px'>%d</td>"
                      "<td style='text-align:center;padding:6px'>%d 天</td>"
                      "<td style='padding:6px'>%s</td></tr>"
                      % (i + 1, esc_html(o["k"]), hot, o["total"], o["streak"], per))
        tb.append("</table>")
        body = "".join(tb)
        # 各清单本周命中明细（折叠在议题表下面）
        groups = collect_watch_rows(days=7, seen_urls=set())
        for name, items in groups.items():
            body += "<h2>&#x2B50; %s（本周 %d 条）</h2>" % (esc_html(name), len(items))
            body += _items_html(items)
        # LLM 选题提示（配置了 Key 才调；失败静默跳过）
        llm_tip = ""
        if lists and topics:
            tip_in = "、".join("%s(%d次)" % (o["k"], o["total"]) for o in topics[:8])
            sample = "\n".join("- %s" % t["title"]
                               for o in topics[:5] for t in o["titles"][:3])
            ok, tip, _err = llm_chat([
                {"role": "system", "content":
                    "你是金融/房地产经济方向的科研助理。根据一周新闻高频议题，为研究者提出"
                    "2~3 个可做的实证研究问题。每个问题给出：研究问题、可能的识别策略（如政策"
                    "落地时间差做 DiD）、需要的数据。用简体中文，总长不超过 300 字。"},
                {"role": "user", "content":
                    "本周高频议题：%s\n\n代表性标题：\n%s" % (tip_in, sample)}],
                max_tokens=700, timeout=45)
            if ok and tip:
                llm_tip = tip
                body += ("<h2>&#x1F9E0; AI 选题提示（%s）</h2>"
                         "<div class='tip'>%s</div>"
                         % (esc_html(str(CFG.settings.get("llmModel")
                                         or LLM_PRESETS.get(CFG.settings.get("llmProvider"),
                                             {}).get("models", [""])[0])), esc_html(tip)))
        sub = ("统计窗口：%s ~ %s（7 天）· 缓存标题 %d 条 · 高频议题 Top10 · "
               "连续 3 天以上出现的议题标 🔥（政策信号）" % (
                   days_sorted[0] if days_sorted else "",
                   days_sorted[-1] if days_sorted else "", total_titles))
        html = _report_html("每周综述 · %s" % wk, sub, body)
        d = _rsub("周报")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, wk + ".html"), "w", encoding="utf-8") as f:
            f.write(html)
        data = {"week": wk, "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
                "topics": [{"k": o["k"], "total": o["total"], "streak": o["streak"],
                            "per_day": o["per_day"]} for o in topics],
                "llmTip": llm_tip, "groups": groups}
        with open(os.path.join(d, wk + ".json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        clue_rows = [dict(type="weekly", day=time.strftime("%Y-%m-%d"),
                          ts=time.strftime("%Y-%m-%d %H:%M:%S"),
                          title="[周综述 %s] 议题「%s」周出现 %d 次，连续 %d 天"
                                % (wk, o["k"], o["total"], o["streak"]),
                          url="", src="周综述", cat="", watch="", score=o["total"],
                          hits=[o["k"]])
                     for o in topics]
        _clue_append(clue_rows)
        st = _sched_state()
        st["weekly"] = wk
        _sched_state_save(st)
        log("周综述已生成：%s" % wk)
        return {"ok": True, "week": wk, "topics": len(topics),
                "path": os.path.join(d, wk + ".html")}
    except Exception as e:
        log("生成周综述失败: %r" % (e,))
        return {"ok": False, "error": str(e)[:160]}


def _reports_list(kind):
    d = _rsub(kind)
    out = []
    try:
        for fn in sorted(os.listdir(d), reverse=True):
            if fn.endswith(".html"):
                out.append({"file": fn,
                            "path": os.path.join(d, fn),
                            "ts": os.path.getmtime(os.path.join(d, fn))})
    except Exception:
        pass
    return out[:24]


def _safe_report_path(p):
    """只允许打开研究工作台目录里的文件（防路径穿越）"""
    try:
        root = os.path.realpath(research_dir())
        real = os.path.realpath(p)
        return real.startswith(root + os.sep) and os.path.isfile(real)
    except Exception:
        return False


# ================================================================ V8.1.0 科研线索库（Lab）
# 面向家庭金融 / 行为金融 / 养老金融 / 住房财富 / 养老保障五个研究方向的“科研级”信息流。
# 处理顺序（严格按此顺序，避免脏数据进入线索池）：
#   ① 抓取清洗（导航目录/栏目名/乱码标题剔除，复用热榜清洗规则）
#   ② 词库打分（强核心词 10 分 / 关联拓展词 4 分，主题阈值默认 ≥6 分才入池）
#   ③ 排除词拦截（楼盘/土拍/房企等营销与企业风险新闻直接丢；房价特例放行）
#   ④ 事件去重（同题不同源合并为一条线索，保留全部来源链接与首发时间）
#   ⑤ 打标签（研究方向 / 内容类型 / 地域 / 指标实体）+ 星级判定（官方政策、权威数据、学界观点）
#   ⑥ 入库（SQLite，路径 研究工作台/科研线索库/lab.db，与普通热榜缓存物理隔离）
# 所有产出（线索、专题池、备注、日报、周报）都在 研究工作台/ 下，删掉即清空，不影响热榜。

_LAB_DB_NAME = "lab.db"
_LAB_READY = [False]
_LAB_WLOCK = threading.RLock()

# 五个研究主题的默认词库（可在「匹配词库」界面里改，改完立即生效）
_LAB_TOPICS_SEED = [
    {"id": "t1", "name": "家庭金融", "core": [
        "家庭金融", "居民资产", "家庭负债", "居民负债", "家庭信贷", "居民借贷",
        "家庭储蓄", "居民储蓄", "家庭风险分担", "家庭财务"],
     "ext": ["居民收支", "家庭收支", "居民杠杆", "家庭杠杆率", "家庭流动性",
             "居民债务", "家庭财务脆弱性", "家庭保险", "居民金融参与"]},
    {"id": "t2", "name": "行为经济学 & 行为金融学", "core": [
        "行为金融", "行为金融学", "行为经济学", "金融素养", "风险偏好", "风险认知",
        "理财决策", "心理账户", "行为偏差"],
     "ext": ["过度自信", "损失厌恶", "框架效应", "从众理财", "居民金融认知",
             "投资心理", "储蓄动机", "决策偏差", "家庭理财行为"]},
    {"id": "t3", "name": "养老金融、家庭养老储蓄", "core": [
        "养老金融", "养老储蓄", "个人养老金", "养老年金", "养老理财",
        "养老储蓄存款", "第三支柱养老", "养老资产"],
     "ext": ["养老规划", "养老缴费", "养老收入", "养老资金", "养老缺口",
             "养老储备", "养老投资", "居民养老储蓄"]},
    {"id": "t4", "name": "住房财富、家庭跨期资产配置", "core": [
        "住房财富", "房产财富效应", "家庭资产配置", "跨期消费", "跨期配置",
        "住房资产", "房产占比", "房产挤出效应"],
     "ext": ["房价预期", "房产抵押", "住房资产增值", "房价对消费影响",
             "家庭资产结构", "房产财富冲击", "住房负债", "房产储蓄替代"]},
    {"id": "t5", "name": "养老保障体系", "core": [
        "养老保障", "养老保险", "养老体系", "基本养老金", "延迟退休",
        "长期护理保险", "养老制度", "社会保障", "养老改革"],
     "ext": ["养老金替代率", "养老参保", "养老统筹", "养老政策",
             "养老服务保障", "社保养老", "养老制度改革"]},
]

# V8.0.17：英文词表（路透 / FT / Bloomberg / WSJ 等英文源、英文期刊标题用）。
# 英文命中与中文同权：强核心 10 分、拓展 4 分；匹配时统一转小写。
_LAB_EN_SEED = {
    "t1": {"core": ["household finance", "household debt", "household saving",
                    "household savings", "household credit", "household portfolio",
                    "household leverage"],
           "ext": ["household income", "household balance sheet", "financial fragility",
                   "precautionary saving", "debt-to-income", "consumer credit"]},
    "t2": {"core": ["behavioral finance", "behavioural finance", "behavioral economics",
                    "financial literacy", "risk preference", "risk perception",
                    "mental accounting", "behavioral bias"],
           "ext": ["loss aversion", "overconfidence", "framing effect", "investment psychology",
                   "saving motive", "decision bias", "household investment behavior"]},
    "t3": {"core": ["pension finance", "pension savings", "personal pension",
                    "private pension", "third pillar", "retirement savings",
                    "pension annuity", "pension asset"],
           "ext": ["retirement planning", "pension contribution", "pension gap",
                   "retirement income", "annuity product", "pension investment"]},
    "t4": {"core": ["housing wealth", "housing asset", "house price", "wealth effect",
                    "portfolio allocation", "housing equity", "intertemporal consumption"],
           "ext": ["homeownership", "property wealth", "housing wealth effect",
                   "crowding out", "asset allocation", "housing debt",
                   "house price expectation"]},
    "t5": {"core": ["pension system", "old-age insurance", "social security",
                    "basic pension", "long-term care insurance", "delayed retirement",
                    "pension reform"],
           "ext": ["replacement rate", "pension coverage", "social insurance",
                   "pension scheme", "retirement age", "social pension"]},
}
for _t in _LAB_TOPICS_SEED:
    _en = _LAB_EN_SEED.get(_t["id"]) or {}
    _t["core"] = list(_t["core"]) + [w for w in (_en.get("core") or []) if w not in _t["core"]]
    _t["ext"] = list(_t["ext"]) + [w for w in (_en.get("ext") or []) if w not in _t["ext"]]

# 全局排除词（优先级最高：命中即丢，专门挡楼盘营销 / 房企风险 / 土拍这类企业端新闻）
_LAB_EXCL_SEED = [
    "楼盘", "开盘", "房企", "地产商", "开发商", "拿地", "土拍", "土地出让",
    "楼盘促销", "现房", "期房", "房价涨跌", "房企债务", "房企暴雷", "城投",
    "工地", "新房", "二手房成交", "楼盘优惠", "购房团购", "楼市营销",
    "公寓商铺", "土地拍卖", "房企融资",
]

# 默认专题池（长期聚合，按研究子问题而不是按日期）
_LAB_POOLS_SEED = [
    {"id": "p1", "name": "住房财富效应：住房资产对家庭储蓄、消费的影响",
     "desc": "收集房价、住房资产占比变化带来居民跨期消费、预防性储蓄调整的报道、调研与政策解读",
     "topic": "t4", "auto": ["住房财富", "房产财富效应", "住房资产", "房价预期", "房产挤出"]},
    {"id": "p2", "name": "养老第三支柱：个人养老金与养老储蓄产品试点进展",
     "desc": "个人养老金制度、第三支柱、养老理财与储蓄产品的试点扩容、缴存与投资进展",
     "topic": "t3", "auto": ["个人养老金", "第三支柱", "养老储蓄", "养老理财", "养老年金"]},
    {"id": "p3", "name": "金融素养、认知偏差对家庭金融决策的影响",
     "desc": "行为金融方向：金融素养、风险认知、心理账户、过度自信等对家庭投资与储蓄决策的影响",
     "topic": "t2", "auto": ["金融素养", "风险偏好", "风险认知", "心理账户", "行为偏差", "过度自信"]},
    {"id": "p4", "name": "养老保障体系改革：延迟退休、长护险、养老金统筹",
     "desc": "基本养老保险、延迟退休、长期护理保险、养老金全国统筹与制度改革的政策与讨论",
     "topic": "t5", "auto": ["延迟退休", "长期护理", "养老保障", "基本养老金", "养老统筹", "养老改革"]},
    {"id": "p5", "name": "家庭债务、居民杠杆与家庭财务脆弱性",
     "desc": "居民杠杆率、家庭负债结构、房贷压力与财务脆弱性相关的事实、数据与研究",
     "topic": "t1", "auto": ["家庭负债", "居民负债", "居民杠杆", "家庭杠杆", "家庭债务", "财务脆弱"]},
]

_LAB_KIND_LABEL = {"policy": "政策", "data": "数据", "research": "研究", "news": "报道"}
_LAB_REGION_LABEL = {"cn": "国内", "ov": "海外"}

# 官方发布主体：命中即认定为政策/官方数据（自动加星）
_LAB_OFFICIAL = [
    "国务院", "人民银行", "央行", "统计局", "人社部", "人力资源和社会保障部", "财政部",
    "住房和城乡建设部", "住建部", "发展改革委", "发改委", "金融监管总局", "银保监",
    "证监会", "民政部", "国家医保局", "医保局", "社科院", "中国社会科学院",
]
# 权威研究机构 / 国际组织（调查、报告类自动加星）
_LAB_AUTHORITY = [
    "IMF", "国际货币基金组织", "世界银行", "OECD", "经合组织", "CHFS", "CHARLS",
    "中国家庭金融调查", "西南财经大学", "北大", "北京大学", "清华", "清华大学",
    "人民大学", "中国人民大学", "麦肯锡", "贝莱德", "布鲁金斯", "社科院",
]
# 内容类型判定（顺序：政策 → 数据 → 研究 → 报道）
_LAB_POLICY_WORDS = ["政策", "通知", "意见", "办法", "条例", "规定", "规划", "改革",
                     "试点", "部署", "决定", "印发", "出台", "落地", "实施", "征求意见"]
_LAB_DATA_WORDS = ["数据", "统计", "公报", "调查", "指数", "报告显示", "发布", "测算",
                   "问卷", "普查", "抽样", "同比", "环比", "规模达"]
_LAB_RESEARCH_WORDS = ["研究", "论文", "学者", "实证", "观点", "教授", "课题组",
                       "白皮书", "研讨", "学术", "期刊", "实验", "机制"]
# 指标实体（P2 进阶：按指标筛选线索）
_LAB_IND_DICT = {
    "储蓄率": ["储蓄率", "储蓄倾向", "储蓄存款", "居民储蓄", "储蓄意愿"],
    "住房资产占比": ["住房资产占比", "房产占比", "住房资产占", "房产占家庭", "住房财富占",
                 "住房资产"],
    "参保率": ["参保率", "参保人数", "覆盖人数", "参保覆盖面", "参保比例", "参保扩面"],
    "养老金替代率": ["替代率", "养老金替代", "退休金替代"],
    "居民杠杆率": ["杠杆率", "负债率", "债务收入比"],
    "消费率": ["消费率", "消费倾向", "边际消费", "消费支出"],
    "金融素养指数": ["金融素养指数", "金融知识指数", "金融素养", "金融知识"],
    "风险偏好": ["风险偏好", "风险厌恶", "风险承受", "风险态度", "风险容忍"],
    "养老缴费": ["缴费", "缴存", "缴费基数", "缴费上限", "缴费年限", "税优额度"],
    "房贷利率": ["房贷利率", "住房贷款利率", "LPR", "按揭利率", "首付比例"],
    "风险认知": ["风险认知", "风险意识", "风险感知", "风险判断", "风险识别"],
    "家庭债务": ["家庭债务", "家庭负债", "住户部门债务", "居民债务", "房贷余额"],
    "养老资产": ["养老资产", "养老财富", "养老储备", "第三支柱资产", "个人养老金账户"],
    "预期寿命": ["预期寿命", "健康预期", "寿命延长"],
    "生育意愿": ["生育意愿", "生育率", "二孩", "三孩", "育儿成本"],
    "数字金融": ["数字金融", "数字普惠", "移动支付", "互联网理财", "数字信贷"],
}
# 海外信源 / 地域判定
_LAB_OV_SRC = ["路透", "reuters", "ft", "金融时报", "wsj", "华尔街日报", "bloomberg", "彭博",
               "nytimes", "纽约时报", "economist", "经济学人", "nikkei", "日经", "cnn", "bbc",
               "imf", "world bank", "世界银行"]
_LAB_OV_TITLE = ["美国", "欧洲", "欧元区", "日本", "英国", "德国", "法国", "全球", "海外",
                 "新兴市场", "美联储", "OECD", "IMF", "世界银行"]

_LAB_JUNK_RE = re.compile(
    r"^(更多|查看更多|浏览更多|点击更多|更多资讯|更多内容|全部新闻|进入专题|点击查看|查看详情|"
    r"首页|主页|登录|注册|退出|上一页|下一页|下载|详情|评论|广告|推广|栏目|频道|"
    r"editor'?s\s*picks?|most\s*popular|read\s*more|see\s*more)\b", re.I)
_LAB_DROP_RE = re.compile(
    r"(更多\s*[>》]|查看更多|浏览更多|点击查看更多|进入专题|查看全部|返回首页|"
    r"^\s*[\|｜·•\-—_]{2,}\s*$|^\s*\d+\s*$)")
# V8.0.16：定向检索会捞到营销稿/问答稿，按「研究价值」判废（宁可少一条，不放广告进来）
_LAB_AD_RE = re.compile(
    r"(哪家好|哪家保险|多少钱一年|值得买|划算吗|怎么买|如何购买|投保入口|保费测算|"
    r"免费领取|限时优惠|立即咨询|咨询热线|扫码|微信号|加微|代理招募|加盟|招商|"
    r"点击进入|点此|抢购|秒杀|直播带货|明星代言|产品发布会|开门红|爆款|榜单揭晓)", re.I)
# 投顾/荐股软文、课程题库、地方批次公示 —— 检索通道的高频噪声，全部拒收
_LAB_SPAM_RE = re.compile(
    r"(可以退款吗|能退费|退费|荐股|诊股|牛股|涨停|炒股软件|投顾|证券投资顾问|"
    r"金证|九方|巨丰|和信|顶点财经|华讯|亚商|"
    r"智投|三笔钱|理财课|训练营|网课|公开课|课全|课件|讲义|题库|\d+讲|"
    r"章节精选|考点|真题|报名入口|课程大纲|"
    r"(失能等级|护理需求|评估|评定|认定)(结果|结论)?公示|"
    r"拟定点|名单公示$|遴选公告|招标公告|比选公告|采购公告|"
    r"第[一二三四五六七八九十\d]+批)", re.I)
# 疑问式/猜测式标题（“养老金不涨了吗？”“什么时候公布？”）—— 不是事实，是流量稿
_LAB_ASK_RE = re.compile(r"([?？]\s*$|了吗|涨不涨|会不会|是不是|什么时候公布)")
# 机构宣传稿 / 股市快评 / 诈骗辟谣 / 卖方周报：检索通道里最占位的几类，按关键字判废
_LAB_PR_RE = re.compile(
    r"(分行|支行|农商行|村镇银行|营业部|绘就|答卷|新图景|大文章|获评|获颁|揭牌|"
    r"人才培[养训]|党建|清廉金融|金融文化|普及月|宣传月|"
    r"A股|港股|大盘|题材|行情|涨停|缩量|放量|北向资金|金股|选股|周报|晨会|策略会|"
    r"诈骗|获刑|判了|落网|谣言|辟谣|别轻信|织密|建章立制|保驾护航|深入贯彻|专题党课|"
    r"夜读|荐读|必读|心头爱|琳琅满目|"
    r"下乡|集中宣传|缴费提醒|倒计时|精准服务|股份有限公司|分公司|支公司|"
    r"我市|我县|我区|走进|"
    r"取得圆满成功|顺利举行|成功举办|拉开帷幕|"
    r"基金[^,，。]{0,10}[:：]|加配|配置正当时|布局正当时)", re.I)
# 机构英文简写开头（"CBCX:家庭负债压力…"）多是经纪商/平台软文
_LAB_BROKER_RE = re.compile(r"^[A-Za-z]{2,8}\s*[:：]")


def lab_db_path():
    return os.path.join(research_dir(), "科研线索库", _LAB_DB_NAME)


def _lab_conn():
    p = lab_db_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    c = sqlite3.connect(p, timeout=12)
    c.row_factory = sqlite3.Row
    try:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA busy_timeout=5000")
        c.execute("PRAGMA synchronous=NORMAL")
    except Exception:
        pass
    return c


def _lab_init():
    """建表 + 首次写入 5 套词库 / 5 个专题池 / 排除词（幂等，启动/每次请求都会快速过一次）"""
    if _LAB_READY[0]:
        return
    with _LAB_WLOCK:
        if _LAB_READY[0]:
            return
        c = _lab_conn()
        try:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS topics(
              id TEXT PRIMARY KEY, name TEXT NOT NULL, ord INTEGER DEFAULT 0,
              thr INTEGER DEFAULT 6, enabled INTEGER DEFAULT 1, builtin INTEGER DEFAULT 0,
              core TEXT DEFAULT '[]', ext TEXT DEFAULT '[]');
            CREATE TABLE IF NOT EXISTS leads(
              id TEXT PRIMARY KEY, topic TEXT, evkey TEXT, pre TEXT,
              title TEXT, url TEXT, src TEXT, cat TEXT,
              day TEXT, last_day TEXT, ts TEXT,
              score INTEGER DEFAULT 0, hits TEXT DEFAULT '[]', core_hits TEXT DEFAULT '[]',
              star INTEGER DEFAULT 0, kind TEXT DEFAULT 'news', region TEXT DEFAULT 'cn',
              inds TEXT DEFAULT '[]', summary TEXT DEFAULT '', note TEXT DEFAULT '',
              fav INTEGER DEFAULT 0, pool TEXT DEFAULT '', pool_auto INTEGER DEFAULT 0,
              links TEXT DEFAULT '[]', dup INTEGER DEFAULT 0,
              invalid INTEGER DEFAULT 0, chk TEXT DEFAULT '',
              created TEXT, updated TEXT);
            CREATE INDEX IF NOT EXISTS idx_leads_topic ON leads(topic, last_day);
            CREATE INDEX IF NOT EXISTS idx_leads_pre ON leads(topic, pre);
            CREATE INDEX IF NOT EXISTS idx_leads_star ON leads(star);
            CREATE INDEX IF NOT EXISTS idx_leads_fav ON leads(fav);
            CREATE INDEX IF NOT EXISTS idx_leads_pool ON leads(pool);
            CREATE TABLE IF NOT EXISTS pools(
              id TEXT PRIMARY KEY, name TEXT, desc TEXT, ord INTEGER DEFAULT 0,
              topic TEXT DEFAULT '', auto TEXT DEFAULT '[]', builtin INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
            CREATE TABLE IF NOT EXISTS snapshots(
              id TEXT PRIMARY KEY, item_id TEXT, kind TEXT DEFAULT 'lead', url TEXT,
              title TEXT, plain TEXT, sha256 TEXT, bytes INTEGER DEFAULT 0,
              created TEXT);
            CREATE INDEX IF NOT EXISTS idx_snap_item ON snapshots(item_id);
            """)
            # V8.1.38：lab_v41 会先建一套「候选题 topics」表（无 ord/core/ext），
            # 而主程序这里还要写旧词库列；全新库必须先补列，否则报
            # "table topics has no column named ord"。幂等，不影响线上已有库。
            for _sql in ("ALTER TABLE topics ADD COLUMN ord INTEGER DEFAULT 0",
                         "ALTER TABLE topics ADD COLUMN thr INTEGER DEFAULT 6",
                         "ALTER TABLE topics ADD COLUMN enabled INTEGER DEFAULT 1",
                         "ALTER TABLE topics ADD COLUMN builtin INTEGER DEFAULT 0",
                         "ALTER TABLE topics ADD COLUMN core TEXT DEFAULT '[]'",
                         "ALTER TABLE topics ADD COLUMN ext TEXT DEFAULT '[]'",
                         "ALTER TABLE topics ADD COLUMN name TEXT DEFAULT ''"):
                try:
                    c.execute(_sql)
                except Exception:
                    pass
            # V8.0.17：已读标记（老库补列，老线索一律视为未读，方便用户第一次过一遍）
            try:
                c.execute("ALTER TABLE leads ADD COLUMN read INTEGER DEFAULT 0")
            except Exception:
                pass
            n = c.execute("SELECT COUNT(*) FROM topics").fetchone()[0]
            if not n:
                for i, t in enumerate(_LAB_TOPICS_SEED):
                    c.execute("INSERT INTO topics(id,name,ord,thr,enabled,builtin,core,ext)"
                              " VALUES(?,?,?,?,1,1,?,?)",
                              (t["id"], t["name"], i, 6,
                               json.dumps(t["core"], ensure_ascii=False),
                               json.dumps(t["ext"], ensure_ascii=False)))
            n = c.execute("SELECT COUNT(*) FROM pools").fetchone()[0]
            if not n:
                for i, p in enumerate(_LAB_POOLS_SEED):
                    c.execute("INSERT INTO pools(id,name,\"desc\",ord,topic,auto,builtin)"
                              " VALUES(?,?,?,?,?,?,1)",
                              (p["id"], p["name"], p["desc"], i, p.get("topic") or "",
                               json.dumps(p.get("auto") or [], ensure_ascii=False)))
            if not c.execute("SELECT v FROM meta WHERE k='excl'").fetchone():
                c.execute("INSERT INTO meta(k,v) VALUES('excl',?)",
                          (json.dumps(_LAB_EXCL_SEED, ensure_ascii=False),))
            # 老库补英文词表（只补一次；之后用户手改的词库不会被覆盖）
            if not c.execute("SELECT v FROM meta WHERE k='seed_en_v1'").fetchone():
                for tid, en in _LAB_EN_SEED.items():
                    row = c.execute("SELECT core,ext FROM topics WHERE id=?", (tid,)).fetchone()
                    if not row:
                        continue
                    try:
                        core = json.loads(row[0] or "[]")
                        ext = json.loads(row[1] or "[]")
                    except Exception:
                        continue
                    core += [w for w in (en.get("core") or []) if w not in core]
                    ext += [w for w in (en.get("ext") or []) if w not in ext]
                    c.execute("UPDATE topics SET core=?,ext=? WHERE id=?",
                              (json.dumps(core, ensure_ascii=False),
                               json.dumps(ext, ensure_ascii=False), tid))
                c.execute("INSERT INTO meta(k,v) VALUES('seed_en_v1','1')")
            c.commit()
            _LAB_READY[0] = True
        finally:
            c.close()


def _lab_meta_get(k, default=""):
    _lab_init()
    c = _lab_conn()
    try:
        r = c.execute("SELECT v FROM meta WHERE k=?", (k,)).fetchone()
        return r[0] if r else default
    except Exception:
        return default
    finally:
        c.close()


def _lab_meta_set(k, v):
    with _LAB_WLOCK:
        c = _lab_conn()
        try:
            c.execute("INSERT INTO meta(k,v) VALUES(?,?)"
                      " ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))
            c.commit()
        finally:
            c.close()


def lab_excl_list():
    try:
        v = json.loads(_lab_meta_get("excl", "[]"))
        return [str(x).strip() for x in v if str(x).strip()]
    except Exception:
        return list(_LAB_EXCL_SEED)


def lab_excl_save(words):
    if not isinstance(words, list):
        return lab_excl_list()
    clean, seen = [], set()
    for w in words[:400]:
        w = str(w).strip()[:20]
        if w and w not in seen:
            seen.add(w)
            clean.append(w)
    _lab_meta_set("excl", json.dumps(clean, ensure_ascii=False))
    return clean


def lab_topic_list(with_counts=True):
    _lab_init()
    c = _lab_conn()
    out = []
    try:
        rows = c.execute("SELECT * FROM topics ORDER BY ord, name").fetchall()
        counts = {}
        if with_counts:
            for r in c.execute("SELECT topic, COUNT(*) n FROM leads GROUP BY topic").fetchall():
                counts[r["topic"]] = r["n"]
        for r in rows:
            try:
                core = json.loads(r["core"] or "[]")
            except Exception:
                core = []
            try:
                ext = json.loads(r["ext"] or "[]")
            except Exception:
                ext = []
            out.append({"id": r["id"], "name": r["name"], "ord": r["ord"],
                        "thr": int(r["thr"] or 6), "enabled": bool(r["enabled"]),
                        "builtin": bool(r["builtin"]), "core": core, "ext": ext,
                        "count": counts.get(r["id"], 0)})
    finally:
        c.close()
    return out


def lab_topic_get(tid):
    for t in lab_topic_list(False):
        if t["id"] == tid:
            return t
    return None


def _lab_words_clean(words, cap=200):
    out, seen = [], set()
    for w in (words or [])[:cap]:
        w = str(w).strip()
        if not w or w in seen:
            continue
        seen.add(w)
        out.append(w[:40])
    return out


def lab_topic_save(body):
    """新建 / 修改主题词库。name 必填；core/ext 接受数组或换行/顿号分隔的文本。"""
    _lab_init()
    tid = str(body.get("id") or "").strip()
    name = str(body.get("name") or "").strip()[:30]
    core = body.get("core")
    ext = body.get("ext")
    if isinstance(core, str):
        core = re.split(r"[\n,，、;；]+", core)
    if isinstance(ext, str):
        ext = re.split(r"[\n,，、;；]+", ext)
    core = _lab_words_clean(core or [])
    ext = _lab_words_clean(ext or [])
    if not name:
        return {"ok": False, "error": "分类名称不能为空"}
    if not core and not ext:
        return {"ok": False, "error": "至少填一个关键词"}
    try:
        thr = max(1, min(50, int(body.get("thr") or 6)))
    except Exception:
        thr = 6
    enabled = 1 if body.get("enabled", True) else 0
    with _LAB_WLOCK:
        c = _lab_conn()
        try:
            if tid:
                row = c.execute("SELECT id FROM topics WHERE id=?", (tid,)).fetchone()
                if not row:
                    return {"ok": False, "error": "分类不存在（可能已被删除）"}
                c.execute("UPDATE topics SET name=?,thr=?,enabled=?,core=?,ext=? WHERE id=?",
                          (name, thr, enabled, json.dumps(core, ensure_ascii=False),
                           json.dumps(ext, ensure_ascii=False), tid))
            else:
                tid = "u%x" % (int(time.time() * 1000) & 0xFFFFFFFF)
                if c.execute("SELECT 1 FROM topics WHERE id=?", (tid,)).fetchone():
                    tid = "u%x%x" % (int(time.time() * 1000) & 0xFFFFFFFF, os.getpid())
                mx = c.execute("SELECT MAX(ord) FROM topics").fetchone()[0] or 0
                c.execute("INSERT INTO topics(id,name,ord,thr,enabled,builtin,core,ext)"
                          " VALUES(?,?,?,?,?,0,?,?)",
                          (tid, name, int(mx) + 1, thr, enabled,
                           json.dumps(core, ensure_ascii=False),
                           json.dumps(ext, ensure_ascii=False)))
            c.commit()
        finally:
            c.close()
    return {"ok": True, "id": tid, "topics": lab_topic_list()}


def lab_topic_del(tid):
    _lab_init()
    t = lab_topic_get(tid)
    if not t:
        return {"ok": False, "error": "分类不存在"}
    with _LAB_WLOCK:
        c = _lab_conn()
        try:
            c.execute("DELETE FROM topics WHERE id=?", (tid,))
            c.execute("DELETE FROM leads WHERE topic=?", (tid,))
            c.commit()
        finally:
            c.close()
    return {"ok": True, "topics": lab_topic_list()}


def lab_pool_list():
    _lab_init()
    c = _lab_conn()
    out = []
    try:
        for r in c.execute("SELECT * FROM pools ORDER BY ord, name").fetchall():
            try:
                auto = json.loads(r["auto"] or "[]")
            except Exception:
                auto = []
            n = c.execute("SELECT COUNT(*) FROM leads WHERE pool=?", (r["id"],)).fetchone()[0]
            un = c.execute("SELECT COUNT(*) FROM leads WHERE COALESCE(pool,'')=''").fetchone()[0]
            out.append({"id": r["id"], "name": r["name"], "desc": r["desc"],
                        "topic": r["topic"], "auto": auto, "count": n,
                        "unassigned": un, "builtin": bool(r["builtin"])})
    finally:
        c.close()
    return out


def lab_pool_save(body):
    _lab_init()
    pid = str(body.get("id") or "").strip()
    name = str(body.get("name") or "").strip()[:60]
    desc = str(body.get("desc") or "").strip()[:240]
    topic = str(body.get("topic") or "").strip()
    auto = body.get("auto")
    if isinstance(auto, str):
        auto = re.split(r"[\n,，、;；]+", auto)
    auto = _lab_words_clean(auto or [])
    if not name:
        return {"ok": False, "error": "专题名称不能为空"}
    with _LAB_WLOCK:
        c = _lab_conn()
        try:
            if pid:
                c.execute("UPDATE pools SET name=?,desc=?,topic=?,auto=? WHERE id=?",
                          (name, desc, topic, json.dumps(auto, ensure_ascii=False), pid))
            else:
                pid = "q%x" % (int(time.time() * 1000) & 0xFFFFFFFF)
                mx = c.execute("SELECT MAX(ord) FROM pools").fetchone()[0] or 0
                c.execute("INSERT INTO pools(id,name,\"desc\",ord,topic,auto,builtin)"
                          " VALUES(?,?,?,?,?,?,0)",
                          (pid, name, desc, int(mx) + 1, topic,
                           json.dumps(auto, ensure_ascii=False)))
            c.commit()
        finally:
            c.close()
    return {"ok": True, "id": pid, "pools": lab_pool_list()}


def lab_pool_del(pid):
    _lab_init()
    with _LAB_WLOCK:
        c = _lab_conn()
        try:
            c.execute("DELETE FROM pools WHERE id=?", (pid,))
            c.execute("UPDATE leads SET pool='' WHERE pool=?", (pid,))
            c.commit()
        finally:
            c.close()
    return {"ok": True, "pools": lab_pool_list()}


# ---------------- 文本清洗 / 打分 / 标签 ----------------

# 繁简折叠表：Buzzing/FB 等港台信源常用繁体，词库是简体。
# 只覆盖研究词库里会出现的字，够用且零依赖（不做全文转换，避免误改专有名词）。
_LAB_T2S = {}
for _pair in ("養养 儲储 財财 務务 負负 債债 貸贷 產产 資资 險险 風风 為为 會会 與与 "
              "學学 際际 計计 齡龄 護护 醫医 統统 籌筹 費费 繳缴 給给 預预 調调 認认 "
              "帳账 戶户 傾倾 損损 厭厌 眾众 動动 機机 構构 參参 遲迟 長长 試试 點点 "
              "個个 樓楼 開开 盤盘 營营 銷销 團团 購购 優优 現现 發发 價价 漲涨 結结 "
              "從从 體体 規规 劃划 決决 惡恶 壽寿 銀银 國国 內内 貸贷 債债 萬万 億亿 "
              "業務 數據据 調查查 統計计 發佈布 頒布布 實施实 監管监 風險险 資產资 "
              "擴扩 縣县 鎮镇 鄉乡 農农 業业 匯汇 幣币 歐欧 亞亚 灣湾 臺台 網网 絡络 "
              "訊讯 報报 導导 讀读 題题 關关 鍵键 總总 現现 趨趋 勢势 數数 據据 顯显 "
              "學学 術术 雜杂 誌志 圖图 書书 館馆 與与 為为 個个 這这 說说 時时 間间 "
              "負債债 儲蓄储 養老养 保險险 養護护 醫保医 統籌筹 繳費缴 參保参 延遲迟 "
              "退休休 制度度 改革革 試點试 個人个 家庭庭 住房房 房價价 房產产 財富富 "
              "效應应 擠出挤 跨期期 配置置 消費费 槓桿杠 脆弱弱 認知认 偏差差 心理理 "
              "帳戶账 損失损 厭惡恶 框架架 從眾从 投資资 儲蓄储 動機动 金融融 素養养 "
              "風險险 偏好好 理財财 決策决 行為为 社會会 保障障 體系体 基本本 長期长 "
              "護理护 養老金金 替代代 率率 統籌筹 政策策 服務务 社保保 改革革").split():
    if len(_pair) == 2:
        _LAB_T2S[ord(_pair[0])] = _pair[1]


def _lab_fold(t):
    try:
        return str(t or "").translate(_LAB_T2S).lower()
    except Exception:
        return str(t or "").lower()


def lab_clean_title(t):
    """标题清洗：解实体、去栏目前缀、去导航残留。只做“轻清洗”，不改写原意。"""
    t = _html.unescape(str(t or "")).strip()
    t = re.sub(r"^[\s\-—|｜:：]+", "", t)
    t = re.sub(r"^[\s'\"‘’“”]+", "", t)
    # 聚合站常见的「'47'' 标题」「标题 101（阅读数）」编号/引号残留
    t = re.sub(r"^\d{1,4}[\s'\"‘’“”]{1,4}", "", t)
    t = re.sub(r"\s+\d{1,4}$", "", t)
    t = re.sub(r"^[\[【(（][^\]】)）]{1,12}[\]】)）]\s*", "", t)
    # 检索结果里的章节编号：「一、」「（三）」「1.」「2、」——不属于标题本身
    t = re.sub(r"^[\(（][一二三四五六七八九十\d]{1,3}[\)）]\s*", "", t)
    t = re.sub(r"^[一二三四五六七八九十]{1,2}[、\.．]\s*", "", t)
    t = re.sub(r"^\d{1,2}[、\.．]\s*", "", t)
    t = re.sub(r"\s+", " ", t)
    return t[:220]


def lab_title_ok(t):
    """前置清洗判定：导航目录、栏目标签、纯符号、“更多>>”这类一律不收。"""
    if not t or len(t) < 6:
        return False
    if _LAB_JUNK_RE.match(t) or _LAB_DROP_RE.search(t):
        return False
    if t.count("?") >= 3 or t.count("＋") >= 3:
        return False
    # 问卷/清单式长标题（“你对养老、托育、教育、医疗、就业…”）不是新闻事件，挡在线索池外
    if len(t) >= 45 and t.count("、") >= 4:
        return False
    # 营销稿/问答稿：检索结果里常混进来，研究价值为零
    if _LAB_AD_RE.search(t) or _LAB_BROKER_RE.match(t):
        return False
    # 泛问句（“发挥怎样的作用？”“扮演什么角色？”）：没有事实内核
    if re.search(r"(怎样的作用|什么角色|能做什么|该怎么办)", t):
        return False
    # 投顾软文、课程题库、地方批次公示：检索通道的高频噪声
    if _LAB_SPAM_RE.search(t):
        return False
    # 疑问/猜测式标题：只在带「吗/呢/涨/公布」时才判废，别误伤「一文读懂」这类解释稿
    if _LAB_ASK_RE.search(t) and any(k in t for k in ("吗", "呢", "涨", "公布", "多少")):
        return False
    # 机构宣传稿、股市快评、诈骗辟谣、卖方周报
    if _LAB_PR_RE.search(t):
        return False
    # 纯课程页（“行为金融学-中央财经大学”）
    if re.search(r"[-—－]\s*\S{0,10}(大学|学院|培训)\s*$", t):
        return False
    try:
        if _looks_garbled(t):
            return False
    except Exception:
        pass
    return True


def lab_norm_title(t):
    s = _lab_fold(t)
    s = re.sub(r"^[\[【(（][^\]】)）]{1,12}[\]】)）]", "", s)
    s = re.sub(r"[\s\u3000]+", "", s)
    s = re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", s)
    s = re.sub(r"^(重磅|独家|快讯|最新|刚刚|突发|热点|观察|深度|解读|聚焦|关注|图解)", "", s)
    return s[:60]


def _lab_bigrams(s):
    return set(s[i:i + 2] for i in range(max(0, len(s) - 1)))


def _lab_sim(a, b):
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    A, B = _lab_bigrams(a), _lab_bigrams(b)
    if not A or not B:
        return 0.0
    return len(A & B) / float(len(A | B))


def _lab_same_event(a, b):
    """同事件判定：前 4 字相同 + 较短标题有 80% 以上字符能被长标题覆盖。
    （媒体转发时常只删改「显示/记者/来源」等少量字，覆盖率比 Jaccard 更稳）"""
    if not a or not b:
        return False
    if a == b:
        return True
    if a[:4] != b[:4]:
        return False
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    matched = sum(x.size for x in sm.get_matching_blocks())
    return matched / float(min(len(a), len(b))) >= 0.80


def lab_score_title(title, topic):
    """强核心词 10 分、关联拓展词 4 分；同一词只计一次，封顶 50 分。"""
    tl = _lab_fold(title)
    score = 0
    hits, core_hits, ext_hits = [], [], []
    for w in (topic.get("core") or []):
        wl = str(w).lower()
        if wl and wl in tl:
            score += 10
            hits.append(w)
            core_hits.append(w)
    for w in (topic.get("ext") or []):
        wl = str(w).lower()
        if wl and wl in tl and w not in hits:
            score += 4
            hits.append(w)
            ext_hits.append(w)
    return min(score, 50), hits, core_hits, ext_hits


def lab_excl_hits(title, core_hits, words=None):
    """排除词判定。特例：命中「住房财富 / 房产财富效应」且标题含「房价」→ 放行。"""
    if not title:
        return []
    _t = _lab_fold(title)
    hit = [w for w in (words if words is not None else lab_excl_list())
           if w and _lab_fold(w) in _t]
    if not hit:
        return []
    if "房价" in title and (set(core_hits) & {"住房财富", "房产财富效应"}):
        return []
    return hit


def lab_classify(title, src):
    t = _lab_fold(title)
    s = _lab_fold(src)
    kind = "news"
    def _has(ws, text):
        return any(str(w).lower() in text for w in ws)

    if _has(_LAB_POLICY_WORDS, t) or _has(_LAB_OFFICIAL, t) or _has(_LAB_OFFICIAL, s):
        kind = "policy"
    if _has(_LAB_DATA_WORDS, t) and kind != "policy":
        kind = "data"
    elif _has(_LAB_RESEARCH_WORDS, t) and kind == "news":
        kind = "research"
    if _has(_LAB_DATA_WORDS, t) and kind == "policy" and not _has(
            ("通知", "意见", "办法", "条例", "印发", "出台"), t):
        kind = "data"
    star = 0
    if _has(_LAB_OFFICIAL, s) or _has(_LAB_OFFICIAL, t[:24]):
        star = 1
    elif _has(_LAB_AUTHORITY, s) or _has(_LAB_AUTHORITY, t):
        if _has(("调查", "研究", "报告", "数据", "实证", "白皮书", "测算"), t):
            star = 1
    if kind in ("policy", "data") and _has(_LAB_OFFICIAL, t):
        star = 1
    region = "cn"
    if _has(_LAB_OV_SRC, s) or _has(_LAB_OV_TITLE, t):
        region = "ov"
    inds = []
    for name, pats in _LAB_IND_DICT.items():
        if any(p.lower() in t.lower() for p in pats):
            inds.append(name)
    tags = []
    if star:
        tags.append("重点")
    tags.append(_LAB_KIND_LABEL.get(kind, "报道"))
    tags.append(_LAB_REGION_LABEL.get(region, "国内"))
    tags.extend(inds[:3])
    return kind, star, region, inds, tags


def lab_auto_summary(title, kind, core_hits, inds, star):
    """一句话摘要：先摘「事实内核」（带数字/主体的分句），再给研究用法提示。
    没配大模型时也能读：前半句说这条讲了什么，后半句说能怎么用。"""
    ind = "、".join((inds or [])[:2])
    segs = [x.strip() for x in re.split(r"[，,；;｜|。]", title) if len(x.strip()) >= 6]
    fact = ""
    for sgm in segs:                     # 优先带数字的分句：数据/时间点通常是研究入口
        if re.search(r"\d", sgm) and 6 <= len(sgm) <= 34:
            fact = sgm
            break
    if not fact and segs:
        fact = max(segs[:3], key=len)[:34]
    if not fact:
        fact = title[:34]
    lead = {"policy": "政策要点", "data": "数据点",
            "research": "研究观点"}.get(kind, "事件")
    tail = {"policy": "核对发布主体与生效时间，可直接补进政策时间线",
            "data": "可作典型事实/描述性统计，先确认样本口径与年份",
            "research": "可作文献综述或机制解释的引子，注意区分实证与作者评论"
            }.get(kind, "核对数据口径与发布时间，再决定用在论文哪一节")
    if ind:
        tail += "（涉及%s）" % ind
    elif star:
        tail += "（⭐权威来源，优先读）"
    # 短标题：摘要别把标题再抄一遍，直接给「这是什么 + 怎么用」
    if fact and fact in title and len(fact) >= len(title) - 6:
        return ("%s；%s" % (lead, tail))[:150]
    return ("%s：%s；%s" % (lead, fact, tail))[:150]


def _lab_pool_auto(title, pools=None):
    ft = _lab_fold(title)
    try:
        for p in (pools if pools is not None else lab_pool_list()):
            if any(k and _lab_fold(k) in ft for k in (p.get("auto") or [])):
                return p["id"]
    except Exception:
        pass
    return ""


# ---------------- 线索挖掘（清洗 → 打分 → 排除 → 去重 → 入库） ----------------

def _lab_mine_days():
    """按上次挖矿时间决定要补几天：首次 7 天，之后 N 天没开就补 N+2 天（上限 14 天）。"""
    last = _lab_meta_get("last_mine", "")
    if not last:
        return 7
    try:
        d0 = time.mktime(time.strptime(last[:10], "%Y-%m-%d"))
        gap = int((time.time() - d0) // 86400)
        return max(2, min(14, gap + 2))
    except Exception:
        return 2


# ---------------- V8.0.16：定向检索通道（热榜里没有学术/政策内容时的保底） ----------------
# 起因：热榜源（微博/头条/抖音）几乎不可能出现「家庭金融」「住房财富效应」这类词，
# 只靠缓存挖掘，晨报会长期空白。这里按每个词库的强核心词去新闻检索，把命中的标题
# 喂进同一条 清洗→打分→排除→去重→打标 管线，保证「宁缺毋滥」的前提下总有真线索。

_LAB_HARVEST_CACHE = {"day": "", "got": {}}      # 同一天同一个词不重复检索


# ---------------- V8.0.17：SciEngine 期刊检索（研究台专属通道，5 个词） ----------------
# 站点检索页是纯前端渲染，直接走它的检索接口（与热榜里的 econ_sci_* 同一个 p_sci 解析器）。
_LAB_SCI_TERMS = ["家庭经济", "行为经济", "养老金融", "住房财富", "养老保障体系"]
_LAB_SCI_CACHE = {"day": "", "got": {}}
_LAB_JR_CACHE = {"ts": 0.0, "rows": []}   # V8.0.22：期刊库通道（雷达期刊库 → 线索库）
_LAB_SCI_URL = "https://www.sciengine.com/plat/search?queryField_a="


def _lab_sciengine_rows(terms=None):
    """按 5 个研究词检索 SciEngine 期刊论文 → [(day, row)]，喂进同一条清洗/打分管线。
    当天结果内存缓存，30 分钟一轮后续零网络。"""
    today = time.strftime("%Y-%m-%d")
    if _LAB_SCI_CACHE["day"] != today:
        _LAB_SCI_CACHE["day"] = today
        _LAB_SCI_CACHE["got"] = {}
    lex = []
    for t in lab_topic_list(False):
        for w in (t.get("core") or []) + (t.get("ext") or []):
            if w and w not in lex:
                lex.append(w)
    all_terms = list(terms or _LAB_SCI_TERMS)

    def _fetch(term):
        if term in _LAB_SCI_CACHE["got"]:
            return term, _LAB_SCI_CACHE["got"][term]
        cand = []
        try:
            txt = _post_multipart(SCI_API, {"queryField_a": term, "page": "1",
                                            "size": "60"},
                                  "https://www.sciengine.com/search?queryField_a="
                                  + urllib.parse.quote(term))
            recs = ((json.loads(txt).get("data") or {}).get("records") or [])
            for r in recs:
                doi = (r.get("doi") or "").strip()
                if not doi:
                    continue
                kws = []
                for k in (r.get("keywordZhs") or []):
                    kws.append(k.get("keyword") if isinstance(k, dict) else str(k))
                date = ""
                try:
                    date = time.strftime("%Y-%m-%d",
                                         time.localtime(int(r.get("pubDate") or 0) / 1000))
                except Exception:
                    date = ""
                extra = " · ".join([x for x in ((r.get("journalTitleZh") or "").strip(),
                                                date[:7]) if x])
                cand.append({"title": (r.get("titleZh") or "").strip(),
                             "url": "https://www.sciengine.com/doi/" + doi,
                             "extra": extra or "期刊论文", "keywords": kws})
        except Exception as e:
            log("SciEngine 检索失败 %s: %r" % (term, e))
        _LAB_SCI_CACHE["got"][term] = cand
        return term, cand

    # V8.1.49：并发化——原来每词一次 HTTP + sleep(0.4) 串行；用 labWorkers(默认6) 路并发
    try:
        workers = int(CFG.settings.get("labWorkers") or 6)
    except Exception:
        workers = 6
    workers = max(1, min(workers, 12, len(all_terms) or 1))
    got = dict(_LAB_SCI_CACHE["got"])
    if all_terms:
        try:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(_fetch, term) for term in all_terms]
                for f in as_completed(futs):
                    try:
                        k, v = f.result()
                        got[k] = v
                    except Exception as e:
                        log("SciEngine 并发失败: %r" % (e,))
        except Exception as e:
            log("SciEngine 线程池异常（回退串行）: %r" % (e,))
            for term in all_terms:
                try:
                    k, v = _fetch(term)
                    got[k] = v
                except Exception:
                    pass

    rows, seen = [], set()
    for term in all_terms:
        for it in (got.get(term) or []):
            title = (it.get("title") or "").strip()
            url = (it.get("url") or "").strip()
            if not title or not url.startswith("http") or url in seen:
                continue
            # SciEngine 全文检索噪声很大（"家庭发展韧性"也会被"家庭经济"捞出来），
            # 只有标题或作者关键词真的含研究词 / 词库词，才算候选；其余交给词库打分。
            hay = title + " " + " ".join(it.get("keywords") or [])
            if term not in hay and not any(w and w in hay for w in lex):
                continue
            seen.add(url)
            extra = (it.get("extra") or "期刊").strip()
            rows.append((today, {
                "title": title, "url": url,
                "src": ("SciEngine · " + extra)[:40],
                "cat": "期刊", "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
            }))
    return rows


def _lab_journal_due():
    """V8.0.24 / V8.3.2：期刊是慢流，默认每周自动一次，不每日检索；
    日常以使用者自行检索为主。labJournalEvery=7 每周；=0 仅手动；=1 每天。"""
    try:
        raw = CFG.settings.get("labJournalEvery", 7)
        every = 7 if raw is None else int(raw)
    except Exception:
        every = 7
    if every <= 0:
        return False
    if every == 1:
        return True
    last = str(_lab_meta_get("last_journal_day", "") or "")[:10]
    if not last:
        return True
    try:
        d0 = time.mktime(time.strptime(last, "%Y-%m-%d"))
        d1 = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))
        return (d1 - d0) / 86400.0 >= every - 0.5
    except Exception:
        return True


def _lab_journal_rows(per=8, max_journals=60, ttl=None, force=False):
    """V8.0.22：把「选题雷达·期刊库」（26 本种子 + 经济期刊分类下的国内/国外期刊源）
    的最新文章标题喂进线索库管线。进程内缓存 ttl 秒，避免每轮挖矿都去抓几十本刊。
    V8.0.24：默认按周（ttl=7 天），force=True 强制重抓。"""
    now = time.time()
    if ttl is None:
        try:
            _ev = CFG.settings.get("labJournalEvery", 7)
            _ev = 7 if _ev is None else int(_ev)
            ttl = (max(3600, _ev * 86400) if _ev > 0 else 10 ** 9)
        except Exception:
            ttl = 7 * 86400
    if not force and _LAB_JR_CACHE["rows"] and now - _LAB_JR_CACHE["ts"] < ttl:
        return _LAB_JR_CACHE["rows"]
    try:
        cfg = _radar_load()
    except Exception as e:
        log("线索库期刊通道读配置失败: %r" % (e,))
        return []
    jobs = []
    for j in (cfg.get("journals") or []):
        if not j.get("enabled", True):
            continue
        sid = str(j.get("id") or "")
        # 检索通道（las / nstl / kd / sci）本就有专属通道，避免重复抓
        if any(sid.startswith("js_" + x) for x in _RADAR_SRC_SKIP_LAB):
            continue
        jobs.append(j)
    jobs = jobs[:max_journals]
    if not jobs:
        return []
    today = time.strftime("%Y-%m-%d")
    ts = time.strftime("%Y-%m-%d %H:%M:%S")
    rows, seen = [], set()

    def work(j):
        try:
            return j, _radar_feed(j, per), ""
        except Exception as e:
            return j, [], str(e)[:80]

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=6) as ex:
        for j, items, err in ex.map(work, jobs):
            for it in items:
                u = (it.get("url") or "").strip()
                t = (it.get("title") or "").strip()
                if not t or not u.startswith("http") or u in seen:
                    continue
                seen.add(u)
                rows.append((today, {"title": t, "url": u,
                                     "src": ("期刊 · " + (j.get("name") or ""))[:40],
                                     "cat": "期刊", "ts": ts}))
    _LAB_JR_CACHE["ts"] = now
    _LAB_JR_CACHE["rows"] = rows
    _lab_meta_set("last_journal_day", today)
    _lab_meta_set("last_journal_stat", json.dumps(
        {"day": today, "journals": len(jobs), "rows": len(rows), "ts": ts},
        ensure_ascii=False))
    log("线索库期刊通道：%d 本刊 / %d 条标题入管线" % (len(jobs), len(rows)))
    return rows


def _lab_fix_titles(limit=15):
    """补全被检索源截断的标题（以 ... / … 结尾）：抓原文页 og:title / <title> 回填。
    失败就保持原样——绝不把标题改坏；只处理带省略号的条目，成本可控。"""
    _lab_init()
    c = _lab_conn()
    try:
        rows = c.execute(
            "SELECT id,title,url FROM leads "
            "WHERE (title LIKE '%...' OR title LIKE '%…') AND url LIKE 'http%' LIMIT ?",
            (max(1, min(40, int(limit or 15))),)).fetchall()
    finally:
        c.close()
    fixed = 0
    for r in rows:
        url = r["url"] or ""
        try:
            h = http_text(url, timeout=10)
        except Exception:
            continue
        cand = ""
        m = re.search(r'<meta[^>]+(?:property|name)=["\']og:title["\'][^>]*content=["\']([^"\']{6,200})', h, re.I)
        if not m:
            m = re.search(r'<meta[^>]+content=["\']([^"\']{6,200})["\'][^>]*(?:property|name)=["\']og:title', h, re.I)
        if not m:
            m = re.search(r'<title[^>]*>([^<]{6,200})</title>', h, re.I)
        if m:
            cand = _html.unescape(m.group(1))
        cand = lab_clean_title(re.split(r"[|｜_]", cand)[0].strip())
        old = (r["title"] or "").rstrip(".… ")
        if not cand or len(cand) <= len(old) + 1:
            continue
        # 这里只做「补全已有线索的标题」，不再按入库规则判废：
        # 原文页标题常含「成功举办」这类宣传词，但线索本身已经过词库与排除词筛选。
        if len(cand) < 6 or not re.search(r"[\u4e00-\u9fa5A-Za-z]", cand):
            continue
        with _LAB_WLOCK:
            c2 = _lab_conn()
            try:
                c2.execute("UPDATE leads SET title=?, updated=? WHERE id=?",
                           (cand[:220], time.strftime("%Y-%m-%d %H:%M:%S"), r["id"]))
                c2.commit()
                fixed += 1
            finally:
                c2.close()
        log("线索标题补全：%s → %s" % (old[:28], cand[:50]))
    return fixed


def _lab_harvest_terms(topic, n=2):
    """挑检索词：按用户词库里的顺序取强核心词（她自己把最重要的写在前面）。"""
    core = [w for w in (topic.get("core") or []) if 3 <= len(w) <= 14]
    if not core:
        core = [w for w in (topic.get("ext") or []) if 3 <= len(w) <= 14]
    out = []
    for w in core:
        if w not in out:
            out.append(w)
        if len(out) >= max(1, min(4, int(n or 2))):
            break
    return out


def _lab_harvest_rows(topics, per_topic=2, pages=1, gap=0.6):
    """按词库核心词做新闻检索 → 返回 [(day, row)]，结构与标题缓存行一致。
    V8.1.49：并发化——原来 5方向×3词 串行 15 次请求+每次 sleep(0.6) 要 20s+，
    是「AI科研工作慢/提取慢」的主因。改为按 term 用 labWorkers(默认6) 路并发，
    只抓缓存里没有的词；命中缓存的零网络。礼貌间隔保留但只在并发槽里 sleep。"""
    today = time.strftime("%Y-%m-%d")
    if _LAB_HARVEST_CACHE["day"] != today:
        _LAB_HARVEST_CACHE["day"] = today
        _LAB_HARVEST_CACHE["got"] = {}
    # 收集所有待检索词（去重且保序）
    terms = []
    for t in topics:
        for term in _lab_harvest_terms(t, per_topic):
            if term not in terms:
                terms.append(term)

    def _fetch(key):
        if key in _LAB_HARVEST_CACHE["got"]:
            return key, _LAB_HARVEST_CACHE["got"][key]
        cand = []
        for pg in range(1, max(1, pages) + 1):
            try:
                u = ("https://news.so.com/ns?q=" + urllib.parse.quote(key) +
                     "&pn=%d" % pg)
                cand.extend(p_360news(u) or [])
            except Exception as e:
                log("线索检索失败 %s: %r" % (key, e))
            if gap:
                time.sleep(gap)
        _LAB_HARVEST_CACHE["got"][key] = cand
        return key, cand

    try:
        workers = int(CFG.settings.get("labWorkers") or 6)
    except Exception:
        workers = 6
    workers = max(1, min(workers, 12, len(terms) or 1))
    got = dict(_LAB_HARVEST_CACHE["got"])
    if terms:
        try:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(_fetch, key) for key in terms]
                for f in as_completed(futs):
                    try:
                        k, v = f.result()
                        got[k] = v
                    except Exception as e:
                        log("线索检索并发失败: %r" % (e,))
        except Exception as e:
            log("线索检索线程池异常（回退串行）: %r" % (e,))
            for key in terms:
                try:
                    k, v = _fetch(key)
                    got[k] = v
                except Exception:
                    pass

    rows, seen = [], set()
    for t in topics:
        for term in _lab_harvest_terms(t, per_topic):
            for it in (got.get(term) or []):
                title = (it.get("title") or "").strip()
                url = (it.get("url") or "").strip()
                if not title or not url.startswith("http"):
                    continue
                if url in seen:
                    continue
                seen.add(url)
                rows.append((today, {
                    "title": title, "url": url,
                    "src": (it.get("extra") or "新闻检索")[:40],
                    "cat": "检索", "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                }))
    return rows


# ==================== V8.0.21 可信层 + 可引层 ====================
# 字段有名有姓（tier）/ 原文快照（snapshots）/ 引文卡（GB/T 7714 + APA）/ 0 值三态机

_TIER_LEGEND = (
    "T1 部委/央行/统计局等官网原文 ｜ T2 主流财经媒体原创 ｜ "
    "T3 地方媒体或转载 ｜ T4 聚合号/自媒体（仅参考）")

_TIER_RULES = [
    ("T1", (".gov.cn", ".gov", "pbc.gov.cn", "stats.gov.cn", "mohrss.gov.cn",
            "mof.gov.cn", "ndrc.gov.cn", "cdek.org.cn")),
    ("T2", ("财新", "第一财经", "经济观察", "21世纪经济报道", "证券时报", "中国证券报",
            "上海证券报", "金融时报", "每日经济新闻", "澎湃", "界面", "财经", "新华社",
            "人民日报", "央视", "光明网", "中新", "工人日报", "中国青年报", "经济日报")),
    ("T4", ("百家号", "搜狐号", "网易号", "头条号", "快照", "自媒体", "百家", "头条")),
]

def _tier_of(url="", src=""):
    """来源层级 T1–T4：域名规则 + 媒体名规则，猜不出按 T3。"""
    u = (url or "").lower()
    s = src or ""
    for t, keys in _TIER_RULES:
        for k in keys:
            if k in u or k in s:
                return t
    if any(k in s for k in ("网", "日报", "晚报", "时报", "周刊", "电台", "电视台")):
        return "T3"
    return "T3"

def _snap_strip_html(html):
    """HTML → 纯文本：去 script/style，块级标签换行。只存首 12000 字（版权边界：本地私有存档）。"""
    html = re.sub(r"(?is)<(script|style|noscript|svg|iframe)[^>]*>.*?</\1>", " ", html)
    html = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</h[1-6]>|</tr>", "\n", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    import html as _h
    try:
        text = _h.unescape(text)
    except Exception:
        pass
    lines = [ln.strip() for ln in text.split("\n")]
    lines = [ln for ln in lines if ln]
    return "\n".join(lines)[:12000]

def _snap_fetch(url, timeout=8):
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept": "text/html,application/xhtml+xml"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read(400000)
        ct = resp.headers.get("Content-Type", "") or ""
    charset = "utf-8"
    m = re.search(r"charset=([\w\-]+)", ct)
    if m:
        charset = m.group(1)
    elif raw[:2000].lower().find(b"charset=gb") >= 0:
        charset = "gb18030"
    try:
        html = raw.decode(charset, errors="replace")
    except Exception:
        html = raw.decode("utf-8", errors="replace")
    return raw, html

def _snap_save(kind, item_id, url, title=""):
    """入库即存：抓正文纯文本 + sha256 去重。返回快照 id 或 None。仅本地私有存档。"""
    if not url or not str(url).startswith("http"):
        return None
    try:
        raw, html = _snap_fetch(url)
        plain = _snap_strip_html(html)
        if len(plain) < 40:
            return None
        sha = hashlib.sha256(raw).hexdigest()
        c = _lab_conn()
        try:
            dup = c.execute("SELECT id FROM snapshots WHERE sha256=? LIMIT 1", (sha,)).fetchone()
            if dup:
                c.execute("UPDATE snapshots SET item_id=? WHERE id=?", (item_id, dup["id"]))
                c.commit()
                return dup["id"]
            sid = hashlib.md5(("snap|" + item_id + "|" + sha).encode("utf-8")).hexdigest()[:16]
            c.execute("INSERT OR IGNORE INTO snapshots(id,item_id,kind,url,title,plain,sha256,"
                      "bytes,created) VALUES(?,?,?,?,?,?,?,?,?)",
                      (sid, item_id, kind, url, (title or "")[:200], plain, sha,
                       len(raw), time.strftime("%Y-%m-%d %H:%M:%S")))
            c.commit()
            return sid
        finally:
            c.close()
    except Exception:
        return None

def _snap_save_bg(entries):
    """后台线程给新线索存快照（每轮最多 8 条，防止拖慢挖矿）。"""
    def _run():
        for kind, iid, url, title in entries[:8]:
            _snap_save(kind, iid, url, title)
    try:
        th = threading.Thread(target=_run, daemon=True)
        th.start()
    except Exception:
        pass

def _snap_map(item_ids):
    """一批线索的快照状态：{item_id: 'ok'|'missing'} + 快照时间。"""
    out = {}
    if not item_ids:
        return out
    c = _lab_conn()
    try:
        qs = ",".join("?" * min(len(item_ids), 400))
        for r in c.execute("SELECT item_id, MAX(created) mc FROM snapshots WHERE item_id IN (%s) "
                           "GROUP BY item_id" % qs, list(item_ids)[:400]).fetchall():
            out[r["item_id"]] = {"status": "ok", "created": r["mc"]}
    except Exception:
        pass
    finally:
        c.close()
    for iid in item_ids:
        if iid not in out:
            out[iid] = {"status": "missing", "created": ""}
    return out

def lab_snapshot_get(item_id, refetch=False):
    """读取原文快照；没有则尝试现抓一次（链接已死就明确报缺失）。"""
    _lab_init()
    c = _lab_conn()
    try:
        row = c.execute("SELECT * FROM snapshots WHERE item_id=? ORDER BY created DESC LIMIT 1",
                        (item_id,)).fetchone()
        lead = c.execute("SELECT title,url,src FROM leads WHERE id=?", (item_id,)).fetchone()
    finally:
        c.close()
    if row and not refetch:
        return {"ok": True, "found": True, "plain": row["plain"],
                "created": row["created"], "bytes": row["bytes"] or 0,
                "title": row["title"] or (lead["title"] if lead else "")}
    url = lead["url"] if lead else ""
    sid = _snap_save("lead", item_id, url, lead["title"] if lead else "")
    if sid:
        c2 = _lab_conn()
        try:
            row = c2.execute("SELECT * FROM snapshots WHERE id=?", (sid,)).fetchone()
        finally:
            c2.close()
        return {"ok": True, "found": True, "plain": row["plain"],
                "created": row["created"], "bytes": row["bytes"] or 0,
                "title": row["title"]}
    return {"ok": True, "found": False,
            "error": "快照缺失：入库时未能存档，且当前抓取失败（原文可能已失效）",
            "title": lead["title"] if lead else ""}

def _cite_missing(**fields):
    return [k for k, v in fields.items() if not v]

def lab_cite(kind, item_id):
    """引文卡：GB/T 7714-2015 + APA 7 双格式；缺字段显式占位〔佚名〕〔卷期待补〕，不静默省略。
    附带一条规则拼装的「综述句」（默认待核，不使用模型，杜绝幻觉）。"""
    _lab_init()
    today = time.strftime("%Y-%m-%d")
    c = _lab_conn()
    try:
        if kind == "doc":
            row = c.execute("SELECT * FROM radar_items WHERE id=?", (item_id,)).fetchone()
        else:
            row = c.execute("SELECT * FROM leads WHERE id=?", (item_id,)).fetchone()
    finally:
        c.close()
    if not row:
        return {"ok": False, "error": "条目不存在"}
    d = dict(row)
    missing = []
    if kind == "doc":
        title = d.get("title") or ""
        journal = d.get("journal") or ""
        year = ""
        m = re.search(r"(20\d{2})", d.get("pub") or "")
        if m:
            year = m.group(1)
        if not year:
            m = re.search(r"(20\d{2})", d.get("created") or "")
            year = m.group(1) if m else ""
        doi = d.get("doi") or ""
        url = d.get("url") or ""
        missing = _cite_missing(author="佚名占位", title=title, journal=journal, year=year,
                                doi=doi)
        if not doi:
            missing.append("DOI")
        missing.append("卷期")
        missing.append("页码")
        gbt = ("%s. %s[J]. %s, %s〔卷期待补〕. %s." %
               ("〔佚名〕", title, journal, year,
                ("https://doi.org/" + doi) if doi else (url + "（访问日期 %s）" % today)))
        apa = ("%s. (%s). %s. %s%s%s." %
               ("〔佚名〕", year, title, journal,
                (". https://doi.org/" + doi) if doi else (". Retrieved from " + url),
                ""))
        x, y = (d.get("vpair") or "").split("↔", 1) if "↔" in (d.get("vpair") or "") else ("", "")
        if x and y:
            parts = ["已有研究"]
            if d.get("context"):
                parts.append("以%s为情境" % d["context"])
            if d.get("method"):
                parts.append("采用%s" % d["method"])
            parts.append("考察了%s与%s的关系（%s，%s）〔待核：请对照原文确认方向与显著性〕"
                         % (x.strip(), y.strip(), "〔佚名〕", year))
            sentence = "".join(parts)
        else:
            sentence = "%s发表于《%s》（%s）〔待核〕" % (title, journal or "〔刊名待补〕", year)
        head = "〔文献引文 · 部分字段缺失已标注〕"
    else:
        title = d.get("title") or ""
        pub = d.get("src") or ""
        if pub.startswith("期刊 · "):      # V8.0.22：期刊通道入库的线索，引文里只留刊名
            pub = pub[len("期刊 · "):]
        day = d.get("day") or ""
        url = d.get("url") or ""
        missing = _cite_missing(title=title, pub=pub, day=day, url=url)
        if not pub:
            missing.append("发布主体")
        gbt = ("%s. %s[EB/OL]. (%s)[%s]. %s." %
               (pub or "〔佚名〕", title, day or "〔日期待补〕", today, url))
        y, mo = day[:4], ""
        m = re.match(r"20\d{2}-(\d{2})", day)
        if m:
            mo = m.group(1)
        apa = ("%s. (%s%s). %s. %s" %
               (pub or "〔佚名〕", y, ("，" + mo + "月") if mo else "",
                title, "取自 " + url))
        tier = _tier_of(url, pub)
        star = "⭐" if d.get("star") else ""
        pub_disp = pub if pub and pub not in ("新闻检索", "检索", "SciEngine", "期刊检索") else ""
        if pub_disp:
            sentence = ("%s年%s月，%s%s：%s。〔待核：事实请对照原文快照确认〕"
                        % (y, mo or "", pub_disp, star, title))
        else:
            sentence = ("%s年%s月：%s%s。〔待核：事实请对照原文快照确认〕"
                        % (y, mo or "", star, title))
        head = "〔新闻/政策引文〕"
    return {"ok": True, "kind": kind, "gbt": gbt, "apa": apa, "missing": missing,
            "sentence": sentence, "head": head, "visited": today}

def _zero_state(scanned=0, added=0, excluded=0, low=0, total=-1, fail=0, not_ready=False):
    """0 值三态机：FETCH_FAIL → FILTERED_ALL → NO_CONTENT → NOT_READY。任何 0 必须带 state。"""
    if not_ready or total == 0:
        return {"state": "NOT_READY",
                "text": "尚无数据：请先跑「立即匹配」，或到「规则配置」确认词库与期刊源已启用"}
    if added > 0:
        return {"state": "OK", "text": ""}
    if fail > 0 and scanned == 0:
        return {"state": "FETCH_FAIL",
                "text": "今日 0 条：%d 个源抓取失败，没有可匹配的内容" % fail,
                "fail": fail}
    if scanned > 0 and (excluded > 0 or low > 0):
        return {"state": "FILTERED_ALL",
                "text": "今日 0 条：抓到 %d 条，全部被规则处理（排除词拦截 %d、低分丢弃 %d）"
                        % (scanned, excluded, low),
                "scanned": scanned, "excluded": excluded, "low": low}
    if scanned == 0:
        return {"state": "FETCH_FAIL",
                "text": "今日 0 条：本轮没有抓到任何可匹配的标题（抓取可能失败）"}
    return {"state": "NO_CONTENT",
            "text": "今日 0 条：已扫描 %d 条，确认无新内容（下次抓取见后台计划）" % scanned}

def lab_mine(days=0, force=False, max_rows=20000, harvest=None):
    """把最近 days 天的标题缓存跑一遍词库，写入线索库。幂等：重复跑只补新条目。
    harvest=True 时额外按核心词做新闻检索（热榜源喂不饱科研词库时的保底通道）。"""
    _lab_init()
    if not days or days < 1:
        days = _lab_mine_days()
    t0 = time.time()
    topics = [t for t in lab_topic_list(False) if t["enabled"]]
    if not topics:
        return {"ok": True, "added": 0, "merged": 0, "scanned": 0,
                "msg": "没有启用的匹配词库"}
    if harvest is None:
        harvest = bool(CFG.settings.get("labHarvest", True))
    rows = _tl_read_days(days)[-max_rows:]
    hrows, srows, jrows = [], [], []   # V8.0.27：jrows/jdue 提到外层——harvest=False 时返回值统计也要用
    jdue = False
    if harvest:
        try:
            hrows = _lab_harvest_rows(topics, int(CFG.settings.get("labHarvestN") or 3))
        except Exception as e:
            log("定向检索异常: %r" % (e,))
        try:
            srows = _lab_sciengine_rows()
        except Exception as e:
            log("期刊检索异常: %r" % (e,))
        jrows, jdue = [], False
        if CFG.settings.get("labJournals", True):
            try:
                jdue = _lab_journal_due()          # V8.0.24：期刊按周推，不到期不抓
                if jdue:
                    jrows = _lab_journal_rows(force=True)
            except Exception as e:
                log("期刊库通道异常: %r" % (e,))
        rows = hrows + jrows + srows + rows   # 检索结果排前面：同样的事件优先用检索到的信源打底
    excl_words = lab_excl_list()          # 一次读出，循环内不再开库（否则 2500 行会慢 50 倍）
    pools_all = lab_pool_list()
    added = merged = skipped_excl = skipped_low = 0
    scanned = 0
    new_ids = []          # V8.0.21：本轮新入库的线索 → 后台存原文快照
    ex_samples = []       # 被排除词拦掉的样本（供「是否误伤」抽查）
    low_samples = []      # 低分丢弃的样本
    seen_batch = set()
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    today = time.strftime("%Y-%m-%d")
    with _LAB_WLOCK:
        c = _lab_conn()
        try:
            for day, row in rows:
                raw = row.get("title") or ""
                title = lab_clean_title(raw)
                if not lab_title_ok(title):
                    continue
                url = str(row.get("url") or "").strip()
                if not url or not url.startswith("http"):
                    continue
                scanned += 1
                norm = lab_norm_title(title)
                if not norm:
                    continue
                # 前置排除：命中排除词且不属于「住房财富 + 房价」特例 → 整条丢弃（不进任何主题）
                _ex = [w for w in excl_words if w and w in title]
                if _ex and not ("房价" in title and
                                ("住房财富" in title or "房产财富效应" in title)):
                    skipped_excl += 1
                    if len(ex_samples) < 3:
                        ex_samples.append({"title": title[:80], "why": "命中排除词：" + "、".join(_ex[:2])})
                    continue
                src = str(row.get("src") or "")[:40]
                cat = str(row.get("cat") or "")[:40]
                ts = str(row.get("ts") or "")[:19]
                # V8.0.25 [43] 源级黑名单：券商专利稿、基金营销稿不入研究线索
                # （判据写进通道：专利公示 / 券商研报 / 基金营销，不误伤「中国证券报」这类权威媒体）
                if (re.search(r"申请.{0,10}专利|专利号|专利公示|路演|策略会|基金发行|产品说明书|认购|赎回|业绩比较基准", title)
                        or re.search(r"专利|券商研报", src)):
                    skipped_excl += 1
                    if len(ex_samples) < 3:
                        ex_samples.append({"title": title[:80], "why": "源级黑名单（券商/基金营销/专利稿）"})
                    continue
                # V8.0.16：一条线索只归到「得分最高的词库」，否则同一条新闻会在几个分类里重复出现
                _best_id, _best_s = "", 0
                for _t in topics:
                    _s2 = lab_score_title(title, _t)[0]
                    if _s2 > _best_s:
                        _best_id, _best_s = _t["id"], _s2
                for t in topics:
                    if t["id"] != _best_id:
                        continue
                    score, hits, core_hits, _ext = lab_score_title(title, t)
                    if score <= 0:
                        continue
                    if score < int(t.get("thr") or 6):
                        skipped_low += 1
                        if len(low_samples) < 3:
                            low_samples.append({"title": title[:80], "why": "得分 %d 低于阈值 %d" % (score, int(t.get("thr") or 6))})
                        continue
                    if lab_excl_hits(title, core_hits, excl_words):
                        skipped_excl += 1
                        if len(ex_samples) < 3:
                            ex_samples.append({"title": title[:80], "why": "命中排除词（二次校验）"})
                        continue
                    bk = t["id"] + "|" + norm
                    if bk in seen_batch:
                        continue
                    seen_batch.add(bk)
                    pre = norm[:8]
                    # 去重：同主题、近 7 天，先按前 4 字缩小范围，再用序列相似度 ≥0.78 合并
                    cand, self_hit = None, False
                    for r in c.execute(
                            "SELECT id,title,evkey,links,dup,score,star,url,src,day,last_day,"
                            "hits,core_hits,inds "
                            "FROM leads WHERE topic=? AND last_day>=? "
                            "ORDER BY last_day DESC LIMIT 120",
                            (t["id"], _lab_day_shift(today, -7))).fetchall():
                        ev = r["evkey"] or ""
                        if r["url"] == url and ev == norm:
                            cand, self_hit = r, True      # 同一条新闻重复跑：跳过，不重复计数
                            break
                        if _lab_same_event(norm, ev):
                            cand = r
                            break
                    kind, star, region, inds, tags = lab_classify(title, src)
                    summary = lab_auto_summary(title, kind, core_hits, inds, star)
                    if cand is not None and self_hit:
                        continue
                    if cand is not None:
                        try:
                            links = json.loads(cand["links"] or "[]")
                        except Exception:
                            links = []
                        # 清掉历史版本可能写进去的「自己」（同 url），避免看起来像重复来源
                        _ls, _seen = [], set()
                        for l in links:
                            if not isinstance(l, dict):
                                continue
                            u = l.get("url") or ""
                            if not u or u == cand["url"] or u in _seen:
                                continue
                            _seen.add(u)
                            _ls.append(l)
                        links = _ls
                        if any((l.get("url") == url) for l in links):
                            continue          # 这个来源已经并过，不用再改
                        if not links:
                            links = [{"url": cand["url"], "src": cand["src"] or "",
                                      "day": cand["day"] or "",
                                      "title": (cand["title"] or "")[:120]}]
                        links.append({"url": url, "src": src, "day": day, "title": title[:120]})
                        # 命中词/指标取并集，分数取较大值（同一事件后续报道可能补充新标签）
                        def _uni(a, b):
                            try:
                                old = json.loads(cand[a] or "[]")
                            except Exception:
                                old = []
                            return json.dumps(list(dict.fromkeys(
                                [str(x) for x in old] + [str(x) for x in b])),
                                ensure_ascii=False)
                        c.execute("UPDATE leads SET links=?, dup=?, score=MAX(score,?), "
                                  "star=MAX(star,?), last_day=MAX(last_day,?), "
                                  "hits=?, core_hits=?, inds=?, updated=? WHERE id=?",
                                  (json.dumps(links[-12:], ensure_ascii=False),
                                   max(int(cand["dup"] or 0), len(links) - 1),
                                   score, star, day,
                                   _uni("hits", hits), _uni("core_hits", core_hits),
                                   _uni("inds", inds),
                                   now, cand["id"]))
                        merged += 1
                        continue
                    lid = hashlib.md5((t["id"] + "|" + day + "|" + norm).encode("utf-8")).hexdigest()[:16]
                    pool = _lab_pool_auto(title, pools_all)
                    c.execute(
                        "INSERT OR IGNORE INTO leads(id,topic,evkey,pre,title,url,src,cat,"
                        "day,last_day,ts,score,hits,core_hits,star,kind,region,inds,summary,"
                        "pool,pool_auto,links,created,updated) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (lid, t["id"], norm, pre, title[:200], url, src, cat,
                         day, day, ts, score,
                         json.dumps(hits, ensure_ascii=False),
                         json.dumps(core_hits, ensure_ascii=False),
                         star, kind, region,
                         json.dumps(inds, ensure_ascii=False), summary,
                         pool, 1 if pool else 0, "[]", now, now))
                    added += 1
                    new_ids.append((lid, url, title))
            # 兜底清洗：早期版本入库的清单式长标题 / 导航文字，这一轮顺手剔除；
            # 同时把历史版本误写进 links 的「自己」去掉，dup 按真实来源数重算
            try:
                for r in c.execute("SELECT id,title,url,links,dup,summary,inds,core_hits,"
                                   "kind,star FROM leads").fetchall():
                    if not lab_title_ok(r["title"]):
                        c.execute("DELETE FROM leads WHERE id=?", (r["id"],))
                        continue
                    # 旧版模板摘要（“议题跟踪：…”）换成新的「事实内核 + 用法」写法
                    _old = (r["summary"] or "")
                    if _old.startswith(("议题跟踪：", "政策/官方动态：", "数据类线索：",
                                        "研究观点：")):
                        try:
                            _inds = json.loads(r["inds"] or "[]")
                        except Exception:
                            _inds = []
                        c.execute("UPDATE leads SET summary=? WHERE id=?",
                                  (lab_auto_summary(r["title"], r["kind"] or "news",
                                                    [], _inds, bool(r["star"])), r["id"]))
                    try:
                        ls = json.loads(r["links"] or "[]")
                    except Exception:
                        ls = []
                    clean, _seen = [], set()
                    for l in ls:
                        if not isinstance(l, dict):
                            continue
                        u = l.get("url") or ""
                        if not u or u == r["url"] or u in _seen:
                            continue
                        _seen.add(u)
                        clean.append(l)
                    if clean != ls:
                        c.execute("UPDATE leads SET links=?, dup=? WHERE id=?",
                                  (json.dumps(clean, ensure_ascii=False),
                                   max(0, len(clean) - 1), r["id"]))
            except Exception:
                pass
            c.commit()
        finally:
            c.close()
    try:
        _lab_fix_titles(8)
    except Exception as e:
        log("标题补全异常: %r" % (e,))
    _lab_meta_set("last_mine", now)
    _lab_meta_set("last_mine_stat", json.dumps(
        {"added": added, "merged": merged, "scanned": scanned, "harvest": len(hrows),
         "sci": len(srows), "days": days, "ms": int((time.time() - t0) * 1000),
         "exSamples": ex_samples, "lowSamples": low_samples},
        ensure_ascii=False))
    if new_ids:
        _snap_save_bg([("lead", iid, url, title) for iid, url, title in new_ids])
    log("科研线索库：扫描 %d 条（新闻检索 %d / 期刊检索 %d），新增 %d，合并 %d，排除词拦截 %d，低分丢弃 %d（%dms）"
        % (scanned, len(hrows), len(srows), added, merged, skipped_excl, skipped_low,
           int((time.time() - t0) * 1000)))
    return {"ok": True, "added": added, "merged": merged, "scanned": scanned,
            "harvest": len(hrows), "sci": len(srows), "journals": len(jrows),
            "journalRun": bool(jdue),
            "excluded": skipped_excl, "low": skipped_low,
            "ms": int((time.time() - t0) * 1000)}


def _lab_day_shift(day, delta):
    try:
        t = time.mktime(time.strptime(day, "%Y-%m-%d")) + delta * 86400
        return time.strftime("%Y-%m-%d", time.localtime(t))
    except Exception:
        return day


# ---------------- 线索查询 / 更新 / 统计 ----------------

def _lab_row_out(r, names=None):
    d = dict(r)
    for k in ("hits", "core_hits", "inds", "links"):
        try:
            d[k] = json.loads(d.get(k) or "[]")
        except Exception:
            d[k] = []
    for k in ("star", "fav", "invalid", "pool_auto", "read"):
        d[k] = bool(d.get(k))
    d["kindLabel"] = _LAB_KIND_LABEL.get(d.get("kind"), "报道")
    d["regionLabel"] = _LAB_REGION_LABEL.get(d.get("region"), "国内")
    d["tier"] = _tier_of(d.get("url") or "", d.get("src") or "")   # V8.0.21：T1–T4
    if names is not None:
        d["topicName"] = names.get(d.get("topic"), d.get("topic") or "")
    return d


def lab_query(topic="", pool=None, star=None, fav=None, q="", day="", days=0,
              kind="", ind="", limit=80, offset=0, invalid=None, order="smart", unread=False):
    """线索查询。pool: None=全部 / ''=待归档 / 具体 id；star/fav: True 只看；days>0 只看近 N 天。"""
    _lab_init()
    names = {t["id"]: t["name"] for t in lab_topic_list(False)}
    where, args = ["1=1"], []
    if topic and topic not in ("__all", "*"):
        where.append("topic=?")
        args.append(topic)
    if pool is not None:
        if pool == "":
            where.append("COALESCE(pool,'')=''")
        else:
            where.append("pool=?")
            args.append(pool)
    if star:
        where.append("star=1")
    if fav:
        where.append("fav=1")
    if unread:
        where.append("COALESCE(read,0)=0")
    if invalid is not None:
        where.append("invalid=?")
        args.append(1 if invalid else 0)
    if q:
        where.append("(title LIKE ? OR summary LIKE ? OR note LIKE ?)")
        like = "%" + str(q)[:60] + "%"
        args.extend([like, like, like])
    if day:
        where.append("day=?")
        args.append(day)
    if days and not day:
        where.append("last_day>=?")
        args.append(_lab_day_shift(time.strftime("%Y-%m-%d"), -int(days)))
    if kind:
        where.append("kind=?")
        args.append(kind)
    if ind:
        where.append("inds LIKE ?")
        args.append('%"%s"%' % str(ind)[:20])
    sql_order = {
        "new": "day DESC, star DESC, score DESC",
        "score": "score DESC, star DESC, day DESC",
        "smart": "star DESC, last_day DESC, score DESC",
    }.get(order, "star DESC, last_day DESC, score DESC")
    sql = ("SELECT * FROM leads WHERE " + " AND ".join(where) +
           " ORDER BY " + sql_order + " LIMIT ? OFFSET ?")
    c = _lab_conn()
    try:
        total = c.execute("SELECT COUNT(*) FROM leads WHERE " + " AND ".join(where),
                          args).fetchone()[0]
        rows = c.execute(sql, args + [max(1, min(500, int(limit))), max(0, int(offset))]).fetchall()
        items = [_lab_row_out(r, names) for r in rows]
        # V8.0.21：附快照状态（ok=已存档 / missing=未存到）
        try:
            smap = _snap_map([x["id"] for x in items])
            for x in items:
                x["snap"] = smap.get(x["id"]) or {"status": "missing", "created": ""}
        except Exception:
            for x in items:
                x["snap"] = {"status": "missing", "created": ""}
        return {"total": total, "items": items}
    finally:
        c.close()


def lab_stats():
    _lab_init()
    today = time.strftime("%Y-%m-%d")
    week = _lab_day_shift(today, -7)
    c = _lab_conn()
    try:
        g = lambda sql, *a: c.execute(sql, a).fetchone()[0]
        by_topic = {r["topic"]: {"total": r["n"], "today": r["t"] or 0}
                    for r in c.execute(
                        "SELECT topic, COUNT(*) n, SUM(day=?) t FROM leads GROUP BY topic",
                        (today,)).fetchall()}
        st = {"total": g("SELECT COUNT(*) FROM leads"),
              "today": g("SELECT COUNT(*) FROM leads WHERE day=?", today),
              "week": g("SELECT COUNT(*) FROM leads WHERE last_day>=?", week),
              "star": g("SELECT COUNT(*) FROM leads WHERE star=1"),
              "fav": g("SELECT COUNT(*) FROM leads WHERE fav=1 OR COALESCE(note,'')<>''"),
              "unread": g("SELECT COUNT(*) FROM leads WHERE COALESCE(read,0)=0"),
              "unassigned": g("SELECT COUNT(*) FROM leads WHERE COALESCE(pool,'')=''"),
              "invalid": g("SELECT COUNT(*) FROM leads WHERE invalid=1"),
              "byTopic": by_topic,
              "lastMine": _lab_meta_get("last_mine", ""),
              "lastStat": {}}
        try:
            st["lastStat"] = json.loads(_lab_meta_get("last_mine_stat", "{}"))
        except Exception:
            st["lastStat"] = {}
        # V8.0.21：今日新增的 0 值三态机（禁止裸 0）
        ls = st["lastStat"] or {}
        st["todayState"] = _zero_state(
            scanned=int(ls.get("scanned") or 0), added=int(ls.get("added") or 0),
            excluded=int(ls.get("excluded") or 0), low=int(ls.get("low") or 0),
            total=st["total"])
        samples = (ls.get("exSamples") or []) + (ls.get("lowSamples") or [])
        st["filteredSamples"] = samples[:4]
        # V8.0.24：实体提取结果——每个指标各有多少条，前端筛选下拉直接用它（不再写死 10 个）
        inds = []
        try:
            for name in _LAB_IND_DICT:
                n = g("SELECT COUNT(*) FROM leads WHERE inds LIKE ?", '%"' + name + '"%')
                if n:
                    inds.append({"name": name, "n": n})
            inds.sort(key=lambda z: -z["n"])
        except Exception:
            inds = []
        st["inds"] = inds
        return st
    finally:
        c.close()


def lab_today():
    """V8.0.23「今日」四宫格落地页：政策与制度 / 今日文献 / 线索新增分布 / 关注议题曲线"""
    _lab_init()
    today = time.strftime("%Y-%m-%d")
    d3 = _lab_day_shift(today, -3)
    names = {t["id"]: t["name"] for t in lab_topic_list(False)}
    c = _lab_conn()
    try:
        rows = c.execute(
            "SELECT * FROM leads WHERE last_day>=? ORDER BY created DESC LIMIT 500",
            (d3,)).fetchall()
        # 近 14 天每天每主题入库数（曲线；0 值必须画出「媒体沉默」点）
        d14 = _lab_day_shift(today, -13)
        curve_rows = c.execute(
            "SELECT topic, day, COUNT(*) n FROM leads WHERE day>=? GROUP BY topic, day",
            (d14,)).fetchall()
        pending_rows = c.execute(
            "SELECT topic, COUNT(*) n FROM leads WHERE COALESCE(pool,'')='' GROUP BY topic").fetchall()
    finally:
        c.close()
    pending_by_topic = {r["topic"]: int(r["n"]) for r in pending_rows}
    pol, papers = [], []
    for r in rows:
        d = _lab_row_out(r, names)
        title = str(d.get("title") or "")
        url = str(d.get("url") or "")
        src = str(d.get("src") or "")
        # 政策与制度（冷门通道）：T1/T2 且带豁免原因（为什么热榜排行榜上本不该有它）
        if d.get("tier") in ("T1", "T2") and len(pol) < 4:
            why = ""
            if d.get("kind") == "policy":
                why = "政策类目直收"
            elif re.search(r"通知|意见|方案|条例|公报|公告|规划|白皮书|办法", title):
                why = "政策标题词"
            elif "gov.cn" in url:
                why = "政府域名原文"
            elif any(o in title or o in src for o in _LAB_OFFICIAL):
                why = "官方发布主体"
            if why:
                d["why"] = why
                pol.append(d)
        if d.get("kind") == "research" and len(papers) < 4:
            papers.append(d)
    st = lab_stats()
    dist = []
    for t in lab_topic_list(False):
        bt = (st.get("byTopic") or {}).get(t["id"]) or {}
        dist.append({"id": t["id"], "name": t["name"],
                     "today": int(bt.get("today") or 0), "total": int(bt.get("total") or 0),
                     "pending": pending_by_topic.get(t["id"], 0)})
    dist.sort(key=lambda x: (-x["pending"], -x["today"], x["name"]))
    days = [_lab_day_shift(today, -i) for i in range(13, -1, -1)]
    curve = {}
    for r in curve_rows:
        curve.setdefault(r["topic"], {})[r["day"]] = r["n"]
    curve_out = [{"id": t["id"], "name": t["name"],
                  "days": days, "vals": [int(curve.get(t["id"], {}).get(dd, 0)) for dd in days]}
                 for t in lab_topic_list(False)]
    total, en, ok = _src_counts()
    st["srcTotal"], st["srcEnabled"], st["srcOk"] = total, en, ok
    return {"ok": True, "day": today, "policy": pol[:4], "papers": papers[:4],
            "dist": dist, "curve": curve_out, "stats": st,
            "pick": str(CFG.settings.get("briefPick") or "all")}


def _src_counts():
    """源总数 / 启用数 / 在线数（缓存里有货且无错误才算在线）"""
    try:
        srcs = CFG.sources or []
    except Exception:
        srcs = []
    total = len(srcs) or len(DEFAULT_SOURCES)
    en = ok = 0
    for s in srcs:
        if not s.get("enabled", True):
            continue
        en += 1
        d = STORE.get(str(s.get("id") or ""))
        if d and d.get("items") and not d.get("error"):
            ok += 1
    return total, en, ok


def lab_lead_update(lead_id, body):
    _lab_init()
    sets, args = [], []
    allowed = {"star": int, "fav": int, "invalid": int, "read": int}
    for k, cast in allowed.items():
        if k in body:
            sets.append(k + "=?")
            args.append(1 if body.get(k) else 0)
    if "note" in body:
        note = re.sub(r"\s+", " ", str(body.get("note") or "")).strip()[:80]
        sets.append("note=?")
        args.append(note)
        if note:
            sets.append("fav=1")
    if "pool" in body:
        sets.append("pool=?")
        args.append(str(body.get("pool") or "")[:40])
        sets.append("pool_auto=0")
    if not sets:
        return {"ok": False, "error": "没有要修改的字段"}
    sets.append("updated=?")
    args.append(time.strftime("%Y-%m-%d %H:%M:%S"))
    with _LAB_WLOCK:
        c = _lab_conn()
        try:
            cur = c.execute("UPDATE leads SET " + ",".join(sets) + " WHERE id=?",
                            args + [lead_id])
            c.commit()
            if not cur.rowcount:
                return {"ok": False, "error": "线索不存在"}
        finally:
            c.close()
    c = _lab_conn()
    try:
        row = c.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
    finally:
        c.close()
    names = {t["id"]: t["name"] for t in lab_topic_list(False)}
    return {"ok": True, "item": _lab_row_out(row, names) if row else None}


# ---------------- 日报 / 周报（科研线索版） ----------------

def _lab_days_with_leads(n=10):
    c = _lab_conn()
    try:
        rows = c.execute("SELECT day, COUNT(*) n FROM leads GROUP BY day "
                         "ORDER BY day DESC LIMIT ?", (n,)).fetchall()
        return [{"day": r["day"], "n": r["n"]} for r in rows]
    finally:
        c.close()


def _lab_brief_text(day, groups, total, star_n, topics_count):
    L = []
    L.append("=" * 44)
    L.append("家庭金融·养老研究 每日科研简报")
    L.append("日期：%s" % day)
    shown = sum(len(g["items"]) for g in groups)
    L.append("今日有效线索：%d 条（本简报精选 %d 条，⭐重点 %d 条）｜覆盖 %d 个研究方向"
             % (total, shown, star_n, topics_count))
    L.append("过滤说明：已剔除楼盘营销、土拍、房企风险等无关地产新闻")
    L.append("=" * 44)
    L.append("")
    if not groups:
        L.append("【今日概览】今天没有达到阈值的科研线索。可能原因：缓存还没更新，"
                 "或阈值偏高。可在「匹配词库」调低阈值，或点「立即匹配」。")
    else:
        L.append("【今日概览】共 %d 条有效线索，重点信号：%s"
                 % (total, ("有官方政策/权威数据 %d 条，优先看 ⭐ 条目" % star_n) if star_n
                    else "以媒体报道与观点为主，暂未出现官方政策或数据"))
        L.append("")
        for i, g in enumerate(groups, 1):
            L.append("--- %d. %s（%d 条）" % (i, g["topicName"], len(g["items"])))
            for it in g["items"]:
                if it["star"]:
                    L.append("⭐【高价值】")
                L.append("标题：%s" % it["title"])
                if it.get("summary"):
                    L.append("核心提示：%s" % it["summary"])
                L.append("来源：%s｜标签：%s｜日期：%s"
                         % (it.get("src") or "-",
                            " / ".join([it.get("kindLabel", ""), it.get("regionLabel", "")]
                                       + [t for t in (it.get("inds") or [])[:2] if t]),
                            it.get("day") or ""))
                L.append("链接：%s" % (it.get("url") or ""))
                if len(it.get("links") or []) > 1:
                    L.append("同题其他来源：%s" % "；".join(
                        (l.get("src") or "") for l in it["links"][1:4] if isinstance(l, dict)))
                L.append("")
            L.append("")
    L.append("=" * 44)
    L.append("备注：匹配基于预设科研词簇（核心词 10 分 / 拓展词 4 分 / 阈值 6 分），")
    L.append("      仅供线索追踪，引用前请核对原文口径与数据来源。")
    L.append("=" * 44)
    return "\n".join(L)


def _lab_brief_notify_text(day, groups, total, star_n):
    """V8.1.49：重做推送内容——两行头部（简报名 + 时间）+ 每个分类罗列具体标题
       + 重点线索标题 + 重要期刊。用 Android BigTextStyle 展示，支持上下滑动查看；
       点击通知深链到当天简报页（#lab-brief），页内每条标题可点开原文。"""
    def _clip(t, n=26):
        t = str(t or "").replace("\r", " ").replace("\n", " ").strip()
        return t if len(t) <= n else (t[:n] + "…")

    lines = ["【科研线索简报｜%s】" % day]
    # 第二行：单独的推送时间（便于锁屏/通知栏一眼看到「日期 + 时间」两行）
    try:
        now = time.strftime("%Y-%m-%d %H:%M")
    except Exception:
        now = str(day)
    lines.append("推送时间：%s" % now)
    lines.append("")
    # 五个（最多）研究方向，每个后面紧跟该方向的题目清单
    for g in groups[:5]:
        short = g.get("short") or g.get("topicName") or "方向"
        items = g.get("items") or []
        lines.append("【%s】%d条" % (short, len(items)))
        for it in items[:8]:
            star = "⭐" if it.get("star") else "·"
            lines.append("  %s %s" % (star, _clip(it.get("title"), 30)))
        if len(items) > 8:
            lines.append("  …另有 %d 条，点开查看" % (len(items) - 8))
        lines.append("")
    # 重点线索（优先星标，否则第一条）
    top = ""
    for g in groups:
        for it in g.get("items", []):
            if it.get("star"):
                top = it.get("title")
                break
        if top:
            break
    if not top and groups and groups[0]["items"]:
        top = groups[0]["items"][0]["title"]
    lines.append("⭐重点线索：%s" % (_clip(top, 40) if top else "暂无"))
    # 重要期刊：取当天线索里来源层级 T1 / 期刊类来源（去重），没有则引导到相关期刊视图
    try:
        j = []
        seen = set()
        for g in groups:
            for it in g.get("items", []):
                src = str(it.get("src") or "").strip()
                if not src or src in seen:
                    continue
                # 只列真正的学术期刊/学报类来源（不含政府网站——它们是政策线不是期刊）
                if ("学报" in src or "期刊" in src or "评论" in src or
                        "研究" in src or "大学" in src or "科学" in src or
                        str(it.get("cat") or "") == "期刊"):
                    seen.add(src)
                    j.append(src)
        lines.append("📚重要期刊：%s" % ("、".join(j[:4]) if j else "详见 AI科研 → 相关期刊"))
    except Exception:
        lines.append("📚重要期刊：详见 AI科研 → 相关期刊")
    lines.append("（上下滑动查看全部 · 点击打开 AI科研逐条跳转原文）")
    return "\n".join(lines)


def lab_brief_daily(day=None, save=True, limit_items=12, use_llm=False):
    _lab_init()
    day = str(day or "").strip() or time.strftime("%Y-%m-%d")
    q = lab_query(day=day, limit=200, order="smart")
    items = q["items"]
    if not items:
        # 当天还没抓到 → 回退到最近有线索的一天，避免早上打开是空白
        ds = _lab_days_with_leads(5)
        if ds:
            day = ds[0]["day"]
            items = lab_query(day=day, limit=200, order="smart")["items"]
    if use_llm and items and llm_key_get():
        try:
            lab_summarize([x["id"] for x in items[:12]], limit=12)
            items = lab_query(day=day, limit=200, order="smart")["items"]
        except Exception:
            pass
    topics = lab_topic_list(False)
    order = {t["id"]: i for i, t in enumerate(topics)}
    items.sort(key=lambda x: (0 if x["star"] else 1, order.get(x["topic"], 99), -x["score"]))
    # V8.0.25 [40]：晨报 ≤12 条，每条必须带「新事实句」（政策文号 / 数据值 / 机构表态）。
    # 优先选带数字/文号/发布主体的条目；没有事实内核的条目靠后，凑不满 12 条也不拿占位句凑数。
    def _has_fact(it):
        txt = (it.get("title") or "") + " " + (it.get("summary") or "")
        return bool(re.search(r"\d|%|文号|号文|发布|印发|公布|表态|提出|明确|亿元|万人|个百分点", txt))
    _fact_first = [x for x in items if _has_fact(x)]
    _fact_rest = [x for x in items if not _has_fact(x)]
    picked = (_fact_first + _fact_rest)[:max(4, min(12, limit_items))]
    groups = []
    for t in topics:
        gi = [x for x in picked if x["topic"] == t["id"]]
        if not gi:
            continue
        short = t["name"]
        for sep in ("、", "，", ","):
            if sep in short:
                short = short.split(sep)[0]
                break
        short = short.replace("行为经济学 & 行为金融学", "行为金融").replace("家庭跨期资产配置", "")
        groups.append({"topic": t["id"], "topicName": t["name"], "short": short[:10],
                       "items": gi})
    total = len(items)
    star_n = len([x for x in picked if x["star"]]) if picked else 0
    text = _lab_brief_text(day, groups, total, star_n, len(groups))
    notify = _lab_brief_notify_text(day, groups, total, star_n)
    html_path = ""
    if save:
        rows = []
        for g in groups:
            rows.append("<h2>%s（%d 条）</h2>" % (esc_html(g["topicName"]), len(g["items"])))
            for it in g["items"]:
                meta = " · ".join([x for x in [it.get("src"), it.get("day"),
                                               it.get("kindLabel"),
                                               it.get("regionLabel")] if x])
                rows.append(
                    "<div class='item'>%s<a href='%s' target='_blank' rel='noopener'>%s</a>"
                    "<div class='hits'>%s</div>%s</div>"
                    % ("<span class='score'>⭐ 重点</span>" if it["star"] else "",
                       esc_html(it.get("url") or "#"), esc_html(it.get("title") or ""),
                       esc_html(meta),
                       ("<div class='sum'>" + esc_html(it.get("summary") or "") + "</div>")
                       if it.get("summary") else ""))
        body = ("<div class='tip'>今日线索 %d 条，⭐重点 %d 条。已剔除楼盘营销、土拍、房企风险类新闻；"
                "点击标题跳原文。</div>" % (total, star_n)) + "".join(rows)
        sub = ("线索池：%d 条 · 今日新增：%d 条 · 星标重点：%d 条"
               % (lab_stats()["total"], total, star_n))
        html = _report_html("科研线索日报 · %s" % day, sub, body)
        d = _rsub("日报")
        os.makedirs(d, exist_ok=True)
        fp = os.path.join(d, "lab-%s.html" % day)
        with open(fp, "w", encoding="utf-8") as f:
            f.write(html)
        html_path = fp
        with open(os.path.join(d, "lab-%s.json" % day), "w", encoding="utf-8") as f:
            json.dump({"day": day, "total": total, "star": star_n,
                       "groups": groups, "text": text}, f, ensure_ascii=False, indent=1)
        _lab_meta_set("last_brief_day", day)
    return {"ok": True, "day": day, "total": total, "star": star_n,
            "groups": groups, "text": text, "notify": notify,
            "html": html_path, "days": _lab_days_with_leads(10)}


def lab_brief_weekly(days=7, use_llm=False, save=True):
    _lab_init()
    end = time.strftime("%Y-%m-%d")
    start = _lab_day_shift(end, -(days - 1))
    q = lab_query(days=days, limit=500, order="new")
    items = q["items"]
    topics = lab_topic_list(False)
    groups = []
    for t in topics:
        gi = [x for x in items if x["topic"] == t["id"]]
        if not gi:
            continue
        kw, kindc, dayset = {}, {}, set()
        for it in gi:
            dayset.add(it.get("day"))
            kindc[it.get("kind")] = kindc.get(it.get("kind"), 0) + 1
            for h in it.get("core_hits") or []:
                kw[h] = kw.get(h, 0) + 1
        top = sorted(kw.items(), key=lambda x: -x[1])[:5]
        # V8.0.25 [41]：覆盖 ≤1 天且条数 ≤2 的方向不进「主线」，只进「本周零星」，
        # 禁止把「1 条 1 天」当周主线；主线区必须带「覆盖 N 天 / 源 M 个」
        if len(dayset) <= 1 and len(gi) <= 2:
            main = "证据不足（本周 %d 条、覆盖 %d 天，不足以当主线）" % (len(gi), len(dayset))
            sparse = True
        else:
            main = ("本周「%s」出现 %d 次，以%s类信息为主，覆盖 %d 天"
                    % (top[0][0] if top else t["name"], top[0][1] if top else len(gi),
                       _LAB_KIND_LABEL.get(max(kindc, key=kindc.get) if kindc else "news", "报道"),
                       len(dayset)))
            sparse = False
        srcs = set((x.get("src") or "") for x in gi if x.get("src"))
        groups.append({"topic": t["id"], "topicName": t["name"], "total": len(gi),
                       "star": len([x for x in gi if x["star"]]), "kws": top,
                       "kinds": kindc, "days": len(dayset), "main": main,
                       "sparse": sparse, "srcN": len(srcs),
                       "items": gi[:8]})
    total = len(items)
    star_n = len([x for x in items if x["star"]])
    L = ["=" * 44, "【周度科研线索汇总】", "周期：%s ~ %s（%d 天）" % (start, end, days),
         "追踪方向：家庭金融｜行为金融｜养老储蓄｜住房财富配置｜养老保障",
         "=" * 44, "本周总线索：%d 条｜重点政策/数据：%d 条" % (total, star_n), ""]
    for i, g in enumerate(groups, 1):
        L.append("▌主题%d：%s（%d 条｜⭐%d｜覆盖 %d 天 · 源 %d 个）"
                 % (i, g["topicName"], g["total"], g["star"], g["days"], g.get("srcN") or 0))
        if g.get("sparse"):
            L.append("本周零星：%s" % g["main"])
        else:
            L.append("本周主线议题：%s" % g["main"])
        L.append("线索合集：")
        for j, it in enumerate(g["items"], 1):
            L.append("  %d. %s｜%s｜%s" % (j, it["title"], it.get("src") or "-",
                                           it.get("url") or ""))
        L.append("")
    if not groups:
        L.append("本周没有达到阈值的线索。可到「匹配词库」检查关键词，或点「立即匹配」。")
    llm_tip = ""
    if use_llm and items:
        sample = "\n".join("- " + x["title"] for x in items[:20])
        ok, txt, err = llm_chat([
            {"role": "system", "content":
                "你是家庭金融/养老金融方向的科研助理。根据一周线索标题，写出 150 字以内的"
                "「本周观察」：指出集中讨论的变量、出现的政策/数据变化，以及 1~2 个值得做的"
                "实证研究问题（含可能的识别思路）。简体中文，不要罗列标题。"},
            {"role": "user", "content": "本周线索标题：\n" + sample}],
            max_tokens=600, timeout=45)
        if ok:
            llm_tip = txt
            L.append("【本周科研提示】")
            L.append(txt)
            L.append("")
    text = "\n".join(L)
    html_path = ""
    if save:
        rows = []
        for g in groups:
            rows.append("<h2>%s（%d 条 · ⭐%d）</h2><div class='tip'>本周主线：%s</div>"
                        % (esc_html(g["topicName"]), g["total"], g["star"],
                           esc_html(g["main"])))
            for it in g["items"]:
                rows.append("<div class='item'>%s<a href='%s' target='_blank' rel='noopener'>%s</a>"
                            "<span class='meta'>%s · %s</span></div>"
                            % ("<span class='score'>⭐</span>" if it["star"] else "",
                               esc_html(it.get("url") or "#"), esc_html(it.get("title") or ""),
                               esc_html(it.get("src") or ""), esc_html(it.get("day") or "")))
        if llm_tip:
            rows.append("<h2>🧠 本周科研提示</h2><div class='tip'>%s</div>" % esc_html(llm_tip))
        body = "".join(rows) or "<div class='empty'>本周暂无线索。</div>"
        wk = time.strftime("%Y-W%W")
        sub = ("周期 %s ~ %s · 线索 %d 条 · 重点 %d 条 · 词库阈值 6 分（核心词 10 / 拓展词 4）"
               % (start, end, total, star_n))
        html = _report_html("科研线索周报 · %s" % wk, sub, body)
        d = _rsub("周报")
        os.makedirs(d, exist_ok=True)
        fp = os.path.join(d, "lab-%s.html" % wk)
        with open(fp, "w", encoding="utf-8") as f:
            f.write(html)
        html_path = fp
        with open(os.path.join(d, "lab-%s.json" % wk), "w", encoding="utf-8") as f:
            json.dump({"week": wk, "start": start, "end": end, "total": total,
                       "star": star_n, "groups": groups, "text": text,
                       "llmTip": llm_tip}, f, ensure_ascii=False, indent=1)
        _lab_meta_set("last_weekly", wk)
    return {"ok": True, "start": start, "end": end, "total": total, "star": star_n,
            "groups": groups, "text": text, "llmTip": llm_tip, "html": html_path}


def lab_summarize(ids=None, limit=8):
    """用 LLM 给线索生成“一句话核心信息”（没有 Key 就返回提示，不报错）"""
    _lab_init()
    if not llm_key_get():
        return {"ok": False, "error": "还没有配置 LLM API Key（设置 → AI 研究台）"}
    if isinstance(ids, list) and ids:
        marks = ",".join("?" * len(ids[:limit]))
        c = _lab_conn()
        try:
            rows = c.execute("SELECT id,title FROM leads WHERE id IN (%s)" % marks,
                             ids[:limit]).fetchall()
        finally:
            c.close()
    else:
        rows = lab_query(days=2, limit=limit, order="smart")["items"]
    if not rows:
        return {"ok": False, "error": "没有可提炼的线索"}
    titles = [r["title"] if isinstance(r, dict) else r["title"] for r in rows]
    prompt = ("请为下面每条新闻标题写一句不超过 45 字的「科研相关核心信息」，"
              "重点是它涉及的家庭金融变量、政策或数据口径，不要复述标题。\n"
              "输出格式：每行 `序号|摘要`，不要编号以外的解释。\n\n"
              + "\n".join("%d. %s" % (i + 1, t) for i, t in enumerate(titles)))
    ok, txt, err = llm_chat([{"role": "user", "content": prompt}],
                            max_tokens=900, timeout=60)
    if not ok:
        return {"ok": False, "error": err}
    out = {}
    for line in txt.splitlines():
        m = re.match(r"\s*(\d+)\s*[|｜:：.、]\s*(.+)", line)
        if not m:
            continue
        i = int(m.group(1)) - 1
        if 0 <= i < len(rows):
            out[rows[i]["id"] if not isinstance(rows[i], dict) else rows[i]["id"]] = \
                m.group(2).strip()[:120]
    if out:
        with _LAB_WLOCK:
            c = _lab_conn()
            try:
                for lid, s in out.items():
                    c.execute("UPDATE leads SET summary=?, updated=? WHERE id=?",
                              (s, time.strftime("%Y-%m-%d %H:%M:%S"), lid))
                c.commit()
            finally:
                c.close()
    return {"ok": True, "n": len(out), "map": out}


_LINK_DEAD_CODES = (404, 410)


def _link_verdict(url):
    """V8.0.24：三态判定 ok / dead / unknown。

    旧版只有一个布尔：网络抖一下（断网、DNS、超时）就写 invalid=1，而且此后再也不复查
    （查询条件写死 invalid=0），结果整库 41/68 条被误标「原文失效」，点进去其实好着。
    现在只有 404/410 才算真失效；超时/5xx/反爬一律 unknown，状态保持原样，下次巡检再判。"""
    u = str(url or "").strip()
    if not u.startswith("http"):
        return "dead", "url 不是 http 链接"
    h = {"User-Agent": UA,
         "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
         "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6"}

    def once(method):
        hh = dict(h)
        if method == "GET":
            hh["Range"] = "bytes=0-2048"
        req = urllib.request.Request(u, method=method, headers=hh)
        with urllib.request.urlopen(req, timeout=8) as r:
            return getattr(r, "status", 200)

    code = None
    try:
        code = once("HEAD")
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception:
        code = None
    # HEAD 被反爬挡（403/405/400）或没回话：再 GET 一次，带 Range 只读 2KB
    if code is None or code >= 400:
        try:
            code = once("GET")
        except urllib.error.HTTPError as e:
            code = e.code
        except Exception:
            return "unknown", "网络不可达"
    if code in _LINK_DEAD_CODES:
        return "dead", "HTTP %d" % code
    if code < 400:
        return "ok", "HTTP %d" % code
    if code in (401, 403, 405, 429, 451):
        return "ok", "HTTP %d（有响应，属反爬）" % code
    return "unknown", "HTTP %d" % code


def _lab_linkcheck_bg(limit=40, ids=None):
    """V8.0.24：巡检队列改为「今天没查过的都查」，包含已标失效的条目（误标能自愈）；
    只有 404/410 才写 invalid=1，网络问题不写。"""
    ids = [str(x) for x in (ids or []) if str(x).strip()][:80]

    def work():
        _lab_init()
        today = time.strftime("%Y-%m-%d")
        c = _lab_conn()
        try:
            if ids:
                qs = ",".join("?" * len(ids))
                rows = c.execute("SELECT id,url FROM leads WHERE id IN (%s)" % qs,
                                 ids).fetchall()
            else:
                rows = c.execute(
                    "SELECT id,url FROM leads WHERE chk='' OR chk<? "
                    "ORDER BY invalid DESC, last_day DESC LIMIT ?",
                    (_lab_day_shift(today, -1), limit)).fetchall()
        finally:
            c.close()
        bad = fixed = unknown = 0
        for r in rows:
            st, why = _link_verdict(r["url"])
            try:
                c = _lab_conn()
                if st == "ok":
                    c.execute("UPDATE leads SET invalid=0, chk=? WHERE id=?", (today, r["id"]))
                    fixed += 1
                elif st == "dead":
                    c.execute("UPDATE leads SET invalid=1, chk=? WHERE id=?", (today, r["id"]))
                    bad += 1
                else:
                    unknown += 1
                c.commit()
                c.close()
            except Exception:
                pass
            time.sleep(0.2)
        _lab_meta_set("last_linkcheck", time.strftime("%Y-%m-%d %H:%M:%S"))
        log("链接巡检：查 %d 条｜正常/恢复 %d｜真失效 %d｜暂时无法判断 %d"
            % (len(rows), fixed, bad, unknown))
    threading.Thread(target=work, daemon=True).start()
    return {"ok": True, "started": True, "queued": len(ids) if ids else limit}


def _lab_link_reset():
    """把历史上所有「原文失效」标记清掉，交给下一次巡检重新判定。"""
    _lab_init()
    c = _lab_conn()
    try:
        n = c.execute("SELECT COUNT(*) FROM leads WHERE invalid=1").fetchone()[0]
        c.execute("UPDATE leads SET invalid=0, chk='' WHERE invalid=1")
        c.commit()
    finally:
        c.close()
    log("链接巡检：清除 %d 条失效标记，下次巡检重新判定" % n)
    return {"ok": True, "reset": n}


# ================================================================ V8.0.18：选题雷达
# 「新闻快流」回答现实发生了什么；「期刊慢流」回答学界在问什么、哪里还空着。
# 两套词库/阈值/存储物理隔离：radar.json（规则，可编辑+版本化）+ lab.db 的 radar_items（文献条目）。
# 规则保存前必须先过校验（正则能编译、不卡死、打分能跑通），校验不过一律不落盘。

_RADAR_FILE = "radar.json"
_RADAR_RLOCK = threading.RLock()

# ---- 默认学术词库（规格书第二章，中文刊只跑 zh、英文刊只跑 en） ----
_RADAR_WORDS = {
    "family_finance": {
        "name": "家庭金融", "nameEn": "Household Finance",
        "core_zh": "家庭金融、家庭资产、家庭财富、家庭负债、家庭债务、家庭储蓄、家庭信贷、"
                   "居民资产、居民储蓄、居民负债、居民杠杆、居民杠杆率、居民金融资产、"
                   "家庭财务脆弱性、家庭资产负债表、家庭净资产、住户部门杠杆",
        "core_en": "household finance、household debt、household saving、household assets、"
                   "household wealth、household portfolio、household leverage、household credit、"
                   "household balance sheet、financial fragility、leverage ratio",
        "ext_zh": "居民收支、家庭收支、家庭流动性、家庭保险、居民金融参与、金融排斥、金融包容、"
                  "家庭财务困境、家庭消费、家庭代际转移、家庭应急储蓄",
        "ext_en": "household income、household expenditure、financial inclusion、financial exclusion、"
                  "liquidity constraint、net worth、asset allocation、precautionary saving、"
                  "emergency fund、consumption smoothing",
    },
    "behavioral": {
        "name": "行为经济学与行为金融学", "nameEn": "Behavioral Economics & Finance",
        "core_zh": "行为金融、行为经济学、金融素养、金融知识、风险偏好、风险态度、风险认知、"
                   "心理账户、行为偏差、认知偏差、有限理性、损失厌恶、框架效应、过度自信、"
                   "前景理论、助推、默认选项",
        "core_en": "behavioral finance、behavioural finance、behavioral economics、financial literacy、"
                   "financial knowledge、risk preference、risk attitude、risk perception、"
                   "mental accounting、cognitive bias、behavioral bias、loss aversion、framing effect、"
                   "overconfidence、bounded rationality、prospect theory、nudge、default option",
        "ext_zh": "从众行为、羊群效应、锚定效应、现时偏差、双曲贴现、时间偏好、储蓄动机、"
                  "投资决策、决策偏差、金融教育、启发式、处置效应、模糊厌恶、选择架构",
        "ext_en": "herding、anchoring、present bias、hyperbolic discounting、time preference、"
                  "savings motive、investment decision、disposition effect、ambiguity aversion、"
                  "heuristic、financial education、choice architecture、reference point",
    },
    "pension_finance": {
        "name": "养老金融与家庭养老储蓄", "nameEn": "Pension Finance & Retirement Saving",
        "core_zh": "养老金融、养老储蓄、个人养老金、第三支柱、多层次养老、养老年金、企业年金、"
                   "职业年金、养老理财、养老目标基金、养老资产、养老储备、退休储蓄、养老金缺口、"
                   "养老资金缺口",
        "core_en": "pension finance、retirement saving、retirement savings、personal pension、"
                   "third pillar、multi-pillar pension、occupational pension、enterprise annuity、"
                   "pension asset、pension gap、retirement wealth、retirement preparedness、"
                   "retirement adequacy",
        "ext_zh": "养老规划、养老缴费、养老投资、养老收入、居民养老储蓄、商业养老保险、税收递延、"
                  "自动加入、养老金融产品、养老账户、养老储备率",
        "ext_en": "pension contribution、pension plan、tax-deferred、auto-enrollment、annuity product、"
                  "retirement income、defined contribution、defined benefit、pension account、"
                  "retirement portfolio、saving for retirement",
    },
    "housing_wealth": {
        "name": "住房财富与家庭跨期资产配置", "nameEn": "Housing Wealth & Intertemporal Allocation",
        "core_zh": "住房财富、房产财富、房产财富效应、住房资产、住房财富效应、房屋净值、"
                   "家庭资产配置、跨期配置、跨期消费、房产占比、房产挤出效应、住房抵押、"
                   "房产增值、住房资产占比",
        "core_en": "housing wealth、housing wealth effect、home equity、home equity withdrawal、"
                   "housing asset、house price、portfolio allocation、intertemporal choice、"
                   "intertemporal consumption、crowding-out effect、homeownership、mortgage、"
                   "house price appreciation",
        "ext_zh": "房价预期、住房负债、住房贷款、住房消费、财富效应、资产再平衡、家庭代际转移、"
                  "住房可支付性、首付比例、贷款价值比、住房资产流动性",
        "ext_en": "wealth effect、asset rebalancing、house price expectation、housing affordability、"
                  "down payment、loan-to-value、LTV、intergenerational transfer、housing equity、"
                  "consumption crowding out、reverse mortgage",
    },
    "pension_system": {
        "name": "养老保障体系", "nameEn": "Pension & Old-Age Security",
        "core_zh": "养老保障、养老保险、基本养老保险、养老体系、养老金制度、延迟退休、"
                   "长期护理保险、社会保障、养老改革、养老金替代率、养老统筹、养老保险制度、"
                   "多层次养老保障",
        "core_en": "pension system、public pension、social security、old-age security、pension reform、"
                   "retirement age、delayed retirement、long-term care insurance、replacement rate、"
                   "pension adequacy、social insurance、pension sustainability",
        "ext_zh": "养老参保、养老政策、养老服务、医疗保险、人口老龄化、居家养老、护理保障、"
                  "养老基金可持续性、精算平衡、养老待遇、养老金并轨",
        "ext_en": "pension coverage、population aging、ageing、long-term care、actuarial balance、"
                  "elderly care、social assistance、pension eligibility、pension benefit、"
                  "retirement pension、social welfare",
    },
}

_RADAR_HARD_ZH = ("楼盘、开盘、购房团购、楼市营销、中介佣金、房企暴雷、土地拍卖、现房销售、"
                  "售楼处、样板间、房产中介")
_RADAR_HARD_EN = ("property listing、real estate marketing、housing project launch、brokerage fee、"
                  "open house、showroom")
# 软排除：相邻学科（公司金融/宏观/产业）用一个 -6 分扣分抵消，而不是一刀切拒收
_RADAR_SOFT_ZH = ("公司金融、企业融资、首次公开发行、并购重组、盈余管理、股价波动、股票收益率、"
                  "市值管理、汇率、出口贸易、货币政策操作、财政赤字、产业政策、企业创新、供应链")
_RADAR_SOFT_EN = ("corporate finance、IPO、mergers and acquisitions、M&A、earnings management、"
                  "stock return、market volatility、market capitalization、exchange rate、"
                  "monetary policy operation、fiscal deficit、industrial policy、firm innovation、"
                  "supply chain")

_RADAR_TRIPLES = {
    "var_zh": [
        r"(.{2,14})对(.{2,14})的(?:影响|作用|效应|冲击)",
        r"(.{2,14})(?:与|和)(.{2,14})(?:的)?(?:关系|效应|互动|协同)",
        r"(.{2,14})(?:如何|何以|为何)(?:影响|作用于)?(.{2,14})",
        r"^(.{2,14})[、，,]\s*(.{2,14})(?:[、，,]\s*(.{2,14}))?",
        r"^(.{2,22}?)(?:的)?(?:影响)?(?:因素|机制|路径|效应)$",
        r"^(.{2,16}?)(?<![参给授赋交])与(?!会|议)(.{2,16}?)$",
    ],
    "var_en": [
        r"(?i)effects?\s+of\s+(.{3,45}?)\s+on\s+(.{3,45}?)(?:\?|:|$)",
        r"(?i)(.{3,45}?)\s+(?:affect|influence|impact)s?\s+(.{3,45}?)(?:\?|:|$)",
        r"(?i)relationship\s+between\s+(.{3,45}?)\s+and\s+(.{3,45}?)(?:\?|:|$)",
        r"(?i)(?:impact|effects?)\s+on\s+(.{3,45}?)\s*(?:\?|:|$)",
    ],
    "data_zh": [
        r"(?:基于|采用|利用|使用|运用|依托|借助)\s*([^，。；,;：:]{2,30}?)\s*(?:数据|数据库|调查数据|追踪数据|微观数据|面板数据)",
        r"(?:来自|取自)\s*([^，。；,;：:]{2,30}?)\s*(?:数据|调查)",
        r"([^，。；,;：:]{2,20}?)\s*(?:样本|子样本)",
    ],
    "data_en": [
        r"(?i)(?:using|based on|drawing on|employing|with|from)\s+(?:the\s+)?([A-Za-z0-9\-&/ ]{2,60}?)\s+(?:data|dataset|survey|panel|sample|micro-?data)",
    ],
    "method_zh": [
        r"(双重差分|三重差分|DID|DDD|倍差法|断点回归|RD|RDD|工具变量|IV|两阶段最小二乘|2SLS|"
        r"倾向得分匹配|PSM|事件研究法?|合成控制法?|中介效应|调节效应|门槛回归|面板固定效应|"
        r"随机对照试验?|RCT|田野实验|实验室实验|离散选择实验|联合分析|结构方程模型|"
        r"生命周期模型|队列分析|生存分析|分位数回归|机器学习|文本分析|模糊集定性比较|QCA)",
    ],
    "method_en": [
        r"(?i)(difference-in-differences|DiD|triple difference|regression discontinuity|RDD|"
        r"instrumental variable|IV|2SLS|propensity score matching|PSM|event study|synthetic control|"
        r"mediation effect|moderation effect|threshold regression|fixed effects|"
        r"randomized controlled trial|RCT|field experiment|lab experiment|"
        r"discrete choice experiment|conjoint analysis|structural equation model|life-cycle model|"
        r"cohort analysis|survival analysis|quantile regression|machine learning|text analysis|QCA)",
    ],
    "ctx_zh": [
        r"(?:来自|基于|针对|聚焦|以)\s*([^，。；,;：:]{2,20}?)\s*(?:的)?(?:证据|样本|家庭|群体|视角|情境)",
        r"((?:中国|我国)?(?:城镇|农村|城市|乡村)?(?:中老年|老年|青年|女性|男性|农民工|灵活就业|新市民|"
        r"低收入|中等收入|高收入|失能|独居|空巢|单亲)?(?:家庭|居民|群体|样本|老年人|消费者|投资者))",
        r"(中国|我国)(?:城镇|农村|城市|乡村)?(?:家庭|居民|老年人)?",
    ],
    "ctx_en": [
        r"(?i)(?:evidence from|from|among|for|focusing on)\s+(China|Chinese|urban China|"
        r"rural China|OECD countries|Europe|the US|urban areas?|rural areas?|elderly|"
        r"older adults?|low-income|middle-income|migrants|gig workers?|female|women|"
        r"retirees?|single-person households?)",
        r"(?i)\bin\s+(China|urban China|rural China|Europe|the US|Germany|Japan)\b",
    ],
    "ctx_dict": ("中国、我国、城镇、农村、乡村、城市、老年、退休、女性、男性、青年、农民工、"
                 "外来务工、灵活就业、新市民、低收入、中等收入、高收入、失能、独居、空巢、单亲、"
                 "代际、家庭、个人、老年人、残疾人"),
    "data_whitelist": ("CHFS=中国家庭金融调查、CFPS=中国家庭追踪调查、CHARLS=中国健康与养老追踪调查、"
                       "CGSS=中国综合社会调查、CHNS=中国健康与营养调查、UHS=中国城镇住户调查、"
                       "CIRC=中国保险数据库、SHARE=欧洲健康老龄与退休调查、HRS=美国健康与退休研究、"
                       "PSID=美国收入动态面板研究、ELSA=英国老龄化纵向研究、KLoSA=韩国退休与老龄化面板、"
                       "CSMAR=国泰安数据库、CNKI=中国知网、Wind=万得"),
}

_RADAR_SAMPLES = [
    ("zh", "住房财富与家庭预防性储蓄——基于CHFS数据的实证研究"),
    ("zh", "个人养老金参与意愿的影响因素——来自CFPS的证据"),
    ("zh", "延迟退休对城镇职工养老储备的影响：基于双重差分的研究"),
    ("en", "Does housing wealth affect household saving? Evidence from urban China"),
    ("en", "Financial literacy and retirement preparedness: Evidence from China"),
]


def _words(s):
    return [w.strip() for w in re.split(r"[、,，;；\n]+", str(s or "")) if w.strip()]


# V8.2.8：长期返回 EMPTY 的失败期刊，抓取时一律跳过（默认配置 + 加载迁移共用）。
# 财贸经济=ajcass2 当期目录为空；8×SciEngine=站点检索接口失效返回空。
_RADAR_DISABLED_JIDS = {
    "cmjj", "js_econ_sci_jr", "js_econ_sci_jj", "js_econ_sci_sy",
    "js_econ_sci_jtjj", "js_econ_sci_xwjj", "js_econ_sci_yljr",
    "js_econ_sci_zfcf", "js_econ_sci_ylbz",
}


def _radar_default_cfg():
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    themes = []
    for tid, d in _RADAR_WORDS.items():
        themes.append({"id": tid, "name": d["name"], "nameEn": d["nameEn"],
                       "core_zh": _words(d["core_zh"]), "core_en": _words(d["core_en"]),
                       "ext_zh": _words(d["ext_zh"]), "ext_en": _words(d["ext_en"])})
    journals = []
    for jid, name, tier, lang, issn, url, feed, why in _RADAR_JOURNALS_SEED:
        journals.append({"id": jid, "name": name, "tier": tier,
                         "tierW": _RADAR_TIER_W.get(tier, 0.6), "lang": lang,
                         "issn": issn, "url": url, "feed": [feed[0], feed[1]],
                         "note": why, "enabled": feed[0] != "none" and jid not in _RADAR_DISABLED_JIDS,
                         "extra_core": [], "threshold": None, "cats": ["rc_fam"]})
    for _j in _radar_extra_journals():
        _j["cats"] = ["rc_fam"]
        if _j.get("id") in _RADAR_DISABLED_JIDS:
            _j["enabled"] = False
        journals.append(_j)
    cat = {
        "id": "rc_fam", "name": "家庭金融与养老金融", "nameEn": "Household Finance & Pensions",
        "enabled": True, "created": now, "threshold": 6, "threshold_en": 8,
        "themes": themes,
        "hard_zh": _words(_RADAR_HARD_ZH), "hard_en": _words(_RADAR_HARD_EN),
        "soft_zh": _words(_RADAR_SOFT_ZH), "soft_en": _words(_RADAR_SOFT_EN),
        "triples": {k: (list(v) if isinstance(v, list) else _words(v))
                    for k, v in _RADAR_TRIPLES.items()},
    }
    return {"version": 1, "updated": now,
            "scoring": {"core": 10, "ext": 4, "soft": -6, "thr": 6, "thrEn": 8},
            "categories": [cat], "journals": journals, "versions": []}


def _radar_path():
    return os.path.join(research_dir(), "科研线索库", _RADAR_FILE)


def _radar_load():
    p = _radar_path()
    cfg = None
    try:
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                cfg = json.load(f)
    except Exception as e:
        log("雷达配置读取失败（用默认值）: %r" % (e,))
    if not isinstance(cfg, dict) or not cfg.get("categories"):
        cfg = _radar_default_cfg()
        _radar_write(cfg)
        return cfg
    for _c in cfg.get("categories") or []:
        if str(_c.get("id") or "") == "rc_fam":
            _c["name"] = "家庭金融与养老金融"
    # 补齐后加的期刊（软件升级后旧配置也能看到新刊）
    have = {j.get("id") for j in (cfg.get("journals") or [])}
    cats = [c.get("id") for c in cfg.get("categories") or []]
    first = cats[0] if cats else "rc_fam"
    for jid, name, tier, lang, issn, url, feed, why in _RADAR_JOURNALS_SEED:
        if jid in have:
            continue
        cfg.setdefault("journals", []).append({
            "id": jid, "name": name, "tier": tier, "tierW": _RADAR_TIER_W.get(tier, 0.6),
            "lang": lang, "issn": issn, "url": url, "feed": [feed[0], feed[1]],
            "note": why, "enabled": feed[0] != "none", "extra_core": [],
            "threshold": None, "cats": [first]})
    # V8.0.22：把「经济期刊」分类下的国内 / 国外期刊源补进期刊库（升级后旧配置同样生效）
    for _j in _radar_extra_journals():
        if _j["id"] in have:
            continue
        _j["cats"] = [first]
        cfg.setdefault("journals", []).append(_j)
    # V8.0.25 [22]：把已核对的 40 本 ISSN 基线写进配置——只填空值，绝不覆盖已有值
    _filln = 0
    for j in (cfg.get("journals") or []):
        if not str(j.get("issn") or "").strip():
            b = _RADAR_ISSN_BASELINE.get(str(j.get("name") or ""))
            if b:
                j["issn"] = b
                j["issn_source"] = "baseline"
                if j.get("lang") != "zh":
                    j["feed"] = ["crossref", b]
                _filln += 1
    if _filln:
        try:
            _radar_write(cfg)
            log("ISSN 基线补齐 %d 本" % _filln)
        except Exception:
            pass
    cfg.setdefault("scoring", {"core": 10, "ext": 4, "soft": -6, "thr": 6, "thrEn": 8})
    cfg.setdefault("versions", [])
    # V8.2.8：移除 9 个长期 EMPTY 的失败期刊（财贸经济 ajcass2 当期目录为空；
    # 8 个 SciEngine 检索词站点检索接口已失效返回空）。设 enabled=False 而非物理删除，
    # 避免被上面的 seed 补齐逻辑复活，也不破坏主程序「经济期刊」新闻源分类。
    _changed = False
    for _j in (cfg.get("journals") or []):
        if str(_j.get("id") or "") in _RADAR_DISABLED_JIDS and _j.get("enabled", True):
            _j["enabled"] = False
            _j["disabledReason"] = "V8.2.8 移除：抓取长期返回空（EMPTY），适配器失效"
            _changed = True
    if _changed:
        try:
            _radar_write(cfg)
        except Exception:
            pass
    return cfg


def _radar_write(cfg):
    p = _radar_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def _radar_save(cfg, note=""):
    """先校验后落盘：校验不过直接返回错误，绝不写坏配置。"""
    v = radar_validate(cfg)
    if not v["ok"]:
        return {"ok": False, "error": "规则未通过校验，未保存", "checks": v["checks"],
                "errors": v["errors"], "samples": v["samples"]}
    old = None
    try:
        if os.path.exists(_radar_path()):
            with open(_radar_path(), "r", encoding="utf-8") as f:
                old = json.load(f)
    except Exception:
        old = None
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    cfg["version"] = int(cfg.get("version") or 0) + 1
    cfg["updated"] = now
    hist = cfg.get("versions") or []
    if isinstance(old, dict):
        # 存「保存前」的整份快照，回滚时直接用（最多留 8 份）
        hist.insert(0, {"ver": int(old.get("version") or 0), "ts": now,
                        "note": note or "保存", "snapshot": old})
    cfg["versions"] = hist[:8]
    _radar_write(cfg)
    return {"ok": True, "version": cfg["version"], "checks": v["checks"],
            "warns": v["warns"], "samples": v["samples"], "stats": v["stats"]}


# ---------------- 归一化 / 打分 ----------------

_EN_SING = {"savings": "saving", "pensions": "pension", "assets": "asset", "costs": "cost"}


def _radar_norm_en(s):
    s = str(s or "").lower()
    s = s.replace("’", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"[^a-z0-9\u00c0-\u024f]+", " ", s)
    toks = []
    for w in s.split():
        w = _EN_SING.get(w, w)
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        toks.append(w)
    return " ".join(toks)


def _radar_norm(s, lang):
    if lang == "en":
        return " " + _radar_norm_en(s) + " "
    return _lab_fold(str(s or ""))


def _radar_hit_words(text, covered, words, weight):
    """最长匹配优先：长词命中后其子串不再重复计分（规格书 1.3）。返回命中词列表。"""
    got = []
    for w in sorted({str(x).strip() for x in (words or []) if str(x).strip()},
                    key=len, reverse=True):
        key = _radar_norm(w, "en" if re.match(r"^[A-Za-z0-9 \-&/]+$", w) else "zh")
        if not key.strip():
            continue
        ln = len(key)
        start = 0
        while True:
            i = text.find(key, start)
            if i < 0:
                break
            j = i + ln
            if not any(covered[i:j]):
                for k in range(i, j):
                    covered[k] = True
                got.append(w)
            start = i + 1
    return got


def _radar_score(title, theme, cat, scoring, lang, extra_core=None):
    text = _radar_norm(title, lang)
    covered = [False] * (len(text) + 2)
    core = list(theme.get("core_" + lang) or []) + list(extra_core or [])
    ext = list(theme.get("ext_" + lang) or [])
    soft = list(cat.get("soft_" + lang) or [])
    hits_core = _radar_hit_words(text, covered, core, scoring["core"])
    hits_ext = _radar_hit_words(text, covered, ext, scoring["ext"])
    hits_soft = _radar_hit_words(text, covered, soft, scoring["soft"])
    score = scoring["core"] * len(hits_core) + scoring["ext"] * len(hits_ext) \
        + scoring["soft"] * len(hits_soft)
    return max(0, score), hits_core, hits_ext, hits_soft


def _radar_split(title, lang):
    t = str(title or "").strip()
    if lang == "en":
        m = re.search(r"[?:]", t)
        if m and 10 < m.start() < len(t) - 6:
            return t[:m.start()].strip(" ,"), t[m.start() + 1:].strip()
        return t, ""
    for sep in ("——", "—", "：", ":"):
        i = t.find(sep)
        if 6 < i < len(t) - 4:
            return t[:i].strip(), t[i + len(sep):].strip()
    return t, ""


def _radar_re_first(rules, text):
    if not text:
        return ""
    for p in rules or []:
        try:
            m = re.search(p, text)
        except Exception:
            continue
        if not m:
            continue
        gs = [g for g in (m.groups() or ()) if g]
        if gs:
            return " ↔ ".join(x.strip() for x in gs[:2])
    return ""


# ---------------- V8.0.24：变量对抽取（第十二章）----------------
# 旧版「模板命中就入库」，结果 9 组里有 6 组是坏的：英文被 ↔ 劈开、只剩半边、整句进变量名。
# 现在五步管线：取标题 → 规范化 → 模板匹配 → 变量合法性校验 → 归一化去重。
# 第 4 步是关键：校验不过就整条丢弃，宁可少 2 组，也不要 6 组垃圾。

_CANON_DEFAULT = {
    "老年": "养老", "老龄": "养老", "银发": "养老", "老年人": "养老", "老人": "养老",
    "房产": "住房", "住宅": "住房", "房价": "住房价格",
    "医保": "医疗保险", "健康保险": "医疗保险", "医疗险": "医疗保险",
    "第三支柱": "个人养老金", "税优养老": "个人养老金",
    "家庭债务": "家庭负债", "居民杠杆": "家庭负债",
    "储蓄率": "储蓄", "预防性储蓄": "预防性储蓄",
    "金融知识": "金融素养", "金融教育": "金融素养",
    "生育": "生育意愿", "生育率": "生育意愿",
    "延迟退休": "退休年龄",
    "城镇家庭消费": "家庭消费", "居民消费": "家庭消费", "家庭消费支出": "家庭消费",
    "城镇居民消费": "家庭消费", "农村家庭消费": "家庭消费",
    "家庭资产配置": "资产配置", "居民资产配置": "资产配置",
    "住房资产": "住房财富", "房产财富": "住房财富",
}
_CANON_CACHE = {"mtime": 0.0, "map": {}}

_VP_STOP_ZH = {"的", "了", "与", "和", "及", "对", "在", "是", "有", "无", "研究", "分析",
               "影响", "作用", "效应", "问题", "视角", "证据", "基于", "一个", "如何",
               "为何", "为什么", "本文", "我们", "中国"}
_VP_TAIL_ZH = ("研究", "视角", "证据", "综述", "评述", "进展", "思考", "为例", "分析",
               "影响", "作用", "效应", "问题", "探讨", "初探")
_VP_STOP_EN = {"the", "a", "an", "of", "in", "on", "and", "to", "for", "with", "from",
               "by", "at", "as", "is", "are", "does", "do", "how", "why", "what"}
_VP_BAD_EN = ("research", "evidence", "perspective", "review", "study", "analysis")
_VP_GENERIC = {"政策思路", "现状评估", "政策建议", "理论思考", "目标导向", "研究框架",
               "对策建议", "文献综述", "研究进展", "现状分析", "问题分析", "发展路径",
               "实现路径", "政策启示", "经验借鉴", "国际比较", "案例分析", "实证研究",
               "政策效果", "影响机制", "作用机制", "理论分析", "现状", "问题", "对策"}
_VP_TREND = ("偏高", "偏低", "上升", "下降", "提高", "降低", "不足", "失衡", "扩大",
             "缩小", "增加", "减少", "波动", "分化")
_VP_METRICS = ("住房资产占比", "资产占比", "参与率", "储蓄率", "参保率", "替代率", "杠杆率",
               "消费率", "覆盖率", "缴费率", "缴费", "参保", "储蓄", "风险认知", "风险偏好",
               "金融素养", "养老缴费")

_EN2ZH = [
    ("economic policy uncertainty", "经济政策不确定性"),
    ("public pension spending", "公共养老金支出"),
    ("financial literacy", "金融素养"),
    ("retirement saving", "退休储蓄"),
    ("housing wealth", "住房财富"),
    ("old-age support", "养老支持"),
    ("household debt", "家庭负债"),
    ("precautionary saving", "预防性储蓄"),
    ("stock market participation", "股市参与"),
    ("asset allocation", "资产配置"),
    ("credit constraint", "信贷约束"),
    ("labor supply", "劳动供给"),
    ("digital finance", "数字金融"),
    ("long-term care", "长期护理"),
    ("social security", "社会保障"),
    ("savings rate", "储蓄率"),
    ("homeownership", "住房自有"),
    ("consumption", "消费"), ("income", "收入"), ("health", "健康"),
    ("pension", "养老金"), ("fertility", "生育意愿"), ("migration", "迁移"),
    ("education", "教育"), ("insurance", "保险"), ("marriage", "婚姻匹配"),
    ("inequality", "收入不平等"), ("aging", "人口老龄化"), ("ageing", "人口老龄化"),
    ("risk preferences", "风险偏好"), ("risk preference", "风险偏好"),
    ("low-income rental housing construction", "低收入租赁住房建设"),
    ("local house prices", "地方住房价格"), ("house prices", "住房价格"),
    ("low-income rental housing", "低收入租赁住房"),
    ("rental housing construction", "租赁住房建设"),
    ("public housing", "公共住房"), ("housing prices", "住房价格"),
    ("trust", "信任"), ("happiness", "幸福感"), ("wellbeing", "福利"),
]
_EN2ZH.sort(key=lambda kv: -len(kv[0]))     # 长词优先，避免 income 先把 low-income 拆坏

_ZH_PATTERNS = [
    r"(?P<x>[^，。；：\s]{2,14}?)\s*(?:对|对于)\s*(?P<y>[^，。；：\s]{2,14}?)\s*的?\s*(?:影响|作用|效应)",
    r"(?P<x>[^，。；：\s]{2,14}?)\s*(?:如何|怎样)\s*(?:影响|改变|作用于)\s*(?P<y>[^，。；：\s]{2,14})",
    r"(?P<x>[^，。；：\s]{2,14}?)\s*(?:促进|抑制|推高|压低|挤出|替代)\s*(?P<y>[^，。；：\s]{2,14})",
    r"(?P<x>[^，。；：\s]{2,14}?)\s*(?:与|和)\s*(?P<y>[^，。；：\s]{2,14}?)\s*的?\s*(?:关系|关联|互动)",
    r"(?P<x>[^，。；：\s]{2,14}?)\s*(?:是否|能否)\s*(?:影响|提高|降低)\s*(?P<y>[^，。；：\s]{2,14})",
    r"(?P<x>[^，。；：\s]{2,14}?)\s*(?:冲击|作用于)\s*(?P<y>[^，。；：\s]{2,14})",
    r"(?P<y>[^，。；：\s]{2,14}?)\s*的\s*(?P<x>[^，。；：\s]{2,14}?)\s*(?:效应|弹性|敏感性)",
    r"(?P<x>[^，。；：\s]{2,14}?)\s*(?:→|导致|带来)\s*(?P<y>[^，。；：\s]{2,14})",
    r"(?P<x>[^，。；：\s]{2,20}?)\s*(?:为何|为什么|何以)\s*(?P<y>偏高|偏低|上升|下降|不足|失衡|扩大|缩小)",
    r"^(?P<x>[^，。；：\s]{2,14}?)\s*(?:与|和)\s*(?P<y>[^，。；：\s]{2,14})$",
]
_EN_PATTERNS = [
    r"^(?:the\s+)?effect\s+of\s+(?P<x>[A-Za-z][A-Za-z\- ]{2,40}?)\s+on\s+(?P<y>[A-Za-z][A-Za-z\- ]{2,40})$",
    r"^(?:the\s+)?(?:impact|influence)\s+of\s+(?P<x>[A-Za-z][A-Za-z\- ]{2,40}?)\s+on\s+(?P<y>[A-Za-z][A-Za-z\- ]{2,40})$",
    r"^(?P<x>[A-Za-z][A-Za-z\- ]{2,40}?)\s+and\s+(?P<y>[A-Za-z][A-Za-z\- ]{2,40})$",
    r"^(?:the\s+)?role\s+of\s+(?P<x>[A-Za-z][A-Za-z\- ]{2,40}?)\s+in\s+(?P<y>[A-Za-z][A-Za-z\- ]{2,40})$",
    r"^(?:does|do|is|are|can|should|will)\s+(?P<x>[A-Za-z][A-Za-z\- ]{2,40}?)\s+(?:affect|increase|reduce|drive|explain)\s+(?P<y>[A-Za-z][A-Za-z\- ]{2,40})\??$",
    r"^(?P<x>[A-Za-z][A-Za-z\- ]{2,40}?)\s+(?:affect|affects|increase|increases|reduce|reduces|drive|drives|explain|explains)\s+(?P<y>[A-Za-z][A-Za-z\- ]{2,40})\??$",
    r"^(?P<x>[A-Za-z][A-Za-z\- ]{2,40}?)\s+(?:versus|vs\.?)\s+(?P<y>[A-Za-z][A-Za-z\- ]{2,40})$",
]
_ASSOC_HINT = re.compile(r"(?:与|和)[^，。；：]{2,12}(?:的)?(?:关系|关联|互动)")


def _canon_map():
    p = os.path.join(os.path.dirname(_radar_path()), "canon.json")
    try:
        mt = os.path.getmtime(p)
    except Exception:
        try:                              # 首次自动落一份，用户可直接改词表不改代码
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(_CANON_DEFAULT, f, ensure_ascii=False, indent=2)
            mt = os.path.getmtime(p)
        except Exception:
            return _CANON_DEFAULT
    if _CANON_CACHE["mtime"] == mt and _CANON_CACHE["map"]:
        return _CANON_CACHE["map"]
    try:
        with open(p, encoding="utf-8") as f:
            m = json.load(f)
        m = {str(k).strip(): str(v).strip() for k, v in (m or {}).items() if k and v}
    except Exception:
        m = {}
    merged = dict(_CANON_DEFAULT)
    merged.update(m)                     # 用户改的词覆盖默认，默认新增的词也能生效
    m = merged
    _CANON_CACHE["mtime"] = mt
    _CANON_CACHE["map"] = m
    return m


def _vp_canon(s):
    s = str(s or "").strip()
    m = _canon_map()
    return m.get(s, s)


def _vp_prep_zh(t):
    t = _html.unescape(str(t or "")).strip()
    t = re.split(r"[：:]", t)[0]
    t = re.sub(r"[（(][^）)]*[）)]", "", t)
    return t.strip(" .,，。;；!?！？")


def _vp_prep_en(t):
    t = _html.unescape(str(t or "")).strip()
    t = re.split(r"[：:]", t)[0]
    t = re.sub(r"\s*\([^)]*\)", "", t)
    t = re.sub(r"^(does|do|is|are|can|should|will)\s+", "", t, flags=re.I)
    return t.strip(" .?!")


def _vp_en2zh(s):
    out = str(s or "")
    low = out.lower()
    for en, zh in _EN2ZH:
        if en in low:
            out = re.sub(re.escape(en), zh, out, flags=re.I)
            low = out.lower()
    return out.strip()


def _vp_metric_split(side):
    """「个人养老金参与率」→（个人养老金, 参与率）：实体+指标的组合拆开才对得上缺口口径。"""
    s = str(side or "").strip()
    for m in _VP_METRICS:
        if s.endswith(m) and len(s) - len(m) >= 2:
            return s[:-len(m)].strip(), m
    return None


def _vp_check(x, y, lang, title="", src="title"):
    """返回 (ok, why)。why 是规则代码，前端 debug 直接显示。
    V8.1.3（专修文档 六）：
    - R2 泛化/停用词从「命中即弃」改「降权 0.9 保留」，两侧全泛化才弃（R2_ALL_GENERIC）；
    - R3 半句/截断只对标题通道生效（摘要通道自然带长短语，一刀切会误杀）；
    - R4 两侧同义不再直接丢，改自动合并节点（写回 canon.json）。"""
    x, y = str(x or "").strip(" .,，。;；:：、"), str(y or "").strip(" .,，。;；:：、")
    if not x or not y:
        return False, "R1_EMPTY"
    if "↔" in x or "↔" in y:
        return False, "R5_ALREADY_PAIRED"
    tl = str(title or "")
    r2 = []
    if tl and src == "title":
        if len(re.split(r"\s+", tl)) > 25:
            return False, "R6_TITLE_TOO_LONG"
        if re.search(r"[\u4e00-\u9fa5]", tl) and len(tl) > 60:
            return False, "R6_TITLE_TOO_LONG"
    if lang == "zh":
        for s in (x, y):
            if len(s) < 2:
                return False, "R1_TOO_SHORT"
            if len(s) > 12:
                return False, "R1_TOO_LONG"
            if s in _VP_STOP_ZH:
                r2.append("STOPWORD")
            elif s in _VP_GENERIC:
                r2.append("GENERIC")
            elif s.endswith(("综述", "述评", "现状")):
                r2.append("GENERIC_TAIL")
            elif len(s) <= 8 and s.endswith(("建议", "对策", "思路", "展望", "启示",
                                             "路径", "框架")):
                r2.append("GENERIC_TAIL")
            elif src == "title":           # R3：只对标题通道生效
                if any(s.endswith(w) for w in _VP_TAIL_ZH) and len(s) <= 6:
                    return False, "R3_HALF_SENTENCE"
                if len(s) >= 6 and any(w in s for w in ("研究", "证据", "综述", "评述", "视角", "进展")):
                    return False, "R3_HALF_SENTENCE"
                if len(s) >= 4 and s[-1] in "参促抑推压挤替影作导带对与和的了":
                    return False, "R3_TRUNCATED"
    else:
        for s in (x, y):
            ws = [w for w in re.split(r"\s+", s) if w]
            if len(ws) < 2:
                return False, "R1_TOO_SHORT"
            if len(ws) > 6:
                return False, "R1_TOO_LONG"
            if ws[0].lower() in _VP_STOP_EN or ws[-1].lower() in _VP_STOP_EN:
                r2.append("STOPWORD")
            elif src == "title" and any(b in s.lower() for b in _VP_BAD_EN) and len(ws) > 6:
                return False, "R3_HALF_SENTENCE"
        if src == "title" and len(re.split(r"\s+", str(title or ""))) > 25:
            return False, "R6_TITLE_TOO_LONG"
    if len(r2) == 2:                       # 两侧全泛化 → 才弃
        return False, "R2_ALL_GENERIC"
    if r2:                                 # 单侧泛化 → 降权 0.9 保留（专修文档 六）
        return True, "R2_SOFT_" + r2[0]
    if _vp_canon(x) == _vp_canon(y):
        return False, "R4_SAME"
    return True, ""


_VP_DROPS = {}          # V8.1.3：抽取丢弃归因计数 {R1_EMPTY: n, ...}，radar_fetch 每轮 reset
_VP_DROPS_LK = threading.Lock()   # V8.2.8：并行匹配时多线程累加，加锁防竞态


def _vp_drop_count(why):
    """按 R1–R6 分组计数；R2_SOFT_* 归入 R2 组（软保留不丢，仅供观察）。"""
    if not why:
        return
    if why.startswith("R2_SOFT"):
        key = "R2_SOFT(保留)"
    else:
        key = why.split("_")[0] if "_" in why else why
    with _VP_DROPS_LK:
        _VP_DROPS[key] = _VP_DROPS.get(key, 0) + 1


def _canon_add(alias, canon):
    """V8.1.3：R4 两侧同义 → 自动合并节点（同义词写回 canon.json，下次直接归一）。
    合并是「同义对是同一变量，别丢」的实现；失败静默（词表是可选增强）。"""
    alias, canon = str(alias or "").strip(), str(canon or "").strip()
    if not alias or not canon or alias == canon or len(alias) < 2:
        return
    try:
        p = os.path.join(os.path.dirname(_radar_path()), "canon.json")
        m = _canon_map()
        m[alias] = canon
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, indent=2)
        _CANON_CACHE["mtime"] = 0.0        # 让下次读盘重载
    except Exception:
        pass


def _vp_finalize(x, y, lang, title="", src="title"):
    """拆指标 + 归一化 + 校验。返回 (pair, why)；pair 为空表示丢弃。
    V8.1.3：why 可能是软码（R2_SOFT_*，保留但降权 0.9）或 R4_MERGED（同义节点已合并）。"""
    x = re.sub(r"的$", "", _vp_canon(str(x or "").strip()))
    y = re.sub(r"的$", "", _vp_canon(str(y or "").strip()))
    if y in _VP_TREND:
        ms = _vp_metric_split(x)
        if ms:
            x, y = ms
    if x in _VP_TREND:
        ms = _vp_metric_split(y)
        if ms:
            y, x = ms
    ok, why = _vp_check(x, y, lang, title, src)
    if not ok:
        if why == "R4_SAME":
            # V8.1.3：两侧归一后同串 = 同一变量无配对；词表能合并的已在 _vp_canon 完成，
            # 这里如实归因（合并节点由 canon.json 承担，不再有「同义被当脏对」的误杀）
            return "", why
        return "", why
    return "%s ↔ %s" % (x, y), why       # why 可为 R2_SOFT_*（保留，调用方降权）


def _vp_from_builtin(title, lang):
    """内置中英模板（第十二章 12.3/12.4）。返回 (pair, how)。"""
    if lang == "en":
        t = _vp_prep_en(title)
        for p in _EN_PATTERNS:
            m = re.match(p, t, flags=re.I)
            if not m:
                continue
            x = _vp_en2zh(m.group("x"))
            y = _vp_en2zh(m.group("y"))
            pair, why = _vp_finalize(x, y, "zh" if re.search(r"[\u4e00-\u9fa5]", x + y) else "en",
                                     title)
            if pair:
                return pair, "builtin_en"
        return "", ""
    t = _vp_prep_zh(title)
    for p in _ZH_PATTERNS:
        m = re.search(p, t)
        if not m:
            continue
        pair, why = _vp_finalize(m.group("x"), m.group("y"), "zh", title)
        if pair:
            return pair, "builtin_zh"
    return "", ""


def _vp_is_assoc(title):
    return bool(_ASSOC_HINT.search(_vp_prep_zh(title or "")))



def _radar_extract(title, lang, tr, abstract=""):
    """三元组抽取：变量对从主标题取，数据源/方法/情境先副标题后主标题（规格书 3.2）。
    V8.0.24：变量对必须过合法性校验；配置正则不过就退回内置中英模板，都不过就留空。
    V8.1.3（专修文档 六）：标题抽不到 → 再抽 abstract + keywords（R3/R6 只对标题生效）。"""
    main, sub = _radar_split(title, lang)
    out = {"var": "", "vtype": "", "why": "", "evidence": "", "method": "", "context": ""}
    cand = _radar_re_first(tr.get("var_" + lang), main)
    if cand and "↔" in cand:
        parts = cand.split("↔")
        if len(parts) >= 2:
            pair, why = _vp_finalize(parts[0], parts[1], lang, main, "title")
            if pair:
                out["var"] = pair
                out["why"] = why            # 可为 R2_SOFT_*（降权标记）
            else:
                out["why"] = why
    if not out["var"]:
        pair, how = _vp_from_builtin(main, lang)
        if pair:
            out["var"] = pair
            out["why"] = ""
    if not out["var"]:
        pair, how = _vp_from_builtin(title, lang)
        if pair:
            out["var"] = pair
            out["why"] = ""
    # V8.1.3：摘要通道 —— 标题抽不到就从 abstract 里抽（同义对/泛化词杀太狠的两类
    # 误杀都发生在标题通道；摘要句式完整，通过率高得多）
    if not out["var"] and (abstract or "").strip():
        ab = re.sub(r"\s+", " ", str(abstract)).strip()
        ab_head = ab[:600]                  # 只取前 600 字符，避免摘要尾部参考文献污染
        pair, why = "", ""
        cand = _radar_re_first(tr.get("var_" + lang), ab_head)
        if cand and "↔" in cand:
            parts = cand.split("↔")
            if len(parts) >= 2:
                pair, why = _vp_finalize(parts[0], parts[1], lang, "", "abstract")
        if not pair:
            for p in (_ZH_PATTERNS if lang == "zh" else _EN_PATTERNS):
                m = (re.search if lang == "zh" else re.match)(p, _vp_prep_zh(ab_head) if lang == "zh" else ab_head)
                if not m:
                    continue
                pair, why = _vp_finalize(m.group("x"), m.group("y"), lang, "", "abstract")
                if pair:
                    break
        if pair:
            out["var"] = pair
            out["why"] = why
            out["vsrc"] = "abstract"
    out["vtype"] = "assoc" if (out["var"] and _vp_is_assoc(title)) else "causal"
    both = (sub + " " + main).strip()
    data = _radar_re_first(tr.get("data_" + lang), both) or _radar_re_first(tr.get("data_" + lang), main)
    wl = tr.get("data_whitelist") or []
    codes = []
    for item in wl:
        code = str(item).split("=")[0].strip()
        if code and re.search(r"(?i)(?<![A-Za-z])" + re.escape(code) + r"(?![A-Za-z])", title):
            codes.append(code)
    if codes:
        data = ("、".join(codes[:2]) + (" · " if data else "") + data).strip(" ·")
    out["evidence"] = data
    out["method"] = _radar_re_first(tr.get("method_" + lang), both)
    ctx = []
    dict_words = tr.get("ctx_dict") or []
    if isinstance(dict_words, str):
        dict_words = _words(dict_words)
    for w in (dict_words if lang == "zh" else []):
        if w and str(w) in title:
            ctx.append(str(w))
    c2 = _radar_re_first(tr.get("ctx_" + lang), sub) or _radar_re_first(tr.get("ctx_" + lang), main)
    if c2:
        ctx.append(c2)
    uniq = [x for x in dict.fromkeys([x for x in ctx if x]) if x]
    # 去掉被更长情境包含的碎片（如已有「中国城镇家庭」就不再单列「家庭」）
    uniq = [x for x in uniq if not any(x != y and x in y for y in uniq)]
    uniq.sort(key=len, reverse=True)          # 具体情境优先（「中国城镇家庭」>「家庭」）
    out["context"] = " · ".join(uniq[:3])
    # V8.1.3：标题级归因 —— 每条标题只记一次（模板级重复尝试不重复计数）
    if not out["var"] and out["why"]:
        _vp_drop_count(out["why"])
    return out


def _radar_hard_hit(title, cat, lang):
    text = _radar_norm(title, lang)
    for w in cat.get("hard_" + lang) or []:
        if _radar_norm(w, lang).strip() and _radar_norm(w, lang) in text:
            return w
    return ""


def _radar_cat(cfg, cid=""):
    cats = cfg.get("categories") or []
    for c in cats:
        if c.get("id") == cid:
            return c
    return cats[0] if cats else None


def _radar_match(title, cfg, cid="", journal=None, lang=None, abstract=""):
    cat = _radar_cat(cfg, cid)
    if not cat:
        return {"pass": False, "reason": "没有可用的雷达分类", "score": 0}
    if not lang:
        lang = "zh" if re.search(r"[\u4e00-\u9fa5]", str(title)) else "en"
    if journal and journal.get("lang") in ("zh", "en"):
        # 中文标题一律走中文词库（英文刊偶尔也有中文题录）；纯西文标题按刊的语言走
        lang = "zh" if re.search(r"[\u4e00-\u9fa5]", str(title)) else journal["lang"]
    scoring = dict(cfg.get("scoring") or {})
    for k, d in (("core", 10), ("ext", 4), ("soft", -6)):
        try:
            scoring[k] = int(scoring.get(k, d))
        except Exception:
            scoring[k] = d
    hard = _radar_hard_hit(title, cat, lang)
    extra = [w for w in ((journal or {}).get("extra_core") or []) if w]
    block = [w for w in ((journal or {}).get("block_words") or []) if w]
    jmode = ((journal or {}).get("mode") or "add")
    if jmode == "replace" and extra:
        # 替换模式：只用本刊追加词打分，分类词库不参与（全刊同题材的刊物用这个）
        nt = _radar_norm(title, lang)
        hc = []
        for w in sorted(extra, key=len, reverse=True):
            nw = _radar_norm(w, lang)
            if nw and nw in nt:
                hc.append(w)
        score, th, he, hs = len(hc) * scoring["core"], None, [], []
    else:
        best = None
        for th in cat.get("themes") or []:
            score, hc, he, hs = _radar_score(title, th, cat, scoring, lang, extra)
            if best is None or score > best[0]:
                best = (score, th, hc, he, hs)
        score, th, hc, he, hs = best if best else (0, None, [], [], [])
    jthr = (journal or {}).get("threshold")
    thr = int(jthr or cat.get("threshold_en" if lang == "en" else "threshold")
              or (cfg.get("scoring") or {}).get("thrEn" if lang == "en" else "thr") or 6)
    res = {"score": score, "lang": lang, "threshold": thr, "pass": False,
           "theme": (th or {}).get("name", ""), "themeId": (th or {}).get("id", ""),
           "hits": hc, "extHits": he, "softHits": hs,
           "tierW": (journal or {}).get("tierW", 0.6)}
    # 单刊覆盖：追加正则只影响本刊的变量对抽取
    tr = dict(cat.get("triples") or {})
    xr = [x for x in ((journal or {}).get("extra_regex") or []) if str(x).strip()]
    if xr:
        tr["var_" + lang] = xr + list(tr.get("var_" + lang) or [])
    res["triple"] = _radar_extract(title, lang, tr, abstract)
    if hard:
        res["reason"] = "命中硬排除词「%s」，直接丢弃" % hard
        return res
    if block:
        nt = _radar_norm(title, lang)
        bh = next((w for w in block if _radar_norm(w, lang) and _radar_norm(w, lang) in nt), "")
        if bh:
            res["reason"] = "命中本刊屏蔽词「%s」，按单刊覆盖丢弃" % bh
            return res
    if score < thr:
        res["reason"] = "分数不足：%d 分 < 阈值 %d（核心 %d / 拓展 %d / 软排除 %d）" % (
            score, thr, len(hc), len(he), len(hs))
        return res
    res["pass"] = True
    res["reason"] = "命中核心 %d 个、拓展 %d 个、软排除 %d 个 → %d 分（≥%d）" % (
        len(hc), len(he), len(hs), score, thr)
    return res


# ---------------- 校验（保存前必过） ----------------

def _radar_check_regex(p, where, checks):
    p = str(p or "")
    if not p.strip():
        checks.append({"level": "error", "where": where, "msg": "空正则"})
        return
    if len(p) > 800:
        checks.append({"level": "error", "where": where, "msg": "正则过长（>800 字符）"})
        return
    if re.search(r"\)\s*[+*{]", p) and re.search(r"\([^()]{0,60}[+*][^()]{0,60}\)", p):
        checks.append({"level": "error", "where": where,
                       "msg": "疑似嵌套量词（如 (a+)+），可能卡死，已拒绝"})
        return
    if re.search(r"\(\.\*\)\s*[+*]", p) or re.search(r"\([^()]*\|[^()]*\)\s*[+*]{1}", p):
        checks.append({"level": "error", "where": where,
                       "msg": "含 (.*)+ 或空分支重复，可能卡死，已拒绝"})
        return
    try:
        rx = re.compile(p)
    except re.error as e:
        checks.append({"level": "error", "where": where, "msg": "正则编译失败：%s" % e})
        return
    s = ("住房财富与家庭预防性储蓄——基于CHFS数据的实证研究" * 6)[:300]
    t0 = time.time()
    try:
        rx.search(s)
        rx.search("Does housing wealth affect household saving? Evidence from urban China " * 4)
    except Exception as e:
        checks.append({"level": "error", "where": where, "msg": "执行异常：%r" % (e,)})
        return
    ms = (time.time() - t0) * 1000
    if ms > 120:
        checks.append({"level": "error", "where": where,
                       "msg": "执行过慢（%.0fms/300 字），可能拖住匹配，已拒绝" % ms})
        return
    checks.append({"level": "ok", "where": where, "msg": "编译通过 · %.1fms" % ms})


def radar_validate(cfg):
    checks, errors, warns = [], [], []
    stats = {"words": 0, "regex": 0, "themes": 0, "cats": 0, "journals": 0}
    scoring = cfg.get("scoring") or {}
    for k, lo, hi in (("core", 0, 100), ("ext", 0, 100), ("soft", -100, 0),
                      ("thr", 1, 200), ("thrEn", 1, 200)):
        try:
            v = int(scoring.get(k))
            if not (lo <= v <= hi):
                raise ValueError
        except Exception:
            e = {"level": "error", "where": "打分权重", "msg": "%s 必须是 %d~%d 的整数" % (k, lo, hi)}
            checks.append(e); errors.append(e["msg"])
    cats = cfg.get("categories") or []
    stats["cats"] = len(cats)
    if not cats:
        checks.append({"level": "error", "where": "分类", "msg": "至少要有 1 个雷达分类"})
        errors.append("没有雷达分类")
    seen_ids = set()
    for c in cats:
        cid = str(c.get("id") or "")
        nm = str(c.get("name") or "").strip()
        if not nm:
            checks.append({"level": "error", "where": "分类", "msg": "分类名称不能为空"})
            errors.append("分类名称为空")
        if cid in seen_ids:
            checks.append({"level": "error", "where": nm, "msg": "分类 id 重复：%s" % cid})
            errors.append("分类 id 重复")
        seen_ids.add(cid)
        ths = c.get("themes") or []
        stats["themes"] += len(ths)
        if not ths:
            checks.append({"level": "error", "where": nm, "msg": "至少要有 1 个研究主题（词库）"})
            errors.append("%s 没有主题" % nm)
        if len(ths) > 12:
            checks.append({"level": "error", "where": nm, "msg": "主题数上限 12 个"})
            errors.append("%s 主题过多" % nm)
        for th in ths:
            tname = "%s / %s" % (nm, th.get("name") or th.get("id") or "未命名")
            for key in ("core_zh", "core_en", "ext_zh", "ext_en"):
                ws = th.get(key) or []
                stats["words"] += len(ws)
                if len(ws) > 400:
                    checks.append({"level": "error", "where": tname,
                                   "msg": "%s 词条 %d 个，超过 400 上限" % (key, len(ws))})
                    errors.append("%s 词条过多" % tname)
                bad = [w for w in ws if not str(w).strip() or len(str(w)) > 40]
                if bad:
                    checks.append({"level": "error", "where": tname,
                                   "msg": "%s 有 %d 个空词或超长词（>40 字）" % (key, len(bad))})
                    errors.append("%s 词条不合法" % tname)
                dup = len(ws) - len({str(w).strip() for w in ws})
                if dup > 0:
                    checks.append({"level": "warn", "where": tname,
                                   "msg": "%s 有 %d 个重复词（可忽略）" % (key, dup)})
                    warns.append("%s 重复词" % tname)
        for key in ("soft_zh", "soft_en", "hard_zh", "hard_en"):
            stats["words"] += len(c.get(key) or [])
        tr = c.get("triples") or {}
        for key in ("var_zh", "var_en", "data_zh", "data_en", "method_zh", "method_en",
                    "ctx_zh", "ctx_en"):
            rules = tr.get(key) or []
            stats["regex"] += len(rules)
            if len(rules) > 40:
                checks.append({"level": "error", "where": "%s · %s" % (nm, key),
                               "msg": "单组正则上限 40 条"})
                errors.append("%s 正则过多" % nm)
            for i, p in enumerate(rules, 1):
                before = len([x for x in checks if x["level"] == "error"])
                _radar_check_regex(p, "%s · %s #%d" % (nm, key, i), checks)
                if len([x for x in checks if x["level"] == "error"]) > before:
                    errors.append("%s 第 %d 条正则不合规" % (key, i))
    jids = set()
    for j in cfg.get("journals") or []:
        stats["journals"] += 1
        jname = str(j.get("name") or j.get("id") or "未命名期刊")
        if j.get("id") in jids:
            checks.append({"level": "error", "where": jname, "msg": "期刊 id 重复"})
            errors.append("期刊 id 重复")
        jids.add(j.get("id"))
        if j.get("lang") not in ("zh", "en", "both"):
            checks.append({"level": "error", "where": jname, "msg": "语言只能是 zh / en / both"})
            errors.append("%s 语言不合法" % jname)
        if j.get("issn") and not re.fullmatch(r"\d{4}-\d{3}[\dXx]", str(j.get("issn"))):
            checks.append({"level": "warn", "where": jname, "msg": "ISSN 格式看着不对（可忽略）"})
        if not str(j.get("url") or "").startswith("http"):
            checks.append({"level": "warn", "where": jname, "msg": "直达网址为空或不是 http"})
        for w in j.get("extra_core") or []:
            if not str(w).strip():
                checks.append({"level": "error", "where": jname, "msg": "专属核心词里有空词"})
                errors.append("%s 专属词不合法" % jname)
        # V8.0.19 单刊覆盖：屏蔽词 / 模式 / 追加正则 也要过闸门，坏规则不允许落盘
        for w in j.get("block_words") or []:
            if not str(w).strip() or len(str(w)) > 40:
                checks.append({"level": "error", "where": jname,
                               "msg": "屏蔽词里有空词或超长词（>40 字）"})
                errors.append("%s 屏蔽词不合法" % jname)
        if (j.get("mode") or "add") not in ("add", "replace"):
            checks.append({"level": "error", "where": jname, "msg": "覆盖模式只能是 叠加/替换"})
            errors.append("%s 覆盖模式不合法" % jname)
        if (j.get("mode") or "add") == "replace" and not (j.get("extra_core") or []):
            checks.append({"level": "warn", "where": jname,
                           "msg": "选了「替换」但没填追加词，本刊将全部不进池"})
        xrs = [x for x in (j.get("extra_regex") or []) if str(x).strip()]
        if len(xrs) > 12:
            checks.append({"level": "error", "where": jname, "msg": "单刊追加正则上限 12 条"})
            errors.append("%s 追加正则过多" % jname)
        for i, p in enumerate(xrs, 1):
            before = len([x for x in checks if x["level"] == "error"])
            _radar_check_regex(p, "%s · 单刊追加正则 #%d" % (jname, i), checks)
            if len([x for x in checks if x["level"] == "error"]) > before:
                errors.append("%s 第 %d 条追加正则不合规" % (jname, i))
        if j.get("threshold") not in (None, "", 0):
            try:
                tv = int(j.get("threshold"))
                if not (1 <= tv <= 200):
                    raise ValueError
            except Exception:
                checks.append({"level": "error", "where": jname,
                               "msg": "单刊阈值必须是 1~200 的整数"})
                errors.append("%s 单刊阈值不合法" % jname)
    # 冒烟测试：拿内置样例真跑一遍打分 + 三元组，确认不会抛异常、不超时
    samples = []
    t0 = time.time()
    for lang, title in _RADAR_SAMPLES:
        try:
            r = _radar_match(title, cfg, "", None, lang)
            samples.append({"lang": lang, "title": title, "pass": r["pass"], "score": r["score"],
                            "theme": r.get("theme"), "reason": r.get("reason"),
                            "triple": r.get("triple")})
        except Exception as e:
            checks.append({"level": "error", "where": "冒烟测试",
                           "msg": "样例「%s」跑不通：%r" % (title[:18], e)})
            errors.append("打分引擎异常")
    dt = time.time() - t0
    if dt > 3:
        checks.append({"level": "error", "where": "冒烟测试",
                       "msg": "5 条样例耗时 %.1fs，规则可能过重" % dt})
        errors.append("匹配过慢")
    if not errors:
        checks.append({"level": "ok", "where": "整体",
                       "msg": "校验通过：%d 个分类 / %d 个主题 / %d 个词条 / %d 条正则 / %d 本刊 · 样例 %.2fs"
                              % (stats["cats"], stats["themes"], stats["words"],
                                 stats["regex"], stats["journals"], dt)})
    return {"ok": not errors, "checks": checks, "errors": errors, "warns": warns,
            "samples": samples, "stats": stats}


# ---------------- 文献条目存储 ----------------

def _radar_init():
    _lab_init()
    c = _lab_conn()
    try:
        c.execute("""CREATE TABLE IF NOT EXISTS radar_items(
            id TEXT PRIMARY KEY, cat TEXT, jid TEXT, journal TEXT, tier TEXT, lang TEXT,
            title TEXT, url TEXT, doi TEXT, pub TEXT, score INT, themes TEXT, hits TEXT,
            vpair TEXT, evidence TEXT, method TEXT, context TEXT, created TEXT,
            vtype TEXT DEFAULT '', abs_cached TEXT DEFAULT '')""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_radar_cat ON radar_items(cat, created)")
        # V8.1.1：vtype/abs_cached 列迁移必须在 _radar_init 里做，不能只放在 _works_init——
        # 否则旧库只要没触发过文献卡功能，抓取 INSERT 带 vtype 就报
        # 「table radar: items has no column named vtype」（另一台电脑已复现）。
        for _sql in ("ALTER TABLE radar_items ADD COLUMN vtype TEXT DEFAULT ''",
                     "ALTER TABLE radar_items ADD COLUMN abs_cached TEXT DEFAULT ''",
                     "ALTER TABLE radar_items ADD COLUMN abstract TEXT DEFAULT ''",
                     "CREATE TABLE IF NOT EXISTS radar_day("
                     "day TEXT PRIMARY KEY, total INT, pairs INT, snap TEXT)"):
            try:
                c.execute(_sql)
            except Exception:
                pass
        # ---- V8.2.9：跨端共享「已见指纹库」+ 每刊增量水位线 ----
        # radar_seen：DOI 主键，一条文献全库唯一；pooled=是否曾入池，cats=曾归入的专题集合。
        # 作用：①抓取前认出已抓过的 DOI 直接跳过（省下载/打分/匹配）；②题录缓存跨天去重；
        # ③入池判重的权威源（同 DOI 同 cat 唯一，跨 cat 允许一稿多专题）。
        try:
            c.execute("""CREATE TABLE IF NOT EXISTS radar_seen(
                doi TEXT PRIMARY KEY, title TEXT, url TEXT, pooled INT DEFAULT 0,
                cats TEXT DEFAULT '', score INT DEFAULT 0, pub TEXT DEFAULT '',
                first_seen TEXT, last_seen TEXT, src TEXT DEFAULT '')""")
            c.execute("CREATE INDEX IF NOT EXISTS idx_seen_last ON radar_seen(last_seen)")
        except Exception:
            pass
        # radar_wm：每刊水位线。last_deposited=上次抓到的最新 Crossref deposited 日期，
        # 下轮 from-deposit-date 从此日期回退几天抓增量，避免全量重翻 15 年。
        try:
            c.execute("""CREATE TABLE IF NOT EXISTS radar_wm(
                jid TEXT PRIMARY KEY, last_deposited TEXT, last_pub TEXT,
                last_run TEXT, n_seen INT DEFAULT 0)""")
        except Exception:
            pass
        c.commit()
    finally:
        c.close()


def _fp_norm(doi, url=""):
    """V8.2.9：文献指纹——DOI 优先（小写去前缀），无 DOI 回退 url 的 md5。
    返回 ('doi', 值) 或 ('url', 值)；调用方用它拼 radar_seen 的 doi 主键。"""
    d = str(doi or "").strip().lower()
    if d.startswith("https://doi.org/"):
        d = d[len("https://doi.org/"):]
    if d.startswith("doi:"):
        d = d[4:]
    if d:
        return "doi:" + d
    u = str(url or "").strip()
    return "url:" + hashlib.md5(u.encode("utf-8")).hexdigest()[:24] if u else ""


def _radar_seen_load():
    """加载全库已见指纹 {doi_key: (pooled, cats)}，抓取前一次读入内存供 O(1) 查重。"""
    out = {}
    try:
        c = _lab_conn()
        for doi, pooled, cats in c.execute("SELECT doi,pooled,cats FROM radar_seen"):
            out[doi] = (int(pooled or 0), str(cats or ""))
        c.close()
    except Exception:
        pass
    return out


def _radar_seen_upsert(rows):
    """把新指纹写入 radar_seen（本地权威）。rows: [(doi,title,url,pooled,cats,score,pub,src),...]
    冲突时 pooled/cats 取并集（一稿多专题），last_seen 更新。"""
    if not rows:
        return
    try:
        c = _lab_conn()
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        for doi, title, url, pooled, cats, score, pub, src in rows:
            old = c.execute("SELECT pooled,cats FROM radar_seen WHERE doi=?", (doi,)).fetchone()
            if old:
                _p = int(old[0] or 0) | int(pooled or 0)
                _cs = set(filter(None, str(old[1] or "").split(","))) | set(filter(None, str(cats or "").split(",")))
                c.execute("UPDATE radar_seen SET pooled=?,cats=?,last_seen=?,score=MAX(score,?) WHERE doi=?",
                          (_p, ",".join(sorted(_cs)), now, int(score or 0), doi))
            else:
                c.execute("INSERT INTO radar_seen(doi,title,url,pooled,cats,score,pub,first_seen,last_seen,src) "
                          "VALUES(?,?,?,?,?,?,?,?,?,?)",
                          (doi, str(title or "")[:200], str(url or ""), int(pooled or 0), str(cats or ""),
                           int(score or 0), str(pub or ""), now, now, str(src or "")))
        c.commit()
        c.close()
    except Exception as e:
        log("radar_seen 写入失败: %r" % (e,))


def _radar_wm_get(jid):
    """读某刊水位线（上次抓到的最新 deposited 日期）。"""
    try:
        c = _lab_conn()
        r = c.execute("SELECT last_deposited FROM radar_wm WHERE jid=?", (jid,)).fetchone()
        c.close()
        return str(r[0] or "") if r else ""
    except Exception:
        return ""


def _radar_wm_set(jid, deposited, n_seen):
    try:
        c = _lab_conn()
        c.execute("INSERT OR REPLACE INTO radar_wm(jid,last_deposited,last_run,n_seen) VALUES(?,?,?,?)",
                  (jid, str(deposited or ""), time.strftime("%Y-%m-%d %H:%M:%S"), int(n_seen or 0)))
        c.commit()
        c.close()
    except Exception:
        pass


def _radar_fp_sync_pull():
    """V8.2.9：客户端从中心服务器拉取已见指纹，合并进本地 radar_seen。
    服务端(REBANG_SERVER=1)是中心，跳过。失败静默，不影响抓取。"""
    if os.environ.get("REBANG_SERVER"):
        return 0
    try:
        url = FP_SYNC_SERVER + "/api/radar/fp/pull?sharecode=" + FP_SYNC_CODE
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read().decode("utf-8") or "{}")
        fps = data.get("fps") or []
        if not fps:
            return 0
        c = _lab_conn()
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        n = 0
        for row in fps:
            doi = str(row[0] or "")
            if not doi:
                continue
            old = c.execute("SELECT pooled,cats FROM radar_seen WHERE doi=?", (doi,)).fetchone()
            if old:
                _p = int(old[0] or 0) | int(row[2] or 0)
                _cs = set(filter(None, str(old[1] or "").split(","))) | set(filter(None, str(row[3] or "").split(",")))
                c.execute("UPDATE radar_seen SET pooled=?,cats=?,last_seen=? WHERE doi=?", (_p, ",".join(sorted(_cs)), now, doi))
            else:
                c.execute("INSERT INTO radar_seen(doi,title,pooled,cats,score,pub,first_seen,last_seen,src) "
                          "VALUES(?,?,?,?,?,?,?,?,?)",
                          (doi, str(row[1] or "")[:200], int(row[2] or 0), str(row[3] or ""),
                           int(row[4] or 0), str(row[5] or ""), now, now, "sync"))
                n += 1
        c.commit()
        c.close()
        return n
    except Exception:
        return 0


def _radar_fp_sync_push():
    """V8.2.9：客户端把本地新指纹推给中心服务器（幂等 upsert）。服务端跳过。"""
    if os.environ.get("REBANG_SERVER"):
        return 0
    try:
        c = _lab_conn()
        # 只推本地新增（src != 'sync'），避免把刚拉下来的又推回去
        rows = c.execute("SELECT doi,title,pooled,cats,score,pub FROM radar_seen "
                         "WHERE src!='sync' OR src IS NULL LIMIT 50000").fetchall()
        c.close()
        if not rows:
            return 0
        fps = [[r[0], r[1], r[2], r[3], r[4], r[5]] for r in rows]
        body = json.dumps({"fps": fps, "sharecode": FP_SYNC_CODE}).encode("utf-8")
        req = urllib.request.Request(FP_SYNC_SERVER + "/api/radar/fp/push", data=body,
                                     headers={"Content-Type": "application/json", "User-Agent": UA}, method="POST")
        with urllib.request.urlopen(req, timeout=30) as r:
            out = json.loads(r.read().decode("utf-8") or "{}")
        # 推成功后把本地标记为已同步，避免每轮重复推全量
        if out.get("ok"):
            c = _lab_conn()
            c.execute("UPDATE radar_seen SET src='sync' WHERE src!='sync' OR src IS NULL")
            c.commit()
            c.close()
        return len(fps)
    except Exception:
        return 0


def _radar_src_feed(sid, limit=20):
    """V8.0.22：复用主程序解析器抓「经济期刊」分类下的源（crossref / rss / 站点专用都能跑）。"""
    s = _SRC_BY_ID.get(str(sid or ""))
    if not s:
        return []
    items = run_parser(s)
    out = []
    for it in (items or [])[:limit]:
        t = (it.get("title") or "").strip()
        u = (it.get("url") or "").strip()
        if not t or not u.startswith("http"):
            continue
        out.append({"title": t, "url": u, "extra": (it.get("extra") or "")[:40]})
    return out


def _radar_feed(j, limit=20, years=10, seen=None, wm_sink=None):
    """按期刊 feed 形态取最新文章 → [{title,url,pub,doi,abstract?}]
    V8.2.9：crossref 深抓带 seen（前置去重）+ wm_sink（水位线回写），其余源不变。"""
    kind, arg = (j.get("feed") or ["none", ""])[0], (j.get("feed") or ["none", ""])[1]
    if kind == "none":
        return []
    if kind == "src":
        items = _radar_src_feed(arg, limit)
    elif kind == "crossref":
        items = _radar_crossref_deep(arg, years=years, seen=seen, wm_sink=wm_sink)   # V8.2.9：前置去重+水位线
        if not items:                                    # 深抓失败退回「最新 20 条」
            u = CROSSREF_API % arg
            items = p_crossref(u)
    elif kind == "ajcass2":
        ref = urllib.parse.quote(j.get("url") or "", safe="")
        u = ("https://api.ajcass.com/api/SiteWebApi/GetCurrentPeriod?JournalID="
             + str(arg) + "&ref=" + ref)
        items = p_ajcass2(u)
    elif kind == "ajcassmag":
        items = p_ajcassmag(arg)
    elif kind == "cnki":
        items = p_cnki_portal(arg)
    elif kind == "magtech":
        items = p_magtech_toc(arg)
    elif kind == "isc":
        items = p_isc_qk(arg)
    else:
        return []
    out = []
    for it in (items or [])[:max(limit, 40) if kind == "crossref" else limit]:
        t = (it.get("title") or "").strip()
        if not t:
            continue
        u = (it.get("url") or "").strip()
        doi = ""
        m = re.search(r"doi\.org/(10\.[^\s&?#]+)", u)
        if m:
            doi = m.group(1)
        out.append({"title": t, "url": u, "doi": doi,
                    "pub": ((it.get("extra") or "") or (it.get("pub") or ""))[:40],
                    "abstract": (it.get("abstract") or "")[:1500]})
    return out


def _fetch_err_code(err):
    """V8.0.26 [抓取诊断]：把抓取异常归类成稳定 code，供报告卡按 code 分组。
    用户原话：「抓取失败」和「服务没响应」是两件事，混为一谈等于没诊断。"""
    s = str(err or "")
    if re.search(r"timed?\s*out|timeout|超时|time.?out", s, re.I):
        return "TIMEOUT"
    if re.search(r"HTTP\s*5\d\d|bad gateway|service unavailable|网关|服务不可用", s, re.I):
        return "HTTP_5XX"
    if re.search(r"HTTP\s*4\d\d|forbidden|unauthorized|403|401", s, re.I):
        return "HTTP_4XX"
    if re.search(r"refused|getaddrinfo|name or service|unreachable|dns|连接|拒绝", s, re.I):
        return "NETWORK"
    if re.search(r"json|parse|解析|decode|格式", s, re.I):
        return "PARSE"
    if re.search(r"empty|无数据|空|没有", s, re.I):
        return "EMPTY"
    return "OTHER"


def radar_fetch(cid="", limit=25, jids=None):
    """V8.0.26 [26]：jids 不空时只抓指定期刊（「只重试失败」用），其余逻辑不变。"""
    cfg = _radar_load()
    cats = [c for c in (cfg.get("categories") or []) if c.get("enabled", True)]
    if cid:
        cats = [c for c in cats if c.get("id") == cid]
    if not cats:
        if _LABV55:
            _LABV55.set_status("error", "没有启用的雷达分类")
        return {"ok": False, "error": "没有启用的雷达分类", "code": "NO_CAT"}
    if _LABV55:
        _LABV55.set_status("running", "抓取最新期刊中…")
    jobs = []
    only = set(str(x) for x in (jids or []) if str(x).strip())
    for j in cfg.get("journals") or []:
        if not j.get("enabled", True):
            continue
        if only and str(j.get("id")) not in only:
            continue
        if not only and not set(j.get("cats") or []) & {c["id"] for c in cats}:
            continue
        jobs.append(j)
    if not jobs:
        _msg = ("指定的期刊已不存在或已停用" if only else "这个分类下还没有启用的期刊源（去「期刊源」勾选）")
        if _LABV55:
            _LABV55.set_status("error", _msg)
        return {"ok": False, "error": _msg, "code": "NO_JOURNALS"}
    _radar_init()
    # V8.2.9：跨端同步——先从中心服务器拉取已见指纹合并进本地，再加载全库 seen 供前置去重。
    # 服务端(REBANG_SERVER)是中心，pull 内部直接跳过；失败静默不影响抓取。
    _pull_n = _radar_fp_sync_pull()
    _seen = _radar_seen_load()          # {doi_key: (pooled, cats)}
    _wm_by_jid = {j["id"]: _radar_wm_get(j["id"]) for j in jobs}
    _wm_sinks = {}                       # jid -> {"date": 本轮最新 deposited}，写库阶段落盘
    years = 10
    try:
        years = max(2, min(15, int(cfg.get("radarYears") or 10)))   # V8.2.8：可配 5–15，默认 10
    except Exception:
        pass
    results, added, scanned = [], 0, 0
    _pair_tried, _pair_kept = [0], [0]     # V8.1.3：变量对抽取口径——尝试抽的 / 抽出且入库的
    _VP_DROPS.clear()                      # 抽取归因按轮统计
    # V8.1.29：抓取数字进度——每抓完一本刊 +1，实时写进度文件供前端显示「已抓取 X/N」
    _done = [0]
    _total = len(jobs)
    _report_fetch_progress(0, _total)

    # ================= V8.2.8 流水线：抓取(producer) → 并行匹配 → 单写者批量落库 =================
    # 抓取阶段保留快慢道分离（网络IO、易429的源慢走），匹配阶段用线程池并行（纯CPU正则），
    # 写库阶段单线程 executemany 批量提交（SQLite 单写者），题录缓存直接落盘（子进程内）。
    from concurrent.futures import ThreadPoolExecutor, wait
    from threading import Thread as _Thread
    from queue import Queue as _Queue

    slow_kinds = {"crossref", "ajcass2"}
    slow = [j for j in jobs if (j.get("feed") or ["none"])[0] in slow_kinds]
    fast = [j for j in jobs if (j.get("feed") or ["none"])[0] not in slow_kinds]

    # 共享计数（加锁）
    _stat_lk = threading.Lock()
    scan_n = [0]
    tried_n = [0]
    kept_n = [0]

    # 匹配 worker：纯 CPU 正则打分 + 三元组抽取，不碰数据库
    def match_items(j, items):
        cat = _radar_cat(cfg, (j.get("cats") or ["rc_fam"])[0])
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        rows = []          # 待写 radar_items
        rt_rows = []       # 全量题录缓存（含未入池）
        seen_rows = []     # V8.2.9：待写 radar_seen 指纹（含未入池）
        _tried = _kept = 0
        for it in items:
            r = _radar_match(it["title"], cfg, cat["id"], j,
                             abstract=it.get("abstract") or "")
            rt_rows.append((bool(r.get("pass")), r.get("score"), r.get("lang") or "", r.get("theme") or ""))
            # V8.2.9：每条（含未入池）都登记已见指纹，供跨端/跨天去重。
            fk = _fp_norm(it.get("doi"), it.get("url"))
            if fk:
                seen_rows.append((fk, it.get("title", ""), it.get("url", ""),
                                  1 if r.get("pass") else 0, cat["id"], r.get("score", 0),
                                  it.get("pub", ""), j["id"]))
            if not r["pass"]:
                continue
            # V8.2.9：入池键 = md5(DOI指纹|专题)，同 DOI 同 cat 唯一，跨 cat 允许一稿多专题。
            # 无 DOI 用 url 兜底（指纹已含 url: 前缀），保证旧行为不退化。
            _key = (fk or ("url:" + hashlib.md5(it["url"].encode("utf-8")).hexdigest()[:24]))
            rid = hashlib.md5((_key + "|" + cat["id"]).encode("utf-8")).hexdigest()[:16]
            t3 = r.get("triple") or {}
            if (t3.get("var") or "").strip() or (t3.get("why") or "").strip():
                _tried += 1
            if (t3.get("var") or "").strip():
                _kept += 1
            ins_score = r["score"]
            if not (t3.get("var") or "").strip():
                ins_score = min(ins_score, 6)
            elif str(t3.get("why") or "").startswith("R2_SOFT"):
                ins_score = max(1, round(ins_score * 0.9))
            rows.append((
                rid, cat["id"], j["id"], j["name"], j.get("tier", ""), r["lang"],
                it["title"], it["url"], it["doi"], it["pub"], ins_score,
                json.dumps([r.get("theme")], ensure_ascii=False),
                json.dumps(r.get("hits") or [], ensure_ascii=False),
                t3.get("var", ""), t3.get("evidence", ""), t3.get("method", ""),
                t3.get("context", ""), now, t3.get("vtype", ""),
                (it.get("abstract") or "")[:1500]))
        return j, cat["id"], rows, rt_rows, _tried, _kept, seen_rows

    # 写库队列：匹配完一本就投递，单写者消费
    _write_q = _Queue()
    _SENTINEL = object()
    _items_by_jid = {}   # jid -> items，供写库阶段拼全量题录详情
    _items_lk = threading.Lock()

    def match_pool(lane, workers):
        """并发匹配一批刊；每本匹配完立即把结果投进写库队列。"""
        def do(j, items):
            try:
                res = match_items(j, items)
                _write_q.put(res)
            except Exception as e:
                _write_q.put((j, "", [], [], 0, 0, [], "匹配失败: %s" % str(e)[:60]))
        ex = ThreadPoolExecutor(max_workers=workers)
        try:
            futs = [ex.submit(do, j, items) for j, items in lane]
            for f in futs:
                f.result()
        finally:
            ex.shutdown(wait=True)

    def fetch_lane(lane, workers, timeout):
        """抓取一批刊（网络IO），每抓完一本立即交给匹配线程池；返回 (jid, err) 列表。"""
        def work(j):
            try:
                _sink = {"date": _wm_by_jid.get(j["id"], "")}
                _wm_sinks[j["id"]] = _sink
                items = _radar_feed(j, limit, years, seen=_seen, wm_sink=_sink)
                if not items:
                    return j, [], "该源本次没有返回可用条目（适配器可能已失效）"
                return j, items, ""
            except Exception as e:
                return j, [], str(e)[:90]
            finally:
                with _PROGRESS_LK:
                    _done[0] += 1
                    _report_fetch_progress(_done[0], _total)

        handed = []   # 已成功抓取并交给匹配的 (j, items)
        ex = ThreadPoolExecutor(max_workers=workers)
        try:
            futs = [(j, ex.submit(work, j)) for j in lane]
            wait([f for _, f in futs], timeout=timeout)
            errs = []
            for j, f in futs:
                if f.done():
                    try:
                        _j, items, err = f.result()
                    except Exception as e:
                        _j, items, err = j, [], str(e)[:90]
                else:
                    f.cancel()
                    _j, items, err = j, [], "TIMEOUT 抓取超时（该源响应慢，稍后可单独重试）"
                if err:
                    errs.append((_j, err))
                else:
                    handed.append((_j, items))
                    with _items_lk:
                        _items_by_jid[_j["id"]] = items
            return handed, errs
        finally:
            ex.shutdown(wait=False)

    # 两道抓取并行跑；每道抓完把 handed 交给匹配线程池（流水线重叠）
    _lane_out = {}
    _lane_errs = []
    _lanes = []
    if slow:
        _lanes.append(("slow", slow, 3, 420))
    if fast:
        _lanes.append(("fast", fast, 6, 200))

    def _run_lane(name, lane, workers, timeout):
        handed, errs = fetch_lane(lane, workers, timeout)
        _lane_out[name] = handed
        _lane_errs.extend(errs)
        if handed:
            match_pool(handed, max(2, min(4, workers)))   # 匹配并发 2–4

    _ths = [_Thread(target=_run_lane, args=(n, l, w, t), daemon=True) for n, l, w, t in _lanes]
    for _t in _ths:
        _t.start()
    for _t in _ths:
        _t.join()
    _write_q.put(_SENTINEL)

    # 单写者：批量写 radar_items + 全量题录直接落盘
    err_by_jid = {j["id"]: e for j, e in _lane_errs}
    _INS_SQL = ("INSERT OR IGNORE INTO radar_items(id,cat,jid,journal,tier,lang,title,url,"
                "doi,pub,score,themes,hits,vpair,evidence,method,context,created,vtype,abstract) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)")
    _keep_by_jid = {}
    _now0 = time.strftime("%Y-%m-%d %H:%M:%S")
    with _LAB_WLOCK:
        c = _lab_conn()
        try:
            while True:
                item = _write_q.get()
                if item is _SENTINEL:
                    break
                j, cat_id, rows, rt_rows, _tried, _kept = item[:6]
                seen_rows = item[6] if len(item) > 6 and isinstance(item[6], list) else []
                err = item[7] if len(item) > 7 else ""
                scanned += len(rt_rows)
                tried_n[0] += _tried
                kept_n[0] += _kept
                _keep_by_jid[j["id"]] = _keep_by_jid.get(j["id"], 0) + (len(rows) if rows else 0)
                if rows:
                    c.executemany(_INS_SQL, rows)   # 批量写，一次 executemany
                # V8.2.9：登记已见指纹到 radar_seen（含未入池），同连接同事务
                for (fk, _title, _url, _pooled, _cat, _score, _pub, _src) in seen_rows:
                    try:
                        old = c.execute("SELECT pooled,cats FROM radar_seen WHERE doi=?", (fk,)).fetchone()
                        if old:
                            _p = int(old[0] or 0) | int(_pooled or 0)
                            _cs = set(filter(None, str(old[1] or "").split(","))) | {_cat}
                            c.execute("UPDATE radar_seen SET pooled=?,cats=?,last_seen=?,score=MAX(score,?) WHERE doi=?",
                                      (_p, ",".join(sorted(_cs)), _now0, int(_score or 0), fk))
                        else:
                            c.execute("INSERT INTO radar_seen(doi,title,url,pooled,cats,score,pub,first_seen,last_seen,src) "
                                      "VALUES(?,?,?,?,?,?,?,?,?,?)",
                                      (fk, str(_title or "")[:200], str(_url or ""), int(_pooled or 0), _cat,
                                       int(_score or 0), str(_pub or ""), _now0, _now0, _src))
                        _seen[fk] = (int(_pooled or 0), _cat)   # 更新内存 seen，供本轮后续刊前置去重
                    except Exception:
                        pass
                # V8.2.9：落本刊水位线（最新 deposited），下轮只抓增量
                _sk = _wm_sinks.get(j["id"])
                if _sk and _sk.get("date"):
                    try:
                        c.execute("INSERT OR REPLACE INTO radar_wm(jid,last_deposited,last_run,n_seen) VALUES(?,?,?,?)",
                                  (j["id"], _sk["date"], _now0, len(rt_rows)))
                    except Exception:
                        pass
                if err:
                    err_by_jid[j["id"]] = err
                # 全量题录（含未入池 + 详情）直接落盘
                rt_full = []
                _now = time.strftime("%Y-%m-%d %H:%M:%S")
                _day = time.strftime("%Y-%m-%d")
                for i, (pooled, sc, lg, th) in enumerate(rt_rows):
                    it = _items_by_jid.get(j["id"], [])[i] if i < len(_items_by_jid.get(j["id"], [])) else {}
                    rt_full.append((_day, _now, j["id"], j["name"], cat_id,
                                    it.get("title", "")[:200], it.get("url", ""),
                                    it.get("doi", ""), it.get("pub", ""),
                                    pooled, sc, lg, th,
                                    {"abstract": it.get("abstract", "")}))
                _rt_write_rows_direct(rt_full)
            c.commit()
        finally:
            c.close()
    added = sum(_keep_by_jid.values())
    _pair_tried[0], _pair_kept[0] = tried_n[0], kept_n[0]

    # 汇总结果（按 jobs 原顺序，保证报告稳定）
    for j in jobs:
        jid = j["id"]
        if jid in err_by_jid:
            err = err_by_jid[jid]
            results.append({"jid": jid, "name": j["name"], "n": 0, "kept": 0,
                            "err": err, "code": _fetch_err_code(err)})
        else:
            n_items = len(_items_by_jid.get(jid, []))
            results.append({"jid": jid, "name": j["name"], "n": n_items,
                            "kept": _keep_by_jid.get(jid, 0)})
    cfg["lastFetch"] = time.strftime("%Y-%m-%d %H:%M:%S")
    # V8.1.3（专修文档 六）：抽取归因落盘 —— 每轮写「抽取N→通过M→丢弃K(R1–R6分布)」，
    # 通过率看得见，不再只有一句"已弃 6 条"
    try:
        cfg["lastExtract"] = {
            "at": cfg["lastFetch"], "cand": scanned,
            "tried": _pair_tried[0], "pairKept": _pair_kept[0],
            "kept": added,
            "drops": dict(_VP_DROPS),
            "dropN": sum(_VP_DROPS.values()),
            "years": years,
        }
    except Exception:
        pass
    # V8.0.21：抓取健康度写回期刊配置（适配器坏了看得见）
    jmap = {j["id"]: j for j in (cfg.get("journals") or [])}
    for r in results:
        j = jmap.get(r.get("jid"))
        if not j:
            continue
        if r.get("err"):
            j["lastErr"] = time.strftime("%Y-%m-%d %H:%M") + " " + str(r["err"])[:60]
        else:
            j["lastOk"] = time.strftime("%Y-%m-%d %H:%M")
            j["lastScanN"] = r.get("n") or 0
            j["lastKept"] = r.get("kept") or 0
    try:
        _radar_write(cfg)
    except Exception:
        pass
    # V8.2.9：把本地新指纹推给中心服务器（三端共享已见，客户端生效，服务端跳过）
    _push_n = _radar_fp_sync_push()
    ok_j = [x for x in results if not x.get("err")]
    err_j = [x for x in results if x.get("err")]
    # V8.3.6 R10：周期速览抓取状态机——成功写 idle（允许算本期新增），全失败写 error（不得静默显示旧数据）
    if _LABV55:
        if ok_j:
            _LABV55.set_status("idle", "")
        else:
            _LABV55.set_status("error", "本次抓取 %d 本刊全部失败：%s" % (
                len(err_j), "；".join(str(x.get("err") or "")[:40] for x in err_j[:3])))
    # V8.0.26 [26]：报告卡按 code 分组 + 失败期刊 id 列表（供「只重试失败」）
    by_code = {}
    for x in err_j:
        by_code.setdefault(x.get("code") or "OTHER", []).append(x.get("name") or x.get("jid"))
    return {"ok": True, "scanned": scanned, "added": added, "journals": results,
            "okN": len(ok_j), "errN": len(err_j),
            "byCode": {k: len(v) for k, v in by_code.items()},
            "failedJids": [x.get("jid") for x in err_j],
            "fpSync": {"pulled": _pull_n, "pushed": _push_n},
            "msg": "成功 %d 本 · 失败 %d 本 · %d 条入池" % (len(ok_j), len(err_j), added)}


def _lit_score100(r):
    """V8.0.25 P0-5：相关度＝未截断规则分（0–100）。
    原始分（核心10/拓展4）太粗：一篇命中 1 个核心词的文献全是 10 分，排序毫无区分度。
    现在换算成 0–100 并叠加 期刊等级 / 三元组完整度 / DOI 几个真实信号，同页
    至少出现 3 个不同分值。"""
    raw = r["score"] or 0
    s = 25 + raw * 5
    tier = str(r["tier"] or "")
    if "权威" in tier:
        s += 3
    elif "核心" in tier or "顶刊" in tier:
        s += 2
    if r["vpair"]:
        s += 3
    if r["method"]:
        s += 2
    if r["context"]:
        s += 1
    if r["doi"]:
        s += 1
    return max(0, min(100, int(s)))


def _rd_theme_label(name):
    """把内部主题 id 显示成贴合功能的中文名；不影响数据库原始值。"""
    m = {"rc_fam": "家庭金融与养老金融", "family_finance": "家庭金融",
         "behavioral": "行为经济学与行为金融学", "pension": "养老保障体系",
         "housing": "住房财富与跨期配置", "finance": "家庭金融与家庭储蓄"}
    s = str(name or "")
    return m.get(s, s or "未分类")


def radar_items(cid="", days=0, theme="", limit=120, q=""):
    _radar_init()
    c = _lab_conn()

    def _jlist(v):
        """兼容旧数据：themes/hits 早期被写成纯文本，统一按字符串数组读出。"""
        if not v:
            return []
        try:
            x = json.loads(v)
            if isinstance(x, list):
                return x
            return [x] if x else []
        except Exception:
            return [str(v)]

    try:
        where, args = [], []
        if cid:
            where.append("cat=?")
            args.append(cid)
        if days:
            where.append("created>=?")
            args.append(_lab_day_shift(time.strftime("%Y-%m-%d"), -int(days)) + " 00:00:00")
        if q:
            where.append("(title LIKE ? OR vpair LIKE ? OR context LIKE ?)")
            args += ["%" + q + "%"] * 3
        sql = ("SELECT * FROM radar_items" + (" WHERE " + " AND ".join(where) if where else "")
               + " ORDER BY created DESC, score DESC LIMIT ?")
        args.append(max(1, min(500, int(limit or 120))))
        rows = c.execute(sql, args).fetchall()
        out = []
        for r in rows:
            themes = _jlist(r["themes"])
            if theme and theme not in (themes or []):
                continue
            out.append({"id": r["id"], "cat": r["cat"], "jid": r["jid"],
                        "journal": r["journal"], "tier": r["tier"], "lang": r["lang"],
                        "title": r["title"], "url": r["url"], "doi": r["doi"], "pub": r["pub"],
                        "score": _lit_score100(r), "scoreRaw": r["score"],
                        "theme": _rd_theme_label((themes or [""])[0]),
                        "hits": _jlist(r["hits"]), "vpair": r["vpair"],
                        "vtype": (r["vtype"] if "vtype" in r.keys() else "") or "",
                        "evidence": r["evidence"], "method": r["method"],
                        "context": r["context"], "created": r["created"]})
        return out
    finally:
        c.close()


def radar_stats():
    """V8.1.3（专修文档 五）：数据体检条——5 个数各对应一层故障：
    新增 0 → 抓取坏；参与打分远小于库内 → 窗口错；覆盖刊 5/56 → 抓取范围截断；
    薄样本多 → 门槛问题。外加本周 Δ（解决"数字不动"的感知）与连续无变化天数。"""
    _radar_init()
    cfg = _radar_load()
    c = _lab_conn()
    try:
        today = time.strftime("%Y-%m-%d")
        total = c.execute("SELECT COUNT(*) FROM radar_items").fetchone()[0]
        week = c.execute("SELECT COUNT(*) FROM radar_items WHERE created>=?",
                         (_lab_day_shift(today, -7) + " 00:00:00",)).fetchone()[0]
        byj = c.execute("SELECT jid,COUNT(*) n FROM radar_items GROUP BY jid "
                        "ORDER BY n DESC LIMIT 8").fetchall()
        enabled_j = [j for j in (cfg.get("journals") or []) if j.get("enabled", True)]
        cover_j = c.execute("SELECT COUNT(DISTINCT journal) FROM radar_items").fetchone()[0]
        n12 = c.execute("SELECT COUNT(*) FROM radar_items WHERE created>=?",
                        (_lab_day_shift(today, -365) + " 00:00:00",)).fetchone()[0]
        last_add = c.execute("SELECT MAX(substr(created,1,10)) FROM radar_items").fetchone()[0] or ""
        # 连续无变化天数：从今天往回数，库内总篇数没变的天数
        no_change = 0
        try:
            for i in range(30):
                d = _lab_day_shift(today, -i)
                row = c.execute("SELECT total FROM radar_day WHERE day=?", (d,)).fetchone()
                if row and row[0] is not None:
                    if no_change == 0 or row[0] == total:
                        no_change += 1
                    else:
                        break
                elif no_change == 0:
                    continue                 # 今天还没快照，不计入
                else:
                    break
        except Exception:
            no_change = 0
        # 本周 Δ：与 7 天前快照对比
        delta = None
        try:
            old = c.execute("SELECT total, snap FROM radar_day WHERE day=?",
                            (_lab_day_shift(today, -7),)).fetchone()
            snap_now = c.execute("SELECT snap FROM radar_day WHERE day=?", (today,)).fetchone()
            if snap_now is None:
                _snap_now = json.dumps({"pairs": []})   # radar_gap 今天跑过才有对数据
            pairs_now = 0
            if snap_now and snap_now[0]:
                try:
                    pairs_now = len((json.loads(snap_now[0]) or {}).get("pairs") or [])
                except Exception:
                    pairs_now = 0
            if old:
                old_total = old[0] or 0
                old_pairs = 0
                try:
                    old_pairs = len((json.loads(old[1] or "{}") or {}).get("pairs") or [])
                except Exception:
                    old_pairs = 0
                delta = {"added": total - old_total, "pairsDelta": pairs_now - old_pairs}
        except Exception:
            delta = None
        # 写今天的快照（保留 radar_gap 已写的 pairs/snap 字段；total 供连续无变化统计）
        try:
            ex = c.execute("SELECT pairs,snap FROM radar_day WHERE day=?", (today,)).fetchone()
            ex_pairs = ex[0] if ex else 0
            ex_snap = ex[1] if ex else "{}"
            c.execute("INSERT OR REPLACE INTO radar_day(day,total,pairs,snap) VALUES(?,?,?,?)",
                      (today, total, ex_pairs or 0, ex_snap or "{}"))
            c.commit()
        except Exception:
            pass
        # V8.0.21：文献数的 0 值三态机
        lf = cfg.get("lastFetch") or ""
        if not enabled_j:
            z = {"state": "NOT_READY", "text": "尚无文献：请先到「规则配置 · 期刊源」启用期刊源"}
        elif week == 0:
            if not lf:
                z = {"state": "FETCH_FAIL", "text": "文献 0 条：还没抓取过，点「抓取最新期刊」开始"}
            elif any(j.get("lastErr") for j in enabled_j):
                nerr = sum(1 for j in enabled_j if j.get("lastErr"))
                z = {"state": "FETCH_FAIL", "text": "近 7 天 0 篇：%d 个源上次抓取失败，请检查期刊源健康列" % nerr}
            else:
                z = {"state": "FILTERED_ALL",
                     "text": "近 7 天 0 篇：抓到了标题，但都被词库规则过滤（可在「高级 · 调试台」抽样验证）"}
        else:
            z = {"state": "OK", "text": ""}
        return {"total": total, "week": week, "zero": z,
                "byJournal": [{"jid": r[0], "n": r[1]} for r in byj],
                "health": {"n12": n12, "coverJ": cover_j, "enabledJ": len(enabled_j),
                           "lastAdd": last_add, "noChange": no_change,
                           "delta": delta, "lastFetch": lf,
                           "lastExtract": cfg.get("lastExtract") or {},
                           "years": max(2, min(15, int(cfg.get("radarYears") or 10)))
                           if str(cfg.get("radarYears") or "").strip().isdigit()
                           else (cfg.get("radarYears") or 10)}}
    finally:
        c.close()


def radar_gap(cid="", days=None, fmt="", debug=False):
    """选题缺口雷达：变量对频次 × 情境多样性 × 三分数（空白/可做/价值）。
    V8.0.21：每行输出 blank/data/value/total + 结论徽章 + 一句话选题草案（带免责）。
    V8.0.24：入库前的脏变量对在这里再拦一遍（老数据不必重抓也能立刻变干净），
    并给出 dropped[] 说明每条为什么被丢。
    V8.1.3（专修文档 二/三）：双窗——空白度只看近 12 月；证据厚度（n≥3/源≥2/
    价值度·期刊在发）看近 6 年（radarYears 可配 5–10）。同一窗口既算「没人写」又算
    「期刊在发」是对冲设计，必须拆开。薄样本不排除只降档（五档）。"""
    _radar_init()
    _works_init()
    cfg = _radar_load()
    try:
        years = max(2, min(15, int(cfg.get("radarYears") or 10)))
    except Exception:
        years = 10
    if not days:
        days = years * 365
    pools_all = lab_pool_list()
    c = _lab_conn()
    try:
        args, where = [], ["vpair<>''"]
        if cid:
            where.append("cat=?")
            args.append(cid)
        where.append("created>=?")
        args.append(_lab_day_shift(time.strftime("%Y-%m-%d"), -int(days)) + " 00:00:00")
        rows = c.execute("SELECT vpair,context,journal,tier,created,title,url,cat,vtype "
                         "FROM radar_items "
                         "WHERE " + " AND ".join(where), args).fetchall()
        # 价值度①：政策/新闻侧近 12 月命中（变量词出现在线索标题里）
        lead_rows = c.execute("SELECT title,day FROM leads WHERE day>=? LIMIT 4000",
                              (_lab_day_shift(time.strftime("%Y-%m-%d"), -365),)).fetchall()
        lib_total = c.execute("SELECT COUNT(*) FROM radar_items").fetchone()[0]
        n12_all = c.execute("SELECT COUNT(*) FROM radar_items WHERE created>=?",
                            (_lab_day_shift(time.strftime("%Y-%m-%d"), -365) + " 00:00:00",)).fetchone()[0]
    finally:
        c.close()
    m12_cut = _lab_day_shift(time.strftime("%Y-%m-%d"), -365) + " 00:00:00"
    lead_titles = [r["title"] or "" for r in lead_rows]

    _DATA_MAP = [
        (("债务", "杠杆", "debt", "credit", "loan", "房贷"),
         "CHFS 负债模块、CFPS 家庭经济", ["CHFS", "CFPS"]),
        (("住房", "房产", "房价", "housing", "house"),
         "CHFS 资产模块、UHS（城镇住户调查）", ["CHFS", "UHS"]),
        (("养老", "养老金", " pension", "pension", "retirement", "储蓄", "saving", "缴费"),
         "CHFS、CFPS、CHARLS（个人养老金模块）", ["CHFS", "CFPS", "CHARLS"]),
        (("消费", "consumption", "支出", "expenditure"),
         "CHFS 支出模块、CFPS", ["CHFS", "CFPS"]),
        (("金融素养", "financial literacy", "认知", "literacy",
          "风险偏好", "risk preference", "preferences", "偏好"),
         "CHFS 金融知识模块、CFPS 主观态度", ["CHFS", "CFPS"]),
        (("代际", "赡养", "transfer", "照料", "长期护理", "long-term care", "ltc"),
         "CHARLS、CFPS", ["CHARLS", "CFPS"]),
        (("劳动", "退休", "labor", "labour", "就业"),
         "CHARLS、CFPS", ["CHARLS", "CFPS"]),
    ]

    def _data_of(x, y):
        for keys, dsn, short in _DATA_MAP:
            if any(k in x or k in y for k in keys):
                return dsn, 0.85, short
        return "", 0.2, []

    def _pool_hit(words):
        for p in pools_all:
            for w in (p.get("auto") or []):
                if w and any(w in x for x in words):
                    return 1
        return 0

    agg = {}
    dropped = []
    for r in rows:
        k = (r["vpair"] or "").strip()
        if "↔" not in k:
            dropped.append({"vpair": k, "why": "R0_NO_PAIR", "title": r["title"] or ""})
            continue
        x0, y0 = [s.strip() for s in k.split("↔", 1)]
        if re.search(r"[A-Za-z]", x0):      # 老数据里的英文半边先尽量汉化再校验
            x0 = _vp_en2zh(x0)
        if re.search(r"[A-Za-z]", y0):
            y0 = _vp_en2zh(y0)
        lang = "zh" if re.search(r"[\u4e00-\u9fa5]", x0 + y0) else "en"
        ok, why = _vp_check(_vp_canon(x0), _vp_canon(y0), lang, r["title"] or "")
        if not ok:
            dropped.append({"vpair": k, "why": why, "title": r["title"] or ""})
            continue
        x, y = _vp_canon(x0), _vp_canon(y0)
        key = " ↔ ".join(sorted([x, y]))          # 同义/倒序合并成一组
        a = agg.setdefault(key, {"pair": "%s ↔ %s" % (x, y), "n": 0, "ctx": {},
                                 "journals": set(), "months": {}, "last": "",
                                 "items": [], "cat": r["cat"], "assoc": False,
                                 "n12": 0, "j12": set(), "months12": {}})
        a["n"] += 1
        is12 = (r["created"] or "") >= m12_cut
        if is12:
            a["n12"] += 1
            if r["journal"]:
                a["j12"].add(r["journal"])
        if (r["vtype"] or "") == "assoc" or _vp_is_assoc(r["title"] or ""):
            a["assoc"] = True
        ctx = (r["context"] or "未标注").strip() or "未标注"
        a["ctx"][ctx] = a["ctx"].get(ctx, 0) + 1
        if r["journal"]:
            a["journals"].add(r["journal"])
        mon = (r["created"] or "")[:7]
        if mon:
            a["months"][mon] = a["months"].get(mon, 0) + 1
            if is12:
                a["months12"][mon] = a["months12"].get(mon, 0) + 1
        if (r["created"] or "") > a["last"]:
            a["last"] = r["created"]
        if len(a["items"]) < 3:
            a["items"].append({"title": r["title"], "url": r["url"], "journal": r["journal"]})
    out = []
    for k, a in agg.items():
        nctx = len(a["ctx"])
        # 撞车 = 同月发表 ≥2 篇的月份数（同月同变量对 = 大概率撞车）
        # V8.1.3：空白度撞车看 12 月窗；6 年撞车只做展示信号
        collide12 = sum(1 for _, v in a["months12"].items() if v >= 2)
        collide = sum(1 for _, v in a["months"].items() if v >= 2)
        signal = ""
        if a["n"] >= 3 and nctx <= 1:
            signal = "热门但情境单一（可能缺中国农村 / 失能老人 / 灵活就业等样本）"
        elif a["n"] <= 1:
            signal = "组合稀缺（近一年只有 1 篇，交叉方向近乎空白）"
        elif nctx >= 4:
            signal = "情境已铺开，适合做异质性比较"
        # ---- 三分数 ----
        parts = k.split("↔")
        x = parts[0].strip() if parts else k
        y = parts[1].strip() if len(parts) > 1 else ""
        # 空白度：只看近 12 月（专修文档 二：与"期刊在发"拆双窗）
        blank = 0.4 * (1 - min(a["n12"] / 3.0, 1)) + \
            0.6 * ((1.0 if collide12 == 0 else 0.4) * (1.0 if len(a["j12"]) <= 1 else 0.6))
        dsn, dsc, dshort = _data_of(x, y)
        # 价值度：政策侧命中 / 期刊侧篇数（6 年窗 = "这本刊会发这个题"）/ 是否命中专题池
        words = [w for w in (x, y) if len(w) >= 2]
        pol_hits = sum(1 for t in lead_titles if any(w in t for w in words)) if words else 0
        v1 = 1.0 if pol_hits > 3 else (0.6 if pol_hits >= 1 else 0.2)
        v2 = 1.0 if a["n"] >= 3 else (0.6 if a["n"] >= 1 else 0.2)
        v3 = _pool_hit(words + ([w for w in k.replace("↔", " ").split()] if k else []))
        value = 0.4 * v1 + 0.4 * v2 + 0.2 * v3
        total = 0.4 * blank + 0.35 * dsc + 0.25 * value
        capped = ""
        if not dsn:
            capped = "需自建数据，短期不可做"
        if re.search(r"[A-Za-z]{3}", x + y):
            total = min(total, 0.69)
            capped = "英文原题未归一（可读，但不计入🟢）"
        if a.get("assoc"):
            # 「A 与 B 的关系」是并列不是因果：只进价值度，绝不允许占 🟢 的位置
            total = min(total, 0.69)
            capped = "并列关系（非因果，不计入🟢）· 建议先做描述性"
        out.append({"pair": k, "n": a["n"], "n12": a["n12"], "ctxN": nctx,
                    "ctx": sorted(a["ctx"].items(), key=lambda z: -z[1])[:5],
                    "journals": sorted(a["journals"])[:5], "last": a["last"],
                    "srcN": len(a["journals"]), "src12": len(a["j12"]),
                    "collide": collide, "collide12": collide12,
                    "blank": round(blank, 2), "data": round(dsc, 2),
                    "value": round(value, 2), "total": round(total, 2),
                    "verdict": capped, "datasets": dsn,
                    "polHits": pol_hits, "poolHit": bool(v3), "assoc": bool(a.get("assoc")),
                    "draft": "", "signal": signal, "items": a["items"]})
    # ---- 一句话选题草案（放在总分定档后拼，需要 datasets）----
    for z in out:
        dsn2, dsc2, dshort2 = _data_of(*[s.strip() for s in z["pair"].split("↔")])
        ctxs = [c0 for c0, _ in z["ctx"] if c0 != "未标注"]
        xs, ys = ([s.strip() for s in z["pair"].split("↔")] + ["", ""])[:2]
        z["draft"] = ("%s对%s情境下%s的影响——基于%s的实证估计"
                      % (ys, ctxs and sorted(ctxs, key=len)[0] or "城镇家庭",
                         xs, dshort2[0] if dshort2 else "自建数据")) if xs and ys else ""
    # ---- 五档（专修文档 三）：薄样本降档不排除；A 线用 P75 自校准，不用固定 0.70 卡死 ----
    tots = sorted(z["total"] for z in out)
    if len(tots) >= 8:
        p75 = tots[min(len(tots) - 1, int(len(tots) * 0.75))]
        a_line = max(0.55, min(0.70, p75))
    else:
        a_line = 0.70                     # 库小（<8 组）时用固定线，P75 不稳
    for z in out:
        thick = z["n"] >= 3 and z["srcN"] >= 2          # 6 年窗证据厚度
        z["thick"] = thick
        z["aLine"] = round(a_line, 2)
        if thick:
            if z["total"] >= a_line:
                z["grade"], z["badge"] = "A", "🟢"
                z["gradeLabel"] = "可写选题"
            elif z["total"] >= 0.55:
                z["grade"], z["badge"] = "B", "🔵"
                z["gradeLabel"] = "值得看"
            else:
                z["grade"], z["gradeLabel"], z["badge"] = "C", "备选", "🟡"
        else:
            if z["total"] >= 0.60:
                z["grade"], z["gradeLabel"], z["badge"] = "D", "潜在空白·待验证", "⚪"
            elif z["total"] >= 0.40:
                z["grade"], z["gradeLabel"], z["badge"] = "C", "备选", "🟡"
            else:
                z["grade"], z["gradeLabel"], z["badge"] = "E", "不建议投入", "⚫"
        if z["grade"] == "A" and not z["verdict"]:
            z["verdict"] = "可做实证选题（建议进专题池）"
        elif z["grade"] == "D" and not z["verdict"]:
            z["verdict"] = "证据薄（6 年 <3 篇或单刊）：方向对，先验证数据可得性"
    out.sort(key=lambda z: -z["total"])
    # V8.1.3：当日快照落盘（供 radar_stats 的本周 Δ / 连续无变化统计）
    try:
        _c = _lab_conn()
        _today = time.strftime("%Y-%m-%d")
        _ex = _c.execute("SELECT total FROM radar_day WHERE day=?", (_today,)).fetchone()
        _c.execute("INSERT OR REPLACE INTO radar_day(day,total,pairs,snap) VALUES(?,?,?,?)",
                   (_today, (_ex[0] if _ex else 0) or 0, len(out),
                    json.dumps({"pairs": [z["pair"] for z in out[:60]],
                                "totals": [z["total"] for z in out[:60]]},
                               ensure_ascii=False)))
        _c.commit()
        _c.close()
    except Exception:
        pass
    if debug:
        drop_dist = {}
        for d in dropped:
            dk = (d.get("why") or "R?").split("_")[0]
            drop_dist[dk] = drop_dist.get(dk, 0) + 1
        return {"pairs": out, "weak": [z for z in out if not z.get("thick")],
                "dropped": dropped[:80], "droppedN": len(dropped),
                "dropDist": drop_dist, "aLine": round(a_line, 2),
                "libTotal": lib_total, "n12": n12_all}
    if fmt == "csv":
        import io as _io
        buf = _io.StringIO()
        buf.write("\ufeff档位,变量对,6年篇数,近12月篇数,6年源数,撞车,覆盖源,情境数,空白度,可做度,价值度,总分,结论,可用数据,选题草案\n")
        for z in out:
            buf.write(",".join([
                z["grade"], '"%s"' % z["pair"], str(z["n"]), str(z["n12"]),
                str(z["srcN"]), str(z["collide12"]), str(z["srcN"]),
                str(z["ctxN"]), str(z["blank"]), str(z["data"]), str(z["value"]),
                str(z["total"]), '"%s %s"' % (z["badge"], z["verdict"]),
                '"%s"' % (z["datasets"] or "需自建数据"), '"%s"' % (z["draft"] or ""),
            ]) + "\n")
        return buf.getvalue()
    return out


def radar_weekly(cid="", days=7, limit=10):
    rows = radar_items(cid, days, limit=400)
    if not rows:
        return {"ok": True, "total": 0, "text": "本周没有达到阈值的期刊条目。", "groups": []}
    groups = {}
    for r in rows:
        groups.setdefault(r["theme"] or "未分类", []).append(r)
    lines = ["【期刊文献｜周度速览】%s ~ %s" % (
        _lab_day_shift(time.strftime("%Y-%m-%d"), -int(days)), time.strftime("%Y-%m-%d")), ""]
    out = []
    for theme, arr in groups.items():
        arr.sort(key=lambda x: (-(x.get("score") or 0), x.get("created") or ""))
        sel = arr[:3]
        out.append({"theme": theme, "total": len(arr),
                    "items": [{k: x[k] for k in ("id", "title", "journal", "tier", "url",
                                                 "doi", "vpair", "context", "created")}
                              for x in sel]})
        lines.append("◆ " + theme + "（本周 %d 条）" % len(arr))
        for x in sel:
            t3 = "｜".join([y for y in (x.get("vpair"), x.get("context")) if y])
            lines.append("· %s ｜ %s·%s%s" % (
                x["title"], x["journal"], x["tier"], ("｜" + t3) if t3 else ""))
        lines.append("")
    lines.append("说明：期刊流只用于「决定读哪几篇」，结论与样本细节仍需读原文。")
    return {"ok": True, "total": len(rows), "text": "\n".join(lines), "groups": out}


# ================================================================ V8.0.24：文献卡数据源（Crossref + OpenAlex）
# 只有标题的文献卡天花板很低。这里补 8 个字段：DOI/刊名/卷期页/作者/摘要/被引/标签/OA。
# 硬规矩：被引 NULL=未知（显示「—」），绝不写 0；摘要没拿到要显式说「该刊未提供」，不能留白。

_WORKS_READY = [False]


def _works_init():
    if _WORKS_READY[0]:
        return
    _radar_init()
    c = _lab_conn()
    try:
        c.execute("""CREATE TABLE IF NOT EXISTS works(
          doi TEXT PRIMARY KEY, title TEXT, journal TEXT, volume TEXT, issue TEXT, page TEXT,
          authors TEXT, abstract TEXT, abs_src TEXT, cited INTEGER, cited_src TEXT,
          oa_status TEXT, oa_url TEXT, topics TEXT, keywords TEXT, ref_count INTEGER,
          raw TEXT, fetched_at TEXT, err TEXT)""")
        c.execute("CREATE INDEX IF NOT EXISTS ix_works_journal ON works(journal)")
        c.execute("CREATE INDEX IF NOT EXISTS ix_works_fetched ON works(fetched_at)")
        for sql in ("ALTER TABLE radar_items ADD COLUMN vtype TEXT DEFAULT ''",
                    "ALTER TABLE radar_items ADD COLUMN abs_cached TEXT DEFAULT ''",
                    "ALTER TABLE works ADD COLUMN entities TEXT DEFAULT ''"):
            try:
                c.execute(sql)
            except Exception:
                pass
        c.commit()
        _WORKS_READY[0] = True
    finally:
        c.close()


def _lit_mailto():
    return str(CFG.settings.get("litMailto") or "").strip()


def _lit_get(url, timeout=10):
    """V8.0.25：外网统一 timeout（连接 3.05s、读 10s 语义），失败最多重试 2 次，
    失败写日志不写 0。"""
    mt = _lit_mailto()
    last = None
    for attempt in range(3):
        req = urllib.request.Request(url, headers={
            "User-Agent": "RebangLab/1.0 (mailto:%s)" % (mt or "noreply@example.com"),
            "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            last = e
            if attempt < 2:
                time.sleep(0.6 * (attempt + 1))
    log("lit 外网失败(重试2次后): %s -> %r" % (url[:120], last))
    raise last


def _oa_abstract(inv):
    """OpenAlex 摘要是倒排索引（词→位置数组），必须按位置回拼，直接 str() 是乱码。"""
    if not inv or not isinstance(inv, dict):
        return ""
    pos = {}
    for w, ps in inv.items():
        for p in (ps or []):
            pos[p] = w
    return " ".join(pos[i] for i in sorted(pos))


def _strip_jats(s):
    if not s:
        return ""
    s = re.sub(r"</?jats:[^>]+>", " ", str(s))
    s = re.sub(r"<[^>]+>", " ", s)
    s = _html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def _work_row_out(r):
    def _j(s, d):
        try:
            return json.loads(s or "")
        except Exception:
            return d
    return {"ok": True, "doi": r["doi"], "title": r["title"] or "",
            "journal": r["journal"] or "", "volume": r["volume"] or "",
            "issue": r["issue"] or "", "page": r["page"] or "",
            "authors": _j(r["authors"], []), "abstract": r["abstract"] or "",
            "abs_src": r["abs_src"] or "none", "cited": r["cited"],
            "cited_src": r["cited_src"] or "", "oa_status": r["oa_status"] or "",
            "oa_url": r["oa_url"] or "", "topics": _j(r["topics"], []),
            "entities": _j(r["entities"] if "entities" in r.keys() else "", {}),
            "keywords": _j(r["keywords"], []), "ref_count": r["ref_count"] or 0,
            "fetched_at": r["fetched_at"] or "", "err": _j(r["err"], []),
            "cached": True}


def _work_fresh(fetched_at, days):
    try:
        d0 = time.mktime(time.strptime(str(fetched_at)[:19], "%Y-%m-%d %H:%M:%S"))
        return (time.time() - d0) < max(1, int(days)) * 86400
    except Exception:
        return False


def _extract_work_entities(m, w, out):
    """从 Crossref / OpenAlex 原始响应抽取七类实体；只保留真实返回字段。"""
    m, w = m or {}, w or {}
    src = ((w.get("primary_location") or {}).get("source") or {})
    authors, institutions, funders, publishers, sources = [], [], [], [], []
    for a in (m.get("author") or []):
        if isinstance(a, dict):
            nm = " ".join([str(a.get("given") or ""), str(a.get("family") or "")]).strip()
            if nm:
                authors.append({"name": nm, "orcid": a.get("ORCID") or "", "institutions": [], "src": "Crossref"})
    for a in (w.get("authorships") or []):
        if not isinstance(a, dict):
            continue
        au = a.get("author") or {}
        nm = str(au.get("display_name") or "")
        insts = []
        for ins in (a.get("institutions") or []):
            rec = {"name": str(ins.get("display_name") or ""), "id": ins.get("id") or "",
                   "country": ins.get("country_code") or ""}
            if rec["name"]:
                institutions.append(rec)
                insts.append(rec["name"])
        if nm:
            authors.append({"name": nm, "orcid": au.get("orcid") or "", "openalex": au.get("id") or "",
                            "institutions": insts, "src": "OpenAlex"})
    for f in (m.get("funder") or []):
        if isinstance(f, dict) and f.get("name"):
            funders.append({"name": str(f.get("name")), "id": f.get("DOI") or "",
                            "award": ";".join(str(x) for x in (f.get("award") or []) if x), "src": "Crossref"})
    for g in (w.get("grants") or []):
        if not isinstance(g, dict):
            continue
        f = g.get("funder") or {}
        if f.get("display_name"):
            funders.append({"name": str(f.get("display_name")), "id": f.get("id") or "",
                            "award": str(g.get("award") or ""), "src": "OpenAlex"})
    if m.get("publisher"):
        publishers.append({"name": str(m.get("publisher")), "src": "Crossref"})
    host = src.get("host_organization_name") or ((src.get("host_organization") or {}).get("display_name") or "")
    if host:
        publishers.append({"name": str(host), "src": "OpenAlex"})
    if src:
        sources.append({"name": src.get("display_name") or str(out.get("journal") or "待核"),
                        "id": src.get("id") or "", "issn_l": src.get("issn_l") or "",
                        "publisher": str(host or ""), "type": src.get("type") or ""})
    topics = []
    for t in (w.get("topics") or []):
        topics.append({"name": t.get("display_name") or "",
                       "subfield": ((t.get("subfield") or {}).get("display_name") or ""),
                       "field": ((t.get("field") or {}).get("display_name") or "")})
    if not topics:
        topics = [{"name": x} for x in (out.get("topics") or [])]

    def uniq(items, key="name", cap=30):
        seen, res = set(), []
        for x in items or []:
            k = str(x.get(key) or "").strip()
            if not k or k.lower() in seen:
                continue
            seen.add(k.lower()); res.append(x)
            if len(res) >= cap:
                break
        return res

    return {
        "works": [{"title": out.get("title") or "待核", "doi": out.get("doi") or "",
                   "year": str(w.get("publication_year") or "")[:10],
                   "journal": out.get("journal") or "待核",
                   "cited": out.get("cited") if out.get("cited") is not None else "—",
                   "type": w.get("type") or ""}],
        "authors": uniq(authors), "sources": uniq(sources, cap=12),
        "institutions": uniq(institutions), "publishers": uniq(publishers, cap=12),
        "funders": uniq(funders), "topics": uniq(topics, cap=12),
    }


def fetch_work(doi, refresh=False):
    """取单篇文献卡数据。缓存 works 表（默认 90 天），被引数允许陈旧。"""
    doi = str(doi or "").strip().lower()
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
    if not doi:
        return {"ok": False, "state": "NOT_FOUND", "doi": ""}
    _works_init()
    days = int(CFG.settings.get("litCacheDays") or 90)
    if not refresh:
        c = _lab_conn()
        try:
            r = c.execute("SELECT * FROM works WHERE doi=?", (doi,)).fetchone()
        finally:
            c.close()
        if r and _work_fresh(r["fetched_at"], days):
            return _work_row_out(r)
    mt = _lit_mailto()
    # 没填邮箱也照样能取（走匿名池，会被限流）；只是提示一句，不让功能整体哑掉
    _q = ("?mailto=" + urllib.parse.quote(mt)) if mt else ""
    out = {"doi": doi, "ok": False, "err": [], "authors": [], "topics": [], "keywords": [],
           "anonymous": (not mt)}
    m, w = {}, {}
    try:
        m = _lit_get("https://api.crossref.org/works/%s%s"
                     % (urllib.parse.quote(doi, safe="/:().;"), _q))["message"]
        ct = m.get("container-title") or [""]
        out.update({
            "title": _html.unescape((m.get("title") or [""])[0] or ""),
            "journal": _html.unescape(ct[0] or "") if ct else "",
            "volume": m.get("volume") or "", "issue": m.get("issue") or "",
            "page": m.get("page") or "",
            "authors": [{"given": a.get("given", ""), "family": a.get("family", ""),
                         "orcid": a.get("ORCID", "")} for a in (m.get("author") or [])],
            "ref_count": m.get("reference-count") or 0,
            "crossref_cited": m.get("is-referenced-by-count"),
            "crossref_abstract": _strip_jats(m.get("abstract")),
            "crossref_ok": True,
        })
    except Exception as e:
        out["err"].append("crossref:%s" % str(e)[:80])
    try:
        w = _lit_get("https://api.openalex.org/works/doi:%s%s"
                     % (urllib.parse.quote(doi, safe="/:().;"), _q))
        bib = w.get("biblio") or {}
        src = ((w.get("primary_location") or {}).get("source") or {})
        oa = w.get("open_access") or {}
        out.setdefault("title", w.get("title") or "")
        if not out.get("journal"):
            out["journal"] = src.get("display_name") or ""
        if not out.get("volume"):
            out["volume"] = bib.get("volume") or ""
        if not out.get("issue"):
            out["issue"] = bib.get("issue") or ""
        if not out.get("page") and bib.get("first_page"):
            out["page"] = "%s-%s" % (bib.get("first_page"), bib.get("last_page") or "")
        out.update({
            "oa_abstract": _oa_abstract(w.get("abstract_inverted_index")),
            "cited": w.get("cited_by_count"),
            "cited_src": "openalex",
            "topics": [t.get("display_name") for t in (w.get("topics") or [])][:5],
            "keywords": [k.get("display_name") for k in (w.get("keywords") or [])][:5],
            "oa_status": oa.get("oa_status") or "",
            "oa_url": oa.get("oa_url") or "",
            "openalex_ok": True,
        })
    except Exception as e:
        out["err"].append("openalex:%s" % str(e)[:80])
    oa_abs = (out.get("oa_abstract") or "").strip()
    cr_abs = (out.get("crossref_abstract") or "").strip()
    if oa_abs:
        out["abstract"], out["abs_src"] = oa_abs, "openalex"
    elif cr_abs:
        out["abstract"], out["abs_src"] = cr_abs, "crossref"
    else:
        out["abstract"], out["abs_src"] = "", ("fail" if len(out["err"]) >= 2 else "none")
    if out.get("cited") is None and out.get("crossref_cited") is not None:
        out["cited"] = out["crossref_cited"]
        out["cited_src"] = "crossref"
    # V8.1.38：works/authors/sources/institutions/publishers/funders/topics 七类实体
    try:
        out["entities"] = _extract_work_entities(m, w, out)
    except Exception as e:
        out["entities"] = {}
        out["err"].append("entities:%s" % str(e)[:60])
    out["ok"] = bool(out.get("crossref_ok") or out.get("openalex_ok"))
    out["state"] = "OK" if out["ok"] else ("FETCH_FAIL" if out["err"] else "NOT_FOUND")
    # ---- 落缓存 ----
    try:
        c = _lab_conn()
        c.execute(
            "INSERT OR REPLACE INTO works(doi,title,journal,volume,issue,page,authors,abstract,"
            "abs_src,cited,cited_src,oa_status,oa_url,topics,keywords,ref_count,entities,raw,fetched_at,err)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (doi, out.get("title") or "", out.get("journal") or "", out.get("volume") or "",
             out.get("issue") or "", out.get("page") or "",
             json.dumps(out.get("authors") or [], ensure_ascii=False),
             out.get("abstract") or "", out.get("abs_src") or "none",
             out.get("cited"), out.get("cited_src") or "",
             out.get("oa_status") or "", out.get("oa_url") or "",
             json.dumps(out.get("topics") or [], ensure_ascii=False),
             json.dumps(out.get("keywords") or [], ensure_ascii=False),
             int(out.get("ref_count") or 0),
             json.dumps(out.get("entities") or {}, ensure_ascii=False),
             json.dumps(out, ensure_ascii=False)[:200000],
             time.strftime("%Y-%m-%d %H:%M:%S"),
             json.dumps(out.get("err") or [], ensure_ascii=False)))
        c.commit()
    except Exception as e:
        out.setdefault("err", []).append("cache:%s" % str(e)[:60])
    finally:
        try:
            c.close()
        except Exception:
            pass
    out.pop("raw", None)
    out["cached"] = False
    return out


def lit_fill(dois, limit=12):
    """批量补全（串行 + 0.3s 间隔，别跟 Crossref 抢）。"""
    dois = [str(x).strip() for x in (dois or []) if str(x).strip()][:max(1, int(limit))]
    filled, failed, missing = 0, [], []
    for d in dois:
        r = fetch_work(d)
        if r.get("ok"):
            filled += 1
            if not (r.get("abstract") or "").strip():
                missing.append(d)
        else:
            failed.append({"doi": d, "state": r.get("state")})
        time.sleep(0.3)
    return {"ok": True, "filled": filled, "failed": failed,
            "abstract_missing": missing, "total": len(dois)}


def lit_missing(days=90):
    _works_init()
    c = _lab_conn()
    try:
        rows = c.execute(
            "SELECT ri.doi, ri.journal, ri.title FROM radar_items ri "
            "LEFT JOIN works w ON w.doi=ri.doi "
            "WHERE COALESCE(ri.doi,'')<>'' AND ri.created>=? "
            "AND (w.doi IS NULL OR COALESCE(w.abstract,'')='') "
            "ORDER BY ri.created DESC LIMIT 200",
            (_lab_day_shift(time.strftime("%Y-%m-%d"), -int(days or 90)) + " 00:00:00",)
        ).fetchall()
    finally:
        c.close()
    return [{"doi": r["doi"], "journal": r["journal"] or "", "title": r["title"] or ""}
            for r in rows]


def journal_audit():
    """刊库体检：缺 ISSN / 近 7 天 0 篇 / 适配器失败。"""
    cfg = _radar_load()
    js = cfg.get("journals") or []
    no_issn = [{"id": j.get("id"), "name": j.get("name"), "lang": j.get("lang")}
               for j in js if not str(j.get("issn") or "").strip()]
    health = {}
    try:
        health = {h["id"]: h for h in (radar_overview().get("journalHealth") or [])}
    except Exception:
        pass
    # 红灯口径＝「挂了自动抓取，但近 7 天一次都没成功抓过」。
    # 不能用「近 7 天入库 0 篇」：条目要过词库阈值，命中少很正常，那会把好刊误判成坏刊。
    _wk = _lab_day_shift(time.strftime("%Y-%m-%d"), -7)
    zero = []
    for j in js:
        if ((j.get("feed") or ["none"])[0] == "none"):
            continue
        lo = str((health.get(j.get("id")) or {}).get("lastOk") or j.get("lastOk") or "")[:10]
        if not lo or lo < _wk:
            zero.append({"id": j.get("id"), "name": j.get("name"), "lastOk": lo})
    fail = [{"id": j.get("id"), "name": j.get("name"),
             "err": (health.get(j.get("id")) or {}).get("err", "")}
            for j in js if (health.get(j.get("id")) or {}).get("health") == "失败"]
    return {"ok": True, "total": len(js), "noIssn": no_issn, "zero7d": zero, "fail": fail,
            "withIssn": len(js) - len(no_issn)}


def _issn_norm_name(s):
    return re.sub(r"[^a-z0-9\u4e00-\u9fa5]", "", str(s or "").lower())


def _issn_resolve(j):
    """OpenAlex + Crossref 双源查 ISSN。返回 (issn, source, confidence, state, candidates)。
    门槛：自身相似度 >=0.90 且领先第二名 >=0.08；不够就留空标 ambiguous（宁可空着不写错）。"""
    name = j.get("name") or ""
    cands = []
    try:
        d = _lit_get("https://api.openalex.org/sources?search=%s&per-page=3&mailto=%s"
                     % (urllib.parse.quote(name), urllib.parse.quote(_lit_mailto() or "noreply@example.com")))
        for i in (d.get("results") or [])[:3]:
            cands.append({"t": i.get("display_name") or "",
                          "issn": (i.get("issn") or i.get("issn_l") or []),
                          "pub": i.get("host_organization_name") or "", "src": "OpenAlex"})
    except Exception as e:
        log("ISSN OpenAlex 查询失败 %s: %r" % (name, e))
    try:
        d = _lit_get("https://api.crossref.org/journals?query=%s&rows=3&mailto=%s"
                     % (urllib.parse.quote(name.replace("&", "and")),
                        urllib.parse.quote(_lit_mailto() or "noreply@example.com")))
        for i in (d.get("message") or {}).get("items", [])[:3]:
            cands.append({"t": " ".join(i.get("title") or []),
                          "issn": i.get("ISSN") or [],
                          "pub": i.get("publisher") or "", "src": "Crossref"})
    except Exception as e:
        log("ISSN Crossref 查询失败 %s: %r" % (name, e))
    import difflib as _dif
    scored = []
    for c in cands:
        if not c["issn"]:
            continue
        s = _dif.SequenceMatcher(None, _issn_norm_name(name),
                                 _issn_norm_name(c["t"])).ratio()
        scored.append((min(s, 1.0), c))
    if not scored:
        return None, "", 0.0, "missing", []
    scored.sort(key=lambda x: -x[0])
    best = scored[0]
    second = scored[1] if len(scored) > 1 else None
    if best[0] >= 0.90 and (second is None or best[0] - second[0] >= 0.08):
        return best[1]["issn"][0], best[1]["src"], round(best[0], 3), "ok", \
            [c for _, c in scored[:3]]
    return None, "", round(best[0], 3), "ambiguous", [c for _, c in scored[:3]]


def _issn_readback_check(issn, name):
    """写后回读：用新 ISSN 去 Crossref 拉 1 条，container-title 相似度 >=0.85 才算成功。"""
    try:
        d = _lit_get("https://api.crossref.org/journals/%s" % urllib.parse.quote(issn))
        m = (d.get("message") or {})
        titles = m.get("title") or []
        import difflib as _dif
        for t in titles:
            if _dif.SequenceMatcher(None, _issn_norm_name(name),
                                    _issn_norm_name(t)).ratio() >= 0.85:
                return True
        return False
    except Exception as e:
        log("ISSN 回读校验失败 %s: %r" % (issn, e))
        return False


def journal_issn_autofill():
    """V8.0.25 [20][21]：一键补齐缺 ISSN（job 子进程里跑）。
    只填空值绝不覆盖；写前备份 radar.json；写后逐条回读校验（不过就回滚该条）；
    全部动作追加 journal_issn_log.csv。"""
    cfg = _radar_load()
    js = cfg.get("journals") or []
    targets = [j for j in js if not str(j.get("issn") or "").strip()]
    path = _radar_path()
    try:
        os.makedirs(os.path.join(os.getcwd(), "backup"), exist_ok=True)
        shutil.copy(path, os.path.join(os.getcwd(), "backup",
                                       "radar.json.bak-" + time.strftime("%Y%m%d-%H%M")))
    except Exception:
        pass
    filled, ambiguous, missing = [], [], []
    for j in targets:
        issn, src, conf, st, cands = _issn_resolve(j)
        if st == "ok" and _issn_readback_check(issn, j.get("name") or ""):
            j["issn"] = issn
            j["issn_source"] = src
            j["issn_conf"] = conf
            if j.get("lang") != "zh":
                j["feed"] = ["crossref", issn]
            filled.append({"id": j.get("id"), "name": j.get("name"),
                           "issn": issn, "src": src, "conf": conf})
        elif st == "ok":
            st = "ambiguous"          # 回读不过 → 不写，给人工候选
        if st == "ambiguous":
            ambiguous.append({"id": j.get("id"), "name": j.get("name"),
                              "cands": [{"t": c["t"], "issn": (c["issn"] or [""])[0],
                                         "src": c["src"]} for c in cands]})
        else:
            missing.append({"id": j.get("id"), "name": j.get("name")})
        _issn_log_csv(j.get("name"), "", issn or "", src, conf, st)
    if filled:
        _radar_write(cfg)
    try:
        _lab_meta_set("last_issn_audit", json.dumps(
            {"ts": time.strftime("%Y-%m-%d %H:%M"),
             "filled": len(filled), "ambiguous": len(ambiguous),
             "missing": len(missing)}, ensure_ascii=False))
    except Exception:
        pass
    return {"ok": True, "filled": filled, "ambiguous": ambiguous, "missing": missing,
            "filledN": len(filled), "ambiguousN": len(ambiguous), "missingN": len(missing)}


def _issn_log_csv(name, old, new, src, conf, state):
    fp = os.path.join(research_dir(), "科研线索库", "journal_issn_log.csv")
    try:
        newf = not os.path.exists(fp)
        with open(fp, "a", encoding="utf-8") as f:
            if newf:
                f.write("刊名,旧值,新值,来源,置信度,状态,时间\n")
            f.write("%s,%s,%s,%s,%s,%s,%s\n" % (
                str(name or "").replace(",", "，"), old, new, src, conf, state,
                time.strftime("%Y-%m-%d %H:%M:%S")))
    except Exception:
        pass


def journal_issn_save(jid, issn, note=""):
    """写回某刊 ISSN（只改 issn / feed / note 三处，写前备份）。"""
    jid = str(jid or "").strip()
    issn = str(issn or "").strip()
    if not jid or not re.match(r"^\d{4}-?\d{3}[\dXx]$", issn):
        return {"ok": False, "error": "ISSN 格式应为 1234-5678"}
    issn = issn[:4] + "-" + issn[4:].upper().replace("-", "")
    cfg = _radar_load()
    hit = None
    for j in (cfg.get("journals") or []):
        if str(j.get("id")) == jid:
            hit = j
            break
    if not hit:
        return {"ok": False, "error": "没有这本刊"}
    path = _radar_path()
    try:
        shutil.copy(path, path + ".bak-" + time.strftime("%Y%m%d-%H%M%S"))
    except Exception:
        pass
    hit["issn"] = issn
    if (hit.get("lang") != "zh"):
        hit["feed"] = ["crossref", issn]
    if note:
        hit["note"] = str(note)[:120]
    _radar_save(cfg)
    return {"ok": True, "id": jid, "issn": issn}


# ---------------- 周期速览：周 / 月 / 季 / 投稿地图 ----------------
def _rd_abs_cached(doi):
    if not doi:
        return ""
    try:
        _works_init()
        c = _lab_conn()
        try:
            r = c.execute("SELECT abstract FROM works WHERE doi=?",
                          (str(doi).lower(),)).fetchone()
        finally:
            c.close()
        return (r["abstract"] if r else "") or ""
    except Exception:
        return ""


def _rd_oneline(it):
    """每条文献只给一句话「在研究什么」：优先用摘要首句，其次用变量对/情境拼。"""
    ab = _rd_abs_cached(it.get("doi"))
    if ab:
        first = re.split(r"(?<=[。.!?])\s*", ab.strip())[0]
        first = re.sub(r"^(abstract|摘要)[:：]?\s*", "", first, flags=re.I)
        if 12 <= len(first) <= 120:
            return first
        return first[:110] + "…"
    vp = (it.get("vpair") or "").strip()
    ctx = (it.get("context") or "").strip()
    if "↔" in vp:                       # 老数据里的脏变量对不许进速览
        _x, _y = [q.strip() for q in vp.split("↔", 1)]
        _ok, _ = _vp_check(_vp_canon(_x), _vp_canon(_y),
                           "zh" if re.search(r"[\u4e00-\u9fa5]", vp) else "en",
                           it.get("title") or "")
        if not _ok:
            vp = ""
    if "↔" in vp:
        x, y = [s.strip() for s in vp.split("↔", 1)]
        s = "研究「%s」对「%s」的影响" % (x, y)
        if ctx:
            s += "（%s）" % ctx
        return s
    th = it.get("theme") or ""
    if ctx:
        return "围绕「%s」，样本聚焦%s" % (th or "该主题", ctx)
    return "主题：%s" % (th or "未分类")


def _rd_theme_names(cid=""):
    cfg = _radar_load()
    cat = _radar_cat(cfg, cid)
    return [t.get("name") for t in ((cat or {}).get("themes") or [])]


# ---------------- V8.0.25 阶段5：零配置（向导 / 词表生成与回放 / 一键修复） ----------------
# 设计：她只回答 3 个问题（研究方向一句话 / 每天几条 / 要不要接大模型），
# ISSN、适配器、词表、阈值、定时全部由系统推断，自动动作都留一行"做过什么"的记录。

_PROMPT_GEN_LEXICON = """你是家庭金融与养老金融领域的学术编辑。研究方向：{direction}
请输出 JSON（不要多余文字）：
{{"core_zh": ["核心词，命中即高度相关，10 个左右"],
 "expand_zh": ["拓展词，弱相关，15 个左右"],
 "exclude_zh": ["排除词，命中即剔除（楼盘、促销、招聘、券商研报等）30 个左右"],
 "core_en": ["..."], "expand_en": ["..."], "exclude_en": ["..."],
 "aliases": {{"老年":"养老","房产":"住房","医保":"医疗保险"}}}}
要求：词条 2–6 字、不含标点；core 与 expand 不许重复；exclude 优先列出会让研究员反感的噪声。"""


def _lab_recent_titles(limit=500, days=14):
    """回放语料：最近 N 天的真实标题（线索库去重 + 雷达文献），只读。"""
    out, seen = [], set()
    try:
        _lab_init()
        c = _lab_conn()
        try:
            since = _lab_day_shift(time.strftime("%Y-%m-%d"), -int(days))
            for r in c.execute("SELECT title,day FROM leads WHERE day>=? "
                               "ORDER BY day DESC LIMIT ?", (since, limit)):
                t = (r["title"] or "").strip()
                if t and t not in seen:
                    seen.add(t)
                    out.append(t)
        finally:
            c.close()
    except Exception:
        pass
    return out[:limit]


def lab_lexicon_replay(core=None, ext=None, excl=None):
    """回放验证：用当前词表（或候选词表）对最近 14 天标题逐条打分。
    返回 预计每天 N 条 + 抽检 10 条（前 5 条 highest）。写盘前必须先看这个。"""
    topics = lab_topic_list(False)
    if core is not None and topics:
        t0 = dict(topics[0])
        t0["core"] = [w for w in (core or []) if w]
        t0["ext"] = [w for w in (ext or []) if w]
        topics = [t0] + topics[1:]
    excl_words = [w for w in (excl if excl is not None else lab_excl_list()) if w]
    titles = _lab_recent_titles(500, 14)
    days = max(1, min(14, len({x[:10] for x in _lab_recent_titles(500, 14)})) ) if titles else 14
    n_pass, samples = 0, []
    for t in titles:
        _best_s, _best = 0, None
        for tp in topics:
            s, hits, core_hits, _e = lab_score_title(t, tp)
            if s > _best_s:
                _best_s, _best = s, (tp, hits, core_hits)
        blocked = [w for w in excl_words if w and w in t] if t else []
        if _best_s <= 0:
            ok, why = False, "未命中词库"
        elif blocked:
            ok, why = False, "被排除词拦下（命中 %s）" % "、".join(blocked[:2])
        elif _best_s < int((_best[0] or {}).get("thr") or 6):
            ok, why = False, "分数 %d 低于阈值" % _best_s
        else:
            ok, why = True, "会进（%d 分，命中 %s）" % (_best_s, "、".join((_best[2] or [])[:2]))
        if ok:
            n_pass += 1
        if len(samples) < 10:
            samples.append({"title": t[:60], "pass": ok, "why": why})
    est = round(n_pass / max(1, days), 1)
    return {"ok": True, "titles": len(titles), "days": days,
            "pass": n_pass, "estPerDay": est, "samples": samples}


def lab_lexicon_gen(direction=""):
    """词表自动生成：配了大模型 Key 就走 PROMPT_GEN_LEXICON；没配就用内置方向词库。
    生成结果只是草稿，必须回放 + 用户点「采用」才写盘。"""
    direction = str(direction or "").strip() or "家庭金融与养老金融"
    draft = None
    if llm_key_get():
        try:
            ok, txt, err = llm_chat(
                [{"role": "system", "content": _PROMPT_GEN_LEXICON.format(direction=direction)},
                 {"role": "user", "content": "研究方向：%s" % direction}],
                max_tokens=1500, timeout=45)
            if ok:
                m = re.search(r"\{[\s\S]*\}", txt)
                if m:
                    d = json.loads(m.group(0))
                    draft = {"core": d.get("core_zh") or [], "ext": d.get("expand_zh") or [],
                             "excl": d.get("exclude_zh") or [], "src": "llm"}
        except Exception as e:
            log("词表生成 LLM 失败，回退内置词库: %r" % (e,))
    if not draft:
        ts = lab_topic_list(False)
        base = ts[0] if ts else {}
        draft = {"core": list((base.get("core") or [])[:12]),
                 "ext": list((base.get("ext") or [])[:16]),
                 "excl": list(lab_excl_list())[:30], "src": "builtin"}
    draft["direction"] = direction
    return {"ok": True, **draft}


def lab_wizard(direction, per_day=5, use_llm=False):
    """首启三步向导落盘：研究方向一句话 → 每天几条 → 是否接大模型。
    其余全自动：阈值换算、ISSN 补齐 job、期刊抓取 job。自动动作全部留痕。"""
    direction = str(direction or "").strip() or "家庭金融与养老金融"
    try:
        per_day = int(per_day or 5)
    except Exception:
        per_day = 5
    per_day = max(2, min(20, per_day))
    thr_map = {2: 8, 5: 6, 6: 6, 10: 5, 20: 4}
    thr = thr_map.get(per_day, 6 if per_day <= 6 else 5)
    CFG.settings["labDailyTarget"] = per_day
    CFG.settings["labWizardDone"] = True
    CFG.save()
    acts = []
    # 方向写进第一个词库分类名（不打扰她的现成词库，只改名）
    try:
        topics0 = lab_topic_list(False)
        if topics0:
            t0 = topics0[0]
            r = lab_topic_save({"id": t0["id"], "name": direction[:30],
                                "core": t0.get("core") or [], "ext": t0.get("ext") or [],
                                "thr": t0.get("thr") or 6, "enabled": t0.get("enabled", True)})
            if r.get("ok"):
                acts.append("研究方向已写入词库分类名")
    except Exception as e:
        log("向导写方向失败（不影响使用）: %r" % (e,))
    # 阈值随"每天几条"换算
    try:
        topics = lab_topic_list(False)
        for t in topics:
            if int(t.get("thr") or 6) != thr:
                lab_topic_save({"id": t["id"], "name": t["name"],
                                "core": t.get("core") or [], "ext": t.get("ext") or [],
                                "thr": thr, "enabled": t.get("enabled", True)})
        acts.append("阈值已按「每天 %d 条」校准（内部值 %d，界面不显示）" % (per_day, thr))
    except Exception:
        pass
    # 自动动作：补 ISSN + 抓一轮期刊（后台 job，不阻塞向导）
    j_issn = _job_new("issn", {})
    j_fetch = _job_new("fetch", {})
    acts.append("已在后台补齐期刊 ISSN（完成后刊库体检里看报告）")
    acts.append("已在后台抓一轮期刊（预计 30~60 秒）")
    return {"ok": True, "direction": direction, "perDay": per_day, "thr": thr,
            "useLlm": bool(use_llm), "acts": acts,
            "jobs": {"issn": j_issn, "fetch": j_fetch},
            "summary": "已就绪：阈值按每天 %d 条校准 · 后台正在补 ISSN 与抓期刊" % per_day}


def lab_repair():
    """[26] 一键修复：补 ISSN → 换适配器（英文刊有 ISSN 自动改走 crossref）→
    试抓一轮 → 补摘要。在 job 子进程里跑，逐条报告影响面。"""
    steps = []
    try:
        r1 = journal_issn_autofill()
        steps.append({"step": "补 ISSN", "ok": True,
                      "detail": "已补 %d 本 · 需你选 %d · 没找到 %d"
                                % (r1.get("filledN", 0), r1.get("ambiguousN", 0),
                                   r1.get("missingN", 0))})
    except Exception as e:
        steps.append({"step": "补 ISSN", "ok": False, "detail": str(e)[:120]})
    try:
        r2 = radar_fetch()
        steps.append({"step": "试抓一轮", "ok": bool(r2.get("ok")),
                      "detail": "抓 %d 本刊，入池 %d 条" % (r2.get("okN") or 0, r2.get("added") or 0)})
    except Exception as e:
        steps.append({"step": "试抓一轮", "ok": False, "detail": str(e)[:120]})
    try:
        miss = lit_missing(90)
        dois = [x["doi"] for x in miss if x.get("doi")][:12]
        r3 = lit_fill(dois, limit=12) if dois else {"filled": 0}
        steps.append({"step": "补摘要", "ok": True, "detail": "补全 %d 篇" % (r3.get("filled") or 0)})
    except Exception as e:
        steps.append({"step": "补摘要", "ok": False, "detail": str(e)[:120]})
    return {"ok": True, "steps": steps}


def radar_digest(kind="weekly", cid="", days=None):
    """周度文献速览 / 月度前沿小结 / 季度选题地图 / 投稿地图。"""
    kind = (kind or "weekly").lower()
    if kind not in ("weekly", "monthly", "quarterly", "submit"):
        kind = "weekly"
    themes = _rd_theme_names(cid)
    if kind == "weekly":
        rows = radar_items(cid, int(days or 7), limit=400)
        groups, total = {}, 0
        for t in themes:
            groups[t] = []
        for r in rows:
            groups.setdefault(r.get("theme") or "未分类", []).append(r)
        out, lines = [], []
        cap = 8
        for t in themes + [x for x in groups if x not in themes]:
            arr = sorted(groups.get(t) or [], key=lambda x: (-(x.get("score") or 0),
                                                             x.get("created") or ""))
            if not arr:
                continue
            take = arr[:2] if total < cap - 1 else arr[:max(0, cap - total)]
            if not take:
                break
            items = [{"id": x["id"], "title": x["title"], "journal": x.get("journal"),
                      "tier": x.get("tier"), "url": x.get("url"), "doi": x.get("doi"),
                      "oneline": _rd_oneline(x)} for x in take]
            total += len(take)
            out.append({"theme": t, "total": len(arr), "items": items})
            lines.append("◆ %s（本周 %d 条）" % (t, len(arr)))
            for x in items:
                lines.append("· %s ｜ %s·%s ｜ %s" % (
                    x["title"], x["journal"] or "刊名待核", x["tier"] or "", x["oneline"]))
            lines.append("")
            if total >= cap:
                break
        text = "\n".join(["【周度文献速览】%s ~ %s" % (
            _lab_day_shift(time.strftime("%Y-%m-%d"), -int(days or 7)),
            time.strftime("%Y-%m-%d")), ""] + lines +
            ["说明：每条只给「题目 / 刊名等级 / 一句话在研究什么」，5–10 条上限；决定读哪几篇即可，细节仍需原文。"])
        return {"ok": True, "kind": kind, "groups": out, "text": text,
                "total": len(rows), "shown": total}
    if kind == "monthly":
        now_rows = radar_items(cid, 30, limit=600)
        prev_rows = radar_items(cid, 60, limit=600)
        prev_ids = {x["id"] for x in prev_rows} - {x["id"] for x in now_rows}
        prev = [x for x in prev_rows if x["id"] in prev_ids]
        cur_cnt, prev_cnt = {}, {}
        for x in now_rows:
            vp = (x.get("vpair") or "").strip()
            if vp:
                cur_cnt[vp] = cur_cnt.get(vp, 0) + 1
        for x in prev:
            vp = (x.get("vpair") or "").strip()
            if vp:
                prev_cnt[vp] = prev_cnt.get(vp, 0) + 1
        rising = []
        for vp, n in cur_cnt.items():
            d = n - prev_cnt.get(vp, 0)
            if d >= 1 and n >= 2:
                rising.append({"pair": vp, "now": n, "prev": prev_cnt.get(vp, 0), "delta": d})
        rising.sort(key=lambda z: (-z["delta"], -z["now"]))
        cur_ctx, prev_ctx = {}, {}
        for x in now_rows:
            c0 = (x.get("context") or "").strip()
            if c0:
                cur_ctx[c0] = cur_ctx.get(c0, 0) + 1
        for x in prev:
            c0 = (x.get("context") or "").strip()
            if c0:
                prev_ctx[c0] = prev_ctx.get(c0, 0) + 1
        new_ctx = [{"context": k, "n": v} for k, v in cur_ctx.items()
                   if k not in prev_ctx and v >= 1]
        new_ctx.sort(key=lambda z: -z["n"])
        lines = ["【月度前沿小结】近 30 天", ""]
        if rising:
            lines.append("◆ 在升温的变量组合")
            for x in rising[:8]:
                lines.append("· %s：本月 %d 篇（上月 %d 篇，+%d）" % (
                    x["pair"], x["now"], x["prev"], x["delta"]))
        else:
            lines.append("◆ 在升温的变量组合：本月没有明显升温的组合（篇数都在 1–2 篇，属正常波动）")
        lines.append("")
        if new_ctx:
            lines.append("◆ 新出现的情境样本")
            for x in new_ctx[:8]:
                lines.append("· %s（%d 篇）" % (x["context"], x["n"]))
        else:
            lines.append("◆ 新出现的情境样本：本月没有首次出现的情境（说明这批刊在复用既有样本）")
        lines.append("")
        lines.append("口径：升温＝本月篇数＞上月且本月≥2 篇；新情境＝上月没出现过、本月出现的样本描述。")
        return {"ok": True, "kind": kind, "rising": rising[:12], "newContexts": new_ctx[:12],
                "text": "\n".join(lines), "cur": len(now_rows), "prev": len(prev)}
    if kind == "quarterly":
        gap = radar_gap(cid, int(days or 365))
        empties = [g for g in gap if g["n"] <= 1]
        solid = [g for g in gap if g["n"] >= 2][:8]
        # 组合频次表：主题 × 变量对 篇数
        rows = radar_items(cid, int(days or 365), limit=800)
        freq = {}
        for x in rows:
            th = x.get("theme") or "未分类"
            vp = (x.get("vpair") or "").strip()
            if not vp:
                continue
            freq.setdefault(th, {})
            freq[th][vp] = freq[th].get(vp, 0) + 1
        lines = ["【季度选题地图】近 %d 天" % int(days or 365), ""]
        if empties:
            lines.append("◆ 以下角落近一年近乎空白（只有 0–1 篇）")
            for g in empties[:10]:
                lines.append("· %s（%d 篇，覆盖源 %d，%s）" % (
                    g["pair"], g["n"], g["srcN"],
                    "可用数据：" + (g["datasets"] or "需自建")))
        else:
            lines.append("◆ 近一年没有「近乎空白」的变量组合——说明样本里每个组合都至少有 2 篇")
        lines.append("")
        if solid:
            lines.append("◆ 已经有人做、但还没做满的组合")
            for g in solid[:8]:
                lines.append("· %s：%d 篇 / 情境 %d 种 / 结论 %s %s" % (
                    g["pair"], g["n"], g["ctxN"], g["badge"], g["verdict"]))
        lines.append("")
        lines.append("口径：空白度按 0.40 权重、可做度 0.35、价值度 0.25 合成；分数由规则计算，不含模型判断。")
        return {"ok": True, "kind": kind, "empty": empties[:12], "solid": solid,
                "freq": [{"theme": k, "pairs": sorted(v.items(), key=lambda z: -z[1])[:10]}
                         for k, v in freq.items()],
                "text": "\n".join(lines)}
    # 投稿地图
    rows = radar_items(cid, int(days or 365), limit=1000)
    per = {}
    for x in rows:
        th = x.get("theme") or "未分类"
        j = x.get("journal") or "刊名待核"
        per.setdefault(th, {})
        per[th][j] = per[th].get(j, 0) + 1
    out = []
    lines = ["【投稿地图】近 %d 天：每个主题主要落在哪些刊" % int(days or 365), ""]
    for t in themes + [k for k in per if k not in themes]:
        js = per.get(t) or {}
        if not js:
            continue
        tot = sum(js.values())
        arr = sorted(js.items(), key=lambda z: -z[1])[:6]
        out.append({"theme": t, "total": tot,
                    "journals": [{"name": k, "n": v, "share": round(v * 100.0 / tot)}
                                 for k, v in arr]})
        lines.append("◆ %s（%d 篇）" % (t, tot))
        for k, v in arr:
            lines.append("· %s：%d 篇（%d%%）" % (k, v, round(v * 100.0 / tot)))
        lines.append("")
    lines.append("口径：只统计近一年入库条目，未区分中英文刊；投稿前仍需核对刊物的选题范围与影响因子。")
    return {"ok": True, "kind": "submit", "rows": out, "text": "\n".join(lines)}


def radar_contrast(cid="", days=60):
    """文献—现实对照表：同一议题，学界用什么概念表述、现实里政策推进到哪一步。
    期刊侧按主题取最近的高分条目；现实侧从线索库（新闻快流）里按主题核心词捞最近报道。"""
    cfg = _radar_load()
    cat = _radar_cat(cfg, cid)
    if not cat:
        return {"ok": False, "error": "没有可用的雷达分类", "rows": []}
    jitems = radar_items(cat["id"], max(90, int(days or 60)), limit=500)
    _radar_init()
    c = _lab_conn()
    try:
        rows = c.execute("SELECT id,title,url,day,src,topic,score FROM leads WHERE day>=? "
                         "ORDER BY score DESC, day DESC LIMIT 600",
                         (_lab_day_shift(time.strftime("%Y-%m-%d"), -int(days or 60)),)
                         ).fetchall()
    finally:
        c.close()
    out = []
    for th in cat.get("themes") or []:
        words = [w for w in (th.get("core_zh") or []) + (th.get("ext_zh") or [])
                 if 3 <= len(w) <= 14]
        news = []
        for r in rows:
            t = r["title"] or ""
            if any(w in t for w in words):
                news.append({"id": r["id"], "title": t, "url": r["url"],
                             "day": r["day"], "src": r["src"]})
                if len(news) >= 3:
                    break
        js = [x for x in jitems if x.get("theme") == th.get("name")][:3]
        out.append({"theme": th.get("name"),
                    "concept": "、".join((th.get("core_zh") or [])[:4]),
                    "journals": js, "news": news})
    return {"ok": True, "rows": out, "days": int(days or 60)}


def radar_export(ids, fmt="ris"):
    _radar_init()
    c = _lab_conn()
    try:
        qs = ",".join("?" * len(ids)) if ids else ""
        rows = (c.execute("SELECT * FROM radar_items WHERE id IN (%s)" % qs, ids).fetchall()
                if ids else [])
    finally:
        c.close()
    out = []
    for r in rows:
        if fmt == "bib":
            key = re.sub(r"\W+", "", (r["journal"] or "ref"))[:12].lower() + r["id"][:6]
            out.append("@article{%s,\n  title = {%s},\n  journal = {%s},\n  year = {%s},\n"
                       "  doi = {%s},\n  url = {%s}\n}" % (
                           key, r["title"], r["journal"], (r["pub"] or r["created"] or "")[:4],
                           r["doi"] or "", r["url"] or ""))
        else:
            out.append("TY  - JOUR\nTI  - %s\nJO  - %s\nPY  - %s\nDO  - %s\nUR  - %s\nER  - " % (
                r["title"], r["journal"], (r["pub"] or r["created"] or "")[:4],
                r["doi"] or "", r["url"] or ""))
    return "\n\n".join(out)


# ---------------- 素材包导出（F1–F8） ----------------
# 一份素材包 = 概览 / 时间轴 / 关键新闻 / 文献 / 理论—现实对照 / 引用 / 口径与边界
# 版权边界：新闻只出标题 + 首句 + 链接；期刊只出元数据（题录 + DOI）。不出正文全文。

_PACK_SECTIONS = [("overview", "概览"), ("timeline", "时间轴"), ("news", "关键新闻"),
                  ("docs", "文献"), ("contrast", "理论—现实对照"),
                  ("cite", "引用"), ("metric", "口径与边界")]


def _pk_md(s):
    """Markdown 表格里不能出现裸竖线 / 换行，否则整张表会破格。"""
    return re.sub(r"\s+", " ", str(s or "")).replace("|", "\\|").strip()


def _pk_first_sentence(s, n=90):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    if not s:
        return ""
    m = re.split(r"(?<=[。！？；.!?])", s)
    out = s
    for seg in m:
        if seg.strip():
            out = seg.strip()
            break
    return out[:n]


def _pk_bib(r):
    key = re.sub(r"\W+", "", (r.get("journal") or "ref"))[:12].lower() + str(r.get("id") or "")[:6]
    yr = (r.get("pub") or r.get("created") or "")[:4]
    return "@article{%s,\n  title = {%s},\n  journal = {%s},\n  year = {%s},\n  doi = {%s}\n}" % (
        key or "ref", _pk_md(r.get("title")), _pk_md(r.get("journal")), yr, r.get("doi") or "")


def radar_pack(cid="", theme="", days=90, parts=None, pair=""):
    """V8.0.23：多一个 pair（变量对）限定——从缺口雷达某一行直接出素材包。"""
    _radar_init()
    cfg = _radar_load()
    cat = _radar_cat(cfg, cid) or {}
    try:
        days = int(days or 90)
    except Exception:
        days = 90
    days = max(7, min(1095, days))
    want = list(parts or [k for k, _ in _PACK_SECTIONS])
    since_day = _lab_day_shift(time.strftime("%Y-%m-%d"), -days)
    since = since_day + " 00:00:00"
    today = time.strftime("%Y-%m-%d")
    kws = []
    for th in (cat.get("themes") or []):
        if theme and str(th.get("name") or "") != str(theme):
            continue
        kws += [str(w) for w in (th.get("core_zh") or []) if 2 <= len(str(w)) <= 14]
    kws = list(dict.fromkeys(kws))[:12]
    pair = str(pair or "").strip()
    pair_sides = [s.strip() for s in pair.split("↔") if s.strip()] if pair else []
    if pair_sides:
        # 变量对的两个词直接进新闻检索词，保证素材包里的新闻侧也贴着这一对变量
        kws = list(dict.fromkeys([w for w in pair_sides if 2 <= len(w) <= 14] + kws))[:12]
    docs, news, total_leads = [], [], 0
    c = _lab_conn()
    try:
        q = "SELECT * FROM radar_items WHERE created>=?"
        args = [since]
        if cid:
            q += " AND cat=?"
            args.append(cid)
        if pair:
            q += " AND vpair=?"
            args.append(pair)
        q += " ORDER BY created DESC LIMIT 200"
        for r in c.execute(q, args).fetchall():
            d = dict(r)
            if theme and not pair:
                try:
                    ths = json.loads(d.get("themes") or "[]")
                except Exception:
                    ths = []
                if theme not in (ths or []) and (d.get("theme") or "") != theme:
                    continue
            docs.append(d)
        if kws:
            cond = " OR ".join(["title LIKE ?"] * len(kws))
            rows = c.execute("SELECT title,url,src,day,summary,star FROM leads WHERE ("
                             + cond + ") AND last_day>=? ORDER BY last_day DESC LIMIT 240",
                             ["%" + w + "%" for w in kws] + [since_day]).fetchall()
            seen = set()
            for r in rows:
                d = dict(r)
                k = re.sub(r"\W+", "", str(d.get("title") or ""))[:40]
                if k in seen:
                    continue
                seen.add(k)
                news.append(d)
        total_leads = c.execute("SELECT COUNT(*) FROM leads WHERE last_day>=?",
                                (since_day,)).fetchone()[0]
    finally:
        c.close()
    docs.sort(key=lambda x: (-int(x.get("score") or 0), str(x.get("created") or "")))
    news.sort(key=lambda x: (-int(x.get("star") or 0), str(x.get("day") or "")), reverse=False)
    news = list(reversed(news))
    TL, LN, LD = 30, 12, 10
    title = pair or theme or (cat.get("name") or "全部主题")
    blocks = []
    S = dict(_PACK_SECTIONS)

    if "overview" in want:
        b = ["## 概览", "",
             "**议题**：%s　**统计期**：%s ~ %s　**生成时间**：%s" % (
                 _pk_md(title), since_day, today, time.strftime("%Y-%m-%d %H:%M")),
             "",
             "- 文献 **%d** 条（本库入库、已按阈值筛过）· 相关新闻 **%d** 条（去重后）" % (
                 len(docs), len(news)),
             "- 样本基数：本库近 %d 天共 **%d** 条线索；期刊侧 %d 本刊在读" % (
                 days, total_leads, len(cfg.get("journals") or [])),
             "- 来源：本地连续缓存（每日抓取）+ 期刊当期目录；**T4 聚合源只作线索、不作事实源**",
             "",
             "> 用法：整段粘进笔记后按小节删改。新闻引用已按「媒体．标题．日期．URL」生成，期刊给 APA 简式与 BibTeX。",
             ""]
        blocks.append(("overview", "\n".join(b)))

    if "timeline" in want:
        rows = []
        for d in news[:120]:
            rows.append((str(d.get("day") or "")[:10], "新闻", d.get("title") or "",
                         d.get("src") or ""))
        for d in docs[:80]:
            # 期刊侧优先用刊期（pub），拿不到月份才退回入库日，避免"全部堆在今天"
            pub = str(d.get("pub") or "")
            m = re.search(r"(20\d{2})[-/年.](\d{1,2})", pub)
            if m:
                dt = "%s-%02d" % (m.group(1), int(m.group(2)))
            else:
                m2 = re.search(r"(20\d{2})", pub)
                dt = m2.group(1) if m2 else str(d.get("created") or "")[:10]
            rows.append((dt, "文献", d.get("title") or "", d.get("journal") or ""))
        rows = [r for r in rows if r[0]]
        rows.sort(key=lambda x: x[0])
        rows = rows[:TL]
        b = ["## 时间轴（最近 %d 条，按发布时间升序）" % len(rows), "",
             "| 日期 | 类型 | 事件 | 来源 |", "|---|---|---|---|"]
        for dt, kind, t, src in rows:
            b.append("| %s | %s | %s | %s |" % (dt, kind, _pk_md(t)[:60], _pk_md(src)))
        if not rows:
            b.append("| — | — | 本期没有可用条目 | — |")
        blocks.append(("timeline", "\n".join(b)))

    if "news" in want:
        b = ["## 关键新闻（上限 %d 条）" % LN, ""]
        for i, d in enumerate(news[:LN], 1):
            b.append("%d. **%s** — %s（%s）" % (i, _pk_md(d.get("title")), _pk_md(d.get("src")),
                                               _pk_md(str(d.get("day") or "")[:10])))
            fs = _pk_first_sentence(d.get("summary"))
            if fs:
                b.append("   > %s" % fs)
            if d.get("url"):
                b.append("   [原文](%s)" % d["url"])
        if len(news) > LN:
            b.append("")
            b.append("*另有 %d 条未列出（超过上限，去线索库按主题筛）。*" % (len(news) - LN))
        if not news:
            b.append("本期该议题**本库未见报道**——注意写成「本库未见」，不能写成「无报道」。")
        blocks.append(("news", "\n".join(b)))

    if "docs" in want:
        b = ["## 文献（上限 %d 篇）" % LD, ""]
        for d in docs[:LD]:
            tr = []
            if d.get("vpair"):
                tr.append("变量 " + str(d["vpair"]))
            if d.get("method"):
                tr.append("方法 " + str(d["method"]))
            if d.get("context"):
                tr.append("情境 " + str(d["context"]))
            b.append("- **%s**" % _pk_md(d.get("title")))
            b.append("  %s · %s · %s%s" % (_pk_md(d.get("journal")), _pk_md(d.get("tier")),
                                           _pk_md(str(d.get("created") or "")[:10]),
                                           ("　" + _pk_md(" ｜ ".join(tr))) if tr else ""))
            if d.get("doi"):
                b.append("  DOI: https://doi.org/%s" % d["doi"])
        if len(docs) > LD:
            b.append("")
            b.append("*另有 %d 篇未列出。*" % (len(docs) - LD))
        if not docs:
            b.append("本期还没有入库文献，先在「选题雷达 · 文献流」抓一轮。")
        blocks.append(("docs", "\n".join(b)))

    if "contrast" in want:
        pairs = {}
        for d in docs:
            if d.get("vpair"):
                pairs[d["vpair"]] = pairs.get(d["vpair"], 0) + 1
        top_pair = sorted(pairs.items(), key=lambda x: -x[1])[:1]
        mainline = ("%s 与 %s 的关系（本刊库出现 %d 次）" % (top_pair[0][0], "家庭行为/结果变量", top_pair[0][1])
                    if top_pair else "尚未抽出稳定的变量对，先补一轮抓取")
        where = []
        if any(re.search(r"DID|双重差分|IV|工具变量|RDD|断点|PSM|匹配", str(d.get("method") or ""))
               for d in docs):
            where.append("实证部分 · 识别策略（可用文献里的做法做对照）")
        if any(d.get("context") for d in docs):
            where.append("异质性分析 · 情境分组（文献里出现的情境可直接借来做分组）")
        if news:
            where.append("引言 · 现实背景（新闻时间轴给出现实推进节奏）")
        if len(docs) > max(2, len(news)):
            tension = "学界讨论多于现实案例，适合做理论/综述"
        elif len(news) > max(2, len(docs)):
            tension = "现实已发生、学界尚未跟上，适合做实证/首发"
        else:
            tension = "两侧大致同步，可做机制检验"
        first_day = ""
        for _n in news:
            if _n.get("day"):
                first_day = str(_n.get("day"))[:10]
        b = ["## 理论—现实对照", "",
             "- **主线**：%s" % mainline,
             "- **学界议题**：" + ("；".join(_pk_md(d.get("title"))[:40] for d in docs[:3]) or "—"),
             "- **现实侧**：本库近 %d 天相关新闻 %d 条，最早 %s" % (
                 days, len(news), first_day or "—"),
             "- **可用位置**：" + ("；".join(where) if where else "—"),
             "- **张力点**：期刊 %d 篇 vs 新闻 %d 条 —— %s" % (len(docs), len(news), tension)]
        blocks.append(("contrast", "\n".join(b)))

    if "cite" in want:
        b = ["## 引用", "", "### 新闻（中文式）", ""]
        for d in news[:LN]:
            b.append("- %s．%s．%s．%s（访问日期：%s）" % (
                _pk_md(d.get("src") or "来源"), _pk_md(d.get("title")),
                _pk_md(str(d.get("day") or "")[:10]), d.get("url") or "", today))
        if not news:
            b.append("- （本期无）")
        b += ["", "### 期刊（BibTeX）", "", "```bibtex"]
        for d in docs[:LD]:
            b.append(_pk_bib(d))
        b.append("```")
        blocks.append(("cite", "\n".join(b)))

    if "metric" in want:
        b = ["## 口径与边界（引用时必须一起带上）", "",
             "- 统计期：%s ~ %s；最小粒度：周（日粒度噪音大，仅调试用）" % (since_day, today),
             "- 计数单位：**事件**优先于文章；同一事件多源转载应合并（当前为标题去重 + 库内合并）",
             "- 归一化：本包给的是**原始条数**；跨月比较请用「全库占比 ‰」口径（见热度曲线统计口径）",
             "- 库覆盖：本库源集合固定，**未覆盖全部中文财经媒体**；「本库未见报道」≠「无报道」",
             "- 时间：以发布时间归期，不用抓取日；时间未知条目（fallback）不进曲线",
             "- 边界：媒体关注度 ≠ 现实重要性，只能作「讨论热度」证据，不可当因果",
             ]
        blocks.append(("metric", "\n".join(b)))

    md = "# 素材包｜%s\n\n" % _pk_md(title) + "\n\n".join(x[1] for x in blocks) + "\n"
    return {"ok": True, "md": md, "title": title,
            "stats": {"docs": len(docs), "news": len(news), "leads": total_leads,
                      "days": days, "since": since_day, "today": today,
                      "trunc": {"timeline": TL, "news": LN, "docs": LD}},
            "sections": [{"key": k, "name": S[k], "chars": len(v)} for k, v in blocks]}


def radar_debug(titles, cid="", lang="", jid="", cfg=None):
    cfg = cfg if isinstance(cfg, dict) else _radar_load()
    cat = _radar_cat(cfg, cid)
    j = None
    if jid:
        j = next((x for x in cfg.get("journals") or [] if x.get("id") == jid), None)
    rows = []
    for t in [x for x in str(titles or "").split("\n") if x.strip()][:40]:
        r = _radar_match(t.strip(), cfg, (cat or {}).get("id", ""), j, lang or None)
        rows.append({"title": t.strip(), "pass": r["pass"], "score": r["score"],
                     "threshold": r.get("threshold"), "theme": r.get("theme"),
                     "hits": r.get("hits"), "extHits": r.get("extHits"),
                     "softHits": r.get("softHits"), "reason": r.get("reason"),
                     "triple": r.get("triple"), "lang": r.get("lang")})
    return {"ok": True, "rows": rows, "cat": (cat or {}).get("name", "")}


def radar_overview():
    cfg = _radar_load()
    st = radar_stats()
    # V8.0.21：每本刊的抓取健康度（上次成功抓取 / 近 7 天入库 / 适配器状态）
    _radar_init()
    week = _lab_day_shift(time.strftime("%Y-%m-%d"), -7) + " 00:00:00"
    c = _lab_conn()
    try:
        per = {}
        for r in c.execute("SELECT jid, MAX(created) last_in, SUM(created>=?) w7 "
                           "FROM radar_items GROUP BY jid", (week,)).fetchall():
            per[r["jid"]] = {"lastIn": r["last_in"], "w7": r["w7"] or 0}
    finally:
        c.close()
    health = []
    for j in cfg.get("journals") or []:
        if not j.get("enabled", True):
            continue
        p = per.get(j["id"], {})
        # V8.0.25 P0-3：「上次成功抓取 = —」却有「近 7 天入库」的组合不允许出现。
        # 入库本身来自一次成功抓取（同一次抓取事务里写入 radar_items），所以
        # lastOk 缺失时以最新入库时间兜底显示，二者永远一致。
        lo = str(j.get("lastOk") or "")
        if not lo and p.get("lastIn"):
            lo = str(p["lastIn"])[:16]
        if j.get("lastErr") and not p.get("lastIn"):
            h = "失败"
        elif p.get("lastIn") and p["lastIn"] < (week[:10] + " 00:00:00") and \
                (not lo or lo < week[:10]):
            h = "降级"
        else:
            h = "正常"
        health.append({"id": j["id"], "name": j.get("name"), "lastOk": lo,
                       "lastErr": j.get("lastErr", ""), "lastIn": p.get("lastIn", ""),
                       "w7": p.get("w7", 0), "health": h})
    return {"ok": True, "config": cfg, "stats": st,
            "tiers": _RADAR_TIER_W,
            "journalHealth": health,
            "lastFetch": cfg.get("lastFetch", ""),
            "sampleTitles": [{"lang": l, "title": t} for l, t in _RADAR_SAMPLES]}



def _lab_sched_loop():
    """科研线索库后台线程：定时挖矿（30 分钟）+ 晚间简报 + 周日周报。不阻塞抓取。"""
    time.sleep(45)
    while True:
        try:
            if CFG.settings.get("labEnabled", True):
                st = _lab_meta_get("last_mine", "")
                last = 0
                if st:
                    try:
                        last = time.mktime(time.strptime(st, "%Y-%m-%d %H:%M:%S"))
                    except Exception:
                        last = 0
                if time.time() - last > 1800:
                    lab_mine(days=0)
                now = time.localtime()
                hhmm = time.strftime("%H:%M", now)
                today = time.strftime("%Y-%m-%d")
                bt = str(CFG.settings.get("labBriefTime") or "20:00")
                _pick = str(CFG.settings.get("briefPick") or "all")
                if _pick in ("all", "daily") and hhmm >= bt and _lab_meta_get("last_brief_day", "") != today:
                    lab_brief_daily(today, save=True)
                    try:
                        freq = max(1, min(7, int(CFG.settings.get("labPushEvery") or 1)))
                    except Exception:
                        freq = 1
                    last_push = _lab_meta_get("last_push", "")
                    ok_push = True
                    if last_push:
                        try:
                            gap = (time.mktime(time.strptime(today, "%Y-%m-%d"))
                                   - time.mktime(time.strptime(last_push, "%Y-%m-%d"))) // 86400
                            ok_push = gap >= freq
                        except Exception:
                            ok_push = True
                    if ok_push:
                        _lab_meta_set("notify_pending", today)
                        _lab_meta_set("last_push", today)
                wk = time.strftime("%Y-W%W")
                if _pick in ("all", "weekly") and now.tm_wday == 6 and hhmm >= "20:30" and _lab_meta_get("last_weekly", "") != wk:
                    lab_brief_weekly(days=7, save=True)
        except Exception as e:
            log("科研线索库定时任务异常: %r" % (e,))
        time.sleep(300)


if os.environ.get("REBANG_JOB_WORKER") != "1":   # V8.0.25：job 子进程不跑定时任务
    threading.Thread(target=_lab_sched_loop, daemon=True).start()


def _report_sched_loop():
    """定时任务线程：每 60 秒检查一次晨报/周综述时间点（错峰：启动后先等 90 秒）"""
    time.sleep(90)
    while True:
        try:
            if CFG.settings.get("reportEnabled", True):
                now = time.localtime()
                hhmm = time.strftime("%H:%M", now)
                today = time.strftime("%Y-%m-%d")
                st = _sched_state()
                _pick = str(CFG.settings.get("briefPick") or "all")
                mt = str(CFG.settings.get("reportMorning") or "07:30")
                if _pick in ("all", "morning") and hhmm >= mt and st.get("morning") != today:
                    gen_morning_report()
                wd = int(CFG.settings.get("reportWeeklyDay") if
                         CFG.settings.get("reportWeeklyDay") is not None else 6)
                wt = str(CFG.settings.get("reportWeeklyTime") or "08:00")
                wk = _week_label()
                if _pick in ("all", "weekly") and now.tm_wday == wd and hhmm >= wt and st.get("weekly") != wk:
                    gen_weekly_report()
        except Exception as e:
            log("定时报告任务异常: %r" % (e,))
        time.sleep(60)


if os.environ.get("REBANG_JOB_WORKER") != "1":   # V8.0.25：job 子进程不跑定时任务
    threading.Thread(target=_report_sched_loop, daemon=True).start()


# 同一源同时只允许一个线程在抓：定时预取与用户请求不再重复抓同一个源，
# 省下线程池资源，整批速度更快
_INFLIGHT = {}
_INFLIGHT_LK = threading.Lock()


_LAST_STORE_SAVE = [0.0]


def _store_save_throttled():
    """M5.8/V7.5：抓取结果落盘节流（最长 120 秒一次），deadline 快路径的结果也持久化，重启不丢"""
    try:
        if time.time() - _LAST_STORE_SAVE[0] > 120:
            _LAST_STORE_SAVE[0] = time.time()
            STORE.save()
    except Exception:
        pass


def refresh_source(src, force=False):
    sid = src["id"]
    cur = STORE.get(sid)
    # 快路径：有数据直接返回缓存；完全没数据的失败源只缓存 60 秒就允许重抓
    # （优化重新请求时间：坏源/网络抖动 1 分钟内即可自动恢复，而不是干等 150 秒）
    if not force and cur and (cur.get("items") or cur.get("error")):
        gap = REFRESH_GAP if cur.get("items") else 60
        if time.time() - cur["ts"] < gap:
            return cur
    with _INFLIGHT_LK:
        ev = _INFLIGHT.get(sid)
        owner = ev is None
        if owner:
            ev = _INFLIGHT[sid] = threading.Event()
    if not owner:
        ev.wait(25)          # 别人在抓，直接等结果，不重复抓
        return STORE.get(sid)
    items = None
    try:
        # 失败自动重试一次（网络抖动常见，重试能救回一部分源）
        for attempt in range(2):
            try:
                items = run_parser(src)
                break
            except Exception as e:
                if attempt == 0:
                    time.sleep(0.6)
                    continue
                msg = str(e) or e.__class__.__name__
                log("[%s] 失败: %s" % (src.get("name"), msg))
                old = STORE.get(sid) or {}
                STORE.put(sid, old.get("items", []), msg)
        if items is not None:
            STORE.put(sid, items, "")
            # V8.0.5：题目入缓存队列（按天 JSONL，供 AI 分析；后台线程落盘不阻塞）
            if items:
                titles_log(src, items)
    finally:
        with _INFLIGHT_LK:
            _INFLIGHT.pop(sid, None)
        ev.set()
        _store_save_throttled()      # M5.8/V7.5：结果落盘（节流）
    return STORE.get(sid)


def refresh_many(sources, force=False, deadline=None):
    """并发抓取多个源。deadline（秒）给定时：到点返回未完成的源列表，
    让调用方决定转后台继续抓，接口不必陪最慢的源干等。"""
    if not sources:
        return []
    if deadline:
        from concurrent.futures import wait as _cf_wait
        ex = ThreadPoolExecutor(max_workers=_news_workers(len(sources)))
        futs = [ex.submit(refresh_source, s, force) for s in sources]
        _cf_wait(futs, timeout=deadline)
        pending = [s for s, f in zip(sources, futs) if not f.done()]
        for f in futs:
            f.cancel()
        ex.shutdown(wait=False)
        return pending
    with ThreadPoolExecutor(max_workers=_news_workers(len(sources))) as ex:
        list(ex.map(lambda s: refresh_source(s, force), sources))
    STORE.save()
    return []


def _news_workers(n):
    """V8.0.25：抓取并发跟着 newsWorkers 设置走（默认 4）。
    24 线程并发解析会把 GIL 抢爆——accept/接口延迟实测飙到 500ms+，
    这正是 Stage 1「服务层止血」要掐的点：抓得再快也不能拖慢 UI。"""
    try:
        w = int(CFG.settings.get("newsWorkers") or 4)
    except Exception:
        w = 4
    return max(1, min(w, max(1, n)))


# V7.9.2：后台刷新统一走一个共享线程池 + 按源去重。
# 页面会并发发 4~5 个 /api/hot，每个请求都开 24 线程池 → 上百线程抢 GIL，
# 接口响应被拖到 1 秒以上。现在抓取线程数跟着 newsWorkers 设置走（默认 4），
# 且同一个源不会重复抓。
def _refresh_workers():
    try:
        return max(1, int(CFG.settings.get("newsWorkers") or 4))
    except Exception:
        return 4
_REFRESH_EX = ThreadPoolExecutor(max_workers=_refresh_workers())
_REFRESH_SET = set()
_REFRESH_LK = threading.Lock()


def refresh_bg(sources, force=False):
    if not sources:
        return 0
    todo = []
    with _REFRESH_LK:
        for s in sources:
            if s.get("id") in _REFRESH_SET:
                continue
            _REFRESH_SET.add(s["id"])
            todo.append(s)

    def run(src):
        try:
            refresh_source(src, force)
        except Exception:
            pass
        finally:
            with _REFRESH_LK:
                _REFRESH_SET.discard(src.get("id"))
    for s in todo:
        _REFRESH_EX.submit(run, s)
    return len(todo)


_STORE_WK_LK = {"github商店": threading.Lock(), "huggingface": threading.Lock()}
_STORE_MOD = {"github商店": lambda: _GHSTORE, "huggingface": lambda: _HFSTORE}
_STORE_FILE = {"github商店": "ghstore_weekly.json", "huggingface": "hfstore_weekly.json"}


def _store_weekly_state(cat):
    """独立商店分类每周提取的水位记录（落 data_dir，三端各自记录）。"""
    try:
        p = os.path.join(data_dir(), _STORE_FILE.get(cat, "ghstore_weekly.json"))
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {}


def _store_weekly_set(cat, n=0):
    d = {"ts": time.time(), "at": time.strftime("%Y-%m-%d %H:%M:%S"), "sources": n}
    try:
        p = os.path.join(data_dir(), _STORE_FILE.get(cat, "ghstore_weekly.json"))
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except Exception:
        pass
    return d


def _store_weekly_refresh(cat, force=False):
    """独立商店分类每周统一提取一次（其余定时循环不再碰它们）。"""
    mod = _STORE_MOD.get(cat, lambda: None)()
    if not mod:
        return {"ok": False, "error": "%s 模块未加载" % cat}
    lk = _STORE_WK_LK.get(cat) or threading.Lock()
    if not lk.acquire(False):
        return {"ok": True, "running": True, "sources": 0}
    try:
        st = _store_weekly_state(cat)
        days = getattr(mod, "WEEKLY_DAYS", 7)
        is_src = getattr(mod, "is_ghstore", None) or getattr(mod, "is_hfstore")
        srcs = [s for s in CFG.sources if s["enabled"] and is_src(s)]
        if not force and st.get("ts") and time.time() - float(st["ts"]) < days * 86400:
            return {"ok": True, "skipped": True, "last": st, "sources": len(srcs)}
        log("%s 每周提取：%d 个源（间隔 %d 天）" % (cat, len(srcs), days))
        refresh_many(srcs, force=True)
        d = _store_weekly_set(cat, len(srcs))
        return {"ok": True, "skipped": False, "last": d, "sources": len(srcs)}
    finally:
        lk.release()


def _store_weekly_loop(cat):
    time.sleep(20)          # 启动先让窗口打开与常规缓存预热
    while True:
        try:
            _store_weekly_refresh(cat, False)
        except Exception as e:
            log("%s 每周提取异常: %r" % (cat, e))
        time.sleep(3600)     # 每小时复查是否满 7 天，只提取一次


def _ghstore_weekly_state():
    return _store_weekly_state("github商店")


def _ghstore_weekly_refresh(force=False):
    return _store_weekly_refresh("github商店", force)


def _ghstore_weekly_loop():
    return _store_weekly_loop("github商店")


def _periodic_refresh():
    """桌面版定时预取：后台强制刷新全部启用源，打开即显示最新缓存，不必等抓取。
    间隔可由环境变量 REBANG_REFRESH_SEC 覆盖：桌面默认 240s，
    服务端（1核1G 低配）在 .env 里设 600s，两端共用同一份代码，避免同步时互相覆盖。
    V8.3.9：github商店分类改走每周一次的独立提取循环，不参与常规高频刷新。"""
    try:
        _sec = max(60, int(os.environ.get("REBANG_REFRESH_SEC") or "240"))
    except Exception:
        _sec = 240
    while True:
        time.sleep(_sec)
        try:
            srcs = [s for s in CFG.sources if s["enabled"]
                    and not (_GHSTORE and _GHSTORE.is_ghstore(s))
                    and not (_HFSTORE and _HFSTORE.is_hfstore(s))]
            log("定时预取 %d 个源（间隔 %ds）" % (len(srcs), _sec))
            refresh_many(srcs, force=True)
        except Exception as e:
            log("定时预取异常: %r" % (e,))


# ---------------------------------------------------------------- 翻译

TRANS_CACHE = {}


def _t_google(text):
    u = ("https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=zh-CN"
         "&dt=t&q=" + urllib.parse.quote(text))
    raw = http_text(u, timeout=10)
    data = json.loads(raw)
    return "".join(seg[0] for seg in data[0] if seg and seg[0])


def _t_mymemory(text):
    u = ("https://api.mymemory.translated.net/get?q=" + urllib.parse.quote(text[:480]) +
         "&langpair=en|zh-CN")
    data = http_json(u, timeout=10)
    return ((data.get("responseData") or {}).get("translatedText") or "").strip()


def _t_baidu_api(text, keys):
    """百度翻译开放平台（免费标准版申请 appid）：keys = 'appid|secret'，未配置走降级链"""
    if not keys:
        raise RuntimeError("百度翻译未配置密钥")
    appid, _, secret = keys.partition("|")
    if not appid or not secret:
        raise RuntimeError("百度翻译密钥格式应为 appid|secret")
    salt = str(int(time.time() * 1000))
    sign = hashlib.md5((appid + text + salt + secret).encode("utf-8")).hexdigest()
    data = http_json("https://fanyi-api.baidu.com/api/trans/vip/translate?"
                     + urllib.parse.urlencode({"q": text, "from": "auto", "to": "zh",
                                               "appid": appid, "salt": salt, "sign": sign}),
                     timeout=10)
    if data.get("error_code"):
        raise RuntimeError("百度翻译 %s" % (data.get("error_msg") or data.get("error_code")))
    return "".join(r.get("dst", "") for r in (data.get("trans_result") or []))


def _t_youdao_api(text, keys):
    """有道智云（免费额度申请 appkey）：keys = 'appkey|secret'"""
    if not keys:
        raise RuntimeError("有道翻译未配置密钥")
    appkey, _, secret = keys.partition("|")
    if not appkey or not secret:
        raise RuntimeError("有道翻译密钥格式应为 appkey|secret")
    salt = str(int(time.time() * 1000))
    cur = str(int(time.time()))
    short = text if len(text) <= 20 else text[:10] + str(len(text)) + text[-10:]
    sign = hashlib.sha256((appkey + short + salt + cur + secret).encode("utf-8")).hexdigest()
    data = http_json("https://openapi.youdao.com/api", timeout=10,
                     data=urllib.parse.urlencode({"q": text, "from": "auto", "to": "zh",
                                                  "appKey": appkey, "salt": salt, "curtime": cur,
                                                  "signType": "v3", "sign": sign}).encode())
    if str(data.get("errorCode", "0")) != "0":
        raise RuntimeError("有道翻译 errorCode=%s" % data.get("errorCode"))
    return "".join(data.get("translation") or [])


def translate_text(text, engine="google", keys=None):
    """多引擎翻译：优先所选引擎，失败自动降级（谷歌→MyMemory）；百度/有道需在设置里填密钥"""
    text = (text or "").strip()
    if not text:
        return ""
    ck = (engine or "google") + "|" + text
    if ck in TRANS_CACHE:
        return TRANS_CACHE[ck]
    if not re.search(r"[A-Za-z]{3}", text):
        return text
    keys = keys if isinstance(keys, dict) else {}
    if engine == "argos":
        # V8.0.9：仅离线——只走本机模型，失败就留原文，不偷偷联网
        try:
            r = ARGOS.translate(text, beam_size=2)
        except Exception:
            r = ""
        if r:
            TRANS_CACHE[ck] = r
        return r
    if engine == "baidu":
        chain = [(_t_baidu_api, "baidu"), (_t_google, None), (_t_mymemory, None)]
    elif engine == "youdao":
        chain = [(_t_youdao_api, "youdao"), (_t_google, None), (_t_mymemory, None)]
    elif engine == "mymemory":
        chain = [(_t_mymemory, None), (_t_google, None)]
    else:
        chain = [(_t_google, None), (_t_mymemory, None)]
    for fn, need in chain:
        if need and not keys.get(need):
            continue
        try:
            r = fn(text, keys.get(need)) if need else fn(text)
            if r and not r.lower().startswith("mymemory") and len(r) > 1:
                TRANS_CACHE[ck] = r
                return r
        except Exception:
            continue
    return ""


def translate_many(texts, engine="google", keys=None):
    texts = [t for t in (texts or []) if isinstance(t, str) and t.strip()][:60]
    out = {}
    if not texts:
        return out
    # V8.0.13：已经是中文的标题不必再翻（送进英译中模型只会吐出垃圾）；
    # 被反爬混淆的标题也原样返回，避免一堆条目撞 key 共用同一句译文。
    _skip = []
    for t in texts:
        _cjk = len(re.findall(r"[\u3400-\u9fff]", t))
        if _looks_garbled(t) or (_cjk >= 4 and _cjk / max(len(t.replace(" ", "")), 1) > 0.35):
            out[t] = t
            _skip.append(t)
    if _skip:
        texts = [t for t in texts if t not in out]
        if not texts:
            return out
    # 先用本机持久缓存（翻过一次的标题立刻返回，整页翻译第二次基本 0 秒）
    with _TR_LOCK:
        for t in texts:
            v = _TR_DISK.get(t)
            if v:
                out[t] = v
    texts = [t for t in texts if t not in out]
    if not texts:
        return out
    # V8.0.9：离线/自动优先整批推理（40 条 1~2 秒），别按单条循环——那样每条都要
    # 重新跑一次完整推理，320 条标题要十几分钟，看起来就像「永远翻不完」。
    if engine in ("auto", "argos") and ARGOS.available():
        try:
            got = ARGOS.translate_batch(texts, beam_size=1)
        except Exception:
            got = {}
        if got:
            out.update(got)
            with _TR_LOCK:
                _TR_DISK.update(got)
            _tr_save_cache()
        if engine == "argos":
            return out
    rest = [t for t in texts if t not in out]
    if not rest:
        return out
    with ThreadPoolExecutor(max_workers=4) as ex:   # M5.5/V7.2 实测 8 并发会触发上游限流反而变慢，保持 4
        for src, dst in zip(rest, ex.map(lambda t: translate_text(t, engine, keys), rest)):
            if dst:
                out[src] = dst
    return out


# ---------------- V7.8.5：离线标题翻译（Argos 插槽 + CTranslate2 预留 + 本地缓存） ----------------
# 设计：界面层只认 /api/translate(engine="auto")；引擎优先级 = 本地缓存 → Argos 离线 → CTranslate2(预留) → 在线降级链。
# 任何一步失败都静默跳过（前端不显示翻译行、不报错），绝不改动原始标题。

_TRANS_KEYS_FILE = os.path.join(data_dir(), "trans_keys.json")     # 百度/有道密钥（仅本机，不上云）
_TR_CACHE_FILE = os.path.join(data_dir(), "translate_cache.json")  # 标题翻译缓存（本机持久）
_TR_LOCK = threading.Lock()
_TR_DISK = {}          # 标题 -> 中文译文
_TR_KEYS_FILE_DATA = {}  # {baidu: "appid|secret", youdao: "appkey|secret"}


def _tr_seed_dir():
    """V8.2.4：内置翻译种子目录（须在 _tr_load_all 之前定义，故独立一份）"""
    base = getattr(sys, "_MEIPASS", "") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for p in (os.path.join(base, "seed_lab"), os.path.join(exe_dir(), "seed_lab"),
              os.path.join(data_dir(), "seed_lab")):
        if os.path.isdir(p):
            return p
    return os.path.join(base, "seed_lab")


def _tr_load_all():
    global _TR_DISK, _TR_KEYS_FILE_DATA
    try:
        with open(_TR_CACHE_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            _TR_DISK = {k: v for k, v in d.items() if isinstance(k, str) and isinstance(v, str) and v}
    except Exception:
        _TR_DISK = {}
    # V8.2.4：合并内置翻译种子（技能/开源榜简介），新装 EXE 无网也能显示中文小字
    try:
        _sp = os.path.join(_tr_seed_dir(), "translate_seed.json")
        if os.path.isfile(_sp):
            with open(_sp, encoding="utf-8") as f:
                _sd = json.load(f)
            if isinstance(_sd, dict):
                for k, v in _sd.items():
                    if isinstance(k, str) and isinstance(v, str) and k not in _TR_DISK:
                        _TR_DISK[k] = v
    except Exception:
        pass
    try:
        with open(_TRANS_KEYS_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            _TR_KEYS_FILE_DATA = {k: str(v) for k, v in d.items() if isinstance(k, str)}
    except Exception:
        _TR_KEYS_FILE_DATA = {}


def _tr_save_cache():
    try:
        if len(_TR_DISK) > 8000:   # 超限只保留最新一半
            keep = list(_TR_DISK.items())[-4000:]
            _TR_DISK.clear()
            _TR_DISK.update(dict(keep))
        tmp = _TR_CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(_TR_DISK, f, ensure_ascii=False)
        os.replace(tmp, _TR_CACHE_FILE)
    except Exception:
        pass


def trans_keys_get():
    with _TR_LOCK:
        return dict(_TR_KEYS_FILE_DATA)


def trans_keys_set(keys):
    with _TR_LOCK:
        for k, v in (keys or {}).items():
            if k in ("baidu", "youdao") and isinstance(v, str):
                if v.strip():
                    _TR_KEYS_FILE_DATA[k] = v.strip()
                else:
                    _TR_KEYS_FILE_DATA.pop(k, None)
        try:
            tmp = _TRANS_KEYS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(_TR_KEYS_FILE_DATA, f, ensure_ascii=False)
            os.replace(tmp, _TRANS_KEYS_FILE)
        except Exception:
            pass
        return dict(_TR_KEYS_FILE_DATA)


# ---------------- V7.9：离线翻译模型（Marian + CTranslate2，Argos 官方 en→zh 包） ----------------
# 模型不打进安装包（68MB），首次在「设置 → 翻译」点「下载离线翻译模型」联网下一份，
# 解压到 <数据目录>/models/ 后永久离线可用；不改动原始标题，失败静默。

OFFLINE_DIR = os.path.join(data_dir(), "models")
OFFLINE_PKG = "translate-en_zh-1_9"
OFFLINE_ROOT = os.path.join(OFFLINE_DIR, OFFLINE_PKG)
OFFLINE_MODEL_URLS = [
    "https://argos-net.com/v1/translate-en_zh-1_9.argosmodel",
]
OFFLINE_TOTAL = 70743021            # 已知体积，用于进度条初值

_OFF = {"state": "idle", "got": 0, "total": OFFLINE_TOTAL, "msg": "", "thread": None}
_OFF_LOCK = threading.Lock()


def offline_runtime():
    """运行库是否可用（ctranslate2 + sentencepiece 是否在当前程序里）。"""
    try:
        import ctranslate2  # noqa: F401
        import sentencepiece  # noqa: F401
        _OFF["rt_err"] = ""
        return True
    except Exception as e:
        _OFF["rt_err"] = "%s: %s" % (e.__class__.__name__, e)
        return False


class _CT2Engine:
    """opus-mt-en-zh + CTranslate2 int8 离线引擎；懒加载，缺模型/缺运行库时静默不可用。"""
    def __init__(self):
        self._lock = threading.Lock()
        self._tr = None
        self._sp = None
        self._prefix = []
        self._bad = ""

    def model_files(self):
        return (os.path.join(OFFLINE_ROOT, "model", "model.bin"),
                os.path.join(OFFLINE_ROOT, "sentencepiece.model"))

    def installed(self):
        m, s = self.model_files()
        return os.path.exists(m) and os.path.exists(s)

    def available(self):
        if self._tr is not None:
            return True
        return self.installed() and offline_runtime()

    def _load(self):
        if self._tr is not None:
            return True
        with self._lock:
            if self._tr is not None:
                return True
            m, s = self.model_files()
            if not (os.path.exists(m) and os.path.exists(s)):
                self._bad = "未下载离线模型"
                return False
            try:
                import ctranslate2
                import sentencepiece as spm
                cpus = os.cpu_count() or 2
                self._tr = ctranslate2.Translator(
                    os.path.dirname(m), device="cpu", compute_type="int8",
                    inter_threads=1, intra_threads=max(2, min(8, cpus)))
                # V8.0.9：数据目录常带中文（C:\Users\xx\AppData\Roaming\热榜助手V2），
                # sentencepiece 用文件名加载会报 NOT_FOUND（它的路径处理不吃非 ASCII），
                # 改成直接把模型字节喂进去，彻底绕开路径编码问题。
                with open(s, "rb") as _f:
                    self._sp = spm.SentencePieceProcessor(model_proto=_f.read())
                pf = self._sp.encode(">>cmn_Hans<<", out_type=str)
                self._prefix = pf if len(pf) == 1 else []   # 目标语言标记（中文简体）
                self._bad = ""
                return True
            except Exception as e:
                self._bad = str(e) or e.__class__.__name__
                self._tr = None
                return False

    def unload(self):
        with self._lock:
            self._tr = None
            self._sp = None

    def translate_batch(self, texts, beam_size=2):
        texts = [t for t in (texts or []) if isinstance(t, str) and t.strip()]
        if not texts or not self._load():
            return {}
        try:
            toks = [list(self._prefix) + self._sp.encode(t, out_type=str) for t in texts]
            res = self._tr.translate_batch(toks, beam_size=beam_size, max_batch_size=64,
                                           batch_type="examples", max_decoding_length=256)
        except Exception as e:
            self._bad = str(e) or e.__class__.__name__
            self.unload()
            return {}
        out = {}
        for t, r in zip(texts, res):
            try:
                hyp = [x for x in r.hypotheses[0] if x not in ("</s>", "<pad>")]
                s = self._sp.decode(hyp).replace("\u2581", " ")
                s = re.sub(r"\s{2,}", " ", s).strip().strip(" ,.")
                if s and s != t:
                    out[t] = s
            except Exception:
                continue
        return out

    def translate(self, text, beam_size=1):
        return self.translate_batch([text], beam_size=beam_size).get(text, "")


ARGOS = _CT2Engine()      # 名字沿用：前端与历史接口不变


def offline_local_size():
    tot = 0
    for root, _, files in os.walk(OFFLINE_ROOT):
        for f in files:
            try:
                tot += os.path.getsize(os.path.join(root, f))
            except Exception:
                pass
    return tot


def offline_status():
    with _OFF_LOCK:
        st, got, total, msg = _OFF["state"], _OFF["got"], _OFF["total"], _OFF["msg"]
    if st == "ready" and not ARGOS.installed():
        st = "idle"
    if st == "idle" and ARGOS.installed():
        st = "ready"
    total = int(total or OFFLINE_TOTAL)
    return {"state": st, "got": int(got), "total": total,
            "pct": max(0, min(100, int(100.0 * got / total))) if total else 0,
            "msg": msg, "installed": bool(ARGOS.installed()), "runtime": offline_runtime(),
            "size": offline_local_size(), "engine": "Marian + CTranslate2 (int8)",
            "rtErr": _OFF.get("rt_err", "")}


def _offline_download_worker():
    tmp = os.path.join(OFFLINE_DIR, "_dl.argosmodel")
    try:
        os.makedirs(OFFLINE_DIR, exist_ok=True)
        last = ""
        for url in OFFLINE_MODEL_URLS:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=30) as r:
                    total = int(r.headers.get("Content-Length") or OFFLINE_TOTAL)
                    with _OFF_LOCK:
                        _OFF.update({"state": "downloading", "got": 0, "total": total,
                                     "msg": "正在下载模型"})
                    with open(tmp, "wb") as f:
                        while True:
                            chunk = r.read(262144)
                            if not chunk:
                                break
                            f.write(chunk)
                            with _OFF_LOCK:
                                _OFF["got"] += len(chunk)
                last = ""
                break
            except Exception as e:
                last = str(e) or e.__class__.__name__
        if last:
            raise RuntimeError("下载失败：" + last)
        with _OFF_LOCK:
            _OFF.update({"state": "unpacking", "msg": "正在解压安装"})
        import zipfile
        with zipfile.ZipFile(tmp) as z:
            names = z.namelist()
            root = names[0].split("/")[0] if names else OFFLINE_PKG
            if os.path.isdir(OFFLINE_ROOT):
                shutil.rmtree(OFFLINE_ROOT, ignore_errors=True)
            z.extractall(OFFLINE_DIR)
        src = os.path.join(OFFLINE_DIR, root)
        if os.path.isdir(src) and os.path.abspath(src) != os.path.abspath(OFFLINE_ROOT):
            if os.path.isdir(OFFLINE_ROOT):
                shutil.rmtree(OFFLINE_ROOT, ignore_errors=True)
            os.replace(src, OFFLINE_ROOT)
        try:
            os.remove(tmp)
        except Exception:
            pass
        ARGOS.unload()
        with _OFF_LOCK:
            _OFF.update({"state": "ready", "got": _OFF["total"], "msg": "离线模型已就绪"})
    except Exception as e:
        with _OFF_LOCK:
            _OFF.update({"state": "error", "msg": str(e) or e.__class__.__name__})
    finally:
        with _OFF_LOCK:
            _OFF["thread"] = None


def offline_start_download():
    if not offline_runtime():
        return {"ok": False, "error": "当前程序缺少离线运行库（ctranslate2 / sentencepiece），请用新版安装包"}
    with _OFF_LOCK:
        if _OFF["state"] in ("downloading", "unpacking"):
            return {"ok": True, "state": _OFF["state"]}
        _OFF.update({"state": "downloading", "got": 0, "total": OFFLINE_TOTAL,
                     "msg": "正在连接"})
        t = threading.Thread(target=_offline_download_worker, daemon=True)
        _OFF["thread"] = t
        t.start()
    return {"ok": True, "state": "downloading"}


def offline_delete():
    try:
        ARGOS.unload()
        shutil.rmtree(OFFLINE_ROOT, ignore_errors=True)
        with _OFF_LOCK:
            _OFF.update({"state": "idle", "got": 0, "msg": ""})
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def offline_tr_status():
    try:
        return {"argos": bool(ARGOS.available()), "model": bool(ARGOS.installed()),
                "runtime": offline_runtime(), "state": _OFF["state"]}
    except Exception:
        return {"argos": False, "model": False, "runtime": False, "state": "idle"}


def translate_titles(texts, keys=None, engine="auto"):
    """新闻标题批量翻译：本地缓存 → 离线模型（Marian + CTranslate2）→ 在线降级链（失败重试一轮）。
    只返回成功项，失败项留给前端下一轮再补（不显示空翻译行，也不改原文）。"""
    req, seen = [], set()
    for t in (texts or []):
        if isinstance(t, str) and t.strip() and t not in seen:
            seen.add(t)
            req.append(t.strip())
    if not req:
        return {}
    out = {}
    with _TR_LOCK:
        for t in req:
            v = _TR_DISK.get(t)
            if v:
                out[t] = v
    rest = [t for t in req if t not in out]
    # 1) 离线模型（已下载时整批推理，几百毫秒出结果，不联网）
    if rest and engine in ("auto", "argos") and ARGOS.installed():
        try:
            out.update(ARGOS.translate_batch(rest, beam_size=1))
        except Exception:
            pass
        rest = [t for t in rest if t not in out]
    # 2) 在线降级链（仅显式指定在线引擎时；auto=只用离线，装不上就保持原文）
    if rest and engine in ("google", "baidu", "youdao", "mymemory"):
        eng = "google" if engine == "auto" else engine
        kk = trans_keys_get()
        if isinstance(keys, dict):
            kk.update(keys)              # 前端传入的密钥优先
        for attempt in range(2):
            if not rest:
                break
            try:
                got = translate_many(rest, eng, kk)
            except Exception:
                got = {}
            if got:
                out.update(got)
                rest = [t for t in rest if t not in out]
            if rest and attempt == 0:
                time.sleep(0.35)
    if out:
        with _TR_LOCK:
            for k, v in out.items():
                if v:
                    _TR_DISK[k] = v
            _tr_save_cache()
    return out


_tr_load_all()   # 启动即加载翻译缓存与密钥文件（静默，文件缺失不报错）


# ---------------------------------------------------------------- 页面

def load_page():
    env_ui = os.environ.get("REBANG_UI")
    if env_ui:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), env_ui)
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                return f.read()
    if os.environ.get("REBANG_DEV"):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui2.html")
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                return f.read()
    try:
        from ui_embed import HTML_B64
        return gzip.decompress(base64.b64decode(HTML_B64)).decode("utf-8")
    except Exception:
        pass
    for p in (os.path.join(exe_dir(), "ui.html"),
              os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui.html")):
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                return f.read()
    return "<h1>界面文件缺失</h1>"


PAGE = load_page()

# V8.1.28：下载中心已从三端移除，原先随 EXE 启动的本地 yt-dlp/FFmpeg 服务一并撤销。

# V8.1.26：桌面 EXE（本机服务，非 REBANG_SERVER）注入标记，界面据此判定「桌面端」
# —— 桌面端沿用本机配置，网页版 / APK 首次打开才套用与桌面一致的默认分类。
if PAGE and not PAGE.startswith("<h1>") and not os.environ.get("REBANG_SERVER"):
    _mark = "<script>window.__REBANG_DESKTOP__=1;</script>"
    if "<head>" in PAGE:
        PAGE = PAGE.replace("<head>", "<head>" + _mark, 1)
    else:
        PAGE = _mark + PAGE
# V8.4.2：网页版（REBANG_SERVER）注入标记；APK 壳虽同源加载，但带 RebangNative/wv UA，前端据此区分
if PAGE and not PAGE.startswith("<h1>") and os.environ.get("REBANG_SERVER"):
    _mark = "<script>window.__REBANG_WEB__=1;</script>"
    if "<head>" in PAGE:
        PAGE = PAGE.replace("<head>", "<head>" + _mark, 1)
    else:
        PAGE = _mark + PAGE
# V8.1.16：首页 HTML 的 ETag——页面内容只在换版本/换界面文件时才变。
# 浏览器每次仍会来校验（no-cache），但内容没变时只回 304 空体，
# 不再把 600KB+ 的整页重新下载一遍（网页版二次打开速度的根因）。
PAGE_ETAG = '"%s-%s"' % (APP_VER, hashlib.md5(PAGE.encode("utf-8")).hexdigest()[:16]) if PAGE and not PAGE.startswith("<h1>") else None

# ---------------------------------------------------------------- 图片

IMG_CACHE = {}
IMG_CACHE_MAX = 420
PRIVATE_RE = re.compile(r"^(localhost|127\.|10\.|192\.168\.|169\.254\.|0\.|\[?::1)")


def img_fetch(url, referer=""):
    if not re.match(r"^https?://", url or "", re.I):
        return None
    host = urllib.parse.urlparse(url).hostname or ""
    if PRIVATE_RE.match(host):
        return None
    hit = IMG_CACHE.get(url)
    if hit and time.time() - hit[0] < 1800:
        return hit[1], hit[2]
    raw, _ = fetch_bytes(url, referer=referer or ("https://%s/" % host), timeout=12)
    low = url.lower()
    ctype = "image/jpeg"
    for ext, ct in ((".png", "image/png"), (".gif", "image/gif"), (".webp", "image/webp"),
                    (".svg", "image/svg+xml"), (".ico", "image/x-icon")):
        if low.endswith(ext):
            ctype = ct
            break
    if len(IMG_CACHE) > IMG_CACHE_MAX:
        IMG_CACHE.clear()
    IMG_CACHE[url] = (time.time(), raw, ctype)
    return raw, ctype


# ---------------------------------------------------------------- V8.0.25 自愈与任务队列
import faulthandler
import socket as _socket

_PROC_T0 = time.time()
_LOGS_DIR = os.path.join(data_dir(), "logs")
os.makedirs(_LOGS_DIR, exist_ok=True)
_APP_LOG = os.path.join(_LOGS_DIR, "app.log")
try:
    faulthandler.enable(open(_APP_LOG, "a", encoding="utf-8"))
except Exception:
    faulthandler.enable()


def _wedge_dump(headline):
    """把当前所有线程的栈写进 logs/app.log（WEDGE/自杀重启前必留证据）"""
    try:
        with open(_APP_LOG, "a", encoding="utf-8") as f:
            f.write("\n[%s] %s (pid=%s)\n" % (time.strftime("%Y-%m-%d %H:%M:%S"),
                                              headline, os.getpid()))
            f.flush()
            faulthandler.dump_traceback(file=f, all_threads=True)
    except Exception:
        pass
    log(headline)


# V8.0.25 Stage 1：只读端点微缓存（2s TTL + single-flight）。
# 验收判据 20 并发 × p99<300ms：lab/overview 单次 CPU ~40ms，20 并发在 GIL 上
# 串行就是 800ms+。同一瞬间只让一个线程计算，其余等它写缓存（等 ~40ms 远比自己
# 重算便宜）。写接口进来先清缓存，读到的最多旧 2 秒。
_RO_CACHE = {}
_RO_BUSY = {}
_RO_LK = threading.Lock()


def ro_cached(key, ttl, fn, *args, **kw):
    compute = False
    with _RO_LK:
        e = _RO_CACHE.get(key)
        if e and time.time() - e[0] < ttl:
            return e[1]
        if not _RO_BUSY.get(key):
            _RO_BUSY[key] = True
            compute = True
    if compute:
        try:
            val = fn(*args, **kw)
        except Exception:
            with _RO_LK:
                _RO_BUSY[key] = False
            raise
        with _RO_LK:
            _RO_CACHE[key] = (time.time(), val)
            _RO_BUSY[key] = False
        return val
    # 别人在算：等它落缓存（最多 4s），等不到就自己算兜底
    for _ in range(400):
        time.sleep(0.01)
        with _RO_LK:
            e = _RO_CACHE.get(key)
            if e and time.time() - e[0] < ttl and not _RO_BUSY.get(key):
                return e[1]
            if not _RO_BUSY.get(key):
                _RO_BUSY[key] = True
                compute = True
                break
    if compute:
        try:
            val = fn(*args, **kw)
        except Exception:
            with _RO_LK:
                _RO_BUSY[key] = False
            raise
        with _RO_LK:
            _RO_CACHE[key] = (time.time(), val)
            _RO_BUSY[key] = False
        return val
    return fn(*args, **kw)


def _ro_invalidate():
    with _RO_LK:
        _RO_CACHE.clear()


# 在途请求表：rid -> [t0, endpoint, conn]。超 30 秒由看门狗强制断开。
_REQ_INFLIGHT = {}
_REQ_INFLIGHT_LK = threading.Lock()
_LAST_OK = [time.time()]          # 每个请求正常返回时刷新


# V8.1.29：这些端点的首次开销天然超 30s（离线翻译 85MB 模型加载 / TTS 引擎 4s+合成 /
# 离线模型下载 70MB），不能被 30s 看门狗误杀（曾导致「翻译点了没反应、连接被掐断」）。
# V8.1.48：fundnotice 强制刷新要抓 20 个官网源（含详情抽取，约 30-45s），加入慢端点白名单避免被 30s 看门狗掐断。
_SLOW_ENDPOINTS = ("/api/translate", "/api/tts/audio", "/api/offline/download", "/api/job/",
                   "/api/fundnotice/", "/api/labv5", "/api/lab/", "/api/radar/", "/api/hot")


def _req_watchdog_loop():
    """看门狗线程：每 2 秒扫在途请求，>30 秒 dump 栈 + 强制断开该连接。
    V8.1.29：慢端点放宽到 180s，其余仍 30s。"""
    while True:
        time.sleep(2)
        try:
            now = time.time()
            with _REQ_INFLIGHT_LK:
                stuck = [(rid, list(v)) for rid, v in _REQ_INFLIGHT.items()
                         if now - v[0] > (180 if any(v[1].startswith(e) for e in _SLOW_ENDPOINTS) else 30)]
            for rid, v in stuck:
                _wedge_dump("WEDGE %s %s %ds 在途=%d"
                            % (rid, v[1], int(now - v[0]), len(_REQ_INFLIGHT)))
                conn = v[2]
                try:
                    conn.shutdown(_socket.SHUT_RDWR)
                except Exception:
                    pass
                try:
                    conn.close()
                except Exception:
                    pass
                with _REQ_INFLIGHT_LK:
                    _REQ_INFLIGHT.pop(rid, None)
        except Exception:
            pass


def _suicide_watch_loop():
    """全局无响应自重启：在途>=3 且 60 秒无任何请求完成 → dump → flush → os._exit(3)
    由 start.py supervisor 对退出码 3 用最短退避拉起。"""
    while True:
        time.sleep(5)
        try:
            with _REQ_INFLIGHT_LK:
                n = len(_REQ_INFLIGHT)
            if n >= 3 and time.time() - _LAST_OK[0] > 60:
                _wedge_dump("SELF-RESTART: 60s 无请求完成，在途 %d" % n)
                sys.stdout.flush()
                sys.stderr.flush()
                os._exit(3)
        except Exception:
            pass


def _pid_alive(pid):
    """Windows 安全探活（不能用 os.kill(pid,0)，在 Windows 上那会直接杀进程）"""
    try:
        import ctypes
        k = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))
        if k:
            ctypes.windll.kernel32.CloseHandle(k)
            return True
        return False
    except Exception:
        return False


def _cleanup_stale_pid():
    """启动读 pid 文件：进程在但 ping 不通 → taskkill /F /PID 后再起，避免僵尸占端口"""
    pf = os.path.join(data_dir(), "rebang.pid")
    try:
        if not os.path.exists(pf):
            return
        old = int((open(pf, "r", encoding="utf-8").read() or "0").strip() or 0)
        if not old or old == os.getpid() or not _pid_alive(old):
            return
        try:
            # V8.3.7：必须绕过系统代理探测本机，否则开了代理的电脑会误判健康实例为僵尸并 taskkill
            with _LOCAL_OPENER.open(
                    "http://127.0.0.1:%d/api/ping" % _guess_port(), timeout=2):
                return  # ping 得通 = 正常实例，别动它
        except Exception:
            pass
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/PID", str(old)],
                           capture_output=True, timeout=10, **_sub_hidden())
            log("清理僵尸进程 pid=%s 后重新启动" % old)
    except Exception:
        pass


def _guess_port():
    try:
        return int(os.environ.get("REBANG_PORT") or os.environ.get("PORT") or 8920)
    except Exception:
        return 8920


def _health_logger_loop():
    """句柄与内存护栏：每 5 分钟记 RSS 与句柄数到 logs/health.log；
    RSS>600MB 且无在途任务（受 supervisor 托管时）→ 优雅重启。"""
    while True:
        time.sleep(300)
        try:
            rss, hd = 0, 0
            try:
                import psutil
                pr = psutil.Process()
                rss = int(pr.memory_info().rss / 1048576)
                hd = pr.num_handles() if os.name == "nt" else pr.num_fds()
            except Exception:
                pass
            with _REQ_INFLIGHT_LK:
                n = len(_REQ_INFLIGHT)
            with open(os.path.join(_LOGS_DIR, "health.log"), "a", encoding="utf-8") as f:
                f.write("%s pid=%s rss=%dMB handles=%d inflight=%d\n"
                        % (time.strftime("%Y-%m-%d %H:%M:%S"), os.getpid(), rss, hd, n))
            if rss > 600 and n == 0 and os.environ.get("REBANG_SUPERVISED") == "1":
                _wedge_dump("MEM-GUARD: RSS %dMB 且空闲，优雅重启" % rss)
                try:
                    STORE.save()
                    CFG.save()
                except Exception:
                    pass
                sys.stdout.flush()
                os._exit(0)
        except Exception:
            pass


# ---------------- 任务队列（POST /api/job/* → 子进程 worker → GET /api/job/<id>） ----------------

_JOBS = {}
_JOBS_LK = threading.Lock()
_JOB_SEQ = [0]

# V8.1.29：抓取数字进度（已抓取 X/N）。worker 子进程每抓完一本刊写一次进度文件，
# 父进程 supervisor 轮询该文件转发到 j["progress"]，前端 GET /api/job/<id> 实时显示。
_PROGRESS_FILE = [None]
_PROGRESS_LK = threading.Lock()


def _report_fetch_progress(done, total):
    p = _PROGRESS_FILE[0]
    if not p:
        return
    try:
        with open(p, "w", encoding="utf-8") as f:
            f.write("已抓取 %d/%d" % (done, total))
    except Exception:
        pass


def _job_new(kind, params):
    """创建 job 并立即用子进程执行（抓取/解析/摘要/ISSN 等重活不进 web 线程）"""
    with _JOBS_LK:
        _JOB_SEQ[0] += 1
        jid = "%d-%d" % (int(time.time()), _JOB_SEQ[0])
        _JOBS[jid] = {"id": jid, "kind": kind, "params": dict(params or {}),
                      "state": "queued", "progress": "", "msg": "", "ts": time.time()}
        for k in [k for k, v in _JOBS.items() if time.time() - v["ts"] > 3600]:
            _JOBS.pop(k, None)
    threading.Thread(target=_job_spawn, args=(kind, params, jid), daemon=True).start()
    return jid


def _job_spawn(kind, params, jid):
    hb = os.path.join(_LOGS_DIR, "job_%s.hb" % jid)
    pfile = os.path.join(_LOGS_DIR, "job_%s.json" % jid)
    progfile = os.path.join(_LOGS_DIR, "job_%s.prog" % jid)
    payload = json.dumps({"kind": kind, "params": params, "job": jid,
                          "hb": hb, "pfile": pfile, "progfile": progfile}, ensure_ascii=False)
    if getattr(sys, "frozen", False):
        cmd = [sys.executable, "--jobexec", payload]
    else:
        cmd = [sys.executable, os.path.abspath(__file__), "--jobexec", payload]
    env = dict(os.environ)
    env["REBANG_JOB_WORKER"] = "1"
    env["REBANG_NO_BROWSER"] = "1"
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, env=env,
                                **_sub_hidden())
        # V8.1.22：进程起来后立刻置 running —— 之前一直是 queued，前端只在 running 时刷新进度，
        # 导致「正在抓取期刊…」永远停在那句话（用户反馈一直转圈不出结果）
        with _JOBS_LK:
            j = _JOBS.get(jid)
            if j and j.get("state") == "queued":
                j["state"] = "running"
                j["progress"] = "子进程抓取中（逐本隔离，约 30~60 秒）"
    except Exception as e:
        with _JOBS_LK:
            j = _JOBS.get(jid)
            if j:
                j["state"] = "error"
                j["msg"] = "无法启动抓取服务: %s" % str(e)[:120]
        return
    _job_supervise(jid, proc, hb, pfile, time.time(), progfile)


def _job_supervise(jid, proc, hb, pfile, t0, progfile=None):
    """V8.3.7：600 秒无心跳才 terminate（抓取 60+ 本刊时单次写库/匹配可能耗时长），
    心跳每 3 秒写一次；中断仅影响未完成期刊，已写库期刊全部保留。"""
    while True:
        time.sleep(5)
        with _JOBS_LK:
            j = _JOBS.get(jid)
        if j is None:
            return
        # V8.1.29：转发 worker 写入的数字进度（已抓取 X/N）到前端
        if progfile:
            try:
                _pt = open(progfile, "r", encoding="utf-8").read().strip()
                if _pt:
                    with _JOBS_LK:
                        _j = _JOBS.get(jid)
                        if _j and _j.get("state") in ("queued", "running"):
                            _j["progress"] = _pt
            except Exception:
                pass
        rc = proc.poll()
        if rc is not None:
            with _JOBS_LK:
                j = _JOBS.get(jid)
                if j:
                    j["state"] = "done" if rc == 0 else "error"
                    if rc != 0 and not j.get("msg"):
                        j["msg"] = "任务进程退出码 %s，可重试" % rc
                    try:
                        res = json.load(open(pfile, "r", encoding="utf-8"))
                        if isinstance(res, dict):
                            j.update({k: v for k, v in res.items() if k != "ok"})
                    except Exception:
                        pass
                    if rc != 0 and _LABV55:
                        try:
                            _LABV55.set_status("error", "抓取进程异常退出，已入库部分保留")
                        except Exception:
                            pass
            return
        try:
            lasthb = float(open(hb, "r", encoding="utf-8").read() or 0)
        except Exception:
            lasthb = t0
        if time.time() - lasthb > 600:
            try:
                proc.terminate()
                proc.wait(5)
            except Exception:
                pass
            with _JOBS_LK:
                j = _JOBS.get(jid)
                if j and j["state"] in ("queued", "running"):
                    j["state"] = "error"
                    j["msg"] = "抓取进程无心跳已终止（600s）；此前已成功抓取的期刊已实时入库，可点「只重试失败」补抓"
            if _LABV55:
                try:
                    _LABV55.set_status("error", "抓取进程中断，已入库部分保留")
                except Exception:
                    pass
            return


def _hb_writer_loop(hb_path, stop_ev):
    while not stop_ev.is_set():
        try:
            open(hb_path, "w").write(str(time.time()))
        except Exception:
            pass
        stop_ev.wait(3)


def _job_run(kind, params):
    """job 子进程里真正执行的活（子进程退出前把结果写 pfile）"""
    if kind == "fetch":                      # 强制重抓期刊库（V8.0.26：写 radar_items + 单刊隔离报告卡）
        jids = params.get("jids") or None     # 「只重试失败」传来的期刊 id 列表
        r = radar_fetch(str(params.get("cat") or ""), int(params.get("limit") or 25), jids=jids)
        if not r.get("ok"):
            return {"ok": False, "progress": "100%",
                    "msg": (r.get("error") or "抓取失败") + " · code=" + (r.get("code") or "UNKNOWN"),
                    "code": r.get("code") or "UNKNOWN"}
        return {"progress": "100%", "msg": r["msg"],
                "report": {k: r.get(k) for k in ("okN", "errN", "added", "scanned",
                                                  "byCode", "failedJids", "journals")},
                "okN": r.get("okN"), "errN": r.get("errN")}
    if kind == "match":                      # 新闻→线索匹配重算（走一次完整管线）
        r = lab_mine(days=int(params.get("days") or 0), max_rows=20000,
                     harvest=params.get("harvest"))
        r = r or {}
        msg = ("匹配完成：新增 %d 条，合并 %d 条，扫描 %d 条"
               % (r.get("added") or 0, r.get("merged") or 0, r.get("scanned") or 0))
        if r.get("harvestN"):
            msg += "，定向检索 %d 条" % r["harvestN"]
        if r.get("msg"):
            msg += "（%s）" % r["msg"]
        return {"progress": "100%", "msg": msg,
                "added": r.get("added") or 0, "merged": r.get("merged") or 0,
                "scanned": r.get("scanned") or 0}
    if kind == "gap":                        # 预热缺口雷达计算
        p = radar_gap(str(params.get("cid") or ""))
        return {"progress": "100%", "msg": "缺口重算完成，%d 组" % len(p), "pairs": len(p)}
    if kind == "abstract":                   # 补摘要/被引
        dois = params.get("dois") or []
        if not dois:
            dois = [r["doi"] for r in lit_missing(int(params.get("days") or 90))
                    if r.get("doi")]
        r = lit_fill(dois, limit=int(params.get("limit") or 12))
        return {"progress": "100%", "msg": "补全完成：%s" % json.dumps(r, ensure_ascii=False)[:160],
                "fill": r}
    if kind == "issn":                       # 一键补齐 ISSN
        r = journal_issn_autofill()
        return {"progress": "100%", "msg": "补齐完成：%s" % json.dumps(r, ensure_ascii=False)[:200],
                "report": r}
    if kind == "repair":                     # 一键修复（补ISSN→换适配器→试抓→补摘要）
        r = lab_repair()
        return {"progress": "100%",
                "msg": "修复完成：%s" % "；".join("%s%s" % (s["step"], "✓" if s["ok"] else "✗")
                                                  for s in r.get("steps") or []),
                "report": r}
    raise ValueError("未知任务类型 %s" % kind)


def _jobexec_main(payload_json):
    """子进程入口：--jobexec <payload>。写心跳、跑活、写结果文件，退出码 0/1。"""
    d = json.loads(payload_json)
    stop_ev = threading.Event()
    hb = d.get("hb")
    if hb:
        threading.Thread(target=_hb_writer_loop, args=(hb, stop_ev), daemon=True).start()
    _PROGRESS_FILE[0] = d.get("progfile")   # V8.1.29：抓取进度写文件，父进程转发前端
    rc = 0
    try:
        res = _job_run(d.get("kind"), d.get("params") or {})
        res.setdefault("ok", True)
    except Exception as e:
        res = {"ok": False, "msg": str(e)[:200]}
        rc = 1
    try:
        with open(d.get("pfile") or os.devnull, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False)
    except Exception:
        pass
    stop_ev.set()
    sys.exit(rc)


# ---------------------------------------------------------------- HTTP


class Handler(BaseHTTPRequestHandler):
    server_version = "RebangHelper/" + APP_VER
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True   # V8.0.25：TCP_NODELAY，头/体两次小包写不再吃 delayed-ACK（并发 p99 关键）

    def log_message(self, fmt, *args):
        pass

    def parse_request(self):
        """V8.1.29：BaseHTTPRequestHandler 解析完 self.path 后回填在途端点标签，
        否则看门狗只看到 '?'，慢端点（翻译/TTS/下载）的 180s 豁免匹配不上。"""
        ok = BaseHTTPRequestHandler.parse_request(self)
        try:
            rid = getattr(self, "_rebang_rid", None)
            if rid and ok:
                ep = (self.path or "?").split("?")[0][:60]
                with _REQ_INFLIGHT_LK:
                    v = _REQ_INFLIGHT.get(rid)
                    if v is not None:
                        v[1] = ep
        except Exception:
            pass
        return ok

    def handle_one_request(self):
        """V8.0.25 自愈：记录在途请求（30 秒 deadline 由看门狗强制断开），
        请求正常返回时刷新 LAST_OK（60 秒无完成 + 在途>=3 → 进程自杀重启）。"""
        rid = "%s-%s" % (id(self), time.time())
        self._rebang_rid = rid
        t0 = time.time()
        try:
            ep = (self.path or "?").split("?")[0][:60]
        except Exception:
            ep = "?"
        with _REQ_INFLIGHT_LK:
            _REQ_INFLIGHT[rid] = [t0, ep, self.connection]
        ok_req = False
        try:
            BaseHTTPRequestHandler.handle_one_request(self)
            ok_req = True
        finally:
            with _REQ_INFLIGHT_LK:
                _REQ_INFLIGHT.pop(rid, None)
            if ok_req:
                _LAST_OK[0] = time.time()

    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        hdr = dict(extra or {})
        # V7.9.2：文本响应走 gzip。config 137KB→19KB、hot 290KB→78KB，
        # 手机流量和首屏等待都能省一大半（图片/音频等二进制不动）
        try:
            ae = (self.headers.get("Accept-Encoding") or "").lower()
        except Exception:
            ae = ""
        if (code == 200 and len(body) >= 700 and "gzip" in ae
                and (ctype.startswith("application/json") or ctype.startswith("text/")
                     or ctype.startswith("application/javascript"))
                and "Content-Encoding" not in hdr):
            try:
                body = gzip.compress(body, 6)
                hdr["Content-Encoding"] = "gzip"
                hdr["Vary"] = "Accept-Encoding"
            except Exception:
                pass
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        # V8.1.16：默认 no-store（API 动态数据不缓存）；
        # extra 里显式给了 Cache-Control 就用调用方的（首页 HTML 走 no-cache+ETag/304）
        self.send_header("Cache-Control", hdr.pop("Cache-Control", "no-store"))
        for k, v in hdr.items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _json(self, obj, code=200, extra=None):
        self._send(code, json.dumps(obj, ensure_ascii=False),
                   "application/json; charset=utf-8", extra)

    def _fb_list(self, qs):
        """建议/反馈列表：mode = public(已审核) | mine(我的) | admin(审核台，仅管理员)。GET/POST 共用。"""
        mode = (qs.get("mode") or ["public"])[0]
        is_admin = bool(ACCOUNT.user and
                        ACCOUNT.user.get("email") == FEEDBACK_ADMIN_EMAIL)
        if mode == "admin" and not is_admin:
            self._json({"ok": False, "error": "仅管理员可查看审核台"})
            return
        if mode == "mine":
            if not ACCOUNT.user:
                self._json({"ok": True, "items": [], "isAdmin": False})
                return
            q = ("/v1/rdb/rest/feedback?user_id=eq.%s&order=created_at.desc&limit=100"
                 % urllib.parse.quote(str(ACCOUNT.user["sub"])))
        else:
            # admin：全部（含待审核）；public：仅已通过（含作者回复）
            q = "/v1/rdb/rest/feedback?order=created_at.desc&limit=100"
            if mode != "admin":
                q = ("/v1/rdb/rest/feedback?status=eq.approved&deleted=eq.false"
                     "&order=created_at.desc&limit=100")
        ok, r = _cb_request("GET", q,
                            token=ACCOUNT.access_token if ACCOUNT.user else None)
        if not ok:
            self._json({"ok": False, "error": r.get("error") or "加载失败"})
            return
        items = r if isinstance(r, list) else (r.get("data") or [])
        self._json({"ok": True, "items": items, "isAdmin": is_admin})

    def do_GET(self):
        p = urllib.parse.urlparse(self.path)
        path, qs = p.path, urllib.parse.parse_qs(p.query)
        # V3.1：AI科研双通道 API（独立模块，先于其他路由；只处理 /api/labv31/*）
        if path.startswith("/api/labv31/") and _LABV31:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LABV31.dispatch(path, q, {}))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V4.1：好题工坊（选题质量/衍生收缩/自定义开题），只处理 /api/labv41/*
        if path.startswith("/api/labv41/") and _LABV41:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LABV41.dispatch(path, q, {}))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V5.0：好题工坊落地/侧栏计数/真数据管线/素材包
        if path.startswith("/api/labv50/") and _LABV50:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LABV50.dispatch(path, q, {}))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V5.2：第二轮迭代 API（GET）
        if path.startswith("/api/labv52/") and _LABV52:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LABV52.dispatch(path, q, {}))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V5.3：素材包 / 来源状态 / 比较矩阵 / 分类计数（GET）
        if path.startswith("/api/labv53/") and _LABV53:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LABV53.dispatch(path, q, {}))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V8.3.2：五分类详情 / 候选选题详情 / 新方向缺口（GET）
        if path.startswith("/api/labv54/") and _LABV54:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LABV54.dispatch(path, q, {}))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V8.3.6：周期速览（本期新到文献初筛值班表，GET）
        if path.startswith("/api/labv55/") and _LABV55:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LABV55.dispatch(path, q, {}))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V8.3.3：NCPSSD 国内文献检索（GET）
        if path == "/api/ncpssd/search":
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                if _NCPSSD:
                    self._json(_NCPSSD.search(q.get("q", ""), q.get("dim", "title"),
                                              q.get("page", 1), q.get("size", 20),
                                              str(q.get("doi_only", "")).lower() in ("1", "true", "yes")))
                else:
                    self._json({"ok": False, "error": "ncpssd 模块未加载"})
            except Exception as _e:
                self._json({"ok": False, "error": str(_e)[:200]})
            return
        # V8.1.37：国家自然科学基金委检索（GET）
        if path.startswith("/api/nsfc/") and _NSFC:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_NSFC.dispatch(path, q, {}))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V8.1.47：科研基金（GET）
        if path.startswith("/api/fund/") and _FUND:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_FUND.dispatch(path, q, {}))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V8.1.48：科研基金·项目通知审核器（GET）
        if path.startswith("/api/fundnotice/") and _FUNDNOTICE:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_FUNDNOTICE.dispatch(path, q, {}))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V8.1.38：Crossref / OpenAlex 学术实体（GET）
        if path.startswith("/api/litmeta/") and _LITMETA:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LITMETA.dispatch(path, q, {}))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        try:
            if path in ("/", "/index.html"):
                # V8.1.16：no-cache + ETag/304——页面没变时只回 304 空体，
                # 浏览器继续用本地副本，600KB+ 的整页不再每次重下
                inm = (self.headers.get("If-None-Match") or "").strip()
                if PAGE_ETAG and inm and PAGE_ETAG in inm:
                    self.send_response(304)
                    self.send_header("ETag", PAGE_ETAG)
                    self.send_header("Cache-Control", "no-cache")
                    self.end_headers()
                else:
                    self._send(200, PAGE, "text/html; charset=utf-8",
                               extra={"ETag": PAGE_ETAG, "Cache-Control": "no-cache"}
                               if PAGE_ETAG else None)
            elif path in ("/dl", "/download"):
                # 手机下载页：静态托管上的安装包页面（网页版入口处也给这个短链）
                self.send_response(302)
                self.send_header("Location", DL_PAGE_URL)
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif path == "/api/stats":
                # 全网汇总仅持作者查看凭证的请求可见；个人数据所有用户可见。
                allowed = self.headers.get("X-Rebang-Stats") == "rb-7d-stats-8126-owner"
                self._json(usage_stats(qs.get("did", [""])[0], allow_global=allowed))
            elif path == "/api/levels":
                self._json({"ok": True, "levels": [{"min": t, "name": nm} for t, nm in LEVELS]})
            elif path == "/api/feedback/list":
                self._fb_list(qs)
            elif path == "/api/auth/me":
                # M8.0：当前登录态（前端启动时调用；含云端是否有配置 / 本机是否全新安装）
                logged = ACCOUNT.resume()
                has_cloud = None
                if logged:
                    okc, ccfg = ACCOUNT.cloud_pull()
                    has_cloud = bool(okc and ccfg)
                self._json({"ok": True, "logged": logged, "user": ACCOUNT.user,
                            "admin": is_admin(),
                            "hasCloudCfg": has_cloud, "fresh": bool(CFG.is_new)})
            elif path == "/api/ad":
                # V7.9.4：推广位内容（公开只读，所有端拉同一份；写入需作者登录）
                self._json({"ok": True, "ad": ad_block(), "ts": time.time()},
                           extra={"Access-Control-Allow-Origin": "*"})
            elif path == "/api/cert/list":
                # V7.8.1：证书修复面板数据（哪些站点证书链有问题、下载/安装状态）
                self._json({"ok": True, "items": cert_issues_payload()})
            elif path == "/api/offline/status":
                self._json({"ok": True, "status": offline_status()})
            elif path == "/api/trans/keys":
                # V7.8.5：读取本机保存的百度/有道密钥（启动时前端自动回填 localStorage）
                self._json({"ok": True, "keys": trans_keys_get()})
            elif path == "/api/exam":
                # V8.1.12：职业考试导航数据（内置烘焙，公开只读，三端共用）
                if EXAM_NAV_DATA:
                    self._json({"ok": True, "data": EXAM_NAV_DATA})
                else:
                    self._json({"ok": False, "error": "exam nav data unavailable"})
            elif path == "/api/config":
                # V8.1.28：公网服务（网页/APK）只给一份只读公共基线，绝不让某个用户
                # 改源/隐藏分类写进全局配置影响所有人；个人习惯由前端 localStorage 保存。
                if os.environ.get("REBANG_SERVER"):
                    self._json({"app": APP_VER, "author": AUTHOR, "name": APP_NAME,
                                "settings": public_config_payload(), "sources": PUBLIC_SOURCES,
                                "retiredSources": sorted(_REMOVED_SRC),
                                "favorites": deep_copy(CFG.favorites), "history": deep_copy(CFG.history),
                                "publicBaseline": True, "dataDir": data_dir()})
                else:
                    self._json({"app": APP_VER, "author": AUTHOR, "name": APP_NAME,
                                "settings": CFG.settings, "sources": CFG.sources,
                                "retiredSources": sorted(_REMOVED_SRC),
                                "favorites": CFG.favorites, "history": CFG.history,
                                "dataDir": data_dir()})
            elif path == "/api/titles/info":
                # V8.0.5：题目缓存目录信息（前端设置页显示 + 一键复制）
                # V8.0.6：任何异常都不许让前端只看到「服务未响应」——目录必须回给前端
                try:
                    d = titles_dir()
                    try:
                        os.makedirs(d, exist_ok=True)
                    except Exception:
                        pass
                    try:
                        files = sorted([x for x in os.listdir(d)
                                        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x)])[-7:] \
                                if os.path.isdir(d) else []
                    except Exception:
                        files = []
                    self._json({"ok": True, "dir": d, "keep": int(CFG.settings.get("titlesKeep") if CFG.settings.get("titlesKeep") is not None else 30),
                                "days": files, "desktop": True, "dataDir": data_dir(),
                                "exists": os.path.isdir(d)})
                except Exception as e:
                    log("titles/info 失败: %r" % (e,))
                    self._json({"ok": False, "error": str(e)[:120],
                                "dir": os.path.join(data_dir(), "titles"),
                                "keep": 30, "desktop": True, "dataDir": data_dir()})
            elif path == "/api/titles/preview":
                # V8.0.8：预览当天缓存（设置页「预览」按钮），返回最近 60 条
                try:
                    root = titles_dir()
                    day = time.strftime("%Y-%m-%d")
                    p_all = os.path.join(root, day, "_all.jsonl")
                    items = []
                    if os.path.isfile(p_all):
                        try:
                            with open(p_all, "r", encoding="utf-8", errors="replace") as f:
                                lines = f.readlines()[-600:]
                            for ln in lines[-60:]:
                                ln = ln.strip()
                                if not ln:
                                    continue
                                try:
                                    o = json.loads(ln)
                                except Exception:
                                    continue
                                items.append({"ts": o.get("ts", ""), "src": o.get("src", ""),
                                              "cat": o.get("cat", ""), "title": o.get("title", "")})
                        except Exception as e:
                            log("titles/preview 读取失败: %r" % (e,))
                    try:
                        days = sorted([x for x in os.listdir(root)
                                       if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x)]) if os.path.isdir(root) else []
                    except Exception:
                        days = []
                    self._json({"ok": True, "dir": root, "day": day, "days": days,
                                "count": len(items), "items": items})
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:120], "items": []})
            elif path == "/api/radar-titles/info":
                # V8.1.6：期刊题目缓存目录信息（含统计：累计题数 / 入池数 / 未入池数）
                try:
                    d = radar_titles_dir()
                    try:
                        os.makedirs(d, exist_ok=True)
                    except Exception:
                        pass
                    files = sorted([x for x in os.listdir(d)
                                    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x)])[-7:] \
                            if os.path.isdir(d) else []
                    total = pooled = 0
                    for day in files:
                        f = os.path.join(d, day, "_all.jsonl")
                        if not os.path.isfile(f):
                            continue
                        try:
                            with open(f, "r", encoding="utf-8", errors="replace") as fh:
                                for ln in fh:
                                    if not ln.strip():
                                        continue
                                    total += 1
                                    try:
                                        if json.loads(ln).get("pooled"):
                                            pooled += 1
                                    except Exception:
                                        pass
                        except Exception:
                            pass
                    self._json({"ok": True, "dir": d,
                                "keep": int(CFG.settings.get("radarTitlesKeep") if CFG.settings.get("radarTitlesKeep") is not None else 30),
                                "days": files, "desktop": True, "dataDir": data_dir(),
                                "exists": os.path.isdir(d), "total": total,
                                "pooled": pooled, "unpooled": total - pooled})
                except Exception as e:
                    log("radar-titles/info 失败: %r" % (e,))
                    self._json({"ok": False, "error": str(e)[:120],
                                "dir": os.path.join(research_dir(), "期刊题目缓存"),
                                "keep": 30, "desktop": True, "dataDir": data_dir()})
            elif path == "/api/radar-titles/preview":
                # V8.1.6：期刊题目缓存预览（最近 40 条）
                try:
                    items = radar_titles_preview(40)
                    self._json({"ok": True, "dir": radar_titles_dir(),
                                "count": len(items), "items": items})
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:120], "items": []})
            elif path == "/api/llm/presets":
                # V8.1：LLM 预设清单 + 当前配置（Key 只回掩码，不回原文）
                self._json({"ok": True, "presets": LLM_PRESETS,
                            "provider": CFG.settings.get("llmProvider") or "zhipu",
                            "base": CFG.settings.get("llmBase") or "",
                            "model": CFG.settings.get("llmModel") or "",
                            "hasKey": bool(llm_key_get()),
                            "keyMasked": llm_key_masked()})
            elif path == "/api/llm/usage":
                # V8.0.23：D 质量与成本 —— 本月用量 / 任务表 / 四道闸 / 发送范围 / 每日上限
                self._json({"ok": True, "usage": _llm_usage_snapshot(),
                            "tasks": _llm_tasks_norm(CFG.settings.get("llmTasks")),
                            "taskDefs": [{"id": t["id"], "name": t["name"], "desc": t["desc"],
                                          "temp": t["temp"], "maxN": t["maxN"]}
                                         for t in LLM_TASKS_DEF],
                            "gates": _llm_gates_norm(CFG.settings.get("llmGates")),
                            "gatesOff": _llm_gates_off(_llm_gates_norm(CFG.settings.get("llmGates"))),
                            "send": _llm_send_norm(CFG.settings.get("llmSend")),
                            "dailyCap": int(CFG.settings.get("llmDailyCap") or 300),
                            "briefPick": str(CFG.settings.get("briefPick") or "all")})
            elif path == "/api/llm/prompts":
                # V8.0.23：C 提示词 —— 当前版本 + 历史（默认模板一并回，便于恢复）
                self._json({"ok": True, "prompts": _llm_prompts_norm(CFG.settings.get("llmPrompts"))})
            elif path == "/api/research/dir":
                # V8.1：研究工作台目录信息（设置页显示 + 一键打开）
                _research_ensure_readme()
                self._json({"ok": True, "dir": research_dir(),
                            "exists": os.path.isdir(research_dir()),
                            "desktop": sys.platform == "win32",
                            "dataDir": data_dir()})
            elif path == "/api/lab/today":
                # V8.0.23：「今日」四宫格落地页
                self._json(lab_today())
            elif path == "/api/lab/overview":
                # V8.1.0 科研线索库：总览（词库、专题、统计、待读简报）；V8.0.25 微缓存
                try:
                    def _lab_ov():
                        st = lab_stats()
                        return {"ok": True, "stats": st, "topics": lab_topic_list(),
                                "pools": lab_pool_list(),
                                "excl": lab_excl_list(),
                                "settings": {"enabled": bool(CFG.settings.get("labEnabled", True)),
                                             "briefTime": CFG.settings.get("labBriefTime") or "20:00",
                                             "push": bool(CFG.settings.get("labPush", False)),
                                             "harvest": bool(CFG.settings.get("labHarvest", True)),
                                             "journals": bool(CFG.settings.get("labJournals", True)),
                                             "journalEvery": 7 if CFG.settings.get("labJournalEvery") is None else int(CFG.settings.get("labJournalEvery") or 0),
                                             "journalLast": _lab_meta_get("last_journal_day", ""),
                                             "journalStat": _lab_meta_get("last_journal_stat", ""),
                                             "litMailto": CFG.settings.get("litMailto") or "",
                                             "harvestN": int(CFG.settings.get("labHarvestN") or 3),
                                             "labWizardDone": bool(CFG.settings.get("labWizardDone")),
                                             "dailyTarget": int(CFG.settings.get("labDailyTarget") or 5)},
                                "notifyPending": _lab_meta_get("notify_pending", ""),
                                "today": time.strftime("%Y-%m-%d"),
                                "llmKey": bool(llm_key_get())}
                    self._json(ro_cached("/api/lab/overview", 3.0, _lab_ov))
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160]})
            elif path == "/api/lab/snapshot":
                # V8.0.21 可信层：读原文快照（缺失时尝试现抓一次）
                try:
                    self._json(lab_snapshot_get(qs.get("id", [""])[0]))
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160]})
            elif path == "/api/lab/cite":
                # V8.0.21 可引层：引文卡（GB/T 7714 + APA）+ 规则拼装综述句
                try:
                    self._json(lab_cite(qs.get("kind", ["lead"])[0], qs.get("id", [""])[0]))
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160]})
            elif path == "/api/lab/leads":
                try:
                    g = lambda k, d="": qs.get(k, [d])[0]
                    # 注意：parse_qs 默认丢弃空值，`pool=`（待归档）必须看原始 query 才认得出来
                    pool = g("pool", "__all__")
                    if "pool=" in (p.query or ""):
                        # 注意：parse_qs 默认丢弃空值，`pool=`（待归档）必须看原始 query 才认得出来
                        pool = qs.get("pool", [""])[0]
                    else:
                        pool = "__all__"
                    _qkey = "/api/lab/leads?" + (p.query or "")   # V8.0.25 微缓存（按 query 区分）
                    def _lab_q():
                        return {"ok": True, **lab_query(
                            topic=g("topic"), pool=None if pool == "__all__" else pool,
                            star=g("star") in ("1", "true"),
                            fav=g("fav") in ("1", "true"),
                            unread=g("unread") in ("1", "true"),
                            q=g("q"), day=g("day"), days=int(g("days", "0") or 0),
                            kind=g("kind"), ind=g("ind"),
                            limit=int(g("limit", "80") or 80),
                            offset=int(g("offset", "0") or 0),
                            order=g("order", "smart"))}
                    self._json(ro_cached(_qkey, 3.0, _lab_q))
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160], "items": [], "total": 0})
            elif path == "/api/lab/brief":
                try:
                    kind = qs.get("kind", ["daily"])[0]
                    day = qs.get("day", [""])[0]
                    llm = qs.get("llm", ["0"])[0] in ("1", "true")
                    if kind == "weekly":
                        r = lab_brief_weekly(use_llm=llm)
                    else:
                        r = lab_brief_daily(day=day, use_llm=llm)
                    r["notify"] = r.get("notify") or ""
                    self._json(r)
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160]})
            elif path == "/api/lab/lead":
                lid = qs.get("id", [""])[0]
                names = {t["id"]: t["name"] for t in lab_topic_list(False)}
                c = _lab_conn()
                try:
                    row = c.execute("SELECT * FROM leads WHERE id=?", (lid,)).fetchone()
                finally:
                    c.close()
                self._json({"ok": bool(row),
                            "item": _lab_row_out(row, names) if row else None})
            elif path == "/api/radar/fp/pull":
                # V8.2.9：跨端已见指纹下发——客户端抓取前拉取，合并进本地 radar_seen。
                # 只下发必要列（doi/title/pooled/cats/score/pub），上限 5 万条防超大响应。
                try:
                    _radar_init()
                    c = _lab_conn()
                    rows = c.execute("SELECT doi,title,pooled,cats,score,pub FROM radar_seen "
                                     "ORDER BY last_seen DESC LIMIT 50000").fetchall()
                    c.close()
                    fps = [[r[0], r[1], r[2], r[3], r[4], r[5]] for r in rows]
                    self._json({"ok": True, "fps": fps, "n": len(fps)})
                except Exception as _e:
                    self._json({"ok": False, "error": str(_e)[:120]})
                return
            elif path == "/api/radar/overview":
                # V8.0.18 选题雷达：规则 + 期刊库 + 统计（前端所有编辑页的数据源）；V8.0.25 微缓存
                try:
                    self._json(ro_cached("/api/radar/overview?" + (p.query or ""), 3.0, radar_overview))
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160]})
            elif path == "/api/radar/items":
                try:
                    g = lambda k, d="": qs.get(k, [d])[0]
                    _ik = "/api/radar/items?" + (p.query or "")   # V8.0.25 微缓存
                    def _radar_items():
                        return {"ok": True, "items": radar_items(
                            cid=g("cat"), days=int(g("days", "0") or 0), theme=g("theme"),
                            limit=int(g("limit", "120") or 120), q=g("q"))}
                    self._json(ro_cached(_ik, 3.0, _radar_items))
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160], "items": []})
            elif path == "/api/radar/gap":
                try:
                    g = lambda k, d="": qs.get(k, [d])[0]
                    if g("fmt") == "csv":
                        csv = radar_gap(g("cat"),
                                        int(g("days", "0") or 0) or None, fmt="csv")
                        self._send(200, csv.encode("utf-8"),
                                   "text/csv; charset=utf-8")
                    elif g("debug") == "1":
                        d = radar_gap(g("cat"),
                                      int(g("days", "0") or 0) or None, debug=True)
                        d["ok"] = True
                        self._json(d)
                    else:
                        self._json({"ok": True, "pairs": radar_gap(g("cat"),
                                    int(g("days", "0") or 0) or None)})
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160], "pairs": []})
            elif path == "/api/radar/contrast":
                try:
                    g = lambda k, d="": qs.get(k, [d])[0]
                    self._json(radar_contrast(g("cat"), int(g("days", "60") or 60)))
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160], "rows": []})
            elif path == "/api/radar/digest":
                # V8.0.24：周度文献速览 / 月度前沿 / 季度选题地图 / 投稿地图
                try:
                    g = lambda k, d="": qs.get(k, [d])[0]
                    d = g("days")
                    self._json(radar_digest(g("kind", "weekly") or "weekly", g("cat"),
                                            int(d) if d else None))
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160]})
            elif path == "/api/lit/work":
                # V8.0.25：GET 只读 works 缓存；缓存缺失返回 not_ready 并投递 job，
                # 绝不在请求线程里等 Crossref/OpenAlex
                try:
                    g = lambda k, d="": qs.get(k, [d])[0]
                    doi = str(g("doi") or "").strip().lower()
                    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
                    _works_init()
                    c = _lab_conn()
                    try:
                        r = c.execute("SELECT * FROM works WHERE doi=?", (doi,)).fetchone()
                    finally:
                        c.close()
                    if r and not g("refresh") == "1":
                        self._json(_work_row_out(r))
                        return
                    jid = _job_new("abstract", {"dois": [doi], "limit": 1})
                    self._json({"ok": True, "state": "QUEUED", "doi": doi,
                                "job": jid, "error": "not_ready"})
                except Exception as e:
                    self._json({"ok": False, "state": "FETCH_FAIL", "error": str(e)[:160]})
            elif path == "/api/lit/abstract":
                try:
                    g = lambda k, d="": qs.get(k, [d])[0]
                    doi = str(g("doi") or "").strip().lower()
                    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", doi)
                    cached = _rd_abs_cached(doi)
                    if (cached or "").strip():
                        self._json({"ok": True, "state": "HAS", "text": cached,
                                    "src": ""})
                        return
                    jid = _job_new("abstract", {"dois": [doi], "limit": 1})
                    self._json({"ok": True, "state": "QUEUED", "job": jid,
                                "error": "not_ready", "text": "", "src": ""})
                except Exception as e:
                    self._json({"ok": False, "state": "FETCH_FAIL",
                                "text": str(e)[:120], "src": ""})
            elif path == "/api/lit/missing":
                try:
                    g = lambda k, d="": qs.get(k, [d])[0]
                    self._json({"ok": True, "items": lit_missing(int(g("days", "90") or 90))})
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160], "items": []})
            elif path == "/api/journal/audit":
                try:
                    self._json(journal_audit())
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160]})
            elif path == "/api/radar/weekly":
                try:
                    g = lambda k, d="": qs.get(k, [d])[0]
                    self._json(radar_weekly(g("cat"), int(g("days", "7") or 7)))
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160]})
            elif path == "/api/radar/pack":
                # V8.0.19 素材包：概览 / 时间轴 / 新闻 / 文献 / 对照 / 引用 / 口径
                try:
                    g = lambda k, d="": qs.get(k, [d])[0]
                    parts = [x for x in g("parts").split(",") if x] or None
                    self._json(radar_pack(cid=g("cat"), theme=g("theme"),
                                          days=int(g("days", "90") or 90), parts=parts,
                                          pair=g("pair")))
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:200]})
            elif path == "/api/radar/export":
                try:
                    ids = [x for x in qs.get("ids", [""])[0].split(",") if x]
                    fmt = qs.get("fmt", ["ris"])[0]
                    self._json({"ok": True, "text": radar_export(ids, fmt)})
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160]})
            elif path == "/api/lab/reports":
                kind = qs.get("kind", ["daily"])[0]
                d = _rsub("日报" if kind != "weekly" else "周报")
                pre = "lab-"
                items = []
                try:
                    for fn in sorted(os.listdir(d), reverse=True):
                        if fn.startswith(pre) and fn.endswith(".html"):
                            items.append({"file": fn, "path": os.path.join(d, fn),
                                          "ts": os.path.getmtime(os.path.join(d, fn))})
                except Exception:
                    pass
                self._json({"ok": True, "items": items[:30]})
            elif path == "/api/reports/list":
                kind = qs.get("kind", ["morning"])[0]
                kind = {"morning": "日报", "weekly": "周报"}.get(kind, kind)
                self._json({"ok": True, "dir": _rsub(kind),
                            "items": _reports_list(kind)})
            elif path == "/api/reports/view":
                # 浏览器直接查看报告 HTML（桌面/网页版通用；仅限研究工作台内文件）
                p = qs.get("path", [""])[0]
                if not _safe_report_path(p):
                    self._json({"ok": False, "error": "路径不在研究工作台内"}, code=403)
                else:
                    try:
                        with open(p, "rb") as f:
                            self._send(200, f.read(), "text/html; charset=utf-8")
                    except Exception as e:
                        self._json({"ok": False, "error": str(e)[:120]})
            elif path == "/api/reports/open":
                p = qs.get("path", [""])[0]
                if p == "__root__":
                    # 打开研究工作台根目录（设置页「打开目录」按钮）
                    _research_ensure_readme()
                    rd = research_dir()
                    if sys.platform == "win32" and os.path.isdir(rd):
                        try:
                            os.startfile(rd)  # noqa
                            self._json({"ok": True})
                        except Exception as e:
                            self._json({"ok": False, "error": str(e)[:120]})
                    else:
                        self._json({"ok": False, "error": "仅桌面版支持直接打开目录"})
                    return
                if not _safe_report_path(p):
                    self._json({"ok": False, "error": "路径不在研究工作台内"})
                elif sys.platform == "win32":
                    try:
                        os.startfile(p)  # noqa: 桌面版直接用系统默认程序打开
                        self._json({"ok": True})
                    except Exception as e:
                        self._json({"ok": False, "error": str(e)[:120]})
                else:
                    self._json({"ok": False, "error": "手机/网页版请用「查看」"})
            elif path == "/api/ghstore/weekly":
                # V8.3.9：GitHub商店每周提取状态 / 手动立即提取（不影响常规刷新节奏）
                if not _GHSTORE:
                    self._json({"ok": False, "error": "ghstore 模块未加载"}, code=503)
                    return
                n = sum(1 for s in CFG.sources if s["enabled"] and _GHSTORE.is_ghstore(s))
                self._json({"ok": True, "days": _GHSTORE.WEEKLY_DAYS,
                            "sources": n, "last": _ghstore_weekly_state()})
            elif path == "/api/ghstore/meta":
                self._json({"ok": True, "cat": _GHSTORE.CAT if _GHSTORE else "github商店",
                            "axisA": _GHSTORE.AXIS_A if _GHSTORE else "细分",
                            "axisB": _GHSTORE.AXIS_B if _GHSTORE else "系统/用途",
                            "groups": _GHSTORE.GROUPS if _GHSTORE else [],
                            "platforms": _GHSTORE.PLATFORMS if _GHSTORE else [],
                            "uses": _GHSTORE.USES if _GHSTORE else [],
                            "boards": _GHSTORE.BOARDS if _GHSTORE else []})
            elif path == "/api/hfstore/weekly":
                # V8.4.0：Hugging Face 模型每周提取状态
                if not _HFSTORE:
                    self._json({"ok": False, "error": "hfstore 模块未加载"}, code=503)
                    return
                n = sum(1 for s in CFG.sources if s["enabled"] and _HFSTORE.is_hfstore(s))
                self._json({"ok": True, "days": _HFSTORE.WEEKLY_DAYS,
                            "sources": n, "last": _store_weekly_state("huggingface")})
            elif path == "/api/hfstore/meta":
                self._json({"ok": True, "cat": _HFSTORE.CAT if _HFSTORE else "huggingface",
                            "limit": _HFSTORE.LIMIT if _HFSTORE else 30,
                            "categories": _HFSTORE.CATEGORIES if _HFSTORE else [],
                            "sorts": _HFSTORE.SORTS if _HFSTORE else []})
            elif path == "/api/hot":
                ids = [x for x in (qs.get("ids", [""])[0] or "").split(",") if x]
                force = qs.get("force", ["0"])[0] == "1"
                srcs = [s for s in CFG.sources if s["id"] in ids and s["enabled"]]
                # 缓存秒开：有缓存的源立即返回旧内容（哪怕已过期），
                # 过期源转后台线程刷新；只有"完全没数据"的源才现场等待抓取。
                ready, stale, out = [], [], {}
                # V7.9.2：等源的时间可调，并且最近抓失败的源不再现场等（反正还是失败），
                # 只丢后台重试——否则一个坏源能把整批首屏拖到 7 秒。
                try:
                    wait_s = max(0.0, min(6.0, float(qs.get("wait", ["2.5"])[0])))
                except Exception:
                    wait_s = 2.5
                def _with_new(s, raw_items):
                    # V8.3.5：期刊源新提取题目标记（首次抓取 30 天内、点开前显示「新.」）
                    if NEW_MARKS and (_JMETA and _JMETA.is_journal_src(s)):
                        return NEW_MARKS.annotate(s["id"], raw_items, True)
                    return raw_items

                for s in srcs:
                    cur = STORE.get(s["id"]) or {}
                    items = cur.get("items") or []
                    if (not force and not items and cur.get("error")
                            and time.time() - cur.get("ts", 0) < 90):
                        out[s["id"]] = {"items": [], "error": cur.get("error", ""),
                                        "ts": cur.get("ts", 0)}
                        stale.append(s)
                        continue
                    if force or not items:
                        ready.append(s)
                    else:
                        _is_wk = bool((_GHSTORE and _GHSTORE.is_ghstore(s))
                                      or (_HFSTORE and _HFSTORE.is_hfstore(s)))
                        _cap = 300 if _is_wk else 120
                        out[s["id"]] = {"items": _with_new(s, items[:_cap]),
                                        "error": cur.get("error", ""), "ts": cur.get("ts", 0)}
                        # V8.3.9/V8.4.0：独立商店分类只走每周提取/手动立即提取，不因 150s 缓存过期后台重抓
                        if time.time() - cur.get("ts", 0) > REFRESH_GAP and not _is_wk:
                            stale.append(s)
                if ready:
                    # 限时抓取：最多等 7 秒，没抓完的转后台继续，接口不陪慢源干等
                    pending = refresh_many(ready, force=force, deadline=wait_s)
                    for s in ready:
                        cur = STORE.get(s["id"]) or {}
                        _is_wk = bool((_GHSTORE and _GHSTORE.is_ghstore(s))
                                      or (_HFSTORE and _HFSTORE.is_hfstore(s)))
                        _cap = 300 if _is_wk else 120
                        out[s["id"]] = {"items": _with_new(s, (cur.get("items") or [])[:_cap]),
                                        "error": cur.get("error", ""), "ts": cur.get("ts", 0)}
                    if pending:
                        refresh_bg(pending, force=force)
                        stale.extend(pending)
                if stale and not force:
                    refresh_bg(stale)
                self._json({"ok": True, "sources": out, "now": time.time(),
                            "stale": [s["id"] for s in stale if not force]})
            elif path == "/api/test":
                url = qs.get("url", [""])[0]
                pid = qs.get("parser", ["auto"])[0]
                sel = {}
                try:
                    sel = json.loads(qs.get("sel", [""])[0] or "{}") or {}
                except Exception:
                    sel = {}
                # V8.0.6：异常必须回 JSON 明细（以前裸抛 → 前端只看到笼统的「解析失败」）
                try:
                    items = run_parser({"url": url, "parser": pid, "sel": sel}, url)
                    self._json({"ok": True, "count": len(items), "sample": items[:5]})
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160]})
            elif path == "/api/browsercheck":
                # V8.0.6：探测本机可用的浏览器（设置页「检测」按钮用）
                found = {os.path.basename(p).lower(): p for p in _edge_chrome_paths()}
                self._json({"ok": True, "browsers": found,
                            "edge": found.get("msedge.exe", ""),
                            "chrome": found.get("chrome.exe", ""),
                            "custom": _browser_exe("custom")})
            elif path == "/api/candidates":
                # V8.1 校准向导：枚举页面上可能的新闻列表（候选组+选择器提案+预览）
                url = qs.get("url", [""])[0].strip()
                if not url.lower().startswith(("http://", "https://")) and "{q}" not in url:
                    self._json({"ok": False, "error": "地址无效"})
                else:
                    try:
                        self._json({"ok": True, "candidates": html_candidates(url)})
                    except Exception as e:
                        self._json({"ok": False, "error": str(e)[:120]})
            elif path == "/api/searchsrc":
                # V8.1 源内检索：按源的搜索地址+校准的 search_sel 解析检索结果
                sid = qs.get("id", [""])[0]
                q = (qs.get("q", [""])[0] or "").strip()[:40]
                s = next((x for x in CFG.sources if x["id"] == sid), None)
                if not s or not (s.get("search") or "").strip():
                    self._json({"ok": False, "error": "该源没有搜索地址"})
                elif not q:
                    self._json({"ok": False, "error": "关键词为空"})
                else:
                    try:
                        u = s["search"].replace("{q}", urllib.parse.quote(q))
                        sel = s.get("search_sel") or {}
                        if not sel:
                            # 未校准搜索页：退回通用识别（评分机制会拒绝导航栏）
                            sel = {}
                        items = run_parser({"url": u, "parser": "auto", "sel": sel}, u)
                        self._json({"ok": True, "count": len(items),
                                    "items": [{"title": clean_text(i.get("title", "")),
                                               "url": i.get("url", "")} for i in items[:30]]})
                    except Exception as e:
                        self._json({"ok": False, "error": str(e)[:120]})
            elif path == "/api/default_sources":
                self._json({"ok": True, "sources": deep_copy(DEFAULT_SOURCES)})
            elif path == "/api/tts/audio":
                # 手机/网页端朗读：服务端合成音频 → WebView <audio> 播放。
                # V8.0.10：优先小雅离线女声（零流量、无密钥），失败时微软在线兜底
                text = qs.get("text", [""])[0][:600]
                try:
                    rate = float(qs.get("rate", ["1.0"])[0])
                except Exception:
                    rate = 1.0
                engine = (qs.get("engine", [""])[0]
                          or str(CFG.settings.get("ttsEngine") or "auto"))
                data, mime = tts_synth_audio(text, rate, engine) if text else (None, "")
                if data:
                    self.send_response(200)
                    self.send_header("Content-Type", mime)
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self._json({"ok": False, "error": "语音合成不可用"}, code=503)
            elif path == "/api/fav":
                self._json({"ok": True, "favorites": CFG.favorites})
            elif path == "/api/history":
                self._json({"ok": True, "history": CFG.history})
            elif path == "/api/translate":
                texts = json.loads(qs.get("texts", ["[]"])[0])
                engine = qs.get("engine", ["google"])[0]
                self._json({"ok": True, "map": translate_many(texts, engine)})
            elif path == "/sdk.global.js":
                # V6.7：云服务 SDK（建议反馈上云用）；exe 由 --add-data 打包进 _MEIPASS
                cands = []
                if getattr(sys, "_MEIPASS", ""):
                    cands.append(os.path.join(sys._MEIPASS, "sdk.global.js"))
                cands.append(os.path.join(exe_dir(), "sdk.global.js"))
                got = None
                for p in cands:
                    if os.path.exists(p):
                        got = p
                        break
                if got:
                    with open(got, "rb") as f:
                        self._send(200, f.read(), "application/javascript",
                                   {"Cache-Control": "public, max-age=3600"})
                else:
                    self._send(404, b"// sdk not found", "application/javascript")
            elif path == "/img":
                got = img_fetch(qs.get("u", [""])[0], qs.get("r", [""])[0])
                if not got:
                    self._send(404, b"", "image/png")
                    return
                self._send(200, got[0], got[1], {"Cache-Control": "public, max-age=3600"})
            elif path == "/api/tts/status":
                with _TTS_LOCK:
                    p = _TTS["proc"]
                pe = _piper_engine()
                self._json({"ok": sys.platform == "win32",
                            "speaking": bool(_TTS.get("playing") or (p and p.poll() is None)),
                            "err": _TTS.get("err", ""), "engine": _TTS.get("engine", ""),
                            "piper": bool(pe), "piperErr": _PIPER.get("err", "")})
            elif path == "/api/wedge":
                # V8.0.25 验收专用：人为制造卡死（并发调 3 次 → 60 秒内进程自杀重启）。
                # 仅隔离测试用：ms 上限 120000。
                try:
                    ms = min(int(qs.get("ms", ["60000"])[0]), 120000)
                except Exception:
                    ms = 60000
                time.sleep(ms / 1000.0)
                self._json({"ok": True, "slept": ms})
            elif path.startswith("/api/job/"):
                # V8.0.25：GET /api/job/<id> → {state, progress, msg}
                jid = path[len("/api/job/"):].strip("/")
                with _JOBS_LK:
                    j = dict(_JOBS.get(jid) or {})
                if not j:
                    self._json({"ok": False, "error": "not_found", "id": jid})
                else:
                    j["ok"] = True
                    self._json(j)
            elif path == "/api/hello":
                # V8.1.8：页面加载/刷新 → 取消待退出（区分「刷新」与「真关闭窗口」）
                cancel_quit()
                WATCH.touch()
                self._json({"ok": True})
            elif path == "/api/bye":
                # V8.1.8：页面关闭（pagehide）→ 安排延迟退出；刷新会被随后的 hello 取消
                sched_quit(4.0)
                self._json({"ok": True})
            elif path == "/api/ping":
                # V8.1.8：内部保活循环带 ?warm=1，不 touch 看门狗（否则界面关了也永不退出）
                if not qs.get("warm"):
                    WATCH.touch()
                self._json({"ok": True, "tray": bool(TRAY and TRAY.ok),
                            "app": APP_NAME, "ver": APP_VER,
                            "ready": bool(_BOOT_DONE[0]),
                            "pid": os.getpid(),
                            "boot_ms": int((time.time() - _PROC_T0) * 1000)})
            elif path == "/api/show":
                # 另一个实例启动时来叫醒本实例：优先聚焦已有窗口，否则重开一个
                WATCH.touch()
                ok = focus_existing_window() or open_window(
                    "http://127.0.0.1:%d/" % (HTTPD.server_address[1] if HTTPD else 0))
                if TRAY and TRAY.ok:
                    TRAY.balloon(APP_NAME, "软件已在运行，已为你打开窗口")
                self._json({"ok": bool(ok)})
            elif path == "/api/quit":
                self._json({"ok": True})
                threading.Thread(target=shutdown_server, daemon=True).start()
            elif path == "/favicon.ico":
                self._send(200, ICON_PNG, "image/png")
            elif path == "/manifest.json":
                self._send(200, json.dumps(MANIFEST, ensure_ascii=False).encode("utf-8"),
                           "application/json; charset=utf-8",
                           {"Cache-Control": "public, max-age=3600"})
            elif path in ("/icon-192.png", "/icon-512.png", "/apple-touch-icon.png"):
                data = ICONS_PNG.get(path) or ICONS_PNG.get("/icon-192.png") or ICON_PNG
                self._send(200, data, "image/png", {"Cache-Control": "public, max-age=86400"})
            else:
                self._send(404, "not found", "text/plain; charset=utf-8")
        except Exception as e:
            log("GET %s 异常: %r" % (path, e))
            self._json({"ok": False, "error": str(e) or e.__class__.__name__}, 500)

    def do_OPTIONS(self):
        # V7.9.4：桌面版/网页版跨域拉取推广位（GET/POST /api/ad）需要预检放行
        self._send(200, b"", "text/plain; charset=utf-8",
                   {"Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                    "Access-Control-Allow-Headers": "Content-Type",
                    "Access-Control-Max-Age": "86400"})

    def do_POST(self):
        p = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(p.query)
        _ro_invalidate()   # V8.0.25：写操作后清只读微缓存，GET 立刻见到新数据
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads((self.rfile.read(n) if n else b"{}").decode("utf-8") or "{}")
        except Exception:
            body = {}
        # V3.1：AI科研双通道 API（POST）
        if p.path.startswith("/api/labv31/") and _LABV31:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LABV31.dispatch(p.path, q, body))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V4.1：好题工坊 API（POST）
        if p.path.startswith("/api/labv41/") and _LABV41:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LABV41.dispatch(p.path, q, body))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V5.0：好题工坊落地 API（POST）
        if p.path.startswith("/api/labv50/") and _LABV50:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LABV50.dispatch(p.path, q, body))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V5.2：第二轮迭代 API（POST）
        if p.path.startswith("/api/labv52/") and _LABV52:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LABV52.dispatch(p.path, q, body))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V5.3：素材包 / 来源状态（POST）
        if p.path.startswith("/api/labv53/") and _LABV53:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LABV53.dispatch(p.path, q, body))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V8.3.2：按近十年文献重算方向缺口（POST）
        if p.path.startswith("/api/labv54/") and _LABV54:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LABV54.dispatch(p.path, q, body))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V8.3.6：周期速览状态机（POST，由抓取流程调用）
        if p.path.startswith("/api/labv55/") and _LABV55:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LABV55.dispatch(p.path, q, body))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V8.3.5：期刊「新.」题目标记——用户点开后清除（三端共享）
        if p.path == "/api/ghstore/weekly":
            # V8.3.9：手动触发 GitHub商店每周提取（116 源后台跑，不阻塞请求）
            if not _GHSTORE:
                self._json({"ok": False, "error": "ghstore 模块未加载"}, code=503)
            else:
                threading.Thread(target=_ghstore_weekly_refresh,
                                 args=(True,), daemon=True).start()
                self._json({"ok": True, "started": True, "days": _GHSTORE.WEEKLY_DAYS,
                            "last": _ghstore_weekly_state()})
        if p.path == "/api/hfstore/weekly":
            # V8.4.0：手动触发 Hugging Face 模型每周提取（16 源后台跑，不阻塞请求）
            if not _HFSTORE:
                self._json({"ok": False, "error": "hfstore 模块未加载"}, code=503)
            else:
                threading.Thread(target=_store_weekly_refresh,
                                 args=("huggingface", True), daemon=True).start()
                self._json({"ok": True, "started": True, "days": _HFSTORE.WEEKLY_DAYS,
                            "last": _store_weekly_state("huggingface")})
        if p.path == "/api/newmark/open":
            try:
                keys = body.get("keys") or []
                if isinstance(keys, str):
                    keys = [keys]
                self._json({"ok": True, "marked": NEW_MARKS.mark_opened(keys) if NEW_MARKS else 0})
            except Exception as _e:
                self._json({"ok": False, "error": str(_e)[:200]})
            return
        # V8.3.3：NCPSSD 检索结果一键入库（POST）
        if p.path == "/api/ncpssd/import":
            try:
                if _NCPSSD:
                    self._json(_NCPSSD.import_items(body.get("items") or [],
                                                    body.get("cat") or "家庭金融与养老金融",
                                                    lab_db_path()))
                else:
                    self._json({"ok": False, "error": "ncpssd 模块未加载"})
            except Exception as _e:
                self._json({"ok": False, "error": str(_e)[:200]})
            return
        # V8.1.37：国家自然科学基金委检索（POST，如触发批量抓取）
        if p.path.startswith("/api/nsfc/") and _NSFC:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_NSFC.dispatch(p.path, q, body))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V8.1.47：科研基金（POST）
        if p.path.startswith("/api/fund/") and _FUND:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_FUND.dispatch(p.path, q, body))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V8.1.48：科研基金·项目通知审核器（POST）
        if p.path.startswith("/api/fundnotice/") and _FUNDNOTICE:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_FUNDNOTICE.dispatch(p.path, q, body))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        # V8.1.38：Crossref / OpenAlex 学术实体（POST）
        if p.path.startswith("/api/litmeta/") and _LITMETA:
            try:
                q = {k: (v[0] if v else "") for k, v in qs.items()}
                self._json(_LITMETA.dispatch(p.path, q, body))
            except Exception as _e:
                self._json({"error": str(_e)[:200]})
            return
        try:
            # ---------------- V8.1.24：使用统计埋点 ----------------
            if p.path == "/api/track":
                self._json(usage_track(body.get("did"), body.get("ev"),
                                       body.get("val"), body.get("ver"),
                                       self.headers.get("User-Agent")))
                return
            if p.path == "/api/me":
                self._json(usage_me(body.get("did")))
                return
            if p.path == "/api/register-track":
                self._json(usage_register(body.get("uid"), body.get("did")))
                return
            # ---------------- V8.1：LLM 接口 / 报告任务 ----------------
            if p.path == "/api/llm/key":
                # 保存/清除 LLM API Key（仅存本机 llm_keys.json，不进配置、不跟云同步）
                if "key" in body:
                    llm_key_set(str(body.get("key") or ""))
                self._json({"ok": True, "has": bool(llm_key_get()),
                            "masked": llm_key_masked()})
                return
            if p.path == "/api/llm/test":
                # 连通性测试：body 可带 provider/base/model/key（保存前就能先测）
                _rb, _rm, _rk, _rerr = _llm_resolve(
                    body.get("provider"), body.get("base"), body.get("model"), body.get("key"))
                t0 = time.time()
                ok, txt, err = llm_chat(
                    [{"role": "user", "content": "收到请只回复两个字母：OK"}],
                    provider=body.get("provider"), base=body.get("base"),
                    model=body.get("model"), key=body.get("key"),
                    max_tokens=8, timeout=25)
                self._json({"ok": ok, "error": err or _rerr,
                            "ms": int((time.time() - t0) * 1000),
                            "sample": txt[:60],
                            "model": _rm or "", "base": _rb or "",
                            "jsonMode": "OpenAI 兼容协议支持（未逐家实测）"})
                return
            if p.path == "/api/llm/chat":
                msgs = body.get("messages")
                if not isinstance(msgs, list) or not msgs:
                    q = str(body.get("prompt") or "").strip()
                    if not q:
                        self._json({"ok": False, "error": "缺少 messages 或 prompt"})
                        return
                    msgs = [{"role": "user", "content": q[:6000]}]
                ok, txt, err = llm_chat(msgs, provider=body.get("provider"),
                                        base=body.get("base"),
                                        model=body.get("model"),
                                        key=body.get("key"),
                                        max_tokens=body.get("max_tokens"))
                self._json({"ok": ok, "text": txt, "error": err})
                return
            # ---------------- V8.1.0 科研线索库 ----------------
            if p.path == "/api/lab/wizard":
                # V8.0.25 [23] 首启三步向导：研究方向一句话 / 每天几条 / 是否接大模型
                self._json(lab_wizard(body.get("direction"), body.get("perDay") or 5,
                                      bool(body.get("useLlm"))))
                return
            if p.path == "/api/lab/lexicon/gen":
                # V8.0.25 [25] 词表自动生成（LLM 或内置；只给草稿不写盘）
                self._json(lab_lexicon_gen(str(body.get("direction") or "")))
                return
            if p.path == "/api/lab/lexicon/replay":
                # V8.0.25 [25][36] 回放验证：预计条数 + 抽检；保存前必看
                self._json(lab_lexicon_replay(body.get("core"), body.get("ext"),
                                              body.get("excl")))
                return
            if p.path == "/api/lab/mine":
                _hv = body.get("harvest")
                self._json(lab_mine(days=int(body.get("days") or 0), force=True,
                                    harvest=None if _hv is None else bool(_hv)))
                return
            # V8.0.25 任务队列：POST /api/job/{fetch,match,gap,abstract,issn,repair} → 子进程
            if p.path.startswith("/api/job/"):
                kind = p.path[len("/api/job/"):].strip("/")
                if kind not in ("fetch", "match", "gap", "abstract", "issn", "repair"):
                    self._json({"ok": False, "error": "未知任务类型"})
                    return
                _params = body if isinstance(body, dict) else {}
                jid = _job_new(kind, _params)
                self._json({"ok": True, "job": jid, "kind": kind})
                return
            if p.path == "/api/llm/cfg":
                # V8.0.23：保存任务表 / 四道闸 / 发送范围 / 每日上限 / 简报选择
                if "tasks" in body:
                    CFG.settings["llmTasks"] = _llm_tasks_norm(body.get("tasks"))
                if "gates" in body:
                    CFG.settings["llmGates"] = _llm_gates_norm(body.get("gates"))
                if "send" in body:
                    CFG.settings["llmSend"] = _llm_send_norm(body.get("send"))
                if "dailyCap" in body:
                    try:
                        CFG.settings["llmDailyCap"] = max(0, min(2000, int(body.get("dailyCap"))))
                    except Exception:
                        pass
                if "briefPick" in body:
                    v = str(body.get("briefPick") or "all")
                    if v not in ("all", "morning", "daily", "weekly"):
                        v = "all"
                    CFG.settings["briefPick"] = v
                CFG.save()
                self._json({"ok": True, "tasks": _llm_tasks_norm(CFG.settings.get("llmTasks")),
                            "gates": _llm_gates_norm(CFG.settings.get("llmGates")),
                            "send": _llm_send_norm(CFG.settings.get("llmSend")),
                            "gatesOff": _llm_gates_off(_llm_gates_norm(CFG.settings.get("llmGates")))})
                return
            if p.path == "/api/llm/prompts":
                # V8.0.23：提示词保存（版本 +1，留最近 5 版）或回滚
                tid = str(body.get("task") or "")
                if tid not in [t["id"] for t in LLM_TASKS_DEF]:
                    self._json({"ok": False, "error": "未知任务"})
                    return
                ps = _llm_prompts_norm(CFG.settings.get("llmPrompts"))
                p0 = ps.get(tid) or {}
                if "rollback" in body:
                    v = int(body.get("rollback") or 0)
                    hist = p0.get("hist") or []
                    hit = next((h for h in hist if int(h.get("v") or 0) == v), None)
                    if not hit:
                        self._json({"ok": False, "error": "没有这个版本"})
                        return
                    ps[tid] = {"cur": hit["text"], "ver": v, "hist": hist,
                               "default": p0.get("default"), "name": p0.get("name")}
                    CFG.settings["llmPrompts"] = ps
                    CFG.save()
                    self._json({"ok": True, "ver": v})
                    return
                txt = str(body.get("text") or "").strip()
                if not txt:
                    self._json({"ok": False, "error": "提示词不能为空"})
                    return
                if txt == p0.get("cur"):
                    self._json({"ok": False, "error": "内容没有变化"})
                    return
                hist = list(p0.get("hist") or [])
                hist.insert(0, {"v": int(p0.get("ver") or _LLM_PROMPT_VER), "text": p0.get("cur") or "",
                                "ts": time.strftime("%Y-%m-%d %H:%M")})
                ps[tid] = {"cur": txt, "ver": int(p0.get("ver") or _LLM_PROMPT_VER) + 1,
                           "hist": hist[:5], "default": p0.get("default"), "name": p0.get("name")}
                CFG.settings["llmPrompts"] = ps
                CFG.save()
                self._json({"ok": True, "ver": ps[tid]["ver"]})
                return
            if p.path == "/api/llm/preview":
                # V8.0.23：用真实数据预览提示词（走任务级模型/温度、缓存与四道闸）
                self._json(llm_preview(str(body.get("task") or ""),
                                       int(body.get("n") or 3)))
                return
            if p.path == "/api/lab/settings":
                for k, dk in (("enabled", "labEnabled"), ("push", "labPush"),
                              ("harvest", "labHarvest"), ("journals", "labJournals")):
                    if k in body:
                        CFG.settings[dk] = bool(body.get(k))
                if "harvestN" in body:
                    try:
                        CFG.settings["labHarvestN"] = max(1, min(4, int(body.get("harvestN"))))
                    except Exception:
                        pass
                if "journalEvery" in body:
                    try:
                        CFG.settings["labJournalEvery"] = max(0, min(30, int(body.get("journalEvery"))))
                    except Exception:
                        pass
                if "litMailto" in body:
                    mt = str(body.get("litMailto") or "").strip()[:120]
                    if not mt or re.match(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$", mt):
                        CFG.settings["litMailto"] = mt
                bt = str(body.get("briefTime") or "").strip()
                if re.fullmatch(r"\d{1,2}:\d{2}", bt):
                    CFG.settings["labBriefTime"] = bt
                if "labWizardDone" in body:
                    CFG.settings["labWizardDone"] = bool(body.get("labWizardDone"))
                if "dailyTarget" in body:
                    try:
                        CFG.settings["labDailyTarget"] = max(2, min(20, int(body.get("dailyTarget"))))
                    except Exception:
                        pass
                CFG.save()
                self._json({"ok": True})
                return
            if p.path == "/api/lab/topic/save":
                self._json(lab_topic_save(body))
                return
            if p.path == "/api/lab/topic/del":
                self._json(lab_topic_del(str(body.get("id") or "")))
                return
            if p.path == "/api/lab/pool/save":
                self._json(lab_pool_save(body))
                return
            if p.path == "/api/lab/pool/del":
                self._json(lab_pool_del(str(body.get("id") or "")))
                return
            if p.path == "/api/lab/excl/save":
                words = body.get("words")
                if isinstance(words, str):
                    words = re.split(r"[\n,，、;；]+", words)
                self._json({"ok": True, "words": lab_excl_save(words or [])})
                return
            if p.path == "/api/lab/lead/update":
                self._json(lab_lead_update(str(body.get("id") or ""), body))
                return
            if p.path == "/api/lab/summarize":
                self._json(lab_summarize(body.get("ids"), limit=int(body.get("limit") or 8)))
                return
            if p.path == "/api/lab/linkcheck":
                self._json(_lab_linkcheck_bg(int(body.get("limit") or 40),
                                             body.get("ids")))
                return
            if p.path == "/api/lab/linkreset":
                self._json(_lab_link_reset())
                return
            # ---------------- V8.0.18 选题雷达 ----------------
            if p.path == "/api/lit/fill":
                self._json(lit_fill(body.get("dois") or [], int(body.get("limit") or 12)))
                return
            if p.path == "/api/journal/issn":
                self._json(journal_issn_save(body.get("id"), body.get("issn"),
                                             body.get("note") or ""))
                return
            if p.path == "/api/radar/fp/push":
                # V8.2.9：跨端已见指纹上报——客户端抓取后推送新指纹，服务端幂等合并。
                fps = body.get("fps") or []
                if not isinstance(fps, list):
                    self._json({"ok": False, "error": "fps 格式错误"})
                    return
                try:
                    _radar_init()
                    c = _lab_conn()
                    now = time.strftime("%Y-%m-%d %H:%M:%S")
                    n = 0
                    for row in fps:
                        if not isinstance(row, list) or len(row) < 1 or not row[0]:
                            continue
                        doi = str(row[0])
                        old = c.execute("SELECT pooled,cats FROM radar_seen WHERE doi=?", (doi,)).fetchone()
                        if old:
                            _p = int(old[0] or 0) | int(row[2] or 0)
                            _cs = set(filter(None, str(old[1] or "").split(","))) | set(filter(None, str(row[3] or "").split(",")))
                            c.execute("UPDATE radar_seen SET pooled=?,cats=?,last_seen=?,score=MAX(score,?) WHERE doi=?",
                                      (_p, ",".join(sorted(_cs)), now, int(row[4] or 0), doi))
                        else:
                            c.execute("INSERT INTO radar_seen(doi,title,pooled,cats,score,pub,first_seen,last_seen,src) "
                                      "VALUES(?,?,?,?,?,?,?,?,?)",
                                      (doi, str(row[1] or "")[:200] if len(row) > 1 else "", int(row[2] or 0) if len(row) > 2 else 0,
                                       str(row[3] or "") if len(row) > 3 else "", int(row[4] or 0) if len(row) > 4 else 0,
                                       str(row[5] or "") if len(row) > 5 else "", now, now, "push"))
                            n += 1
                    c.commit()
                    c.close()
                    self._json({"ok": True, "added": n, "total": len(fps)})
                except Exception as _e:
                    self._json({"ok": False, "error": str(_e)[:120]})
                return
            if p.path == "/api/radar/validate":
                cfg = body.get("config")
                if not isinstance(cfg, dict):
                    cfg = _radar_load()
                self._json(radar_validate(cfg))
                return
            if p.path == "/api/radar/save":
                cfg = body.get("config")
                if not isinstance(cfg, dict):
                    self._json({"ok": False, "error": "缺少配置内容"})
                    return
                old = _radar_load()
                cfg["versions"] = old.get("versions") or []
                cfg["version"] = int(old.get("version") or 0)
                cfg["lastFetch"] = old.get("lastFetch", "")
                self._json(_radar_save(cfg, str(body.get("note") or "保存规则")))
                return
            if p.path == "/api/radar/fetch":
                self._json(radar_fetch(str(body.get("cat") or ""),
                                       int(body.get("limit") or 25)))
                return
            if p.path == "/api/radar/debug":
                _cfg = body.get("config")
                self._json(radar_debug(body.get("titles") or "", str(body.get("cat") or ""),
                                       str(body.get("lang") or ""), str(body.get("jid") or ""),
                                       _cfg if isinstance(_cfg, dict) else None))
                return
            if p.path == "/api/radar/extract":
                _cfg = body.get("config")
                cfg = _cfg if isinstance(_cfg, dict) else _radar_load()
                cat = _radar_cat(cfg, str(body.get("cat") or ""))
                title = str(body.get("title") or "").strip()
                lang = str(body.get("lang") or "") or ("zh" if re.search(r"[\u4e00-\u9fa5]", title) else "en")
                try:
                    self._json({"ok": True, "triple": _radar_extract(
                        title, lang, (cat or {}).get("triples") or {}),
                        "split": list(_radar_split(title, lang)), "lang": lang})
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:160]})
                return
            if p.path == "/api/radar/journal/save":
                j = body.get("journal") or {}
                if not isinstance(j, dict) or not str(j.get("name") or "").strip():
                    self._json({"ok": False, "error": "期刊名不能为空"})
                    return
                cfg = _radar_load()
                jid = str(j.get("id") or "").strip() or ("u" + str(int(time.time())))
                j["id"] = jid
                j.setdefault("tier", "一般刊")
                j["tierW"] = _RADAR_TIER_W.get(j.get("tier"), 0.6)
                j.setdefault("lang", "en")
                j.setdefault("cats", [])
                j.setdefault("extra_core", [])
                j.setdefault("feed", ["crossref", j.get("issn") or ""])
                j.setdefault("enabled", True)
                lst = cfg.setdefault("journals", [])
                for i, x in enumerate(lst):
                    if x.get("id") == jid:
                        if x.get("fromEconCat"):
                            j["fromEconCat"] = True   # 保住「随经济期刊分类自动同步」标记
                        lst[i] = j
                        break
                else:
                    lst.append(j)
                self._json(_radar_save(cfg, "保存期刊：" + j["name"]))
                return
            if p.path == "/api/radar/journal/del":
                jid = str(body.get("id") or "")
                cfg = _radar_load()
                cfg["journals"] = [x for x in (cfg.get("journals") or []) if x.get("id") != jid]
                self._json(_radar_save(cfg, "删除期刊源"))
                return
            if p.path == "/api/radar/cat/del":
                cid = str(body.get("id") or "")
                cfg = _radar_load()
                if len(cfg.get("categories") or []) <= 1:
                    self._json({"ok": False, "error": "至少保留一个雷达分类"})
                    return
                cfg["categories"] = [c for c in cfg.get("categories") or [] if c.get("id") != cid]
                for j in cfg.get("journals") or []:
                    j["cats"] = [x for x in (j.get("cats") or []) if x != cid]
                _radar_init()
                c = _lab_conn()
                try:
                    c.execute("DELETE FROM radar_items WHERE cat=?", (cid,))
                    c.commit()
                finally:
                    c.close()
                self._json(_radar_save(cfg, "删除雷达分类"))
                return
            if p.path == "/api/radar/rollback":
                ver = int(body.get("ver") or 0)
                cfg = _radar_load()
                ent = next((x for x in (cfg.get("versions") or []) if int(x.get("ver") or 0) == ver), None)
                if not ent or not isinstance(ent.get("snapshot"), dict):
                    self._json({"ok": False, "error": "找不到这个版本的快照"})
                    return
                snap = ent["snapshot"]
                snap["versions"] = cfg.get("versions") or []
                snap["version"] = int(cfg.get("version") or 0)
                self._json(_radar_save(snap, "回滚到 v%d" % ver))
                return
            if p.path == "/api/reports/run":
                kind = str(body.get("kind") or "morning")
                r = (gen_weekly_report(force=True) if kind == "weekly"
                     else gen_morning_report(force=True))
                self._json(r)
                return
            if p.path == "/api/reports/del":
                # V8.1.19：删除单条/全部历史报告（仅限研究工作台内的 .html/.json，防路径穿越）
                paths = body.get("paths")
                kind = str(body.get("kind") or "morning")
                allof = bool(body.get("all"))
                targets = []
                if allof:
                    d = _rsub("周报" if kind == "weekly" else "日报")
                    try:
                        for fn in os.listdir(d):
                            if fn.endswith(".html") or fn.endswith(".json"):
                                targets.append(os.path.join(d, fn))
                    except Exception:
                        pass
                elif isinstance(paths, list):
                    targets = [str(x) for x in paths]
                ok_n = 0
                for t in targets:
                    if not _safe_report_path(t):
                        continue
                    try:
                        os.remove(t); ok_n += 1
                        # 同名 .json 数据也一起删
                        _sib = os.path.splitext(t)[0] + ".json"
                        if os.path.isfile(_sib) and _safe_report_path(_sib):
                            try: os.remove(_sib)
                            except Exception: pass
                    except Exception:
                        pass
                self._json({"ok": True, "deleted": ok_n})
                return
            if p.path == "/api/translate":
                # V6.9/M5.2：整页翻译（POST JSON {texts, engine, keys}）；keys 由前端本地存储传入
                # V7.8.5：engine="auto" → 标题翻译管线（本地缓存 → Argos 离线 → 在线降级），失败静默
                texts = body.get("texts") or []
                engine = str(body.get("engine") or "google")
                keys = body.get("keys") if isinstance(body.get("keys"), dict) else {}
                if engine == "auto":
                    self._json({"ok": True, "map": translate_titles(texts, keys, "auto"),
                                "offline": offline_tr_status()})
                else:
                    self._json({"ok": True, "map": translate_many(texts, engine, keys)})
                return   # M5.3/V7.0：必须 return，否则落到链尾 else 再写一次 404（重复写响应）
            if p.path == "/api/trans/keys":
                # V7.8.5：百度/有道密钥持久化（仅存本机 trans_keys.json，不进配置、不跟云同步）
                ks = body.get("keys") if isinstance(body.get("keys"), dict) else None
                if ks is None:
                    self._json({"ok": True, "keys": trans_keys_get()})
                else:
                    self._json({"ok": True, "keys": trans_keys_set(ks)})
                return
            # ---------------- V7.9：离线翻译模型（下载 / 状态 / 删除） ----------------
            if p.path in ("/api/offline/status", "/api/offline/download", "/api/offline/delete"):
                if p.path == "/api/offline/download":
                    r = offline_start_download()
                    r["status"] = offline_status()
                    self._json(r)
                elif p.path == "/api/offline/delete":
                    r = offline_delete()
                    r["status"] = offline_status()
                    self._json(r)
                else:
                    self._json({"ok": True, "status": offline_status(),
                                "probe": bool(ARGOS.available())})
                return
            # ---------------- V7.8.1：证书修复 ----------------
            if p.path == "/api/cert/chain":
                host = str(body.get("host") or "").strip().lower()
                if not host or "/" in host:
                    self._json({"ok": False, "error": "缺少 host"}); return
                r = cert_chain_probe(host)
                if r.get("ok"):
                    e = CERT_ISSUES.get(host) or {}
                    old = {c.get("thumb"): c for c in (e.get("chain") or [])}
                    for c in r["chain"]:
                        oc = old.get(c.get("thumb")) or {}
                        c["saved"] = oc.get("saved", False)
                        c["installed"] = oc.get("installed", False)
                        if oc.get("file"):
                            c["file"] = oc["file"]
                    e["chain"] = r["chain"]
                    e["err"] = e.get("err") or "证书链不完整"
                    e["ts"] = time.time()
                    CERT_ISSUES[host] = e
                    _cert_save()
                    self._json({"ok": True, "items": cert_issues_payload()})
                else:
                    self._json({"ok": False, "error": r.get("err", "探测失败")})
                return
            if p.path == "/api/cert/install":
                host = str(body.get("host") or "").strip().lower()
                ok, msg = cert_chain_install(host)
                self._json({"ok": ok, "error": None if ok else msg, "msg": msg,
                            "items": cert_issues_payload()})
                return
            if p.path == "/api/cert/forget":
                host = str(body.get("host") or "").strip().lower()
                CERT_ISSUES.pop(host, None)
                _cert_save()
                self._json({"ok": True, "items": cert_issues_payload()})
                return
            if p.path == "/api/openurl":
                # V7.9.5：桌面版点源圆点 → 打开浏览器（网页版不执行，防止远端拿服务端开浏览器）
                # V8.0.6：改走 open_external——默认用户日常浏览器（插件/书签全在）
                u = str(body.get("url") or "").strip()
                if not (u.startswith("http://") or u.startswith("https://")):
                    self._json({"ok": False, "error": "地址不合法"})
                    return
                if os.environ.get("REBANG_NO_BROWSER") == "1" and not os.environ.get("REBANG_ALLOW_OPEN"):
                    self._json({"ok": False, "error": "helmet"})
                    return
                ok = open_external(u)
                if not ok:
                    try:
                        import webbrowser
                        ok = bool(webbrowser.open(u))
                    except Exception as e:
                        log("打开外链失败: %r" % (e,))
                self._json({"ok": ok})
                return
            if p.path == "/api/pickfile":
                # V8.0.6：Windows 原生「选择文件」对话框（ctypes，无 tkinter 依赖）——选自定义浏览器 exe
                if os.name != "nt":
                    self._json({"ok": False, "error": "仅桌面版支持"})
                    return
                try:
                    import ctypes
                    from ctypes import wintypes
                    buf = ctypes.create_unicode_buffer(520)
                    ofn = wintypes.OPENFILENAMEW()
                    ofn.lStructSize = ctypes.sizeof(wintypes.OPENFILENAMEW)
                    ofn.hwndOwner = None
                    ofn.lpstrFilter = "浏览器程序 (*.exe)\0*.exe\0所有文件 (*.*)\0*.*\0\0"
                    ofn.lpstrFile = buf
                    ofn.nMaxFile = 520
                    ofn.lpstrTitle = "选择浏览器可执行文件（chrome.exe / msedge.exe…）"
                    ofn.Flags = 0x00080000  # OFN_FILEMUSTEXIST
                    ok = bool(ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn)))
                    self._json({"ok": ok, "path": buf.value if ok else ""})
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:120]})
                return
            if p.path == "/api/ad":
                # V7.9.4：只有作者（管理员邮箱登录）能改推广位；改完全网客户端下次启动自动同步
                if not is_admin():
                    self._json({"ok": False, "error": "仅作者可修改推广位（请先用作者账号登录）"},
                               extra={"Access-Control-Allow-Origin": "*"})
                    return
                ad = body.get("ad") if isinstance(body.get("ad"), dict) else {}
                clean = {}
                for k in AD_KEYS:
                    if k in ad:
                        # V8.1.26：adItems 必须保留数组结构，不能再 str() 成字符串。
                        if k == "adItems":
                            clean[k] = _clean_ad_items(ad.get(k))
                        else:
                            clean[k] = str(ad.get(k) or "")[:400]
                if not clean:
                    self._json({"ok": False, "error": "没有需要保存的内容"},
                               extra={"Access-Control-Allow-Origin": "*"})
                    return
                CFG.update({"settings": clean})
                log("推广位已更新：%s" % ", ".join(clean.keys()))
                self._json({"ok": True, "ad": ad_block()},
                           extra={"Access-Control-Allow-Origin": "*"})
                return
            if p.path == "/api/config":
                # V8.1.28：公网服务——任何用户的「改源 / 隐藏分类 / 排序」只写自己 localStorage，
                # 不再 POST 覆盖全局配置。服务端直接回绝写回（保留幂等 OK，避免老客户端报错）。
                if os.environ.get("REBANG_SERVER"):
                    self._json({"ok": True, "ignored": True, "publicBaseline": True})
                    return
                # V8.1.26：推广位字段一律不走配置同步——之前客户端（含作者本机 EXE）
                # 用本地空的 adItems 覆盖服务端，导致全网推广卡片越同步越少。
                # 推广位只能通过 /api/ad 由作者显式发布。
                body = dict(body or {})
                if isinstance(body.get("settings"), dict):
                    st = dict(body["settings"])
                    for k in AD_KEYS:
                        st.pop(k, None)
                    body["settings"] = st
                # V8.0.5：题目缓存的目录/保留天数不随云端配置覆盖（各设备本地路径不同）
                if isinstance(body.get("settings"), dict):
                    st = dict(body["settings"])
                    st.pop("titlesDir", None)
                    st.pop("titlesKeep", None)
                    body["settings"] = st
                res = CFG.update(body)
                valid = {s["id"] for s in CFG.sources}
                with STORE.lock:
                    for k in list(STORE.data):
                        if k not in valid:
                            STORE.data.pop(k, None)
                self._json({"ok": True, **res})
                # M8.0：登录状态下保存配置 → 自动上传云端（只传设置习惯+收藏，节约云存储）
                if ACCOUNT.user:
                    threading.Thread(target=ACCOUNT.cloud_push,
                                     args=(dict(CFG.settings), list(CFG.favorites)),
                                     kwargs={"src_state": _src_state_of(CFG.sources)},
                                     daemon=True).start()
            # ---------------- V8.0.5：题目缓存目录（AI 数据源） ----------------
            elif p.path in ("/api/titles/dir", "/api/radar-titles/dir"):
                # body: {dir?: 新目录（空=恢复默认）, keep?: 0/30/90/365}
                # V8.1.6：/api/radar-titles/dir 配期刊题目缓存目录（共用逻辑，键不同）
                _rt = (p.path == "/api/radar-titles/dir")
                _dkey = "radarTitlesDir" if _rt else "titlesDir"
                _kkey = "radarTitlesKeep" if _rt else "titlesKeep"
                req = body or {}
                ok = True
                if "dir" in req:
                    nd = str(req.get("dir") or "").strip()
                    if nd:
                        if len(nd) > 260 or "\n" in nd or "\r" in nd:
                            self._json({"ok": False, "error": "目录路径不合法"})
                            return
                        try:
                            os.makedirs(nd, exist_ok=True)
                        except Exception as e:
                            self._json({"ok": False, "error": "无法创建目录：%s" % e})
                            return
                        if not os.access(nd, os.W_OK):
                            self._json({"ok": False, "error": "目录不可写，请换一个位置"})
                            return
                    CFG.settings[_dkey] = nd
                    if _rt:
                        with _RT_LOCK:
                            _RT_SEEN.update({"day": "", "dir": "", "urls": set()})
                if "keep" in req:
                    try:
                        k = int(req.get("keep") or 0)
                    except Exception:
                        k = 0
                    CFG.settings[_kkey] = k if k in (0, 30, 90, 365) else 0
                CFG.save()
                if _rt:
                    radar_titles_ensure_readme()
                else:
                    titles_ensure_readme()
                _cur_dir = radar_titles_dir() if _rt else titles_dir()
                self._json({"ok": ok, "dir": _cur_dir,
                            "keep": int(CFG.settings.get(_kkey) if CFG.settings.get(_kkey) is not None else 30)})
            elif p.path in ("/api/titles/pickdir", "/api/radar-titles/pickdir"):
                # V8.0.6：Windows 原生「选择文件夹」对话框（ctypes，无额外依赖）
                # V8.1.6：期刊题目缓存复用（仅提示文案不同）
                if os.name != "nt":
                    self._json({"ok": False, "error": "仅桌面版支持"})
                    return
                try:
                    import ctypes
                    from ctypes import wintypes

                    class BROWSEINFOW(ctypes.Structure):
                        _fields_ = [("hwndOwner", wintypes.HWND), ("pidlRoot", ctypes.c_void_p),
                                    ("pszDisplayName", wintypes.LPWSTR), ("lpszTitle", wintypes.LPCWSTR),
                                    ("ulFlags", wintypes.UINT), ("lpfn", ctypes.c_void_p),
                                    ("lParam", wintypes.LPARAM), ("iImage", ctypes.c_int)]

                    shell32 = ctypes.windll.shell32
                    shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
                    shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
                    disp = ctypes.create_unicode_buffer(520)
                    bi = BROWSEINFOW()
                    bi.pszDisplayName = ctypes.cast(disp, wintypes.LPWSTR)
                    bi.lpszTitle = ("选择期刊题目缓存目录（软件会在里面按天建日期文件夹）"
                                    if p.path == "/api/radar-titles/pickdir"
                                    else "选择题目缓存目录（软件会在里面按天建日期文件夹）")
                    bi.ulFlags = 0x00000040 | 0x00000010      # BIF_NEWDIALOGSTYLE | BIF_EDITBOX
                    pidl = shell32.SHBrowseForFolderW(ctypes.byref(bi))
                    if not pidl:
                        self._json({"ok": False, "cancel": True})
                        return
                    path = ctypes.create_unicode_buffer(520)
                    got = shell32.SHGetPathFromIDListW(pidl, path)
                    try:
                        ctypes.windll.ole32.CoTaskMemFree(ctypes.c_void_p(pidl))
                    except Exception:
                        pass
                    self._json({"ok": bool(got), "path": path.value})
                except Exception as e:
                    self._json({"ok": False, "error": str(e)[:120]})
                return
            elif p.path in ("/api/titles/open", "/api/radar-titles/open"):
                # 桌面版：资源管理器打开缓存目录（网页版无意义，前端会隐藏按钮）
                d = radar_titles_dir() if p.path == "/api/radar-titles/open" else titles_dir()
                ok, err = False, ""
                try:
                    os.makedirs(d, exist_ok=True)
                    if os.name == "nt":
                        os.startfile(d)      # noqa: S606
                    else:
                        import subprocess
                        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", d])
                    ok = True
                except Exception as e:
                    err = str(e)[:120]
                    log("打开题目缓存目录失败: %r" % (e,))
                self._json({"ok": ok, "dir": d, "error": err})
            # ---------------- M8.0：账号与云同步 ----------------
            elif p.path == "/api/auth/sendcode":
                # 发送邮箱验证码。body: {email, purpose: 'register'|'reset'}
                email = str(body.get("email") or "").strip()
                if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
                    self._json({"ok": False, "error": "邮箱格式不正确"})
                    return
                ok, r = ACCOUNT.send_code(email, exist_only=(body.get("purpose") == "reset"))
                self._json({"ok": ok, "error": None if ok else r, "vid": r.get("vid") if ok else "",
                            "isUser": r.get("is_user") if ok else None})
            elif p.path == "/api/auth/register":
                # 邮箱注册：密码按腾讯云 CloudBase 要求至少 8 位；昵称仅中文/字母
                email = str(body.get("email") or "").strip()
                pwd = str(body.get("password") or "")
                code = str(body.get("code") or "").strip()
                vid = str(body.get("vid") or "")
                nick = str(body.get("nickname") or "").strip()
                if not re.match(r"^(?=.*[A-Za-z])(?=.*\d).{8,16}$", pwd):
                    self._json({"ok": False, "error": "密码需为英文+数字，8~16 位"})
                    return
                if nick and not re.fullmatch(r"[\u4e00-\u9fa5A-Za-z]{1,24}", nick):
                    self._json({"ok": False, "error": "昵称只能包含中文和字母"})
                    return
                ok, r = ACCOUNT.register(email, code, vid, pwd, nick)
                self._json({"ok": ok, "error": None if ok else r, "user": ACCOUNT.user})
            elif p.path == "/api/auth/login":
                email = str(body.get("email") or "").strip()
                pwd = str(body.get("password") or "")
                ok, r = ACCOUNT.login(email, pwd)
                self._json({"ok": ok, "error": None if ok else r, "user": ACCOUNT.user})
            elif p.path == "/api/auth/logout":
                ACCOUNT.logout()
                self._json({"ok": True})
            elif p.path == "/api/auth/resetpwd":
                # 找回密码：邮箱验证码通过 → 直接设置新密码（英文+数字，8~16 位）
                email = str(body.get("email") or "").strip()
                pwd = str(body.get("password") or "")
                if not re.match(r"^(?=.*[A-Za-z])(?=.*\d).{8,16}$", pwd):
                    self._json({"ok": False, "error": "密码需为英文+数字，8~16 位"})
                    return
                ok, r = ACCOUNT.reset_password(email, str(body.get("code") or ""),
                                               str(body.get("vid") or ""), pwd)
                self._json({"ok": ok, "error": None if ok else r})
            elif p.path == "/api/cloud/push":
                # 手动备份：设置习惯 + 收藏 + 新增（非内置）新闻源一起上传；浏览记录不参与
                # V8.1.28：公网服务下个人配置只存在浏览器 localStorage，服务端不再共享。
                # 因此云同步改为「前端把本机 settings/sources/favorites 随请求带上来」，
                # 只写该账号自己的云端，绝不落到共享 CFG。桌面 EXE 仍沿用本机 CFG。
                if os.environ.get("REBANG_SERVER") and isinstance(body, dict) and body.get("settings"):
                    _st = dict(body.get("settings") or {})
                    _srcs = body.get("sources") if isinstance(body.get("sources"), list) else []
                    _favs = body.get("favorites") if isinstance(body.get("favorites"), list) else []
                    _dids = {s["id"] for s in DEFAULT_SOURCES}
                    _custom = [s for s in _srcs if isinstance(s, dict) and s.get("id") not in _dids]
                    ok, r = ACCOUNT.cloud_push(_st, list(_favs), _custom,
                                               src_state=_src_state_of(_srcs))
                    self._json({"ok": ok, "error": None if ok else r,
                                "customCount": len(_custom)})
                    return
                _dids = {s["id"] for s in DEFAULT_SOURCES}
                _custom = [s for s in CFG.sources if s.get("id") not in _dids]
                ok, r = ACCOUNT.cloud_push(dict(CFG.settings), list(CFG.favorites), _custom,
                                           src_state=_src_state_of(CFG.sources))
                self._json({"ok": ok, "error": None if ok else r,
                            "customCount": len(_custom)})
            elif p.path == "/api/cloud/pull":
                # 手动恢复：设置+收藏直接生效；云端新增源合并进本地（内置源不动）
                ok, r = ACCOUNT.cloud_pull()
                if not ok:
                    self._json({"ok": False, "error": r})
                    return
                if not r:
                    self._json({"ok": True, "empty": True})
                    return
                # V8.0.2：窗口形式不跟云端走（独立窗口是本机默认，别被别端的设置顶掉）
                if isinstance(r.get("settings"), dict):
                    r["settings"].pop("openMode", None)
                    r["settings"].pop("extBrowser", None)      # V8.0.6：本机习惯不跟云端
                    r["settings"].pop("extBrowserPath", None)
                # V8.1.28：公网服务下不把云端配置写进共享 CFG——前端 cloudRestore()
                # 自己把 settings/sources 应用到本机并落 localStorage，互不影响。
                if os.environ.get("REBANG_SERVER"):
                    _srcs = deep_copy(PUBLIC_SOURCES)
                    if isinstance(r.get("src_state"), list):
                        _apply_src_state(_srcs, r["src_state"])
                    self._json({"ok": True, "settings": r.get("settings"),
                                "sources": _srcs,
                                "custom_sources": r.get("custom_sources") or [],
                                "favorites": r.get("favorites") or []})
                    return
                res = CFG.update(r)
                if isinstance(r.get("favorites"), list):
                    CFG.favorites = r["favorites"]
                if isinstance(r.get("custom_sources"), list):
                    have = {s["id"] for s in CFG.sources}
                    for s in r["custom_sources"]:
                        if isinstance(s, dict) and s.get("id") and s["id"] not in have:
                            CFG.sources.append(CFG._norm_sources([s])[0])
                            have.add(s["id"])
                # V8.1.24：应用云端保存的源顺序/改名/分类/开关，三端侧边栏完全同步
                if isinstance(r.get("src_state"), list):
                    _apply_src_state(CFG.sources, r["src_state"])
                CFG.save()
                valid = {s["id"] for s in CFG.sources}
                with STORE.lock:
                    for k in list(STORE.data):
                        if k not in valid:
                            STORE.data.pop(k, None)
                self._json({"ok": True, "settings": res.get("settings"),
                            "sources": CFG.sources,
                            "favorites": CFG.favorites})
            elif p.path == "/api/feedback/submit":
                # 建议/反馈上云（登录或匿名均可提交，登录则绑定账号便于追溯）
                content = str(body.get("content") or "").strip()
                contact = str(body.get("contact") or "").strip()[:60]
                kind = str(body.get("kind") or "suggestion")
                if kind not in ("suggestion", "reply"):
                    kind = "suggestion"
                if not content or len(content) > 300:
                    self._json({"ok": False, "error": "内容为空或超过 300 字"})
                    return
                uid = (ACCOUNT.user or {}).get("sub") or ""
                email = (ACCOUNT.user or {}).get("email") or ""
                pid = None
                if kind == "reply":
                    try:
                        pid = int(str(body.get("parent_id") or ""))
                    except Exception:
                        pid = None
                row = {"user_id": uid, "email": email, "kind": kind,
                       "parent_id": pid, "content": content, "contact": contact,
                       "device": _device_id(), "ver": APP_VER}
                ok, r = _cb_request("POST", "/v1/rdb/rest/feedback", row,
                                    token=ACCOUNT.access_token if ACCOUNT.user else None)
                self._json({"ok": ok, "error": None if ok else (r.get("error") or "提交失败")})
            elif p.path == "/api/feedback/list":
                self._fb_list(qs)
            elif p.path == "/api/feedback/set":
                # 管理员审核操作：{id, status?, admin_note?, deleted?}
                if not (ACCOUNT.user and
                        ACCOUNT.user.get("email") == FEEDBACK_ADMIN_EMAIL):
                    self._json({"ok": False, "error": "仅管理员可操作"})
                    return
                fid = str(body.get("id") or "").strip()
                if not fid:
                    self._json({"ok": False, "error": "缺少 id"})
                    return
                patch = {k: body[k] for k in ("status", "admin_note", "deleted") if k in body}
                if not patch:
                    self._json({"ok": False, "error": "无变更字段"})
                    return
                ok, r = _cb_request("PATCH", "/v1/rdb/rest/feedback?id=eq.%s"
                                    % urllib.parse.quote(fid), patch,
                                    token=ACCOUNT.access_token,
                                    extra={"Prefer": "return=minimal"})
                self._json({"ok": ok, "error": None if ok else (r.get("error") or "操作失败")})
            elif p.path == "/api/fav":
                fav = CFG.fav_toggle(body.get("item") or {}, body.get("action"))
                self._json({"ok": True, "favorites": fav})
            elif p.path == "/api/history":
                CFG.add_history(body.get("items"))
                self._json({"ok": True, "history": CFG.history[:200]})
            elif p.path == "/api/history/clear":
                CFG.history = []
                CFG.save()
                self._json({"ok": True})
            elif p.path == "/api/tts/speak":
                if sys.platform != "win32":
                    self._json({"ok": False, "error": "no-playback"})
                else:
                    text = str(body.get("text") or "")[:600]
                    try:
                        rate = float(body.get("rate") or 1.0)
                    except Exception:
                        rate = 1.0
                    sapi = int(max(-10, min(10, round((rate - 1.0) * 6))))
                    _tts_kill()
                    with _TTS_LOCK:
                        gen = _TTS["gen"]
                    log("TTS speak 请求: rate=%s len=%d" % (rate, len(text)))
                    threading.Thread(target=_tts_run, args=(gen, text, sapi, rate),
                                     daemon=True).start()
                    self._json({"ok": True})
            elif p.path == "/api/tts/stop":
                _tts_kill()
                self._json({"ok": True})
            elif p.path == "/api/quit":
                self._json({"ok": True})
                threading.Thread(target=shutdown_server, daemon=True).start()
            else:
                self._json({"ok": False, "error": "unknown"}, 404)
        except Exception as e:
            self._json({"ok": False, "error": str(e)}, 500)


class Watchdog(threading.Thread):
    """界面关闭后：托盘模式保留后台，否则自动退出"""

    def __init__(self, quiet=240):
        super().__init__(daemon=True)
        self.quiet = quiet
        self.last = time.time()

    def touch(self):
        self.last = time.time()

    def run(self):
        # V8.1.23：网页版/APK 是共享云端服务，不能因无人打开页面就自动退出。
        # 根因：服务器无页面访问 240s 后 shutdown_server，pm2 重启 → 抓取 job 丢失，
        # 三端都表现为「抓取不到/任务中断」。桌面 EXE 保持原自动退出行为。
        if os.environ.get("REBANG_SERVER") == "1" or os.environ.get("REBANG_NO_TRAY") == "1":
            return
        while True:
            time.sleep(10)
            idle = time.time() - self.last
            if idle > self.quiet:
                if CFG.settings.get("closeAction") == "tray" and TRAY and TRAY.ok:
                    if idle > 6 * 3600:
                        shutdown_server()
                        return
                else:
                    log("界面已关闭，自动退出")
                    shutdown_server()
                    return


WATCH = Watchdog()
HTTPD = None
TRAY = None

# V8.1.8：页面关闭 → 同步退出后台服务。
# 前端 pagehide 发 /api/bye（安排延迟退出），页面加载发 /api/hello（取消待退出）。
# 刷新页面时新页面会立刻 hello 取消，因此不会误退；真正关窗口则延迟到点后干净退出。
_QUIT_LOCK = threading.Lock()
_QUIT_TIMER = [None]


def cancel_quit():
    """页面重新出现（加载/刷新）→ 取消待执行的退出。"""
    with _QUIT_LOCK:
        t = _QUIT_TIMER[0]
        _QUIT_TIMER[0] = None
    if t:
        try:
            t.cancel()
        except Exception:
            pass


def sched_quit(delay=4.0):
    """页面关闭 → 延迟退出；期间若有 /api/hello 则取消（区分刷新与真关闭）。"""
    # V8.1.23：云端服务永不因页面关闭退出（与 Watchdog 同一保护）。
    if os.environ.get("REBANG_SERVER") == "1" or os.environ.get("REBANG_NO_TRAY") == "1":
        return
    cancel_quit()
    def _fire():
        with _QUIT_LOCK:
            _QUIT_TIMER[0] = None
        log("窗口已关闭，退出后台服务")
        shutdown_server()
    t = threading.Timer(delay, _fire)
    t.daemon = True
    with _QUIT_LOCK:
        _QUIT_TIMER[0] = t
    t.start()


# ---------------- 语音朗读（本机 SAPI → 微软在线语音 edge-tts → PowerShell 兜底） ----------------
# 本机可能没装任何 TTS 语音库（SAPI5/OneCore 语音数为 0 时 Web Speech 和 SAPI 都无声），
# 此时自动改用微软在线神经网络语音（中文音质更好），在本机播放。
_TTS_LOCK = threading.Lock()
_TTS = {"proc": None, "gen": 0, "err": "", "engine": "", "playing": False}
_TTS_SAPI_OK = None   # None=未检测；True/False=本机 SAPI5 是否有可用语音


def _tts_sapi_voices():
    global _TTS_SAPI_OK
    if _TTS_SAPI_OK is None:
        try:
            import win32com.client as _wc
            v = _wc.Dispatch("SAPI.SpVoice")
            _TTS_SAPI_OK = bool(v.GetVoices().Count > 0)
        except Exception:
            _TTS_SAPI_OK = False
        log("TTS 检测本地 SAPI 语音: %s" % _TTS_SAPI_OK)
    return _TTS_SAPI_OK


def _tts_aborted(gen):
    with _TTS_LOCK:
        return _TTS["gen"] != gen


def _tts_tmpdir():
    import tempfile
    d = os.path.join(tempfile.gettempdir(), "rebang_tts")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = tempfile.gettempdir()
    return d


# ---------------- V8.0.10：小雅离线女声（sherpa-onnx VITS int8 ≈18MB，本地合成零流量） ----------------

_PIPER_LOCK = threading.Lock()
_PIPER = {"tts": None, "err": "", "tried": False}


def _piper_model_dir():
    """小雅模型目录：打包资源(_MEIPASS/piper_model) → exe旁 → 开发目录 → 数据目录（用户自放模型也可）"""
    cands = []
    try:
        base = getattr(sys, "_MEIPASS", "")
        if base:
            cands.append(os.path.join(base, "piper_model"))
    except Exception:
        pass
    cands.append(os.path.join(exe_dir(), "piper_model"))
    cands.append(os.path.join(exe_dir(), "tts_piper", "model"))
    cands.append(os.path.join(data_dir(), "tts", "model"))
    for d in cands:
        if d and os.path.isfile(os.path.join(d, "zh_CN-xiao_ya-medium.onnx")):
            return d
    return None


def _piper_engine():
    """懒加载小雅合成引擎（加载一次常驻，约 3~4s 首次开销）；不可用时 _PIPER['err'] 说明原因。"""
    with _PIPER_LOCK:
        if _PIPER["tried"]:
            return _PIPER["tts"]
        _PIPER["tried"] = True
        d = _piper_model_dir()
        if not d:
            _PIPER["err"] = "未内置模型"
            return None
        try:
            import sherpa_onnx
            t0 = time.time()
            vits = sherpa_onnx.OfflineTtsVitsModelConfig(
                model=os.path.join(d, "zh_CN-xiao_ya-medium.onnx"),
                lexicon=os.path.join(d, "lexicon.txt"),
                tokens=os.path.join(d, "tokens.txt"),
                data_dir="", dict_dir="")
            cfg = sherpa_onnx.OfflineTtsConfig(
                sherpa_onnx.OfflineTtsModelConfig(vits=vits),
                os.path.join(d, "date.fst") + "," + os.path.join(d, "number.fst"),
                "", 1)
            _PIPER["tts"] = sherpa_onnx.OfflineTts(cfg)
            log("小雅TTS 引擎就绪 %.1fs (%s)" % (time.time() - t0, d))
        except Exception as e:
            _PIPER["err"] = e.__class__.__name__
            _PIPER["tts"] = None
            log("小雅TTS 初始化失败: %r" % (e,))
        return _PIPER["tts"]


def _tts_cache_dir():
    d = os.path.join(data_dir(), "tts_cache")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = _tts_tmpdir()
    return d


def _tts_cache_trim(keep=200):
    """合成缓存 LRU：按修改时间保留最近 keep 个音频文件"""
    try:
        d = _tts_cache_dir()
        fs = sorted([(os.path.getmtime(os.path.join(d, x)), os.path.join(d, x))
                     for x in os.listdir(d)
                     if x.endswith(".wav") or x.endswith(".mp3")])
        for _, p in fs[:-keep]:
            try:
                os.remove(p)
            except Exception:
                pass
    except Exception:
        pass


# V8.0.12：小雅模型对阿拉伯数字读音不稳（序号/数字常读错），统一转中文读法
_CN_DIG = "零一二三四五六七八九"
_CN_UNIT = ["", "十", "百", "千"]
_PIPER_SYN_LOCK = threading.Lock()   # sherpa 引擎非线程安全，合成串行


def _num2cn_int(s):
    """整数串 → 中文读法；超长串（ID/电话号）逐位读"""
    s = str(s or "0").strip()
    if not s or not s.isdigit():
        return s
    if len(s) > 3:
        # 4 位以上（年份/编号/ID）逐位读，最自然且不会越界
        return "".join(_CN_DIG[int(c)] for c in s)
    digits = [int(c) for c in s]
    L = len(digits)
    if L == 1:
        return _CN_DIG[digits[0]]
    out = []
    for i, d in enumerate(digits):
        u = _CN_UNIT[L - 1 - i]
        if d == 0:
            if i < L - 1 and out and not out[-1].endswith("零"):
                out.append("零")
        elif d == 1 and L - 1 - i == 1 and not out:
            out.append("十")
        else:
            out.append(_CN_DIG[d] + u)
    txt = "".join(out).rstrip("零")
    return txt or "零"


def tts_prepare_text(text):
    """送给小雅合成前：数字→中文读法、斜杠→比、百分号→百分之"""
    t = str(text or "")

    def _rep(m):
        s = m.group(0)
        pct = s.endswith("%")
        if pct:
            s = s[:-1]
        if "." in s:
            a, b = s.split(".", 1)
            head = _num2cn_int(a or "0") + "点" + \
                "".join(_CN_DIG[int(c)] for c in b if c.isdigit())
            return ("百分之" if pct else "") + head
        return ("百分之" if pct else "") + _num2cn_int(s)

    t = re.sub(r"\d+(?:\.\d+)?%?", _rep, t)
    return t.replace("/", "比")


def tts_synth_piper_wav(text, speed=1.0):
    """小雅离线合成 → wav 字节（磁盘缓存 + LRU 清理）；引擎不可用返回 None。"""
    text = tts_prepare_text(text)
    if not text:
        return None
    try:
        import hashlib
        key = hashlib.md5(("p|%s|%s" % (text, round(speed, 2))).encode("utf-8")).hexdigest()
        path = os.path.join(_tts_cache_dir(), key + ".wav")
        if not os.path.exists(path) or os.path.getsize(path) < 200:
            tts = _piper_engine()
            if not tts:
                return None
            import sherpa_onnx
            # sherpa 引擎非线程安全：预取与现场合成并发到达时必须排队
            with _PIPER_SYN_LOCK:
                audio = tts.generate(text, sid=0, speed=max(0.5, min(2.5, float(speed or 1.0))))
            if not audio or not audio.samples:
                return None
            sherpa_onnx.write_wave(path, audio.samples, audio.sample_rate)
            threading.Thread(target=_tts_cache_trim, daemon=True).start()
        with open(path, "rb") as f:
            return f.read()
    except Exception as e:
        log("小雅TTS 合成异常: %r" % (e,))
        return None


def tts_synth_audio(text, rate=1.0, engine="auto"):
    """服务端合成音频：小雅离线优先（auto/piper），失败或指定 edge 时走微软在线。
    返回 (bytes, mime)；全失败返回 (None, '')。"""
    if engine in ("auto", "piper"):
        data = tts_synth_piper_wav(text, rate)
        if data:
            return data, "audio/wav"
    if engine != "piper":
        data = tts_synth_mp3(text, rate)
        if data:
            return data, "audio/mpeg"
    return None, ""


def _tts_mci_play(path, gen, mtype="waveaudio"):
    """本机 MCI 播放（wav/mp3 通用），期间轮询 gen 防止被打断"""
    import ctypes
    winmm = ctypes.WinDLL("winmm")
    winmm.mciSendStringW('close tts', None, 0, 0)
    if winmm.mciSendStringW('open "%s" type %s alias tts' % (path, mtype), None, 0, 0) != 0:
        with _TTS_LOCK:
            _TTS["err"] = "音频播放器打开失败"
        return False
    winmm.mciSendStringW('play tts', None, 0, 0)
    while True:
        if _tts_aborted(gen):
            winmm.mciSendStringW('stop tts', None, 0, 0)
            winmm.mciSendStringW('close tts', None, 0, 0)
            return False
        buf = ctypes.create_unicode_buffer(64)
        winmm.mciSendStringW('status tts mode', buf, 64, 0)
        if buf.value != "playing":
            winmm.mciSendStringW('close tts', None, 0, 0)
            return True
        time.sleep(0.12)

def tts_synth_mp3(text, rate=1.0):
    """跨平台在线合成：微软神经网络语音 → mp3 字节（带缓存）；失败返回 None。
    电脑端(Windows)与云端(Linux)通用，供 /api/tts/audio 给手机 WebView 用 <audio> 播放。"""
    try:
        import hashlib
        key = hashlib.md5(("%s|%s" % (text, round(rate, 2))).encode("utf-8")).hexdigest()
        path = os.path.join(_tts_tmpdir(), "a" + key + ".mp3")
        if not os.path.exists(path) or os.path.getsize(path) < 200:
            import asyncio
            import edge_tts
            pct = int(round((rate - 1.0) * 100))

            async def _go():
                c = edge_tts.Communicate(text, "zh-CN-XiaoxiaoNeural",
                                         rate="%+d%%" % pct)
                await c.save(path)
            asyncio.run(_go())
        with open(path, "rb") as f:
            return f.read()
    except Exception as e:
        log("TTS synth 异常: %r" % (e,))
        return None


def _tts_play_sapi(text, sapi, gen):
    """引擎1：本机 SAPI5（进程内，需要系统装有语音库）"""
    try:
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        v = win32com.client.Dispatch("SAPI.SpVoice")
        v.Rate = sapi
        v.Volume = 100
        v.Speak(text, 1)  # SPF_ASYNC
        while True:
            if _tts_aborted(gen):
                try:
                    v.Speak("", 65)   # ASYNC+PURGE 立即停止
                    v.Skip("Sentence", 32767)
                except Exception:
                    pass
                return False
            try:
                st = v.Status.RunningState
            except Exception:
                st = 1
            if st == 1:  # SRPSDone 朗读完成
                return True
            time.sleep(0.1)
    except Exception as e:
        with _TTS_LOCK:
            _TTS["err"] = "本地语音不可用(%s)" % e.__class__.__name__
        log("TTS SAPI 异常: %r" % (e,))
        return False


def _tts_play_piper(text, rate, gen):
    """引擎：小雅离线女声（sherpa-onnx 本地合成 wav → 本机 MCI 播放，零流量）"""
    try:
        data = tts_synth_piper_wav(text, rate)
        if not data:
            return False
        path = os.path.join(_tts_tmpdir(), "piper_%d.wav" % (gen % 4))
        with open(path, "wb") as f:
            f.write(data)
        return _tts_mci_play(path, gen, "waveaudio")
    except Exception as e:
        with _TTS_LOCK:
            _TTS["err"] = "小雅语音不可用(%s)" % e.__class__.__name__
        log("TTS piper 异常: %r" % (e,))
        return False


def _tts_play_edge(text, rate, gen):
    """引擎：微软在线神经网络语音（联网合成 mp3）→ 本机 MCI 播放"""
    try:
        import hashlib
        key = hashlib.md5(("%s|%s" % (text, round(rate, 2))).encode("utf-8")).hexdigest()
        path = os.path.join(_tts_tmpdir(), key + ".mp3")
        if not os.path.exists(path):
            import asyncio
            import edge_tts
            pct = int(round((rate - 1.0) * 100))

            async def _go():
                c = edge_tts.Communicate(text, "zh-CN-XiaoxiaoNeural",
                                         rate="%+d%%" % pct)
                await c.save(path)
            asyncio.run(_go())
        return _tts_mci_play(path, gen, "mpegvideo")
    except Exception as e:
        with _TTS_LOCK:
            _TTS["err"] = "在线语音不可用(%s)" % e.__class__.__name__
        log("TTS edge 异常: %r" % (e,))
        return False


def _tts_play_ps(text, sapi, gen):
    """引擎3：PowerShell System.Speech 子进程兜底"""
    try:
        t = text.replace("'", "''").replace("`", "").replace("\r", " ").replace("\n", " ")
        script = ("Add-Type -AssemblyName System.Speech;"
                  "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer;"
                  "$s.Rate=%d;$s.Speak('%s');$s.Dispose()" % (sapi, t))
        with _TTS_LOCK:
            p = subprocess.Popen(
                ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-Command", script],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            _TTS["proc"] = p
        p.wait()
        return p.returncode == 0 and not _tts_aborted(gen)
    except Exception as e:
        with _TTS_LOCK:
            _TTS["err"] = "PowerShell 语音不可用(%s)" % e.__class__.__name__
        log("TTS PS 异常: %r" % (e,))
        return False


def _tts_seq(engine):
    """按设置排列桌面引擎尝试顺序（V8.0.10 朗读音色）"""
    e = str(engine or "auto").lower()
    seq = {
        "piper": ["piper", "edge", "sapi", "ps"],
        "sapi":  ["sapi", "piper", "edge", "ps"],
        "edge":  ["edge", "piper", "ps"],
    }.get(e, ["sapi", "piper", "edge", "ps"])   # auto / web：先系统，再小雅，再在线
    return seq


def _tts_run(gen, text, sapi, rate):
    t0 = time.time()
    with _TTS_LOCK:
        _TTS["playing"] = True
    try:
        seq = _tts_seq(CFG.settings.get("ttsEngine"))
        fns = {"sapi": lambda: _tts_play_sapi(text, sapi, gen),
               "piper": lambda: _tts_play_piper(text, rate, gen),
               "edge": lambda: _tts_play_edge(text, rate, gen),
               "ps": lambda: _tts_play_ps(text, sapi, gen)}
        for name in seq:
            if _tts_aborted(gen):
                return
            if name == "sapi" and not _tts_sapi_voices():
                continue
            if fns[name]():
                with _TTS_LOCK:
                    _TTS["engine"] = name
                log("TTS[%s] 完成 %.1fs" % (name, time.time() - t0))
                return
            if _tts_aborted(gen):
                return
            log("TTS[%s] 失败，尝试下一个引擎" % name)
        with _TTS_LOCK:
            if not _TTS["err"]:
                _TTS["err"] = "没有可用的语音引擎"
        log("TTS 全部引擎失败: %s" % text[:30])
    finally:
        with _TTS_LOCK:
            _TTS["playing"] = False


def _tts_kill():
    with _TTS_LOCK:
        p = _TTS["proc"]
        _TTS["gen"] += 1
        _TTS["proc"] = None
        _TTS["playing"] = False
    if p and p.poll() is None:
        try:
            p.kill()
        except Exception:
            pass
    if sys.platform == "win32":
        try:
            import ctypes
            w = ctypes.WinDLL("winmm")
            w.mciSendStringW('stop tts', None, 0, 0)
            w.mciSendStringW('close tts', None, 0, 0)
        except Exception:
            pass


def shutdown_server():
    """V8.1.8：彻底退出——主循环是裸 socket.accept()，HTTPD.shutdown() 对它无效，
    必须再关闭监听 socket 打破 accept 阻塞；并用 os._exit 兜底，确保任务管理器里
    进程一定消失（用户反馈「关了软件后台还在」）。"""
    global HTTPD
    # V8.1.8：写「用户主动退出」哨兵，源码模式下 supervisor(start.py) 见此文件不再自动重启
    try:
        with open(os.path.join(data_dir(), "quit.sentinel"), "w", encoding="utf-8") as f:
            f.write(str(int(time.time())))
    except Exception:
        pass
    try:
        STORE.save()
        CFG.save()
    except Exception:
        pass
    try:
        if TRAY:
            TRAY.stop()
    except Exception:
        pass
    # 注意：主循环用裸 socket.accept()，绝不能调 HTTPD.shutdown()——
    # BaseServer.shutdown() 会等 __is_shut_down 事件，而该事件只在 serve_forever() 里 set，
    # 我们没跑 serve_forever → shutdown() 永久阻塞（实测「关了还在」的真凶）。
    try:
        if HTTPD and getattr(HTTPD, "socket", None):
            HTTPD.socket.close()   # 打破主循环里阻塞的 accept()
    except Exception:
        pass
    # 兜底强制退出：给主线程 1.0 秒自然收尾（保存已完成），之后无论如何 os._exit，
    # 确保任务管理器里进程一定消失。
    def _force():
        time.sleep(1.0)
        try:
            os._exit(0)
        except Exception:
            pass
    threading.Thread(target=_force, daemon=True).start()


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


# ---------------------------------------------------------------- 单实例

SINGLE_PORT = 8920  # 固定端口：首个实例占用，后来的实例据此发现已运行的实例

# Windows 命名互斥体：比端口探测更可靠——从进程创建到退出全程由系统持有，
# 进程崩溃也会自动释放，彻底消除“绑定探测口→关闭→正式起服务”之间的空窗竞态
_MUTEX_NAME = "RebangHelper_SingleInstance"
_MUTEX_HOLDER = []   # 仅用于保住句柄不被回收


def _mutex_held():
    """创建互斥体；若已存在（其它实例持有）返回 True，本进程随即退出"""
    if os.name != "nt":
        return False
    try:
        import ctypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        h = k32.CreateMutexW(None, False, _MUTEX_NAME)
        if not h:
            return False
        _MUTEX_HOLDER.append(h)   # 句柄保持到进程退出
        return ctypes.get_last_error() == 183   # ERROR_ALREADY_EXISTS
    except Exception as e:
        log("单实例互斥体创建失败: %r" % (e,))
        return False


# 本机探测必须绕过系统/环境代理，否则开了代理的电脑会探测失败导致多开
_LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _probe_instance(port):
    """检查 127.0.0.1:port 上跑的是不是热榜助手；是则返回信息字典，否则 None"""
    try:
        with _LOCAL_OPENER.open(
                "http://127.0.0.1:%d/api/ping" % port, timeout=2) as r:
            d = json.loads(r.read().decode("utf-8"))
        if d.get("app") == APP_NAME:
            return d
    except Exception:
        pass
    return None


def focus_existing_window():
    """找到标题含软件名的可见窗口并置前（成功返回 True）。
    V8.0.4：只在「标题里的版本号等于当前版本」时才聚焦——
    桌面上如果还留着旧版窗口（V8.0.2 等），以前会被当成本程序的窗口聚焦过去，
    用户看到的就是「打开还是上一代的版本号码」，所以旧版窗口一律跳过。"""
    if os.name != "nt":
        return False
    try:
        import ctypes
        u = ctypes.windll.user32
        found = []          # [(hwnd, title)]
        CB = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_ssize_t, ctypes.c_ssize_t)

        def _cb(hwnd, _lp):
            try:
                if u.IsWindowVisible(hwnd):
                    n = u.GetWindowTextLengthW(hwnd)
                    if n:
                        buf = ctypes.create_unicode_buffer(n + 1)
                        u.GetWindowTextW(hwnd, buf, n + 1)
                        if APP_NAME in buf.value:
                            found.append((hwnd, buf.value))
            except Exception:
                pass
            return 1

        u.EnumWindows(CB(_cb), 0)
        if not found:
            return False

        def _ver_of(title):
            m = re.search(r"[Vv](\d+\.\d+(?:\.\d+)?)", title or "")
            return m.group(1) if m else ""

        cur = [(h, t) for h, t in found if _ver_of(t) == APP_VER]
        pick = cur[0] if cur else None
        if pick is None:
            # 没有当前版本的窗口：宁可开新窗口，也不聚焦旧版/其它程序的窗口
            log("跳过 %d 个非当前版本的窗口：%s"
                % (len(found), ", ".join(t[:28] for _, t in found[:4])))
            return False
        hwnd = pick[0]
        u.ShowWindow(hwnd, 9)  # SW_RESTORE：最小化则还原
        u.SetForegroundWindow(hwnd)
        return True
    except Exception as e:
        log("聚焦已有窗口失败: %r" % (e,))
    return False


def _port_in_use(port):
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", port))
        return False
    except OSError:
        return True
    finally:
        try:
            s.close()
        except Exception:
            pass


def _kill_stale_instance():
    """V7.3/M5.6：运行中的是「旧版本」实例 → 自动关闭它（同版本返回 False，交给唤醒逻辑）。
    顺序：礼貌调用旧实例 /api/quit → 等端口释放 → 兜底按端口找 PID 强杀。"""
    try:
        with _LOCAL_OPENER.open(
                "http://127.0.0.1:%d/api/ping" % SINGLE_PORT, timeout=4) as r:
            j = json.loads(r.read().decode("utf-8", "ignore"))
        if str(j.get("ver") or "") == APP_VER:
            return False   # 同版本：不关，走正常「唤醒窗口」
    except Exception:
        return False       # ping 不通（可能不是本程序占用）：不乱杀
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:%d/api/quit" % SINGLE_PORT, data=b"{}", method="POST")
        _LOCAL_OPENER.open(req, timeout=4)
    except Exception:
        pass
    for _ in range(20):            # 最多等 10 秒
        time.sleep(0.5)
        if not _port_in_use(SINGLE_PORT):
            return True
    try:                            # 兜底：netstat 找监听 PID 强杀
        import subprocess
        out = subprocess.check_output(["netstat", "-ano"], timeout=10,
                                      **_sub_hidden()).decode("gbk", "ignore")
        pids = set()
        for ln in out.splitlines():
            if (":%d " % SINGLE_PORT) in ln and "LISTENING" in ln:
                p = ln.rsplit(None, 1)[-1]
                if p.isdigit():
                    pids.add(p)
        for p in pids:
            subprocess.check_call(["taskkill", "/F", "/PID", p],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  **_sub_hidden())
    except Exception:
        pass
    for _ in range(10):
        time.sleep(0.5)
        if not _port_in_use(SINGLE_PORT):
            return True
    return False


def acquire_port():
    """端口分配 + 单实例守卫：
    1. 环境变量指定端口 → 直接用（云端/调试场景）
    2. 固定端口空闲 → 占用（首个实例）
    3. 固定端口被本程序占用 → 唤起已有实例的窗口后退出（防止多开）
    4. 固定端口被其他程序占用 → 随机端口兜底（不影响使用）
    """
    env = os.environ.get("REBANG_PORT") or os.environ.get("PORT")
    if env:
        return int(env)
    # 互斥体守卫：旧版本实例 → 自动关闭后本次接管；同版本 → 唤醒窗口后退出
    if _mutex_held():
        info = _probe_instance(SINGLE_PORT)
        if not info:
            # V8.0.4：可能是「另一个实例刚双击、还在解压/初始化，没开始监听」。
            # 以前这里直接 sys.exit(0)，用户连点两下图标就会出现「两次都没反应 / 闪退」。
            # 现在等它就绪（最多 8 秒），再唤出它的窗口。
            log("检测到已有实例的互斥体，等待它启动完成…")
            for _ in range(120):        # V8.0.14：62MB 单文件解压可能要 30 秒以上，等足 60 秒
                time.sleep(0.5)
                info = _probe_instance(SINGLE_PORT)
                if info:
                    break
            if not info:
                log("互斥体存在但 8 秒内没有实例监听端口，本次接管启动")
                info = None
        if info and _kill_stale_instance():
            log("检测到旧版本实例，已自动关闭，本次启动接管")
        elif info:
            shown = False
            try:
                _LOCAL_OPENER.open(
                    "http://127.0.0.1:%d/api/show" % SINGLE_PORT, timeout=4)
                shown = True
            except Exception:
                pass
            if not shown:
                shown = focus_existing_window()
            if not shown:
                # V8.0.4：已有实例在跑却唤不出窗口 → 直接给它开一个新窗口，
                # 绝不让用户看到「双击图标什么都没发生」。
                log("唤醒已有实例失败，改为直接打开窗口")
                try:
                    open_window("http://127.0.0.1:%d/" % SINGLE_PORT)
                    shown = True
                except Exception:
                    pass
            log("单实例守卫：已有实例在运行，本次启动退出（shown=%s）" % shown)
            sys.exit(0)
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", SINGLE_PORT))
        return SINGLE_PORT  # 绑定成功 = 我是首个实例
    except OSError:
        pass
    finally:
        try:
            s.close()
        except Exception:
            pass
    # 绑定失败：看端口上是不是已经在跑热榜助手
    if _probe_instance(SINGLE_PORT):
        if _kill_stale_instance():
            log("检测到旧版本实例，已自动关闭，重试固定端口")
            s2 = socket.socket()
            try:
                s2.bind(("127.0.0.1", SINGLE_PORT))
                return SINGLE_PORT   # 旧实例已让位，本次成为首个实例
            except OSError:
                pass
            finally:
                try:
                    s2.close()
                except Exception:
                    pass
            return free_port()
        try:
            _LOCAL_OPENER.open(
                "http://127.0.0.1:%d/api/show" % SINGLE_PORT, timeout=4)
        except Exception:
            # V8.0.4：/api/show 没响应时别静默退出，用户会以为程序坏了
            if not focus_existing_window():
                try:
                    open_window("http://127.0.0.1:%d/" % SINGLE_PORT)
                except Exception:
                    pass
        log("检测到已有实例在运行，本次启动退出")
        sys.exit(0)
    return free_port()


def _edge_chrome_paths():
    """V8.0.2：Edge / Chrome 可执行文件位置（常见目录 + 注册表 App Paths 兜底）"""
    cands = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%LocalAppData%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LocalAppData%\Google\Chrome\Application\chrome.exe"),
    ]
    try:
        import winreg
        for key in (r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe",
                    r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe",
                    r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe"):
            for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(root, key) as k:
                        p = winreg.QueryValue(k, None)
                        if p:
                            cands.append(p)
                except Exception:
                    pass
    except Exception:
        pass
    out = []
    for c in cands:
        if c and os.path.exists(c) and c not in out:
            out.append(c)
    return out


def _profile_dir():
    """V8.0.4：独立窗口的浏览器用户目录。data 目录不可写时退回临时目录，
    避免 Edge 拿到一个写不进去的 --user-data-dir 直接闪退（表现为「双击没反应」）。"""
    cands = [os.path.join(data_dir(), "独立窗口"),
             os.path.join(os.environ.get("TEMP") or os.path.expanduser("~"),
                          "rebang_win_profile")]
    for p in cands:
        try:
            os.makedirs(p, exist_ok=True)
            probe = os.path.join(p, ".rebang_w")
            with open(probe, "w", encoding="utf-8") as f:
                f.write("1")
            os.remove(probe)
            return p
        except Exception as e:
            log("窗口用户目录不可用(%s): %r" % (p, e))
    return ""


def _spawn_ok(exe, args, wait=1.3):
    """启动浏览器并确认它没有立刻退出。
    V8.0.4：以前只要 Popen 不抛异常就当成功，浏览器随后闪退时窗口会「凭空消失」，
    用户看到的就是打不开 / 打开了别的东西。现在等一小会儿看进程是否还活着。"""
    try:
        p = subprocess.Popen([exe] + args, close_fds=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        log("启动失败 %s: %r" % (os.path.basename(exe), e))
        return False
    t0 = time.time()
    while time.time() - t0 < wait:
        if p.poll() is not None:
            log("浏览器进程提前退出(%s, code=%s)，换下一个方案"
                % (os.path.basename(exe), p.returncode))
            return False
        time.sleep(0.12)
    return True


def _default_browser_kind():
    """V8.0.6：读 Windows 的默认浏览器（https 关联），返回 'chrome'/'edge'/''。
    用户选「日常浏览器」时优先用它，没有再用 Edge 兜底。"""
    if os.name != "nt":
        return ""
    try:
        import winreg
        key = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            prog = str(winreg.QueryValueEx(k, "ProgId")[0] or "")
        low = prog.lower()
        if "chrome" in low:
            return "chrome"
        if "edge" in low or "msedge" in low:
            return "edge"
    except Exception:
        pass
    return ""


def _browser_exe(kind):
    """V8.0.6：按名称定位浏览器 exe。edge/chrome 走 _edge_chrome_paths，
    custom 用用户在设置里填的路径。找不到返回空串。"""
    if kind == "custom":
        p = str(CFG.settings.get("extBrowserPath") or "").strip().strip('"')
        return p if p and os.path.exists(p) else ""
    want = {"edge": "msedge.exe", "chrome": "chrome.exe"}.get(kind)
    if not want:
        return ""
    for p in _edge_chrome_paths():
        if os.path.basename(p).lower() == want:
            return p
    return ""


def _spawn_app_window(url):
    """V8.1.14 启动优化：只开一个独立窗口。

    旧版对「每个浏览器 × 4 套参数」逐个试，还等 1.3 秒看进程是否退出；
    Edge 把 URL 交给已有实例时退出码是 0（正常），旧逻辑却当成失败继续试，
    于是连开好几个窗口——用户看到的「闪好几个框」就是这个。
    现在只选一个浏览器、只发一次启动命令，不再轮询等待。
    """
    # 保持原行为：主窗口固定优先 Edge（extBrowser 只管外链），避免升级后窗口换浏览器
    exe = _browser_exe("edge") or _browser_exe("chrome") or (_edge_chrome_paths() or [""])[0]
    if not exe:
        return False
    base = ["--window-size=1320,880", "--no-first-run", "--no-default-browser-check",
            "--disable-features=Translate,msEdgeSidebarV2,msFeedScreenshot",
            "--disable-background-networking"]
    prof = _profile_dir()
    plans = []
    if prof:
        plans.append(["--user-data-dir=" + prof, "--app=" + url] + base)
    plans.append(["--app=" + url] + base)
    for args in plans:
        try:
            subprocess.Popen([exe] + args, close_fds=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             **_sub_hidden())
            log("已用独立窗口打开：%s" % os.path.basename(exe))
            return True
        except Exception as e:
            log("启动独立窗口失败 %s: %r" % (os.path.basename(exe), e))
    return False


def open_external(url):
    """V8.0.7：按设置用「用户选定的浏览器」打开外链（点新闻源「更多」等）。
    关键点：不带 --user-data-dir、不带 --app —— 直接把 URL 交给浏览器，
    打开的就是用户日常那个带插件、带书签、带登录状态的正常环境。
    daily=本机默认浏览器(Chrome/Edge 正常 profile) → sys=系统默认 → app=隔离独立窗口。
    返回 True 表示已交给浏览器（浏览器接管既有实例时进程会立刻退出，属正常）。"""
    mode = str(CFG.settings.get("extBrowser") or "daily")
    if mode == "app":
        if _spawn_app_window(url):
            return True
        log("独立窗口打不开，退回系统默认浏览器")
        try:
            import webbrowser
            return bool(webbrowser.open(url))
        except Exception:
            return False
    order = []
    if mode == "daily":
        # 先试 Windows 默认浏览器（若为 Chrome/Edge），再用其余已装浏览器兜底
        dk = _default_browser_kind()
        first = _browser_exe(dk) if dk else ""
        order = ([first] if first else []) + \
                [p for p in _edge_chrome_paths() if p != first]
    elif mode in ("edge", "chrome", "custom"):
        exe = _browser_exe(mode)
        order = [exe] if exe else []
    for exe in order:
        try:
            subprocess.Popen([exe, url], close_fds=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             **_sub_hidden())
            log("已用日常浏览器打开：%s" % os.path.basename(exe))
            return True
        except Exception as e:
            log("启动浏览器失败 %s: %r" % (exe, e))
    if mode in ("daily", "sys"):
        try:
            import webbrowser
            if webbrowser.open(url):
                log("已用系统默认浏览器打开")
                return True
        except Exception as e:
            log("系统默认浏览器打开失败: %r" % (e,))
    return False


def open_window(url):
    """V8.0.7：主窗口默认「独立窗口」（隔离 --app，像普通软件一样，V8.0.4 行为）。
    只有 设置→常规→窗口形式 明确选了「默认浏览器」时才进浏览器
    （进哪个浏览器由「用哪个浏览器打开」extBrowser 决定）。
    extBrowser 只管外链跳转（/api/openurl）。"""
    if os.environ.get("REBANG_NO_BROWSER"):
        return True
    if str(CFG.settings.get("openMode") or "app") == "browser":
        if open_external(url):
            return True
        log("浏览器方式打不开，退回隔离独立窗口")
    if _spawn_app_window(url):
        return True
    log("独立窗口所有方案都失败，退回默认浏览器")
    try:
        import webbrowser
        webbrowser.open(url)
        return True
    except Exception:
        return False


def start_tray(url):
    global TRAY
    if os.environ.get("REBANG_NO_TRAY") or CFG.settings.get("closeAction") != "tray":
        return
    try:
        from tray import Tray
        icon = None
        for cand in (os.path.join(exe_dir(), "icon.ico"),
                     os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico"),
                     os.path.join(getattr(sys, "_MEIPASS", ""), "icon.ico")):
            if cand and os.path.exists(cand):
                icon = cand
                break
        TRAY = Tray("%s V%s · 作者：%s" % (APP_NAME, APP_VER, AUTHOR),
                    lambda: open_window(url),
                    lambda: threading.Thread(target=lambda: refresh_many(
                        [s for s in CFG.sources if s["enabled"]], force=True), daemon=True).start(),
                    shutdown_server, icon)
        if not TRAY.start():
            TRAY = None
            log("托盘创建失败，关闭窗口将直接退出")
    except Exception as e:
        TRAY = None
        log("托盘异常: %r" % (e,))


ICON_PNG = base64.b64decode(
    b"iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAYAAACqaXHeAAAemklEQVR42o2bebTdRZXvP7vqd6Y7Zx4ISZhJSAKi"
    b"DEZbwiDYooAKtAOoKIrd0IrPbh62jYC8xomnT/EpDu2Eiib6EASFVhsHRJqhwQARJBBC5uTm5s5n+lXt90fVb7j0"
    b"emu9u1ZWzj3n3F9V7fG7v3uX8JIfXb/eyoUXOgS6d997JpPNt8lU5zVMtRdLx9XFKzgHKiCCokj4y/AAI2AMSHzL"
    b"e5TwKwawgPrwXVEwGh6lPvyBZs8xQPyeavawsJ56MIJaEPHhuaIoDgxoPWlRS3ZKX+WBbl/f+vqrL74LEdX1F1i5"
    b"cIMrn1fyg4Nw7bUi11/vmxtuX5eMta5LxtunMOVgrAmtNurD5tR7RABJ4ibjBsUSPtDi6argfXgtUQi5wCQKRcJ3"
    b"wi5AXXgv/57GP/RBaBDWMQomvicKOMCHbdUtDNSg1+KHGn/sDvbfUF/33l+oIqCIhAdJELAK110ncv31vv31226o"
    b"TnT+mb3T+OFxRfEqxog1ItnBojYQO1ND1sbz+/hNE/atGrRuXir38J4aCM924TPV/FAqcT018dwanxOEJUZRUUQU"
    b"FQfqEASPU7xTxImZ1yMs7iXt6/185ZwP/zf9uDdcpyoiKgrC+vVG/uZC1/76j26pjvjLeHa78x6kYq2iiClpw8fD"
    b"Zu+JIHH7RFMOm7YgJmiJaPYS/z6zBglazwUgLmjWB+uIZ86VjpHCQvDBnUxwCTWKikdUwzMyi/AedakjUcyKebbb"
    b"1/uDyjkfvIgNFxou2OAl8/nW12+7pjYmn/BPbetiNJFaImEzPijcxt34TDsmHgBEDUrUskaTFsnjRNi1B3HB8PMN"
    b"xk1nWjYU31eANHpKfI6h5AYutyDEx+fITKfGofggXO/x4rt21fxKp1b7n7XzPvwPun59cLSpH9z9ivqukYfM5mHn"
    b"u85KxUgIQoooqPqo6XjQXPultXJXKDSlqkj2JdUgsNwNfDRxk3sSMYgFecWAWI4d6uOhNbceMpcQLQ6b7U1KrieC"
    b"+q5SxZkjZifpvAWnVdZdel+CCJXhA/9iDjjxzotUbeHqYlDVGNUlnM+Y8LExwdxygfug8VyLFMEqC3jWRjfIgqKJ"
    b"H8eYgi+EKVGQthRztJtbiooiMwKqR3BB8CKINTH2kLuEVIxomgqj04juvFFV10rnuz89ybw48oBsHxcxUWG+tIvE"
    b"QFeRdor21MD6oJjpNtgEGknwM68YVdQoOIWOg0Y1uIMJatRmM2i7Xo3mn6U0EOOjBqXQpnq024FaBWwmuKhRExST"
    b"CVDFleKUR9ShJsag3IKC22jFKIt76MxZdGaiI5Pvsm1jvMdhYxg30feMQOrxswbwy+eTPLkNMIjvkp5wOLJ3gmTX"
    b"KL5RAedQ78A53Kw+dNlC7KYXkU4XfIpaSF9+JLJnP8kLu6EqSMVAJYFOC28VdQ6MICJI1eIbFdyqwzAvbMe0piGR"
    b"IuO0W+EwCl5DfBFrUGvQSg16+pF2E6Pd6JLBXQQQpx4VmzQnLk4k1dcz1QExJrirL/xYwe3ZT/e1q6i96XTaV3+F"
    b"+tYxpgegetl5dH//CHrzXSRz5kBi0EqCjIziTz2W5PwzSK/+Akl/L7p4Dh1x1C89D39gjO537sD01pHhA8j2XaRn"
    b"rsWuOQrb08B3U9yLO0jW30G6bCHJRW+l8/0fUn/oEXT2QFClT3GrVqFDQ0i1Co0GVGtoby92/jxk1mxIanQ3P43c"
    b"+mVMbwP1PndNr96YZgcq9pREpt1CuimCCj4GFGOh1SY9bBH22ndS66livKP60YuYfuwZqisPwapiT1iNfu5g0h3D"
    b"mO/fh3FKOtDA99cQr6R1Q/foJdQuOIu6TWjt3IMkltqV78R5T+v2e0k2PYucdCyycAEHfvcf9Kw6iuraE0j/z110"
    b"raGiirOG7lAfUrUkrQ7dZov0lDOoLTkowDCvJCZ47/SO3aSPbiLdsQP7zJMMJCa4JSE9agwHdD3Sai+016396xvo"
    b"KKKKiAG1wbfwtJqTTIuH3jrJ7EHG//g4U/c9CLUa9cMOZvK5bfhqQnXloaS/exTdP4b7xCXUjlsJ6qmcejJjn/tX"
    b"mrt20fvyY9l54xdob3yKgb86mb1f+wH2Z7+hNtALa4/Hd9uM/8O1VJYtIZk/l/bsAXrOeyN4R3XNauyp63CrV6N/"
    b"fopkYoyJO+5l/O57mf7J7Yx+41vYo4+kunABwx+5EnPvT6lseZKGH8XMHShlhyx+CFhFrCYJqYtBRAqEpR6tWBrj"
    b"06Q3/4ju5W+m5/Bl0GrRr5bu8zsAYeobP6Zn5RHw7nPRtIsRw8gnvsrAlRfROOpQdn7yFgbf+kZ6z1iLN8JBH/sg"
    b"kiR4Y1hw6Vvxf3Ui6U1fx6Qp1XlLWPzz20IyHB2ledevca2UgdNexb4776GxaAF9J7yMdk8fxjkGr7gEs+zQADdU"
    b"0aE5ILD4f90UAq9N0LED+NtuwbSnYw2iqBEgRQiZzUiWSzQN+R4XTGaySbp2BYP3fY3B818HKPUTj2X6lGMZuuwC"
    b"VKE+e4DanEFUBNeZxiaGoSlHMtADwMCao/EDfUxs3MT2t13O+Oat7Ln733nx3Pcysfl52gfG8FNNqFZJR8fZ9o4r"
    b"GP/9g5ihIXq3bMY8sREVg/m3f4fHnggH7Xah02F66z6mdx5gYus+Jrbuw3dTACa27GH0sc2MPr6ZicefRccmQ22A"
    b"xuKJHISBkoSU52LKDjlbvEIlofPnLYx89pvUT1zJ4GtOYuTKf8HuGaFz3Eoqc2fT+4/vYfrJZ+ifnib9m9PpPrsP"
    b"3TdCZdFC1HWpnX0K4089TbVaZe4V76bnZavgZavoHL6UdqOOm9hGtWJQ50nqVea9+bWYZUvQbhezcD7JiiMB6Jk1"
    b"QLJwLjkynTWAffD3dH71K1SU9tgY9mNX07N6Nc3bvofduxu1lmoDZOkgqu1wLgKAyqG1OpJQzsbSNqYYUZBKQmN0"
    b"EnfoPBrLlyAiDBxyEH2fuxo/dzY7rvsSlZFJzMHzMMetYnDtCYw+fye9rzspBCaxDH/0s1SrPfh1r6D/1JOZ+Mvz"
    b"jD30J+oL5iPb95Ns3w0VE/J9pUL7mGPoGRoKKbXVgoMOwntFR0aQejVE8NEJ/DsuoefolfS8tJRXx/wb/8eM91xn"
    b"Cve/P06iLTSD5ib8U5Qkg5rlml4lYH9nBLvmKFrVCge++iOSxzaTPr2Fzjd/Sv/9G+npHyTdtZ99v7gPN94k+beH"
    b"6Jy4itZDjzP7xOMYVEvlwScZ27sbfc2J1JcuDiadOrp79lN5eCMWjxqhs2+Ysff9PXLtf2fgjHV0Vq2g//BDaW/d"
    b"ipk4AH2NAOq6HSZvuxO3bCN4F/aZpgy+4bXUFi5g+Cd34PePoEkCgJ0cYdb0JNpfCfVYXjqHMycSCw/1PiI2zYuK"
    b"ZLLN1H0PI8sXYh54goHL387k8CiNB56kcduncL99BNn0HAMnH8/4d+5gqOk58OGbqL3ldDjhWEwtwSwaYvBv3wbW"
    b"cOCWDcieYfre9Sb61p1I9/4/4A2YwX7qQ0Ms/c0dYKu4Tpv6e9+N1Ou07/0VDe2is2ehqpiGpX/Xc3RefALBod02"
    b"7QMTuJevQhctpPLgL6nt34arVUMm6q1iDp4dsqAhIEr1kUewJKHekBxFqpiAiZod0hVLmfXx9+DTlEnnkSOWMuuw"
    b"g5n89UOQptTOP5P977mGgekW8658J53Ot5n38FN05s9CRPCNGnr526msOYZ9P7id6kOPUj35eCoD/XSbTbrPbUHe"
    b"8gZMbz9Tm7fSen4bnT/+B/bYo5h/3huYemwj2u1Q+cynkUUH0d6zFz2wH7t8Dg2G8LYCb76YuqkiBx9G6j3V2Q3q"
    b"S5YXEFw93qXhpWRMlA9YxyhJVonmNBYRLHhP2wqdbTuZ+ubtDO4eY/qeB2DtapL9U0x95y78K4+h0eoy9bWfIG9a"
    b"hx0dpTLQQ2vLdtIXd9DaO4KfN4up7/yY2g/upHrmq5GL3kJ7bJypb/+IOX0Vmj+9i/Ef3o5MjlGtwJDr0F08h4mn"
    b"nqH7+S9QPfJwmi3Fb/wzzR9vYHbFoy5F8KR7RmlvPUBlzbH4LduY/MXPGBofRhv9aLsTUqSVQJbkBVWWBQTUIP6q"
    b"LyvTgUmJZFGAStbS3rWXsZFhBgcHqR+0gOltu2lPNRk69GDao6N0xsYYOGwp7bFxJveNMHjQApKhHqZ37KY53WRg"
    b"Vi+j+4epVy39hy+lPXyAseERHJ6hOX00ls5FOx2k24LeGlQqIErzhd20R5sMHjqHtNVhYsd+xAj9iwdIFsxCfQpW"
    b"kHabyWf30EwDN9E/r0p9+bzweZbuIl8wA+YLULOQGMRd9WWVpgef5jVAsAAXcqYHEotqiiQ2WIh3iDGhNE67wbeM"
    b"CXHEdwODpA5NQpWHJZhhEvAGVqFqQk6XjDtwMU0pUglFj6Khesz4Qe8DVrEFYJPEgOtCJYAf322HYkoIeEY0J27C"
    b"awm/Vy0klqSoxSMSVAIOEEHVh5iQhmiradiASKi+cV3Eu0jyprmEvXbBeCT1+CTjNHyoFo1HRUOJnRObJfIzM1fV"
    b"AM4wsQDUyAdKQZQAdD2amFDCuyj8yBcoLkZ9Sr4fLEFFEGNIAoeWAN24aAAMIWea6C4ZKSkxg3jEu1hmGsSnaEZV"
    b"mUhUxBpcyloQFzSc1efRNMWnkAawQq0e1jdRCCYDMDmFW0rXHhFfMFZGcpZac4Ilo+l9yQWiMMWT5OIRCQRFibEO"
    b"7E2oFbCKShIKJu8iyRlYX82oKpuZWcQSoojxcTEXeXsJbtBqoeqgkqBDg+iCQ8AmmOeeiXg9I1YDYapldtRkZGgg"
    b"VdCYx6SgyXNyNML8jIHKlBSeQeYCEQG+lOjTgvPXMm0tGRcfILTaDE36EExNIeGioeHytKR9PfhDjkGWLIXFy5D5"
    b"izCN/vDNm/8Zs3c7mhgERSp1qFRDPDAZSvM5MaKqoTkiEsnYGdgw7FkyK8gsUfLXiUb/RCO9nInCuyJ9xPSYU9sZ"
    b"veSjmefFhYuW4uOmfNGxEQUr6MQ4/vwLSNacVGp7pOF50xPo5H782tOQJYfhp8fhiT9i9u6Ger0gVqMlKIqIi92l"
    b"yFFKqXdhfO4uoooaX6LjTSyGtGBRVSXGgNCCCnEgkIy5S2RMa5Za8sjqgBQ10ZKsFlZkJOf/xCaw/nt0nvxPzFnn"
    b"YgfnIOqg0oNOjMLIXjhiDXLIKsQm+FWvxH/rhkCJGQs4xGQtOZcrRDKfN6WOVIZvIv0emOhoqaSggglazlzOlIoi"
    b"cs2H8/u4SEZvl6npNPzLrEHSkitIYXHOQ38vdtc2dON/IkkdSWpQCYUOI3sxqvDVG/F/+zrSDV/G9g7BgiWQNoNQ"
    b"sw4QaQyqWYR3YFxUTAyuxoC1qI0KEh9dwuUBOdEsMsY8mzUwQgSOXR+NwdBIWMT6wAj7Lrg0Sjjvs0XTjN2d3F9B"
    b"rYXRUdIT11J5z4cwlRrdvdsQ9STzDkaHdyHVBDt3Dlp30JmIAdeFQxuHaFhTK9WcTs9TXf6/KWWMTFkREeaYIDRX"
    b"TZ5dKHHzWarR6NdalmwMdNPj4DpBIJoGeltjby7L1+WgYww6dgC3cjX2XVdgKjXcyG78P30A/cm3A4W9dzsSyVV6"
    b"eqB/KJh9Iog4TNpENcUtWIK0xkPay7RqZjZdBIeXYCUSMUqeQC1RuZDk7awMCWYJ15SjqY+BJriBJopfewLy9LOY"
    b"/SOB2p6RCmOXRwOKlG4X35rCrTuN5JwLEZPQ3fJn9ObrqQ7U8ZufJP3CP2HGdyMDA2h3GnwHdj2P2/wnaE9BAq5e"
    b"Qde8FjnmFNyv/xW757nc6lBFjC2yjinF7gxlmtiFMjEVismOGc20zAv6KFkicFFBrIVOG794Nvb8N6PHrYB2EyoG"
    b"Eg28vQ3dHEksYgWmxnAVwb/1YirnvR0xCZ0H7oXP/COVhoUlizGze0l2PY0xXbQ7iU8sfuEymB5Fv/FR5LmHQwps"
    b"dqAxG+kZQjVBu81wEGtj7zICICllKwLZq7G7FfoOUUG4mAbz9lGpTZUBGiJNXvIzzQTk2jGoZAtKgdjak3jt4Fav"
    b"wZ59IXbuAvz0BOkPb8HcdyfJ4oVoLYHpCeipg0lxcxcja9+AWXES2BgYXQu/6Q+4R+7EbN2E//lXSDf9nsoT9+BX"
    b"HI+2p7DdJlR74uHjnsspMevVmthANdmhPYloqRGChsCWpTYtQVbjZxxQsvRCGuCuKtJpo2kbrVrcIcuRdWdSOfpY"
    b"FOg88CvY8A2SiWF07WtwCw8Ovjq8A9n2F9zxp2DP/TsQg994P7r5ccRWkRUnYFafjq54Ne6eL2I33Y/Z+SR+9cmw"
    b"7n3o1DDuD9/FdtuxCMva88FqNYPeEmOjxNmFiGKT2NTPxFbk+hhNA6hxpehRLi4kBCif4n0LP282euRRmJe/kmTJ"
    b"chToPvkI/vZbsc9sJFm8GL90KZx9MXbp0QE6feMaWHoU9rwr8Lu24G6+CkMKa9bC9o3w06+QrjgJe9kN2Nd/GDd1"
    b"ALvnWfxYG1MZgOldMNlE66VWfLa/PA5IQffnrfkAhpI8IPgsDoTCQUowFrSAkvh87gcDkrZwiw9F3nEpZnB26K12"
    b"mnR/+3P0tz/HPPcXqv29yIqVqLEwNRIQm/e4jb+HTY9gr70VnTiA+8xl2Fe9Hjnn/fjtm9GaYNhPsmcT6Rc/RHL1"
    b"t5B1l+B/fA3J+FbS2z+JTO/FJG00GQpnyH08erRIaQKlnO1CwZLkAxAz2tw+bz+LD02TQKj6PMXkOd8AExPoi8/h"
    b"t9+H/ulhdPMz2OYEZqgXDlmCVutopx1QYBZnjIEH74GVL0cG55Le+knMca+C8z+I++QlmO1/RhbOgTmz4MhDsM8+"
    b"R/q7DSSnX4SfuwwqnqS1F3orUOsJFWVEiKqKGJPXL5INbdgso/lQ3pusL6ClOR7vc1QY6vfYxiYj0IOPharYIZUK"
    b"MrwPf9N1GPVIvQ5zZiG1BbhFC+HstyGVGpp20J/dimwdhaQS/n7fi8gpbwobfv4xOOtidP1nSMaeQ1avRLWTp1NZ"
    b"NAt57iE47R0w7xDY8xQMzIo1iQuRXrVk8i4EPXRG8ZNbfLToJD+89xG3l0w9wsd83kFNtIASePIpDM7G9tZCANXQ"
    b"VGFiDD80l2TpUblLuvnz4fkninztu0jPQEBpfXXkzi9BTwWWLsW7VoDeJsLcmkGSNBym0hNH9WLwzYcwSoyP+EiO"
    b"FOM4oSArSBUJfQEtUqBIjuYyrDwDXubjMT4HTYoPcaC/D+nvD7B19ABmwiNpN7hT2oSkEUiPSGAIArU6OronxITB"
    b"QUQnAgLUbgFvjSJiQ9wZmh/EPrYnYo6MJtM84qn4SMKUOI2scJsxveJjnJTSfF5eKrpSoRPZDVXEBIIjTzNGEPF4"
    b"C7zrcsz7r0Yu+xi8/i3QbYbpEjHRqkzM0ym4NCy1cBm66aGwxnFnoG4qEhVlU40jAd02suavg9a3PQU9jRI7VKoK"
    b"k1KhZmLBVAZHme1KiF9Gs+mKiIwCsorfs+WxvliUaBoLnWzkJNJcjd7IDAE9vaEflwtbi4otm/MBeMUZ8JdH8c//"
    b"CfOKc/FHnIRO7MohtVgJdfz4XvwxZ2EPP4n04buRsR1Qa6DeBWVkbmtKhzUu0HzZmTKrwIGkuZWY/GDxg3CoKMG8"
    b"OvQFK6SuCJSUZgCdK5CX68aBxZk/OQkaPzArX4W87JXwzevRiRHsmz+BP/5NIeu0x9HOBM4kuJPeTXLmR9D2NHr/"
    b"rUi1A2k7KqJMcpQaH1KaRDWmZFmusOyABF3A0s4VvqK+oApVQ51jC3o5YxDUmMiyaMkcM04pxasrRueykjjOACkg"
    b"JkHO/gB8/v34my5H3vNxktP/Hj31fejw86GPOO8IwOIn9yN9c7BvuxY/+gLm4e8i6TRU6oEeF0UlzfcdOlzM4C1U"
    b"XGz7mawNFqtBsXEUt5jly8ZPi0OVmgtZGhSPmJBuqFSRmFSkWg8pqFaJATY25pMkCKtazWepqffCQQux+/fjP30p"
    b"6ctOg5POwiw6NHjPo79BH7gLv+VP2Ku/iV20El20Ej+4BL3n45i0GTlDNyNgi4koNrPaSMz8V0rMxC+UB5NNwbJq"
    b"NpGJD1MVJhOgIq4bntNu4fftRJYeBSh+5wvYahUd2Y1220ilim9Po2N7Mcbgd72IzA8H1D1bkfYkctA87GAv/ulf"
    b"oY/fjVbr4FK8EZK+OqbSwe99AeYvRzvjmMVrcGddh//l9WESzNqYCaK/x3RNKZvkHEfGWgPiP3iVIklOKGZEY6Cm"
    b"3cyMULXQbuKGerDXfB6/6RH0O5/CdDr4Zhvt6QsLd8cxgz0wPoE3DbReB9fEVtpIvYY70ITGAFiDuFHMYCWWtC5Y"
    b"iTfo1Ch+9TmYMz6A/vLzmKf/gBu18P7PYpevge4kVPpwz/8Wc/9NSDUp4pcpC0KKIJiP9AcSFTUkmXkoRXtcI7sj"
    b"cZgxn+t1KVKvYbZswT3wS5K1r8VfcSPseTFweZ12MPWeRl5gmXYzgKVqDeo1QDGpg1Yr8AWNOppY8BorNclDhj36"
    b"VLTbQV94GpkzgE1HcV+8AvehL2GXrQmKXX4y/LEP/ESsUCXu2ZeqoTLHGSfQo0skM7m0rIMaB6dsad45jpioF2TW"
    b"XPjqF+mOjWFPez0cfCT/vz/6/3hNUaLke/W7tuBu/wwVtx9NBuCgWVg5gPvSh3Dv/RRm+Srcb76NnRqG2X1h0DI/"
    b"j4kQRouGT2miPTSCLOKvuFJJkiJNqA+0X9b4KKPBfKzCQHMS/+IWfG8vWqsGOjxaipgidEpMSdlwkgqlNlepXycS"
    b"66TY5rIg3XHs3CosmltQdtbC3jH87km0ZwCpTWIOnV8UOlIieUVnUGPhTkM2pW4BS1J0TiQPdmrLIMcU2hITDulT"
    b"6G1gVh6NmZpA0g6alA+UXWCguDNgYnCNxVVOtSGhD2g1H4uXjOBszEEb1bCescXY/eJBzNweJG2j/fNLAi0LIDzP"
    b"KPl6WepTE9M7SpJVenmxoHFoOasRKBUc4maOoauH3gZqai+pE8KonWa1ufh88lutlkblSwy0jYIQH4URcbtzYcih"
    b"sKlgpXUL0hMKMGtzDUuMAaGJ5SMXGOKamOLKjsbLG4mr2k7F+6o3RSdY4shsPjOeAaBYD5RNDE1z/i13ndgRznwN"
    b"SqlWiw4upQnv8IjS90wETSYbYdcih8dxOcWHHoUpbmVprBCNSGB/cgUW9zBC6aQ4TdqGWrIz9PadhnZR1lZOA/Eh"
    b"Lr+cJFm7S9LYhXEFe2R90K4tXWDI6gob40u8bqMmG1Ii37yUBEfE95JdvIgoLu/+4oL15M9xcR5A8ggfagQX1y61"
    b"9YJANHCh1d3GV+zPQhs89UGbWTPB56+LIFhmjB2YLpIJonTRKdug5GMprnT5xxU9/ExztghOGBMobhvyd3CLtBBQ"
    b"3vjU3FUkQnYkLRCrKW6UiDDjKp8IHmtUbc8fjFt08HddN3WkqSluZmSNxuzpsRdHWiyiPp+5Uyt52ZrV30XhowUo"
    b"SYLGMn8WDRVcKGFfOiUSb36oi3cDs+fqS6o7KQYgpdQpysgUddGC4g3HwBwZXCKdxtLvCSK0P/J3d1V992xn1Rn1"
    b"Nmts5jcz8sYJxRBEnATxJQmHoJeW2mGl6GxeEtzyYQZf0PBZbrQZsZHVJIHDK6ZKsuImHNoYKTrYWXsvs1qNly3F"
    b"oFZQEWcNptMefKB67vrXGFWVzhGHftR5TW23ixpVjEPoxtrdz7iYlB/GRJCU860pSDd2igs8jrgAcU1pUCnr3Zv/"
    b"qvnsKpwxwc0kI0fyvqXPb6tmQ1WqJavNx2O0aJ7mKRCkk3pMQ3TOqk+LiDesv8D0X/aRJ9qzZn0EayyunapR1ZiO"
    b"dAaRWGo9Z3jVaB4HJA9sGqfDyjc7Kd3f8TPa2HmlZiIngStyd76+yy1RfIKSBEJrxqwwqBfQCuqzNJaEGSgxqPNd"
    b"M1irpNOd9fW/uvZnuv6CMH+mF1xgZcMG17zuw5+uTw5fhW97X0sU42x+py9nVnnJDB6lVFRym8wFtDRTkFHTZZSZ"
    b"4XVTujgppdhTKapTzXFAZUaBIzH6a5wnCnmuPEmCV4O3Q5XET7j7jBt+A48+2uK6gt2LQvixm77+Q1dVx/Z+ylon"
    b"3jilajyoEaNSmOtLgl6W5rJ7f6bkj1kuzrRvTXAJ8QWys9mAlsuv6BVxI2N2pahKfRKBVFgnz/lxzQCnvYZrjoqp"
    b"GkM9gY67jU71UjnnrumI7XTmSNEFWNmAm77lxldWd265wbTGTg8ROmxYbWmiLBuBK0X+QigSBxdiKyrC4Bn5OEtp"
    b"Up4uk2K6DEoCKFH1KKpJbjwahzjK9LeID6xxJSBJ7/2TRuVT8sZffx9yYKszbo/PtIQNDpswefM1Z9X2b3+7tMdf"
    b"renUYmN8XYyERa2+5GDkkLYgIFwR9a2UYGjBLkkES5J3ogtBac7tl26TiqImKa7fii1YKsnH/VsiutNYHkb1dvan"
    b"d8glv23ptdcarrteS7fA+b82OutxTJA7LwAAAABJRU5ErkJggg=="
)


def _load_icon_png(name):
    for d in (exe_dir(), os.path.dirname(os.path.abspath(__file__)), getattr(sys, "_MEIPASS", "")):
        if not d:
            continue
        p = os.path.join(d, name)
        if os.path.exists(p):
            try:
                with open(p, "rb") as f:
                    return f.read()
            except Exception:
                pass
    return None


def _build_manifest():
    icons = [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png",
              "purpose": "any maskable"},
             {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png",
              "purpose": "any maskable"}]
    return {
        "name": "%s V%s" % (APP_NAME, APP_VER),
        "short_name": APP_NAME,
        "description": "全网热榜聚合阅读 · 作者：%s" % AUTHOR,
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "portrait",
        "background_color": "#f2f3f5",
        "theme_color": "#e8402f",
        "icons": icons,
    }


ICONS_PNG = {k: v for k, v in (
    ("/icon-192.png", _load_icon_png("icon-192.png")),
    ("/icon-512.png", _load_icon_png("icon-512.png")),
    ("/apple-touch-icon.png", _load_icon_png("icon-192.png"))) if v}
MANIFEST = _build_manifest()


_BOOT_DONE = [False]


# ============================================================ V8.2.2：内置科研种子数据
# 新装 EXE / 新服务器 / 网页版首次启动时，研究工作台是空的——AI科研「缺口方向」「线索库」
# 「文献流」全空，用户以为功能坏了。随包携带一份真实种子（lab.db + 期刊题目缓存），
# 仅在目标目录没有有效数据时复制一次；绝不覆盖用户已有数据。
def _seed_bundle_dir():
    cands = []
    if getattr(sys, "_MEIPASS", ""):
        cands.append(os.path.join(sys._MEIPASS, "seed_lab"))
    cands += [os.path.join(exe_dir(), "seed_lab"),
              os.path.join(os.path.dirname(os.path.abspath(__file__)), "seed_lab")]
    for d in cands:
        if d and os.path.isdir(d):
            return d
    return ""


def _seed_research_data():
    """幂等：目标 lab.db 不存在或没有任何线索/题录时，从随包种子复制；不覆盖已有数据。"""
    try:
        bundle = _seed_bundle_dir()
        if not bundle:
            return
        gurl = os.path.join(bundle, "lab.db")
        if not os.path.exists(gurl):
            return
        root = research_dir()
        dst_dir = os.path.join(root, "科研线索库")
        os.makedirs(dst_dir, exist_ok=True)
        dst_db = os.path.join(dst_dir, _LAB_DB_NAME)
        need = True
        if os.path.exists(dst_db) and os.path.getsize(dst_db) > 1024:
            try:
                cc = sqlite3.connect(dst_db)
                n = 0
                for t in ("leads", "radar_items", "pairs", "topics"):
                    try:
                        n += cc.execute("SELECT COUNT(*) FROM " + t).fetchone()[0]
                    except Exception:
                        pass
                cc.close()
                need = (n == 0)
            except Exception:
                need = True
        if need:
            with open(gurl, "rb") as fsrc, open(dst_db, "wb") as fdst:
                shutil.copyfileobj(fsrc, fdst)
            log("V8.2.2：已内置科研种子数据（lab.db）→ %s" % dst_db)
        # 期刊题目缓存：只在整目录为空时复制（绝不全量覆盖）
        dst_cache = os.path.join(root, "期刊题目缓存")
        src_cache = os.path.join(bundle, "期刊题目缓存")
        if os.path.isdir(src_cache) and not os.path.isdir(dst_cache):
            os.makedirs(os.path.dirname(dst_cache), exist_ok=True)
            try:
                shutil.copytree(src_cache, dst_cache)
                log("V8.2.2：已内置期刊题目缓存 → %s" % dst_cache)
            except Exception as _e:
                log("期刊题目缓存复制失败（不影响其他板块）: %r" % (_e,))
    except Exception as _e:
        log("内置科研种子数据失败（不影响其他板块）: %r" % (_e,))


def _merge_seed_codex_data():
    """V8.4.2：老 EXE 用户库缺 Codex 候选题/证据/题录时，从随包种子幂等补齐。
    只 INSERT OR IGNORE 缺失行，绝不覆盖用户已有配置、题录或人工编辑。"""
    try:
        bundle = _seed_bundle_dir()
        src = os.path.join(bundle, "lab.db") if bundle else ""
        if not src or not os.path.exists(src):
            return
        dst = lab_db_path()
        if not os.path.exists(dst):
            return
        sc = sqlite3.connect(src, timeout=30)
        dc = sqlite3.connect(dst, timeout=30)
        try:
            n_codex = dc.execute("SELECT COUNT(*) FROM topics WHERE source='codex'").fetchone()[0]
            s_codex = sc.execute("SELECT COUNT(*) FROM topics WHERE source='codex'").fetchone()[0]
            if s_codex <= 0 or n_codex >= s_codex:
                return

            def _cols(c, t):
                return [r[1] for r in c.execute("PRAGMA table_info(" + t + ")")]

            def _tables(c):
                return set(r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'"))

            def _merge_table(table, where=""):
                if table not in _tables(sc):
                    return 0
                dcols = _cols(dc, table)
                if not dcols:
                    return 0
                scols = set(_cols(sc, table))
                cols = [x for x in dcols if x in scols]
                if not cols:
                    return 0
                qsel = "SELECT %s FROM %s%s" % (
                    ",".join('"%s"' % x for x in cols), table, (" " + where) if where else "")
                rows = sc.execute(qsel).fetchall()
                if not rows:
                    return 0
                qins = "INSERT OR IGNORE INTO %s (%s) VALUES (%s)" % (
                    table, ",".join('"%s"' % x for x in cols), ",".join("?" for _ in cols))
                before = dc.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                dc.executemany(qins, rows)
                dc.commit()
                return dc.execute("SELECT COUNT(*) FROM " + table).fetchone()[0] - before

            s_radar, d_radar = set(_cols(sc, "radar_items")), set(_cols(dc, "radar_items"))
            for col, decl in (("issue", "TEXT"), ("startpage", "TEXT"), ("endpage", "TEXT"),
                              ("authors", "TEXT"), ("keywords", "TEXT"), ("issn", "TEXT"),
                              ("type", "TEXT"), ("institutions", "TEXT")):
                if col in s_radar and col not in d_radar:
                    try:
                        dc.execute("ALTER TABLE radar_items ADD COLUMN %s %s" % (col, decl))
                    except Exception:
                        pass
            if "codex_pairs" not in _tables(dc) and "codex_pairs" in _tables(sc):
                try:
                    dc.execute("""CREATE TABLE codex_pairs(
                        id TEXT PRIMARY KEY, x TEXT, y TEXT, cat TEXT, tier TEXT,
                        hit_n INTEGER, recent_year TEXT, doi TEXT, basis TEXT,
                        query_en TEXT, query_zh TEXT, cat_primary TEXT, source TEXT)""")
                except Exception:
                    pass
            a = _merge_table("topics", "WHERE source='codex'")
            b = _merge_table("topic_evidence")
            d = _merge_table("radar_items")
            e = _merge_table("codex_pairs")
            log("V8.4.2：已补齐 Codex 候选题数据（topics +%d / evidence +%d / radar_items +%d / codex_pairs +%d）"
                % (a, b, d, e))
        finally:
            try:
                sc.close()
            except Exception:
                pass
            try:
                dc.close()
            except Exception:
                pass
    except Exception as _e:
        log("内置 Codex 候选题补齐失败（不影响其他板块）: %r" % (_e,))


def _install_crash_guard():
    """V8.0.4：闪退不再「无声无息」——未捕获异常写崩溃日志；启动阶段失败弹窗告知用户。"""
    def _hook(exc_type, exc, tb):
        try:
            import traceback
            txt = "".join(traceback.format_exception(exc_type, exc, tb))
        except Exception:
            txt = repr(exc)
        try:
            with open(os.path.join(data_dir(), "崩溃日志.txt"), "a", encoding="utf-8") as f:
                f.write("\n=== %s V%s  %s ===\n%s\n"
                        % (APP_NAME, APP_VER, time.strftime("%Y-%m-%d %H:%M:%S"), txt))
        except Exception:
            pass
        log("未捕获异常: " + txt.replace("\n", " | ")[:900])
        if not _BOOT_DONE[0] and os.name == "nt":
            try:
                import ctypes
                ctypes.windll.user32.MessageBoxW(
                    None,
                    "热榜助手启动失败：\n\n%s\n\n日志已写入：\n%s"
                    % (str(exc)[:300], os.path.join(data_dir(), "崩溃日志.txt")),
                    "热榜助手 V%s" % APP_VER, 0x10)
            except Exception:
                pass
    sys.excepthook = _hook
    try:
        def _thook(args):
            if args.exc_type is SystemExit:
                return
            _hook(args.exc_type, args.exc_value, args.exc_traceback)
        threading.excepthook = _thook
    except Exception:
        pass


def main():
    global HTTPD
    _install_crash_guard()
    _rotate_log()                   # V8.1.14：超大日志先轮转，避免每次写入都磁盘寻道
    log("==== 启动 V%s (pid=%s frozen=%s) ====" % (APP_VER, os.getpid(),
                                                bool(getattr(sys, "frozen", False))))
    titles_ensure_readme()          # V8.0.5：题目缓存目录 + 给 AI 的数据说明
    _seed_research_data()           # V8.2.2：新装内置科研种子（lab.db + 期刊题目缓存），先于科研模块 init
    _merge_seed_codex_data()        # V8.4.2：老 EXE 用户库幂等补齐 Codex 候选题与真实题录
    # V3.1：AI科研双通道模块初始化（幂等建表 + 行数守卫；失败不阻塞主程序）
    if _LABV31:
        try:
            _LABV31.init(lab_db_path(), research_dir(), log_fn=log)
            _LABV31.startup_guard()
            _LABV31._backup_db("boot")
        except Exception as _e:
            log("lab_v31 初始化失败（不影响其他板块）: %r" % (_e,))
    if _LABV41:
        try:
            _LABV41.init(lab_db_path(), research_dir(), log_fn=log)
        except Exception as _e:
            log("lab_v41 初始化失败（不影响其他板块）: %r" % (_e,))
    if _LABV50:
        try:
            _LABV50.init(lab_db_path(), research_dir(), log_fn=log)
        except Exception as _e:
            log("lab_v50 初始化失败（不影响其他板块）: %r" % (_e,))
    if _LABV52:
        try:
            _LABV52.init(lab_db_path(), research_dir(), log_fn=log)
        except Exception as _e:
            log("lab_v52 初始化失败（不影响其他板块）: %r" % (_e,))
    if _LABV53:
        try:
            _LABV53.init(lab_db_path(), research_dir(), log_fn=log)
        except Exception as _e:
            log("lab_v53 初始化失败（不影响其他板块）: %r" % (_e,))
    if _LABV54:
        try:
            _LABV54.init(lab_db_path(), research_dir(), log_fn=log)
        except Exception as _e:
            log("lab_v54 初始化失败（不影响其他板块）: %r" % (_e,))
    if _LABV55:
        try:
            _LABV55.init(lab_db_path(), research_dir(), log_fn=log)
        except Exception as _e:
            log("lab_v55 初始化失败（不影响其他板块）: %r" % (_e,))
    if _NSFC:
        try:
            _NSFC.init(lab_db_path(), research_dir(), log_fn=log)
        except Exception as _e:
            log("nsfc 初始化失败（不影响其他板块）: %r" % (_e,))
    if _FUNDNOTICE:
        try:
            _FUNDNOTICE.init(research_dir(), log_fn=log)
        except Exception as _e:
            log("fund_notice 初始化失败（不影响其他板块）: %r" % (_e,))
    if _LITMETA:
        try:
            _LITMETA.init(lab_db_path(), log_fn=log, fetch_work_fn=fetch_work)
        except Exception as _e:
            log("litmeta 初始化失败（不影响其他板块）: %r" % (_e,))
    # V8.1.8：清掉上次残留的「用户主动退出」哨兵，避免本次启动被 supervisor 误判为退出
    try:
        _qf = os.path.join(data_dir(), "quit.sentinel")
        if os.path.exists(_qf):
            os.remove(_qf)
    except Exception:
        pass
    _cleanup_stale_pid()            # V8.0.25：pid 文件指向存活但 ping 不通的进程 → taskkill
    port = acquire_port()
    bind = os.environ.get("REBANG_BIND") or "127.0.0.1"
    HTTPD = None
    class _Server(ThreadingHTTPServer):        # V8.0.25：backlog/复用必须是类属性——listen() 在 __init__ 内就执行了
        daemon_threads = True
        request_queue_size = 128
        allow_reuse_address = True
    for attempt in range(3):                    # V8.0.4：端口偶发占用时重试，别直接崩
        try:
            HTTPD = _Server((bind, port), Handler)
            break
        except OSError as e:
            log("端口 %s 绑定失败(第 %d 次): %r" % (port, attempt + 1, e))
            time.sleep(0.6)
            if attempt == 2:
                port = free_port()
    if HTTPD is None:
        raise RuntimeError("无法启动本地服务（端口 %s 一直被占用）" % port)
    try:                                        # V8.0.25：HTTPServer 默认已 allow_reuse_address=1，显式兜底
        HTTPD.allow_reuse_address = True
    except Exception:
        pass
    try:                                        # V8.0.25：写 pid 文件（supervisor/僵尸清理用）
        with open(os.path.join(data_dir(), "rebang.pid"), "w", encoding="utf-8") as f:
            f.write(str(os.getpid()))
    except Exception:
        pass
    # V8.0.25 自愈三线程：请求看门狗（30s 拆单） / 无响应自杀（60s, exit 3） / 健康护栏（5min）
    threading.Thread(target=_req_watchdog_loop, daemon=True).start()
    threading.Thread(target=_suicide_watch_loop, daemon=True).start()
    threading.Thread(target=_health_logger_loop, daemon=True).start()
    url = "http://%s:%d/" % (bind if bind != "0.0.0.0" else "127.0.0.1", port)
    log("启动成功 %s v%s @ %s" % (APP_NAME, APP_VER, url))
    _BOOT_DONE[0] = True
    # V8.1.14：抓取和 TTS 预热都让位给「窗口先打开」，缓存里已有上次数据，
    # 晚 8 秒刷新用户完全无感，但启动占用（网络/CPU/磁盘）立刻降下来。
    def _lazy_refresh():
        time.sleep(8)
        # V8.1.50：科研基金 20 源 + AA 智力指数榜优先预热——这批源是用户高频查看、
        # 且首次全量同步后本地无缓存的「冷源」，若排在 445 源队尾，用户打开时只有 4 源有数据。
        # 先单独抓这一批（并发抓取，约 10-20s），再抓其余源。
        _priority = [s for s in CFG.sources if s["enabled"] and
                     (s["id"] == "ai_aa" or "科研基金" in str(s.get("cat", "")))]
        try:
            refresh_many(_priority)
        except Exception:
            pass

        def _is_weekly_store(s):
            return bool((_GHSTORE and _GHSTORE.is_ghstore(s))
                        or (_HFSTORE and _HFSTORE.is_hfstore(s)))

        refresh_many([s for s in CFG.sources if s["enabled"] and s not in _priority
                      and not _is_weekly_store(s)])
    threading.Thread(target=_lazy_refresh, daemon=True).start()
    def _lazy_piper():
        time.sleep(25)             # 20MB ONNX 模型不在启动瞬间抢占 CPU/磁盘
        _piper_engine()
    threading.Thread(target=_lazy_piper, daemon=True).start()
    def _lazy_offline_translate():
        # V8.1.29：85MB CTranslate2 模型后台预热，避免用户首次点翻译卡 30s+ 被看门狗掐断
        time.sleep(30)
        try:
            if offline_runtime() and ARGOS.installed():
                ARGOS._load()
        except Exception:
            pass
    threading.Thread(target=_lazy_offline_translate, daemon=True).start()
    threading.Thread(target=_periodic_refresh, daemon=True).start()
    if _GHSTORE:
        threading.Thread(target=_store_weekly_loop, args=("github商店",), daemon=True).start()
    if _HFSTORE:
        threading.Thread(target=_store_weekly_loop, args=("huggingface",), daemon=True).start()
    WATCH.start()
    start_tray(url)
    if not os.environ.get("REBANG_NO_BROWSER"):
        threading.Thread(target=open_window, args=(url,), daemon=True).start()
    # V8.0.25：不再用 serve_forever（每连接 spawn 一个线程，20 并发时 spawn+GIL 排队
    # 实测 p50 900ms+）。改为固定线程池 + 阻塞 accept：连接到达直接入队，worker 复用，
    # 无 per-connection 线程创建成本，抓取高峰期接口延迟稳定在毫秒级。
    import queue as _queue
    import socketserver as _ss
    _HTTP_POOL = _queue.Queue()
    _HTTP_WORKERS = 48   # V8.3.7：抓取高峰并发请求不再排队到看门狗超时

    def _http_worker():
        while True:
            item = _HTTP_POOL.get()
            if item is None:
                break
            req, addr = item
            try:
                HTTPD.finish_request(req, addr)
            except Exception:
                pass
            finally:
                try:
                    HTTPD.shutdown_request(req)
                except Exception:
                    pass

    for _ in range(_HTTP_WORKERS):
        _t = threading.Thread(target=_http_worker, daemon=True)
        _t.start()
    # V8.0.25：只读缓存保活。V8.1.14：启动后延后到 8s、间隔放宽到 4s，
    # 避免和「开窗 + 首屏渲染」抢 CPU；缓存依旧常热。
    def _ro_warm_loop():
        time.sleep(8)
        while True:
            for ep in ("/api/ping?warm=1", "/api/config", "/api/lab/overview",
                       "/api/lab/leads", "/api/radar/overview", "/api/radar/items"):
                try:
                    with _LOCAL_OPENER.open(
                            "http://127.0.0.1:%d%s" % (HTTPD.server_address[1], ep), timeout=8) as _r:
                        _r.read()
                except Exception:
                    pass
            time.sleep(4)
    threading.Thread(target=_ro_warm_loop, daemon=True).start()
    try:
        while True:
            try:
                request, client_address = HTTPD.socket.accept()
            except OSError:
                break
            _HTTP_POOL.put((request, client_address))
    except KeyboardInterrupt:
        pass
    finally:
        try:
            STORE.save()
            CFG.save()
        except Exception:
            pass


if __name__ == "__main__":
    if "--jobexec" in sys.argv:                 # V8.0.25：任务子进程模式
        try:
            import multiprocessing as _mp
            _mp.freeze_support()
        except Exception:
            pass
        _jobexec_main(sys.argv[sys.argv.index("--jobexec") + 1])
    else:
        main()
