#!/usr/bin/env python3
"""YdStore 开发者打包 / 校验工具（Python 3.8+，标准库，无第三方依赖）

用法:
  python pack_app.py --project <应用工程目录> --out <源仓库目录>   # 校验 + 打包 + 写入源索引
  python pack_app.py --project <应用工程目录> --check            # 只校验，不打包

应用工程目录结构:
  myapp/
    meta.json     应用元数据: appid / name / version / tag / desc / features / author
    cover.png     封面图（建议 936x280，PNG）
    a/            词典笔 miniapp 应用包:
                    app.js         应用入口（App 类 + $falcon.__loadModuleDefault）
                    index.js       首页（export default 组件：render / style / 生命周期）
                    app_icon.png   应用图标（建议 256x256 PNG）
                    assets/ icons/ 其它资源（按需）
                    manifest.json  由本工具自动生成（cert md5/size 表，不要手改）
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import struct
import sys
import time
import zipfile

APPID_RE = re.compile(r"^8099\d{12}$")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
TAGS = ["系统工具", "效率", "娱乐", "炫酷", "学习", "其他"]
MAX_JS = 300 * 1024


def png_size(data):
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    w, h = struct.unpack(">II", data[16:24])
    return w, h


def fail(msg):
    print("ERROR:", msg)
    sys.exit(1)


def validate_meta(meta, project):
    for k in ("appid", "name", "version", "tag", "desc", "features", "author"):
        if k not in meta:
            fail("meta.json 缺少字段: " + k)
    if not APPID_RE.match(str(meta["appid"])):
        fail("appid 必须是 8099 开头的 16 位数字（社区号段，如 8099000000000101）")
    if not (1 <= len(str(meta["name"])) <= 20):
        fail("name 长度需在 1~20 字符之间")
    if not VERSION_RE.match(str(meta["version"])):
        fail("version 必须形如 1.0.0")
    if meta["tag"] not in TAGS:
        fail("tag 必须是以下之一: " + " / ".join(TAGS))
    if not (4 <= len(str(meta["desc"])) <= 100):
        fail("desc 长度需在 4~100 字符之间")
    feats = meta["features"]
    if not isinstance(feats, list) or not (1 <= len(feats) <= 6):
        fail("features 必须是 1~6 条字符串的数组")
    for f in feats:
        if not isinstance(f, str) or len(f) > 50:
            fail("features 每条需为字符串且不超过 50 字")


def validate_project(project):
    meta_path = os.path.join(project, "meta.json")
    if not os.path.isfile(meta_path):
        fail("找不到 meta.json")
    with open(meta_path, encoding="utf-8") as f:
        meta = json.load(f)
    validate_meta(meta, project)
    a = os.path.join(project, "a")
    if not os.path.isdir(a):
        fail("找不到 a/ 目录")
    for req in ("app.js", "index.js", "app_icon.png"):
        p = os.path.join(a, req)
        if not os.path.isfile(p):
            fail("a/ 缺少必需文件: " + req)
    for fn in ("app.js", "index.js"):
        sz = os.path.getsize(os.path.join(a, fn))
        if sz > MAX_JS:
            fail("%s 超过 %d KB，请精简代码" % (fn, MAX_JS // 1024))
    for root, _d, files in os.walk(a):
        for fn in files:
            if fn.endswith(".js.bin"):
                fail("检测到 .js.bin 字节码文件：YdStore 只接受明文 .js（不要提交 .js.bin）")
    icon = open(os.path.join(a, "app_icon.png"), "rb").read()
    isz = png_size(icon)
    if not isz:
        fail("a/app_icon.png 不是合法 PNG")
    if isz[0] != isz[1] or not (128 <= isz[0] <= 512):
        print("WARN: 图标建议为 256x256 的正方形 PNG，当前 %dx%d" % isz)
    cover_path = os.path.join(project, "cover.png")
    if not os.path.isfile(cover_path):
        fail("缺少 cover.png（封面图，建议 936x280 PNG）")
    csz = png_size(open(cover_path, "rb").read())
    if not csz:
        fail("cover.png 不是合法 PNG")
    if abs(csz[0] / max(1, csz[1]) - 936 / 280) > 0.25:
        print("WARN: 封面建议 936x280（当前 %dx%d）" % csz)
    # 重新生成 manifest.json（cert = 除 manifest.json 外所有文件的 size + md5）
    cert = {}
    for root, _d, files in os.walk(a):
        for fn in sorted(files):
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, a).replace("\\", "/")
            if rel == "manifest.json":
                continue
            data = open(full, "rb").read()
            cert[rel] = {"size": len(data), "md5": hashlib.md5(data).hexdigest()}
    manifest = {
        "appName": meta["name"],
        "version": meta["version"],
        "appid": str(meta["appid"]),
        "icon": "app_icon.png",
        "quickjs": {"version": "20200705", "bigNum": False},
        "meta": {"otaVersion": "4.61.0"},
        "props": {
            "supportUninstall": True,
            "addDesktop": {
                "coco_platform": True, "almond_platform": True, "x3s_platform": True,
                "plum_platform": True, "pear_platform": True, "peach_platform": True,
                "exam_platform": True, "hermes_platform": True, "melon_platform": True,
                "olive_platform": True, "apollo_platform": True, "hermes_plus_platform": True,
                "y03_platform": True, "y06_platform": True, "y05_platform": True,
                "y02_1_platform": True, "y07_platform": True, "y16_platform": True,
            },
        },
        "cert": cert,
    }
    with open(os.path.join(a, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return meta, a, icon, cover_path


def build(project, out_dir):
    meta, a, icon, cover_path = validate_project(project)
    appid, ver = str(meta["appid"]), meta["version"]
    base = os.path.join(out_dir, "apps", appid, ver)
    os.makedirs(base, exist_ok=True)
    pkg_rel = "apps/%s/%s/%s-%s.ydapp" % (appid, ver, appid, ver)
    pkg_path = os.path.join(out_dir, pkg_rel)
    with zipfile.ZipFile(pkg_path, "w", zipfile.ZIP_DEFLATED) as z:
        for root, _d, files in os.walk(a):
            for fn in sorted(files):
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, a).replace("\\", "/")
                z.write(full, rel)
    shutil.copyfile(os.path.join(a, "app_icon.png"), os.path.join(base, "icon.png"))
    shutil.copyfile(cover_path, os.path.join(base, "cover.png"))
    data = open(pkg_path, "rb").read()
    entry = {
        "appid": appid,
        "name": meta["name"],
        "version": ver,
        "tag": meta["tag"],
        "author": meta["author"],
        "desc": meta["desc"],
        "features": meta["features"],
        "icon": "apps/%s/%s/icon.png" % (appid, ver),
        "cover": "apps/%s/%s/cover.png" % (appid, ver),
        "screenshots": ["apps/%s/%s/cover.png" % (appid, ver)],
        "url": pkg_rel,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "minFirmware": "4.61.0",
    }
    idx_path = os.path.join(out_dir, "index.json")
    if os.path.isfile(idx_path):
        with open(idx_path, encoding="utf-8") as f:
            idx = json.load(f)
    else:
        idx = {"schema": 1, "name": "R3n 官方源", "updated": "", "apps": []}
    apps = [x for x in idx.get("apps", []) if str(x.get("appid")) != appid]
    apps.append(entry)
    apps.sort(key=lambda x: str(x.get("appid")))
    idx["apps"] = apps
    idx["updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with open(idx_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(idx, f, ensure_ascii=False, indent=2)
        f.write("\n")
    print("OK  %s  %s v%s (%d bytes, sha256=%s...)" % (meta["name"], appid, ver, len(data), entry["sha256"][:12]))
    print("    package: %s" % pkg_path)
    print("    index:   %s (%d apps)" % (idx_path, len(apps)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True, help="应用工程目录（含 meta.json / cover.png / a/）")
    ap.add_argument("--out", help="源仓库目录（输出到 <out>/apps/... 并更新 <out>/index.json）")
    ap.add_argument("--check", action="store_true", help="只校验，不打包")
    args = ap.parse_args()
    if args.check or not args.out:
        validate_project(args.project)
        print("VALID OK:", args.project)
    else:
        build(args.project, args.out)


if __name__ == "__main__":
    main()
