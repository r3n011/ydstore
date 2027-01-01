#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YdStore MCP Server —— 让 AI 直接开发 / 校验 / 打包 YdStore miniapp（有道词典笔 Y18）。

传输：MCP stdio（JSON-RPC 2.0，逐行 JSON；兼容 Content-Length 帧）。
依赖：仅 Python 3.9+ 标准库（Pillow 可选，用于生成占位封面/图标；没有则沿用模板图片）。

用法：
  python ydstore_mcp.py [--workspace DIR] [--repo DIR]

环境变量：
  YDSTORE_WORKSPACE  工程工作区（默认：本目录下 workspace/）
  YDSTORE_REPO       静态源仓库目录（默认：ydstore/repo/）

能力：
  tools     get_guide / list_template / init_app / read_file / write_file / list_files /
            validate / pack / list_apps / suggest_appid
  resources 开发者文档、模板源码、index.json、update.json、快速上手速查表
  prompts   develop-miniapp / review-miniapp
"""
import argparse
import importlib.util
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

SERVER_NAME = "ydstore"
SERVER_VERSION = "0.12.0"
SUPPORTED_PROTOCOLS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
DEFAULT_PROTOCOL = "2024-11-05"

HERE = Path(__file__).resolve().parent
YDSTORE_ROOT = HERE.parent


def _default_repo() -> Path:
    """兼容两种摆放：ydstore/mcp/（源码工作区）与 repo/mcp/（发布到 GitHub 的仓库内）。"""
    env = os.environ.get("YDSTORE_REPO")
    if env:
        return Path(env).expanduser().resolve()
    for cand in (HERE.parent / "repo", HERE.parent, HERE.parent.parent / "repo"):
        if (cand / "index.json").is_file() and (cand / "sdk" / "pack_app.py").is_file():
            return cand.resolve()
    return (HERE.parent / "repo").resolve()


REPO_DIR = _default_repo()
WORKSPACE = Path(os.environ.get("YDSTORE_WORKSPACE", str(HERE / "workspace"))).resolve()

APPID_RE = re.compile(r"^8099\d{12}$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
TAGS = ["系统工具", "效率", "娱乐", "炫酷", "学习", "其他"]
MAX_WRITE_BYTES = 600 * 1024
MAX_READ_BYTES = 400 * 1024


def log(*a):
    print("[ydstore-mcp]", *a, file=sys.stderr, flush=True)


# --------------------------------------------------------------------------
# 路径 / 通用工具
# --------------------------------------------------------------------------
class ToolError(Exception):
    pass


def _within(child: Path, parent: Path) -> bool:
    try:
        child.resolve().relative_to(parent.resolve())
        return True
    except Exception:
        return False


def ensure_workspace() -> Path:
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    return WORKSPACE


def resolve_project(project: str, must_exist: bool = True) -> Path:
    if not project or not isinstance(project, str):
        raise ToolError("缺少 project 参数（工作区内的工程目录名，如 myapp）")
    raw = project.strip().replace("\\", "/")
    if not raw or raw in (".", ".."):
        raise ToolError("project 不能为空")
    p = Path(raw)
    if p.is_absolute():
        cand = p.resolve()
    else:
        cand = (ensure_workspace() / p).resolve()
    if not _within(cand, WORKSPACE) or cand == WORKSPACE.resolve():
        raise ToolError("project 必须是工作区内的工程目录（不能越出 %s）" % WORKSPACE)
    if must_exist:
        if not cand.is_dir():
            raise ToolError("工程目录不存在：%s（可先用 ydstore_init_app 创建）" % cand)
        if not (cand / "meta.json").is_file() and not (cand / "a").is_dir():
            raise ToolError("目录不是 YdStore 工程（缺少 meta.json / a/）：%s" % cand)
    return cand


def resolve_project_file(proj: Path, rel: str) -> Path:
    if not rel or not isinstance(rel, str):
        raise ToolError("缺少 path 参数（工程内相对路径，如 a/index.js）")
    rel = rel.strip().replace("\\", "/").lstrip("/")
    p = (proj / rel).resolve()
    if not _within(p, proj):
        raise ToolError("path 必须位于工程目录内（不能使用 ../）")
    return p


def rel_posix(p: Path, base: Path) -> str:
    return p.resolve().relative_to(base.resolve()).as_posix()


def read_text(path: Path, max_bytes: int = MAX_READ_BYTES) -> str:
    data = path.read_bytes()
    if len(data) > max_bytes:
        raise ToolError("文件过大（%d 字节，上限 %d 字节）：%s" % (len(data), max_bytes, path.name))
    if b"\x00" in data[:4096]:
        raise ToolError("这是二进制文件，无法按文本读取：%s" % path.name)
    for enc in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def repo_index() -> dict:
    idx = load_json(REPO_DIR / "index.json")
    if not isinstance(idx, dict):
        return {"schema": 1, "name": "R3n 官方源", "apps": []}
    idx.setdefault("apps", [])
    return idx


def all_used_appids() -> set:
    used = set()
    for a in repo_index().get("apps", []):
        if a.get("appid"):
            used.add(str(a["appid"]))
    apps_dir = REPO_DIR / "apps"
    if apps_dir.is_dir():
        for d in apps_dir.iterdir():
            if d.is_dir():
                used.add(d.name)
    if WORKSPACE.is_dir():
        for meta in WORKSPACE.rglob("meta.json"):
            m = load_json(meta)
            if isinstance(m, dict) and m.get("appid"):
                used.add(str(m["appid"]))
    used.add("8099000000000101")  # 模板示例占用
    return used


def allocate_appid() -> str:
    used = all_used_appids()
    for _ in range(100):
        cand = "8099" + "".join(str(secrets.randbelow(10)) for _ in range(12))
        if cand not in used:
            return cand
    raise ToolError("无法分配空闲 appid，请手动指定")


# --------------------------------------------------------------------------
# pack_app 复用（import + 子进程）
# --------------------------------------------------------------------------
def pack_tool_path() -> Path:
    for p in (REPO_DIR / "sdk" / "pack_app.py", YDSTORE_ROOT / "sdk" / "pack_app.py"):
        if p.is_file():
            return p
    raise ToolError("找不到 sdk/pack_app.py（repo 目录：%s）" % REPO_DIR)


_PACK_MOD = None


def pack_module():
    global _PACK_MOD
    if _PACK_MOD is None:
        p = pack_tool_path()
        spec = importlib.util.spec_from_file_location("ydstore_pack_app", str(p))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _PACK_MOD = mod
    return _PACK_MOD


def run_pack(args, timeout=180):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    p = subprocess.run(
        [sys.executable, str(pack_tool_path())] + args,
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, env=env,
    )
    out = ((p.stdout or "") + (p.stderr or "")).strip()
    return p.returncode, out


def parse_pack_output(out: str):
    warnings, errors, ok_lines = [], [], []
    for line in out.splitlines():
        s = line.strip()
        if s.startswith("WARN:"):
            warnings.append(s[5:].strip())
        elif s.startswith("ERROR:"):
            errors.append(s[6:].strip())
        elif s:
            ok_lines.append(s)
    return warnings, errors, ok_lines


# --------------------------------------------------------------------------
# 占位图片（PIL 可选）
# --------------------------------------------------------------------------
def _hex_to_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _font(size, bold=True):
    from PIL import ImageFont
    cands = [
        r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
    ]
    for c in cands:
        if os.path.isfile(c):
            try:
                return ImageFont.truetype(c, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _palette(seed: str):
    # 由名称派生的暖色/冷色配色对，和 YdStore 的 M3 风格协调
    palettes = [
        ("#1c1226", "#7c4dff", "#ffd6a5"),
        ("#22101a", "#ff6b6b", "#ffe3c9"),
        ("#0f1b24", "#2ec4b6", "#ffe8d6"),
        ("#1a1526", "#b388ff", "#ffd1dc"),
        ("#101c18", "#4ade80", "#fff1c1"),
        ("#22170d", "#ffb703", "#fff3e0"),
        ("#12172b", "#5b8cff", "#ffe0b2"),
        ("#1e1220", "#ff8fab", "#fff0f3"),
    ]
    n = 0
    for ch in seed:
        n = (n * 131 + ord(ch)) % 1000003
    return palettes[n % len(palettes)]


def _gradient_bg(w, h, c0, c1):
    from PIL import Image
    import numpy as np
    a = np.array(_hex_to_rgb(c0), dtype=np.float32)
    b = np.array(_hex_to_rgb(c1), dtype=np.float32)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t = np.clip(0.75 * xx / max(1, w - 1) + 0.25 * yy / max(1, h - 1), 0, 1)[:, :, None]
    arr = a[None, None, :] * (1 - t) + b[None, None, :] * t
    return Image.fromarray(arr.astype("uint8"), "RGB")


def make_placeholder_images(project: Path, name: str, version: str, cover: bool = True, icon: bool = True):
    """生成 936×280 封面与 256×256 图标占位图（无 Pillow 时保留模板图）。"""
    try:
        from PIL import Image, ImageDraw
    except Exception:
        return False
    a = project / "a"
    bg0, accent, ink = _palette(name)
    try:
        if cover:
            W, H = 936, 280
            img = _gradient_bg(W, H, "#120b16", bg0).convert("RGBA")
            glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            gd = ImageDraw.Draw(glow)
            ac = _hex_to_rgb(accent)
            gd.ellipse([W - 330, -160, W + 120, 250], fill=(ac[0], ac[1], ac[2], 150))
            glow = glow.filter(__import__("PIL.ImageFilter", fromlist=["GaussianBlur"]).GaussianBlur(90))
            img.alpha_composite(glow)
            d = ImageDraw.Draw(img)
            # 左侧强调竖条
            d.rounded_rectangle([44, 66, 54, 214], radius=5, fill=_hex_to_rgb(accent) + (255,))
            # 应用名（自动缩小字号以适配 1–20 字）
            nl = len(name)
            fs = 58 if nl <= 8 else 46 if nl <= 12 else 36 if nl <= 16 else 30
            f_title = _font(fs)
            d.text((82, 82), name, font=f_title, fill=(255, 250, 245, 255))
            f_sub = _font(22, bold=False)
            d.text((84, 166), "YdStore miniapp  ·  v" + version + "  ·  936×280", font=f_sub, fill=(240, 214, 200, 235))
            # 右下角小图标
            d.rounded_rectangle([W - 118, 96, W - 50, 164], radius=16, fill=_hex_to_rgb(accent) + (255,))
            img.convert("RGB").save(a.parent / "cover.png")
        if icon:
            S = 256
            ic = _gradient_bg(S, S, bg0, accent).convert("RGBA")
            mask = Image.new("L", (S, S), 0)
            ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=58, fill=255)
            ic.putalpha(mask)
            d = ImageDraw.Draw(ic)
            # 中央取名称首字符（或前 2 个字符）
            ch = (name.strip() or "Y")[0]
            f_big = _font(128)
            bb = d.textbbox((0, 0), ch, font=f_big)
            tw, th = bb[2] - bb[0], bb[3] - bb[1]
            d.text(((S - tw) / 2 - bb[0], (S - th) / 2 - bb[1] - 8), ch, font=f_big, fill=_hex_to_rgb(ink) + (255,))
            f_small = _font(20)
            d.text((22, S - 38), "YdStore", font=f_small, fill=(255, 255, 255, 190))
            ic.save(a / "app_icon.png")
        return True
    except Exception as e:
        log("placeholder image failed:", e)
        return False


# --------------------------------------------------------------------------
# 文档 / 速查表
# --------------------------------------------------------------------------
def guide_path() -> Path:
    for p in (REPO_DIR / "docs" / "开发者入驻.md", YDSTORE_ROOT / "repo" / "docs" / "开发者入驻.md"):
        if p.is_file():
            return p
    raise ToolError("找不到 docs/开发者入驻.md")


QUICKSTART = """# YdStore miniapp 快速上手（速查表）

- 目标设备：有道词典笔 Y18（armv7l / Buildroot / 固件 4.61.0）；页面逻辑分辨率 **936×280 横屏**。
- miniapp 是**明文 ES module**（`app.js` + `index.js` + `app_icon.png` + `manifest.json` + 资源），不是 APK；**禁止 `.js.bin`**。
- 工程结构：`meta.json`、`cover.png`（936×280）、`a/{app.js,index.js,app_icon.png,libs/.keep,manifest.json}`。
- `appid` 必须是 `8099` 开头的 16 位数字（正则 `^8099\\d{12}$`），全局唯一，发布后不要改。
- `index.js`：`export { _exports as default }`，导出 `data/methods/created/onUnload/render/style`；手写 Vue2 风格 `render`（`_c('div', {staticClass:[...], on:{click:...}}, [...])`）。
- 顶部 y < 40px 的点击会被系统下拉菜单截走，可点控件放 y ≥ 45。
- `fs.readFile('/proc/...')` / `/sys/...` 会失败：先 `await fs.copyFile(src, '/tmp/x')` 再读；`process.exec` 必须先 `delete globalThis.process` 再 `import('process')`。
- 本地图片用绝对路径：`file:///userdata/miniapp/data/mini_app/pkg/<appid>/a/assets/xxx.png`。
- `a/libs/` 必须存在（放 `.keep`）；`manifest.json` 由打包工具生成，勿手改。
- 校验：`python sdk/pack_app.py --project myapp --check`；打包：`--out <源仓库目录>`（生成 `apps/<appid>/<version>/<appid>-<version>.ydapp` 并更新 `index.json`）。
- 使用本 MCP 的推荐流程：`ydstore_init_app` → `ydstore_read_file` / `ydstore_write_file` 修改 `a/index.js`、`a/app.js`、`meta.json`、图片 → `ydstore_validate` → `ydstore_pack`。
- 屏幕小、内存少（264MB）：图片控制在几十 KB；单页节点尽量精简；高频定时器 ≥ 250ms。
"""


def get_guide(section: str = "") -> str:
    txt = read_text(guide_path(), 1024 * 1024)
    if not section:
        return txt
    key = section.strip()
    lines = txt.splitlines()
    heads = [(i, l) for i, l in enumerate(lines) if re.match(r"^#{1,3}\s", l)]
    for idx, (i, l) in enumerate(heads):
        if key.lower() in l.lower():
            end = len(lines)
            for j, _l in heads[idx + 1:]:
                if re.match(r"^#{1,2}\s", _l) or len(_l) - len(_l.lstrip("#")) <= len(l) - len(l.lstrip("#")):
                    end = j
                    break
            return "\n".join(lines[i:end]).strip()
    raise ToolError("文档中找不到包含「%s」的章节；可用章节示例：分钟了解 / 官方源地址 / 打包与自测 / 上架与发布 / 审核规范 / FAQ / AI 与 MCP" % key)


# --------------------------------------------------------------------------
# 工具实现
# --------------------------------------------------------------------------
def tool_get_guide(args):
    section = str(args.get("section") or "").strip()
    if section in ("quickstart", "速查", "快速上手"):
        return QUICKSTART
    return get_guide(section)


def tool_list_template(args):
    tpl = REPO_DIR / "sdk" / "template"
    if not tpl.is_dir():
        raise ToolError("找不到模板目录：%s" % tpl)
    files = []
    for root, _dirs, fns in os.walk(tpl):
        for fn in sorted(fns):
            full = Path(root) / fn
            files.append({"path": rel_posix(full, tpl), "size": full.stat().st_size})
    files.sort(key=lambda x: x["path"])
    meta = load_json(tpl / "meta.json")
    return {
        "template_dir": str(tpl),
        "files": files,
        "meta": meta,
        "files_content": {
            "meta.json": read_text(tpl / "meta.json", 64 * 1024),
            "a/app.js": read_text(tpl / "a" / "app.js", 64 * 1024),
            "a/index.js": read_text(tpl / "a" / "index.js", 64 * 1024),
        },
    }


def tool_suggest_appid(args):
    given = str(args.get("appid") or "").strip()
    used = all_used_appids()
    if given:
        if not APPID_RE.match(given):
            return {"ok": False, "appid": given, "error": "appid 必须是 8099 开头的 16 位数字（^8099\\d{12}$）"}
        if given in used:
            return {"ok": False, "appid": given, "taken": True, "error": "该 appid 已被占用，请换一个", "suggestion": allocate_appid()}
        return {"ok": True, "appid": given, "taken": False}
    new_id = allocate_appid()
    return {"ok": True, "appid": new_id, "taken": False, "note": "随机生成的社区号段 appid（8099 + 12 位数字），全局唯一且未占用"}


def tool_init_app(args):
    tpl = REPO_DIR / "sdk" / "template"
    if not tpl.is_dir():
        raise ToolError("找不到模板目录：%s" % tpl)
    name = str(args.get("name") or "").strip()
    if not (1 <= len(name) <= 20):
        raise ToolError("name（应用名）长度需在 1~20 字符之间")
    appid = str(args.get("appid") or "").strip() or allocate_appid()
    if not APPID_RE.match(appid):
        raise ToolError("appid 必须是 8099 开头的 16 位数字（如 8099000000000101）")
    if appid in all_used_appids() and appid != str(load_json(tpl / "meta.json", {}).get("appid")):
        raise ToolError("appid 已被占用：%s（可调用 ydstore_suggest_appid 获取空闲号）" % appid)
    version = str(args.get("version") or "1.0.0").strip()
    if not VERSION_RE.match(version):
        raise ToolError("version 必须形如 1.0.0")
    tag = str(args.get("tag") or "其他").strip()
    if tag not in TAGS:
        raise ToolError("tag 必须是以下之一：" + " / ".join(TAGS))
    author = str(args.get("author") or "developer").strip()
    if not author or len(author) > 30:
        raise ToolError("author 长度需在 1~30 字符之间")
    desc = str(args.get("desc") or ("%s：YdStore 词典笔 miniapp 应用" % name)).strip()
    if not (4 <= len(desc) <= 100):
        raise ToolError("desc 长度需在 4~100 字符之间（当前 %d 字）" % len(desc))
    feats = args.get("features")
    if feats is None:
        feats = ["936×280 横屏页面", "YdStore miniapp"]
    if isinstance(feats, str):
        feats = [s.strip() for s in re.split(r"[\n;；]+", feats) if s.strip()]
    if not isinstance(feats, list) or not (1 <= len(feats) <= 6):
        raise ToolError("features 必须是 1~6 条字符串的数组")
    feats = [str(f).strip() for f in feats]
    for f in feats:
        if not f or len(f) > 50:
            raise ToolError("features 每条需为 1~50 字的字符串")
    features_json = args.get("features_json")  # 可选：直接传 JSON 字符串

    dirname = str(args.get("dir") or "").strip()
    if not dirname:
        dirname = "app-" + appid[-6:]
    dirname = dirname.replace("\\", "/").strip("/")
    if "/" in dirname or dirname in (".", "..") or re.search(r'[<>:"|?*]', dirname):
        raise ToolError("dir 只能是工作区内的单层目录名（如 myapp）")
    proj = (ensure_workspace() / dirname).resolve()
    if not _within(proj, WORKSPACE):
        raise ToolError("dir 越出工作区")
    if proj.exists() and any(proj.iterdir()):
        raise ToolError("目录已存在且非空：%s（换一个 dir，或先手动清理）" % proj)

    ensure_workspace()
    shutil.copytree(tpl, proj, dirs_exist_ok=True)
    # 清理模板自动生成的 manifest.json，让 pack_app 重新生成
    for mf in (proj / "a" / "manifest.json",):
        if mf.exists():
            mf.unlink()
    (proj / "a" / "libs").mkdir(parents=True, exist_ok=True)
    keep = proj / "a" / "libs" / ".keep"
    if not keep.exists():
        keep.write_bytes(b"")

    meta = {
        "appid": appid,
        "name": name,
        "version": version,
        "tag": tag,
        "author": author,
        "desc": desc,
        "features": feats,
    }
    (proj / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    # 改写 app.js / index.js 中的名称与版本
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", dirname).strip("-").lower() or ("app-" + appid[-6:])
    app_js = proj / "a" / "app.js"
    if app_js.is_file():
        s = read_text(app_js, 512 * 1024)
        s = re.sub(r"App\$1\.meta\.name\s*=\s*'[^']*';", "App$1.meta.name = '%s';" % slug.replace("'", "\\'"), s)
        s = re.sub(r"App\$1\.meta\.version\s*=\s*'[^']*';", "App$1.meta.version = '%s';" % version, s)
        app_js.write_text(s, encoding="utf-8", newline="\n")
    index_js = proj / "a" / "index.js"
    if index_js.is_file():
        s = read_text(index_js, 512 * 1024)
        s = s.replace("Hello YdStore", name)
        index_js.write_text(s, encoding="utf-8", newline="\n")

    # 生成占位封面 / 图标（Pillow 不可用时沿用模板图）
    images_generated = make_placeholder_images(proj, name, version)

    return {
        "ok": True,
        "project": dirname,
        "project_dir": str(proj),
        "appid": appid,
        "meta": meta,
        "meta_json": meta,
        "placeholder_images_generated": images_generated,
        "files": [rel_posix(Path(r) / f, proj) for r, _d, fs in os.walk(proj) for f in sorted(fs)],
        "next_steps": [
            "用 ydstore_read_file 查看 a/index.js 与 a/app.js（模板是 Hello YdStore 点击计数示例）",
            "用 ydstore_write_file 重写 a/index.js（936×280 横屏、手写 Vue2 风格 render、export { _exports as default }）",
            "需要图片可放 a/assets/ 并生成 PNG（图标 256×256、封面 936×280）",
            "调用 ydstore_validate 校验，再调用 ydstore_pack 打包；默认输出到工作区 dist/，publish=true 才写入官方 repo",
        ],
    }


def tool_read_file(args):
    proj = resolve_project(args.get("project"))
    p = resolve_project_file(proj, args.get("path"))
    if not p.is_file():
        raise ToolError("文件不存在：%s" % rel_posix(p, proj) if _within(p, proj) else "文件不存在")
    txt = read_text(p)
    lines = txt.splitlines()
    total = len(lines)
    offset = args.get("offset")
    limit = args.get("limit")
    start = 1
    if offset is not None:
        try:
            start = max(1, int(offset))
        except Exception:
            raise ToolError("offset 必须是正整数（行号，从 1 开始）")
    out_lines = lines
    if offset is not None or limit is not None:
        s = start - 1
        e = total if limit is None else min(total, s + max(1, int(limit)))
        out_lines = lines[s:e]
    numbered = "\n".join("%4d| %s" % (start + i, l) for i, l in enumerate(out_lines))
    if offset is None and limit is None:
        return {"project": rel_posix(proj, WORKSPACE), "path": rel_posix(p, proj), "lines": total, "bytes": p.stat().st_size, "content": txt}
    return {"project": rel_posix(proj, WORKSPACE), "path": rel_posix(p, proj), "lines": total, "offset": start,
            "count": len(out_lines), "content": numbered}


def tool_write_file(args):
    proj = resolve_project(args.get("project"))
    p = resolve_project_file(proj, args.get("path"))
    rel = rel_posix(p, proj)
    if rel == "a/manifest.json":
        raise ToolError("a/manifest.json 由 pack_app.py 自动生成（含 cert 校验表），请勿手写；调用 ydstore_validate / ydstore_pack 即可")
    if "content" not in args or args.get("content") is None:
        raise ToolError("缺少 content 参数")
    content = str(args.get("content"))
    data = content.encode("utf-8")
    if len(data) > MAX_WRITE_BYTES:
        raise ToolError("content 过大（%d 字节，上限 %d 字节）" % (len(data), MAX_WRITE_BYTES))
    p.parent.mkdir(parents=True, exist_ok=True)
    if args.get("append"):
        with open(p, "ab") as f:
            f.write(data)
    else:
        p.write_bytes(data)
    return {"ok": True, "path": rel, "bytes": len(data), "mode": "append" if args.get("append") else "overwrite", "lines": content.count("\n") + (0 if content.endswith("\n") or content == "" else 1)}


def tool_list_files(args):
    proj = resolve_project(args.get("project"))
    files = []
    for root, dirs, fns in os.walk(proj):
        dirs.sort()
        for fn in sorted(fns):
            full = Path(root) / fn
            files.append({"path": rel_posix(full, proj), "size": full.stat().st_size})
    files.sort(key=lambda x: x["path"])
    meta = load_json(proj / "meta.json")
    return {"project": rel_posix(proj, WORKSPACE), "meta": meta, "count": len(files), "files": files}


def tool_validate(args):
    proj = resolve_project(args.get("project"))
    rc, out = run_pack(["--project", str(proj), "--check"])
    warnings, errors, ok_lines = parse_pack_output(out)
    ok = rc == 0
    res = {
        "ok": ok,
        "project": rel_posix(proj, WORKSPACE),
        "warnings": warnings,
        "errors": errors if not ok else [],
        "output": out,
        "note": "校验通过后 a/manifest.json 已生成（cert 表）；若修改了 a/ 下任何文件请重新 validate / pack",
    }
    if not ok and not res["errors"]:
        res["errors"] = [out.splitlines()[-1] if out.splitlines() else "校验失败"]
    return res


def tool_pack(args):
    proj = resolve_project(args.get("project"))
    publish = bool(args.get("publish"))
    out_arg = args.get("out")
    if publish or out_arg == "repo":
        out_dir = REPO_DIR
    elif out_arg:
        cand = Path(str(out_arg).replace("\\", "/"))
        out_dir = cand.resolve() if cand.is_absolute() else (ensure_workspace() / cand).resolve()
        if not _within(out_dir, WORKSPACE):
            raise ToolError("out 必须是工作区内的相对目录（如 dist）；写入官方源请传 publish=true 或 out=\"repo\"")
    else:
        out_dir = (ensure_workspace() / "dist").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    rc, out = run_pack(["--project", str(proj), "--out", str(out_dir)])
    warnings, errors, ok_lines = parse_pack_output(out)
    if rc != 0:
        return {"ok": False, "project": rel_posix(proj, WORKSPACE), "warnings": warnings,
                "errors": errors or [out.splitlines()[-1] if out.splitlines() else "打包失败"], "output": out}
    meta = load_json(proj / "meta.json") or {}
    appid, ver = str(meta.get("appid", "")), str(meta.get("version", ""))
    base = out_dir / "apps" / appid / ver
    pkg = base / ("%s-%s.ydapp" % (appid, ver))
    idx = load_json(out_dir / "index.json", {}) or {}
    entry = next((x for x in idx.get("apps", []) if str(x.get("appid")) == appid), None)
    return {
        "ok": True,
        "project": rel_posix(proj, WORKSPACE),
        "warnings": warnings,
        "out_dir": str(out_dir),
        "published_to_repo": out_dir == REPO_DIR,
        "ydapp": str(pkg),
        "ydapp_size": pkg.stat().st_size if pkg.is_file() else None,
        "sha256": entry.get("sha256") if entry else None,
        "index": str(out_dir / "index.json"),
        "index_apps": len(idx.get("apps", [])),
        "entry": entry,
        "output": out,
        "note": ("已写入官方源 repo/：index.json 已更新。还需运行 python publish_github.py 发布到 GitHub。" if out_dir == REPO_DIR
                 else "已打包到工作区输出目录（未改官方 repo）。本地测试可用 python -m http.server 8790 --directory \"%s\"，手机 App 自建源填 http://<电脑IP>:8790/。" % out_dir),
    }


def tool_list_apps(args):
    idx = repo_index()
    q = str(args.get("query") or "").strip().lower()
    tag = str(args.get("tag") or "").strip()
    items = []
    for a in idx.get("apps", []):
        if tag and a.get("tag") != tag:
            continue
        if q and q not in json.dumps(a, ensure_ascii=False).lower():
            continue
        items.append({
            "appid": str(a.get("appid")),
            "name": a.get("name"),
            "version": a.get("version"),
            "tag": a.get("tag"),
            "author": a.get("author"),
            "desc": a.get("desc"),
            "features": a.get("features", []),
            "size": a.get("size"),
            "url": a.get("url"),
        })
    return {"source": idx.get("name", "R3n 官方源"), "updated": idx.get("updated", ""), "total": len(idx.get("apps", [])),
            "count": len(items), "apps": items, "base_urls": ["https://r3n011.github.io/ydstore/", "https://cdn.jsdelivr.net/gh/r3n011/ydstore@main/", "https://raw.githubusercontent.com/r3n011/ydstore/main/"]}


TOOLS = [
    {
        "name": "ydstore_get_guide",
        "description": "读取 YdStore 开发者入驻文档（完整版或指定章节），以及快速上手速查表（section=\"quickstart\"）。开发 miniapp 前先读 quickstart 与「词典笔应用开发基础 / 踩坑清单」。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "section": {"type": "string", "description": "可选：章节标题关键字（如 \"2.5\"、\"踩坑\"、\"上架\"、\"FAQ\"、\"MCP\"）；留空返回全文；传 \"quickstart\" 返回速查表"},
            },
        },
    },
    {
        "name": "ydstore_list_template",
        "description": "列出官方 miniapp 工程模板（sdk/template）的文件与 meta.json / app.js / index.js 内容，供参考或复制改写。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "ydstore_suggest_appid",
        "description": "校验或分配 appid：不传 appid 时随机分配一个未占用的 8099 号段 16 位编号；传入时校验格式（^8099\\d{12}$）与是否被官方源/工作区占用。",
        "inputSchema": {
            "type": "object",
            "properties": {"appid": {"type": "string", "description": "可选：要校验的 appid，如 8099000000000201"}},
        },
    },
    {
        "name": "ydstore_init_app",
        "description": "在工作区用官方模板初始化一个新的 YdStore miniapp 工程：分配/校验 appid，复制模板与 libs/.keep，改写 meta.json 与 a/app.js / a/index.js 的名称和版本，并生成 936×280 占位封面与 256×256 占位图标。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "应用名（1–20 字，显示在词典笔桌面）"},
                "dir": {"type": "string", "description": "工作区内的工程目录名（单层，如 myapp）；默认 app-<appid 后 6 位>"},
                "appid": {"type": "string", "description": "可选：指定 appid（8099+12 位）；不传则自动分配空闲号"},
                "version": {"type": "string", "description": "版本号 x.y.z，默认 1.0.0"},
                "tag": {"type": "string", "enum": TAGS, "description": "分类，默认 其他"},
                "author": {"type": "string", "description": "作者/团队名，默认 developer"},
                "desc": {"type": "string", "description": "4–100 字简介"},
                "features": {"type": "array", "items": {"type": "string"}, "description": "1–6 条特性，每条 ≤50 字"},
            },
            "required": ["name"],
        },
    },
    {
        "name": "ydstore_read_file",
        "description": "读取工作区内某个工程的文件（文本，≤400KB；可带行号 offset/limit）。path 为工程内相对路径，如 a/index.js、meta.json。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "工程目录名（相对工作区，如 myapp）"},
                "path": {"type": "string", "description": "工程内相对路径，如 a/index.js"},
                "offset": {"type": "integer", "description": "可选：起始行号（从 1 开始）"},
                "limit": {"type": "integer", "description": "可选：读取行数"},
            },
            "required": ["project", "path"],
        },
    },
    {
        "name": "ydstore_write_file",
        "description": "写入/覆盖（或 append 追加）工作区内工程的文件，自动创建父目录。支持 a/index.js、a/app.js、a/assets/*.js、meta.json 等文本文件；不要写 a/manifest.json（由打包工具生成）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "工程目录名"},
                "path": {"type": "string", "description": "工程内相对路径，如 a/index.js"},
                "content": {"type": "string", "description": "完整文件内容（UTF-8 文本）"},
                "append": {"type": "boolean", "description": "可选：true 时追加到文件末尾，默认覆盖"},
            },
            "required": ["project", "path", "content"],
        },
    },
    {
        "name": "ydstore_list_files",
        "description": "列出工作区内某个工程的全部文件与 meta.json（用于确认工程结构和检查资源是否齐全）。",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string", "description": "工程目录名"}},
            "required": ["project"],
        },
    },
    {
        "name": "ydstore_validate",
        "description": "调用官方 sdk/pack_app.py --check 校验工程：meta.json 字段/appid/版本/分类/简介、a/ 必需文件、JS 大小、禁止 .js.bin、图标与封面 PNG，并自动生成 a/manifest.json（cert 表）。返回 ok / warnings / errors。",
        "inputSchema": {
            "type": "object",
            "properties": {"project": {"type": "string", "description": "工程目录名"}},
            "required": ["project"],
        },
    },
    {
        "name": "ydstore_pack",
        "description": "校验并打包工程为 .ydapp（zip）：默认输出到工作区 dist/（生成 apps/<appid>/<version>/… 并更新 dist/index.json，不影响官方源）；传 publish=true 或 out=\"repo\" 时才写入官方 repo/（并更新官方 index.json，随后需 publish_github.py 发布）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project": {"type": "string", "description": "工程目录名"},
                "publish": {"type": "boolean", "description": "可选：true 表示写入官方 <ydstore>/repo 并更新官方 index.json，默认 false"},
                "out": {"type": "string", "description": "可选：工作区内的输出目录（默认 dist）；\"repo\" 等价于 publish=true"},
            },
            "required": ["project"],
        },
    },
    {
        "name": "ydstore_list_apps",
        "description": "查询官方源 index.json 中的应用列表（可按关键字 / 分类过滤），用于了解已上架应用、检查 appid 与命名、参考简介/特性写法。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "可选：关键字（匹配名称/简介/作者/appid）"},
                "tag": {"type": "string", "description": "可选：分类过滤（系统工具/效率/娱乐/炫酷/学习/其他）"},
            },
        },
    },
]

TOOL_FUNCS = {
    "ydstore_get_guide": tool_get_guide,
    "ydstore_list_template": tool_list_template,
    "ydstore_suggest_appid": tool_suggest_appid,
    "ydstore_init_app": tool_init_app,
    "ydstore_read_file": tool_read_file,
    "ydstore_write_file": tool_write_file,
    "ydstore_list_files": tool_list_files,
    "ydstore_validate": tool_validate,
    "ydstore_pack": tool_pack,
    "ydstore_list_apps": tool_list_apps,
}


# --------------------------------------------------------------------------
# Resources
# --------------------------------------------------------------------------
def resource_defs():
    return [
        {"uri": "ydstore://quickstart", "name": "YdStore miniapp 速查表", "description": "936×280 miniapp 开发要点、常见坑与 MCP 工具流程", "mimeType": "text/markdown"},
        {"uri": "ydstore://docs/developer-guide", "name": "YdStore 开发者入驻文档", "description": "完整开发者文档：环境、API、打包、上架、审核规范、FAQ、AI 与 MCP", "mimeType": "text/markdown"},
        {"uri": "ydstore://docs/repo-readme", "name": "官方源 README", "description": "官方源地址、目录结构与应用列表", "mimeType": "text/markdown"},
        {"uri": "ydstore://index.json", "name": "官方源 index.json", "description": "当前官方源应用索引", "mimeType": "application/json"},
        {"uri": "ydstore://update.json", "name": "YdStore App update.json", "description": "YdStore 手机 App 自更新清单", "mimeType": "application/json"},
        {"uri": "ydstore://template/meta.json", "name": "模板 meta.json", "description": "miniapp 工程元数据示例", "mimeType": "application/json"},
        {"uri": "ydstore://template/a/app.js", "name": "模板 a/app.js", "description": "miniapp 应用入口模板源码", "mimeType": "text/javascript"},
        {"uri": "ydstore://template/a/index.js", "name": "模板 a/index.js", "description": "miniapp 首页模板源码（手写 render 示例）", "mimeType": "text/javascript"},
    ]


def resource_read(uri: str):
    if uri == "ydstore://quickstart":
        return "text/markdown", QUICKSTART
    if uri == "ydstore://docs/developer-guide":
        return "text/markdown", read_text(guide_path(), 1024 * 1024)
    if uri == "ydstore://docs/repo-readme":
        return "text/markdown", read_text(REPO_DIR / "README.md", 256 * 1024)
    if uri == "ydstore://index.json":
        return "application/json", json.dumps(repo_index(), ensure_ascii=False, indent=2)
    if uri == "ydstore://update.json":
        up = REPO_DIR / "update.json"
        return "application/json", read_text(up, 128 * 1024) if up.is_file() else "{}"
    m = re.match(r"^ydstore://template/(.+)$", uri)
    if m:
        tpl = REPO_DIR / "sdk" / "template"
        p = (tpl / m.group(1)).resolve()
        if _within(p, tpl) and p.is_file():
            mt = "application/json" if p.suffix == ".json" else "text/javascript" if p.suffix == ".js" else "text/plain"
            return mt, read_text(p, 256 * 1024)
    raise ToolError("未知资源：%s" % uri)


# --------------------------------------------------------------------------
# Prompts
# --------------------------------------------------------------------------
PROMPTS = [
    {
        "name": "develop-miniapp",
        "description": "端到端开发一个 YdStore 词典笔 miniapp：初始化工程 → 读模板/文档 → 写 936×280 页面 → 校验 → 打包。",
        "arguments": [
            {"name": "idea", "description": "应用创意 / 功能需求（越具体越好）", "required": True},
            {"name": "name", "description": "可选：应用名（1–20 字）", "required": False},
        ],
    },
    {
        "name": "review-miniapp",
        "description": "按 YdStore 审核规范与踩坑清单检查一个已有工程，并给出修改建议。",
        "arguments": [
            {"name": "project", "description": "工作区内的工程目录名", "required": True},
        ],
    },
]


def prompt_get(name: str, arguments: dict):
    arguments = arguments or {}
    if name == "develop-miniapp":
        idea = str(arguments.get("idea") or "").strip()
        if not idea:
            raise ToolError("develop-miniapp 需要参数 idea")
        nm = str(arguments.get("name") or "").strip()
        text = (
            "你要为有道词典笔 Y18（Buildroot Linux / armv7l，固件 4.61.0）开发一个 YdStore miniapp，并打包成 .ydapp。\n"
            "需求：%s\n%s\n\n"
            "请严格按以下步骤使用 ydstore MCP 工具：\n"
            "1. 调用 ydstore_get_guide(section=\"quickstart\") 和 ydstore_get_guide(section=\"2.4\")、\"2.5\"、\"2.6\" 了解运行环境、render 写法、可用 JS API 与踩坑清单；需要完整背景时读 section 2.2 / 2.3。\n"
            "2. 调用 ydstore_list_template 查看官方模板 app.js / index.js；如参考已有应用写法可调用 ydstore_list_apps。\n"
            "3. 调用 ydstore_init_app 创建工程（name 用应用名；未指定 appid 时自动分配 8099 号段空闲号）。记录返回的 project 目录名和 appid。\n"
            "4. 用 ydstore_read_file 读取 a/index.js、a/app.js、meta.json，再用 ydstore_write_file 重写 a/index.js 实现完整页面：\n"
            "   - 固定逻辑分辨率 936×280 横屏，手写 Vue2 风格 render；文件以 export { _exports as default } 结尾；\n"
            "   - 可点控件放在 y ≥ 45px（顶部 40px 会被系统下拉菜单截走）；\n"
            "   - 需要系统信息/命令时先 delete globalThis.process 再 import('process')；/proc /sys 文件先 copyFile 到 /tmp 再读；\n"
            "   - 图片放 a/assets/ 并用 file:///userdata/miniapp/data/mini_app/pkg/<appid>/a/assets/xxx.png；icons/ 或 libs/ 目录必须保留；不要写 a/manifest.json；不要提交 .js.bin；\n"
            "   - 定时器在 onUnload 里清理，频率不要高于 250ms，避免单页节点过多。\n"
            "5. 如改了应用名/分类/简介/特性，同步更新 meta.json；封面 936×280、图标 256×256（PNG）。\n"
            "6. 调用 ydstore_validate 校验，修复所有 errors 后再次校验。\n"
            "7. 调用 ydstore_pack 打包（默认输出到工作区 dist/，不要传 publish=true，除非用户明确要求写入官方源）。\n"
            "8. 向用户汇报：工程目录、appid、实现的功能、校验/打包结果、.ydapp 路径与大小，以及上架步骤（PR 或自建源）。\n"
        ) % (idea, ("应用名：%s\n" % nm) if nm else "")
        return {"description": "开发 YdStore miniapp：%s" % (nm or idea[:20]), "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}
    if name == "review-miniapp":
        proj = str(arguments.get("project") or "").strip()
        if not proj:
            raise ToolError("review-miniapp 需要参数 project")
        text = (
            "请审查工作区中的 YdStore miniapp 工程 `%s`：\n"
            "1. 调用 ydstore_list_files 与 ydstore_read_file 阅读 meta.json、a/index.js、a/app.js；必要时用 ydstore_get_guide 查看「2.6 踩坑清单」「5 审核规范」。\n"
            "2. 调用 ydstore_validate 查看校验结果与警告。\n"
            "3. 逐项检查：936×280 布局与顶部 40px 点击禁区、render/export 写法、data 与 methods 重名、process/fs 使用是否安全（先 delete globalThis.process、/proc /sys 先 copy 到 /tmp）、定时器是否 onUnload 清理、图片资源路径与体积、文案/图标是否合规、meta.json 字段是否准确。\n"
            "4. 输出问题清单（按严重程度排序）与具体修改建议；必要时直接调用 ydstore_write_file 修复，再 validate / pack 验证。\n"
        ) % proj
        return {"description": "审查工程 %s" % proj, "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}
    raise ToolError("未知 prompt：%s" % name)


# --------------------------------------------------------------------------
# JSON-RPC 2.0 循环
# --------------------------------------------------------------------------
def rpc_result(mid, result):
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def rpc_error(mid, code, message, data=None):
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": mid, "error": err}


def text_result(text: str):
    return [{"type": "text", "text": text}]


def handle_request(msg):
    """返回响应 dict；通知（无 id）返回 None。"""
    method = msg.get("method")
    mid = msg.get("id")
    is_notification = "id" not in msg
    params = msg.get("params") or {}
    try:
        if method == "initialize":
            requested = str(params.get("protocolVersion") or "")
            proto = requested if requested in SUPPORTED_PROTOCOLS else DEFAULT_PROTOCOL
            result = {
                "protocolVersion": proto,
                "capabilities": {
                    "tools": {"listChanged": False},
                    "resources": {"subscribe": False, "listChanged": False},
                    "prompts": {"listChanged": False},
                },
                "serverInfo": {"name": SERVER_NAME, "title": "YdStore MCP", "version": SERVER_VERSION},
                "instructions": (
                    "YdStore miniapp 开发 MCP：面向有道词典笔 Y18（936×280 横屏、明文 ES module、appid 8099 开头 16 位）。"
                    "开始前先调用 ydstore_get_guide(section=\"quickstart\")，再用 ydstore_init_app 建工程、ydstore_write_file 写 a/index.js、"
                    "ydstore_validate 校验、ydstore_pack 打包（默认只输出到工作区 dist/，不会改官方源）。"
                ),
            }
            return None if is_notification else rpc_result(mid, result)
        if method in ("notifications/initialized", "notifications/cancelled", "initialized"):
            return None
        if method == "ping":
            return None if is_notification else rpc_result(mid, {})
        if method == "tools/list":
            return None if is_notification else rpc_result(mid, {"tools": TOOLS})
        if method == "tools/call":
            name = params.get("name")
            arguments = params.get("arguments") or {}
            if name not in TOOL_FUNCS:
                return None if is_notification else rpc_error(mid, -32602, "未知工具：%s" % name)
            try:
                res = TOOL_FUNCS[name](arguments)
                text = json.dumps(res, ensure_ascii=False, indent=2)
                is_err = isinstance(res, dict) and res.get("ok") is False
                return None if is_notification else rpc_result(mid, {"content": text_result(text), "isError": bool(is_err)})
            except ToolError as e:
                return None if is_notification else rpc_result(mid, {"content": text_result(str(e)), "isError": True})
            except Exception as e:
                log("tool error:", name, traceback.format_exc())
                return None if is_notification else rpc_result(mid, {"content": text_result("工具执行异常：%s: %s" % (type(e).__name__, e)), "isError": True})
        if method == "resources/list":
            return None if is_notification else rpc_result(mid, {"resources": resource_defs()})
        if method == "resources/templates/list":
            return None if is_notification else rpc_result(mid, {"resourceTemplates": []})
        if method == "resources/read":
            uri = str(params.get("uri") or "")
            try:
                mt, text = resource_read(uri)
                return None if is_notification else rpc_result(mid, {"contents": [{"uri": uri, "mimeType": mt, "text": text}]})
            except ToolError as e:
                return None if is_notification else rpc_error(mid, -32002, str(e))
        if method == "prompts/list":
            return None if is_notification else rpc_result(mid, {"prompts": PROMPTS})
        if method == "prompts/get":
            name = str(params.get("name") or "")
            try:
                result = prompt_get(name, params.get("arguments") or {})
                return None if is_notification else rpc_result(mid, result)
            except ToolError as e:
                return None if is_notification else rpc_error(mid, -32602, str(e))
        if method in ("logging/setLevel", "completion/complete"):
            return None if is_notification else rpc_result(mid, {})
        if is_notification:
            return None
        return rpc_error(mid, -32601, "Method not found: %s" % method)
    except Exception as e:
        log("request error:", traceback.format_exc())
        return None if is_notification else rpc_error(mid, -32603, "Internal error: %s" % e)


def iter_messages(stream):
    """读取 JSON-RPC 消息：逐行 JSON（MCP stdio），也兼容 Content-Length 帧。"""
    while True:
        line = stream.readline()
        if not line:
            return
        s = line.strip()
        if not s:
            continue
        if s.lower().startswith("content-length:"):
            try:
                length = int(s.split(":", 1)[1].strip())
            except Exception:
                continue
            # 跳过其余头
            while True:
                h = stream.readline()
                if not h or h.strip() == "":
                    break
            body = stream.read(length)
            if not body:
                return
            try:
                yield json.loads(body)
            except Exception:
                continue
            continue
        try:
            yield json.loads(s)
        except Exception:
            log("invalid JSON line ignored:", s[:120])
            continue


def write_message(stream, obj):
    stream.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")
    stream.flush()


def main(argv=None):
    global WORKSPACE, REPO_DIR
    ap = argparse.ArgumentParser(description="YdStore MCP Server (stdio)")
    ap.add_argument("--workspace", help="miniapp 工程工作区目录（默认 %s）" % WORKSPACE)
    ap.add_argument("--repo", help="静态源仓库目录（默认 %s）" % REPO_DIR)
    ap.add_argument("--version", action="store_true", help="打印版本后退出")
    ap.add_argument("--check-env", action="store_true", help="打印环境信息（工作区 / 源仓库 / 模板 / 文档）后退出")
    args = ap.parse_args(argv)
    if args.version:
        print("ydstore-mcp", SERVER_VERSION)
        return 0
    if args.workspace:
        WORKSPACE = Path(args.workspace).expanduser().resolve()
    if args.repo:
        REPO_DIR = Path(args.repo).expanduser().resolve()
    if args.check_env:
        print(json.dumps({
            "version": SERVER_VERSION,
            "workspace": str(WORKSPACE),
            "repo": str(REPO_DIR),
            "repo_ok": (REPO_DIR / "index.json").is_file(),
            "template_ok": (REPO_DIR / "sdk" / "template" / "a" / "index.js").is_file(),
            "pack_app_ok": (REPO_DIR / "sdk" / "pack_app.py").is_file(),
            "guide_ok": (REPO_DIR / "docs" / "开发者入驻.md").is_file(),
        }, ensure_ascii=False, indent=2))
        return 0

    try:
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ensure_workspace()
    log("server %s started; workspace=%s repo=%s" % (SERVER_VERSION, WORKSPACE, REPO_DIR))
    out = sys.stdout
    for msg in iter_messages(sys.stdin):
        if isinstance(msg, list):
            res = [r for r in (handle_request(m) for m in msg if isinstance(m, dict)) if r is not None]
            if res:
                write_message(out, res)
            continue
        if not isinstance(msg, dict):
            continue
        resp = handle_request(msg)
        if resp is not None:
            write_message(out, resp)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
