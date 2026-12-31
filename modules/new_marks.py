# -*- coding: utf-8 -*-
"""V8.3.5：期刊「新提取」标识（首次抓取时间 + 30 天过期 + 点开即清除）。

* 首次启用时把当前已缓存的题目全部记为 firstSeen=0（不算新），
  避免升级瞬间把历史题目全标成「新.」。
* 之后首次出现在某期刊源里的题目记 firstSeen=now；30 天内且未点开则 isNew=True。
* 点开由前端调 /api/newmark/open 记入 opened，之后不再显示「新.」。
* 数据存 data_dir/new_seen.json，三端共用同一份服务器基线。
"""
import hashlib
import json
import os
import time

NEW_DAYS = 30


def key_of(sid, item):
    raw = "%s|%s|%s" % (sid or "", (item or {}).get("url") or "", (item or {}).get("title") or "")
    return hashlib.md5(raw.encode("utf-8")).hexdigest()[:16]


class NewMarks:
    def __init__(self, path):
        self.path = path
        self.lock = None
        self.state = {"seeded": False, "seen": {}, "opened": {}, "inited": {}}
        self._dirty = False
        self.load()

    def load(self):
        try:
            if os.path.isfile(self.path):
                with open(self.path, "r", encoding="utf-8") as f:
                    d = json.load(f) or {}
                self.state = {
                    "seeded": bool(d.get("seeded")),
                    "seen": d.get("seen") if isinstance(d.get("seen"), dict) else {},
                    "opened": d.get("opened") if isinstance(d.get("opened"), dict) else {},
                    "inited": d.get("inited") if isinstance(d.get("inited"), dict) else {},
                }
        except Exception:
            pass

    def save(self):
        if not self._dirty:
            return
        try:
            d = os.path.dirname(self.path)
            if d and not os.path.isdir(d):
                os.makedirs(d, exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.state, f, ensure_ascii=False)
            os.replace(tmp, self.path)
            self._dirty = False
        except Exception:
            pass

    def reseed_recent(self, days=7):
        """V8.3.7：把历史基线（firstSeen=0）重置为「days 天前」，
        让「仅查看新提取到的文献」真正列出近 30 天缓存的期刊题目；
        之后新抓到的题仍以 now 入基线，点开即清除。"""
        now = time.time()
        ts = now - days * 86400
        n = 0
        for k, v in list(self.state["seen"].items()):
            if not v:
                self.state["seen"][k] = ts
                n += 1
        if n:
            self._dirty = True
            self.save()
        return n

    def annotate(self, sid, items, is_journal=True):
        """给期刊源条目附加 _newKey / firstSeen / isNew。"""
        if not is_journal or not items:
            return items
        st = self.state
        now = time.time()
        cutoff = NEW_DAYS * 86400
        if not st["seeded"]:
            # 首次启用：已有历史缓存按 7 天前入库（30 天内可见），不误标升级瞬间全新增
            ts = now - 7 * 86400
            for it in items:
                k = key_of(sid, it)
                if k not in st["seen"]:
                    st["seen"][k] = ts
            st["seeded"] = True
            self._dirty = True
        # 某个源第一次抓到内容：只补登记尚未见过的题，绝不覆盖已有基线/近30天新标记
        if not st.get("inited", {}).get(sid):
            base_ts = now - 7 * 86400
            for it in items:
                k = key_of(sid, it)
                if k not in st["seen"]:
                    st["seen"][k] = base_ts
            st.setdefault("inited", {})[sid] = True
            self._dirty = True
        out = []
        for it in items:
            if not isinstance(it, dict):
                out.append(it)
                continue
            d = dict(it)
            k = key_of(sid, d)
            if k not in st["seen"]:
                st["seen"][k] = now
                self._dirty = True
            ts = float(st["seen"].get(k) or 0)
            d["_newKey"] = k
            d["firstSeen"] = ts
            d["isNew"] = bool(ts > 0 and (now - ts) <= cutoff and k not in st["opened"])
            out.append(d)
        self.save()
        return out

    def mark_opened(self, keys):
        now = time.time()
        n = 0
        for k in keys or []:
            k = str(k or "")
            if k and k not in self.state["opened"]:
                self.state["opened"][k] = now
                n += 1
        if n:
            self._dirty = True
            self.save()
        return n
