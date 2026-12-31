# -*- coding: utf-8 -*-
"""把桌面端 app2.py / ui.html 同步到 webapp/，并自动补回 webapp 版独有的
「内置安装包下载页」路由（/dl809）。

背景：桌面端不需要 /dl809，webapp 需要。以前直接 cp 会把路由冲掉，
线上下载页就 404。此脚本每次同步后检查，缺了就重新插入。用法：
    python sync_webapp.py
"""
import base64
import gzip
import io
import os
import re
import shutil
import sys
import textwrap

BASE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(BASE, "webapp")

ROUTE_OLD = '''            if path in ("/", "/index.html"):
                self._send(200, PAGE, "text/html; charset=utf-8")
            elif path in ("/dl", "/download"):'''

ROUTE_NEW = '''            if path in ("/", "/index.html"):
                self._send(200, PAGE, "text/html; charset=utf-8")
            elif path == "/dl809" or path.startswith("/dl809/"):
                # 内置安装包下载页（webapp 版独有，桌面端不需要）
                self._serve_dl809(path, qs)
            elif path in ("/dl", "/download"):'''

METHOD_ANCHOR = '''    def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):'''

METHOD_CODE = '''    def _serve_dl809(self, path, qs):
        """webapp/dl809/ 下的安装包与下载页（流式输出，不占内存）"""
        import mimetypes
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dl809")
        rel = path[len("/dl809"):].lstrip("/")
        if not rel:
            rel = "index.html"
        fp = os.path.normpath(os.path.join(root, rel))
        if not fp.startswith(os.path.normpath(root)) or not os.path.isfile(fp):
            self._json({"ok": False, "error": "not found"}, code=404)
            return
        size = os.path.getsize(fp)
        if rel == "index.html":
            self._send(200, open(fp, "rb").read(), "text/html; charset=utf-8")
            return
        ctype = mimetypes.guess_type(fp)[0] or "application/octet-stream"
        if fp.endswith(".apk"):
            ctype = "application/vnd.android.package-archive"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        if fp.endswith(".exe"):
            self.send_header("Content-Disposition",
                             "attachment; filename=\\"%s\\"" % os.path.basename(fp))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with open(fp, "rb") as f:
            while True:
                chunk = f.read(65536)
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except Exception:
                    return

'''


def main():
    for name in ("app2.py", "ui.html", "ghstore.py", "hfstore.py", "journal_meta.py", "new_marks.py", "lab_v31.py", "lab_v41.py", "lab_v50.py", "lab_v52.py", "lab_v53.py", "lab_v54.py", "lab_v55.py", "lab_v56.py", "ncpssd.py",
                 "import_literature_library.py", "nsfc.py",
                 "litmeta.py", "research_scope.py", "fund.py", "fund_notice.py",
                 "seed_topics_v4.json", "topic_bank_v4.1.json", "gap.csv"):   # V3.1/V4.1/V5/V5.2/V5.3/V8.1.37/V8.1.38/V8.1.47/V8.1.48：AI科研模块、科研基金、通知审核器与题库随网页版同步
        src = os.path.join(BASE, name)
        dst = os.path.join(WEB, name)
        shutil.copyfile(src, dst)
        print("同步 %s" % name)

    # V8.2.2：内置科研种子数据（lab.db + 期刊题目缓存）随网页版同步；新装首次启动自动落盘
    src_seed = os.path.join(BASE, "seed_lab")
    dst_seed = os.path.join(WEB, "seed_lab")
    if os.path.isdir(src_seed):
        if os.path.isdir(dst_seed):
            shutil.rmtree(dst_seed)
        shutil.copytree(src_seed, dst_seed)
        print("同步 seed_lab/（内置科研种子数据）")

    # V5.3：预置素材包目录（用户下载的 11 份 md）随网页版同步
    src_pack = os.path.join(BASE, "material_packs")
    dst_pack = os.path.join(WEB, "material_packs")
    if os.path.isdir(src_pack):
        os.makedirs(dst_pack, exist_ok=True)
        for fn in os.listdir(src_pack):
            if fn.lower().endswith(".md"):
                shutil.copyfile(os.path.join(src_pack, fn), os.path.join(dst_pack, fn))
        print("同步 material_packs/（%d 份）" % len([f for f in os.listdir(src_pack) if f.lower().endswith(".md")]))

    # webapp 的页面同样是内嵌（gzip+base64）的 ui.html，必须一起重建，
    # 否则线上页面会停留在旧版本（V8.0.7 踩过的坑）。
    raw = open(os.path.join(BASE, "ui.html"), "rb").read()
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as f:
        f.write(raw)
    b64 = base64.b64encode(buf.getvalue()).decode()
    lines = "\n".join('    "%s"' % c for c in textwrap.wrap(b64, 120))
    open(os.path.join(WEB, "ui_embed.py"), "w", encoding="utf-8").write(
        "# -*- coding: utf-8 -*-\n# 内嵌 UI 页面（gzip+base64），由 ui.html 生成，请勿手改\n"
        "HTML_B64 = (\n" + lines + "\n)\n")
    print("重建 webapp/ui_embed.py（%d 字节页面）" % len(raw))

    p = os.path.join(WEB, "app2.py")
    s = io.open(p, encoding="utf-8").read()
    changed = False
    if "_serve_dl809" not in s:
        s = s.replace(METHOD_ANCHOR, METHOD_CODE + METHOD_ANCHOR, 1)
        s = s.replace(ROUTE_OLD, ROUTE_NEW, 1)
        changed = True
        print("已补回 /dl809 下载页路由")
    if changed:
        io.open(p, "w", encoding="utf-8").write(s)
    # 校验
    import ast
    ast.parse(io.open(p, encoding="utf-8").read())
    ok = "_serve_dl809" in io.open(p, encoding="utf-8").read()
    print("webapp/app2.py 语法 OK, dl809 路由:", "有" if ok else "缺失")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
