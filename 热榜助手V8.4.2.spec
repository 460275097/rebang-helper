# -*- mode: python ; coding: utf-8 -*-
# V7.9：离线翻译（Marian + CTranslate2）运行库。
# sentencepiece 的 _sentencepiece.pyd 依赖 sentencepiece.libs 里的 VC 运行库（vcomp140 等），
# 必须原样放到 _MEIPASS/sentencepiece.libs，否则 frozen 后 import 报 DLL load failed。
import os
import site

_sp_libs = []
_bases = list(site.getsitepackages()) + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]
for _base in _bases:
    _d = os.path.join(_base, "sentencepiece.libs")
    if os.path.isdir(_d):
        _sp_libs = [(os.path.join(_d, f), "sentencepiece.libs")
                    for f in os.listdir(_d) if f.lower().endswith(".dll")]
        break

# V8.0.10：小雅离线女声（sherpa-onnx）——pyd 同目录的运行库 DLL 必须显式带上，
# 否则 frozen 后 import sherpa_onnx 报 DLL load failed；模型放 _MEIPASS/piper_model
_sh_libs = []
for _base in list(site.getsitepackages()) + [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p]:
    _d = os.path.join(_base, "sherpa_onnx", "lib")
    if os.path.isdir(_d):
        _sh_libs = [(os.path.join(_d, f), "sherpa_onnx/lib")
                    for f in os.listdir(_d) if f.lower().endswith(".dll")]
        break

_sh_datas = []
_mdir = os.path.join(SPECPATH, "tts_piper", "model")
if os.path.isdir(_mdir):
    _sh_datas = [(os.path.join(_mdir, f), "piper_model")
                 for f in os.listdir(_mdir)
                 if f.lower().endswith((".onnx", ".json", ".txt", ".fst"))]

# M8.1.8：彩色图标随包携带（任务栏/托盘用），避免 --app 窗口回退成默认地球图标
_icon_datas = [(os.path.join(SPECPATH, f), ".") for f in
               ("icon-192.png", "icon-512.png", "icon.ico") if os.path.exists(os.path.join(SPECPATH, f))]
_seed_datas = [(os.path.join(SPECPATH, f), ".") for f in
               ("seed_topics_v4.json", "topic_bank_v4.1.json", "gap.csv") if os.path.exists(os.path.join(SPECPATH, f))]

# V5.3：预置素材包（用户下载的 11 份 md）随 EXE 打包，便于浏览/下载
_pack_dir = os.path.join(SPECPATH, "material_packs")
_pack_datas = [(os.path.join(_pack_dir, f), "material_packs")
               for f in os.listdir(_pack_dir) if f.lower().endswith(".md")] if os.path.isdir(_pack_dir) else []

# V8.2.2：内置科研种子数据（lab.db + 期刊题目缓存 + radar/canon），新装 EXE 首次启动落盘
_seed_lab_dir = os.path.join(SPECPATH, "seed_lab")
_seed_lab_datas = []
if os.path.isdir(_seed_lab_dir):
    for _root, _dirs, _files in os.walk(_seed_lab_dir):
        for _f in _files:
            _full = os.path.join(_root, _f)
            _rel = os.path.relpath(_full, SPECPATH)
            _seed_lab_datas.append((_full, os.path.dirname(_rel)))

# V8.1.28：下载中心已移除，不再打包 yt-dlp / FFmpeg / download_service。

a = Analysis(
    ['app2.py', 'ui_embed.py'],
    pathex=[p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p],
    binaries=_sp_libs + _sh_libs,
    datas=_sh_datas + _icon_datas + _seed_datas + _pack_datas + _seed_lab_datas,
    hiddenimports=["ctranslate2", "sentencepiece", "numpy", "sherpa_onnx", "ghstore", "hfstore", "journal_meta", "new_marks", "lab_v31", "lab_v41", "lab_v50", "lab_v52", "lab_v53", "lab_v54", "lab_v55", "lab_v56", "ncpssd", "nsfc", "litmeta", "research_scope", "fund", "fund_notice"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

# 注：原计划加 PyInstaller Splash 启动画面（解压期间显示「正在启动」），
# 但 Splash 依赖 tkinter，本机打包 Python 无 tcl/tk，放弃。
# 多开问题改由 app2.py 的单实例互斥等待（60 秒）兜底。

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='热榜助手V8.4.2',
    icon='ic_launcher.ico',   # M8.1：与 APK 端同源图标
    version='version_info.txt',   # V8.0.4：exe 属性里的版本号
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=True,   # V8.1.14：异常只写日志文件，不再弹系统错误框
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
