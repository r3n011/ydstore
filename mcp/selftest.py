#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YdStore MCP Server 自测：通过 stdio 走完整 JSON-RPC 流程。

用法：python selftest.py [--keep]
流程：initialize → tools/list → resources/list → resources/read → prompts/list → prompts/get
      → init_app → list_files → read_file → write_file(index.js) → validate → pack（到工作区临时 dist）
      → pack 后再次用 pack_app.py --check 校验生成的 .ydapp 内容 → list_apps → suggest_appid。
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVER = HERE / "ydstore_mcp.py"


def _find_repo() -> Path:
    for cand in (HERE.parent / "repo", HERE.parent, HERE.parent.parent / "repo"):
        if (cand / "index.json").is_file() and (cand / "sdk" / "pack_app.py").is_file():
            return cand
    return HERE.parent / "repo"


REPO = _find_repo()


class Client:
    def __init__(self, workspace):
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        self.p = subprocess.Popen(
            [sys.executable, str(SERVER), "--workspace", str(workspace)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding="utf-8", errors="replace", env=env, bufsize=1,
        )
        self.n = 0

    def send(self, method, params=None, notify=False):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            self.n += 1
            msg["id"] = self.n
        self.p.stdin.write(json.dumps(msg, ensure_ascii=False) + "\n")
        self.p.stdin.flush()
        if notify:
            return None
        line = self.p.stdout.readline()
        if not line:
            err = self.p.stderr.read()
            raise RuntimeError("server closed, stderr: " + err)
        return json.loads(line)

    def call(self, name, args=None):
        r = self.send("tools/call", {"name": name, "arguments": args or {}})
        assert "result" in r, r
        res = r["result"]
        text = res["content"][0]["text"]
        try:
            return json.loads(text), res.get("isError", False)
        except Exception:
            return text, res.get("isError", False)

    def close(self):
        try:
            self.p.stdin.close()
        except Exception:
            pass
        try:
            self.p.wait(timeout=10)
        except Exception:
            self.p.kill()


def main():
    keep = "--keep" in sys.argv
    ws = Path(tempfile.mkdtemp(prefix="ydstore_mcp_test_"))
    c = Client(ws)
    try:
        r = c.send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "selftest", "version": "1.0"}})
        assert r["result"]["protocolVersion"] == "2025-06-18", r
        assert r["result"]["serverInfo"]["name"] == "ydstore"
        print("initialize OK:", r["result"]["serverInfo"], "capabilities:", sorted(r["result"]["capabilities"].keys()))
        c.send("notifications/initialized", {}, notify=True)

        r = c.send("tools/list", {})
        names = [t["name"] for t in r["result"]["tools"]]
        assert len(names) == 10, names
        print("tools/list OK:", ", ".join(names))

        r = c.send("resources/list", {})
        uris = [x["uri"] for x in r["result"]["resources"]]
        assert "ydstore://quickstart" in uris and "ydstore://docs/developer-guide" in uris
        print("resources/list OK:", len(uris), "resources")
        r = c.send("resources/read", {"uri": "ydstore://quickstart"})
        assert "936×280" in r["result"]["contents"][0]["text"]
        r = c.send("resources/read", {"uri": "ydstore://template/a/index.js"})
        assert "export { _exports as default };" in r["result"]["contents"][0]["text"]
        r = c.send("resources/read", {"uri": "ydstore://docs/developer-guide"})
        print("resources/read OK: guide", len(r["result"]["contents"][0]["text"]), "chars")

        r = c.send("prompts/list", {})
        assert [p["name"] for p in r["result"]["prompts"]] == ["develop-miniapp", "review-miniapp"]
        r = c.send("prompts/get", {"name": "develop-miniapp", "arguments": {"idea": "一个显示电量的应用"}})
        assert "ydstore_init_app" in r["result"]["messages"][0]["content"]["text"]
        print("prompts OK")

        g, _ = c.call("ydstore_get_guide", {"section": "quickstart"})
        assert "936×280" in g
        g, _ = c.call("ydstore_get_guide", {"section": "2.5"})
        assert "fs" in g and "process" in g
        print("get_guide OK (quickstart + section 2.5)")

        tpl, _ = c.call("ydstore_list_template")
        assert tpl["meta"]["appid"] == "8099000000000101" and len(tpl["files"]) >= 5
        print("list_template OK:", len(tpl["files"]), "files")

        apps, _ = c.call("ydstore_list_apps", {})
        assert apps["total"] >= 5
        s, _ = c.call("ydstore_list_apps", {"query": "计算器"})
        assert s["count"] == 1 and s["apps"][0]["appid"] == "8099000000000002"
        print("list_apps OK:", apps["total"], "official apps")

        sg, _ = c.call("ydstore_suggest_appid", {})
        assert sg["ok"] and len(sg["appid"]) == 16 and sg["appid"].startswith("8099")
        bad, is_err = c.call("ydstore_suggest_appid", {"appid": "1234"})
        assert bad["ok"] is False
        taken, _ = c.call("ydstore_suggest_appid", {"appid": "8099000000000002"})
        assert taken["ok"] is False and taken["taken"] is True
        print("suggest_appid OK:", sg["appid"], "| taken/bad rejected")

        init, is_err = c.call("ydstore_init_app", {"name": "电量胶囊", "dir": "powerpill", "tag": "系统工具", "author": "selftest", "desc": "测试用应用：在词典笔上显示电量与时间。"})
        assert not is_err and init["ok"], init
        appid = init["appid"]
        project = ws / "powerpill"
        assert project.is_dir() and (project / "a" / "index.js").is_file() and (project / "a" / "libs" / ".keep").is_file()
        meta = json.loads((project / "meta.json").read_text(encoding="utf-8"))
        assert meta["appid"] == appid and meta["name"] == "电量胶囊"
        assert "电量胶囊" in (project / "a" / "index.js").read_text(encoding="utf-8")
        print("init_app OK:", appid, "dir=powerpill, images_generated=", init["placeholder_images_generated"])

        # 重复目录应失败
        dup, dup_err = c.call("ydstore_init_app", {"name": "重复", "dir": "powerpill"})
        assert dup_err, "same dir should fail"
        # 越界写入应失败
        esc, esc_err = c.call("ydstore_write_file", {"project": "powerpill", "path": "../evil.txt", "content": "x"})
        assert esc_err and not (ws.parent / "evil.txt").exists()
        # manifest.json 禁止手写
        man, man_err = c.call("ydstore_write_file", {"project": "powerpill", "path": "a/manifest.json", "content": "{}"})
        assert man_err
        print("guards OK (duplicate dir / path traversal / manifest.json)")

        files, _ = c.call("ydstore_list_files", {"project": "powerpill"})
        paths = [f["path"] for f in files["files"]]
        assert "a/index.js" in paths and "cover.png" in paths and "a/app_icon.png" in paths
        rf, _ = c.call("ydstore_read_file", {"project": "powerpill", "path": "a/app.js", "offset": 200, "limit": 20})
        assert "count" in rf and "App$1.meta.name" in rf["content"]
        print("list_files / read_file(offset) OK:", len(paths), "files")

        new_index = """// 电量胶囊 —— selftest 写入的 936x280 页面
var script = {
  data() { return { level: 86, taps: 0 }; },
  methods: {
    refresh() { this.taps = this.taps + 1; this.level = 86 - (this.taps % 5); }
  }
};
var style = { "_": {
  "pp-root": { "width": "936px", "height": "280px", "flexDirection": "row", "alignItems": "center", "backgroundColor": "#0d1117", "paddingLeft": "44px", "paddingRight": "44px", "boxSizing": "border-box" },
  "pp-title": { "color": "#ffffff", "fontSize": "52px", "fontWeight": "700", "lineHeight": "64px" },
  "pp-sub": { "color": "#8b98a9", "fontSize": "20px", "lineHeight": "30px", "marginTop": "8px" },
  "pp-btn": { "height": "64px", "borderRadius": "32px", "backgroundColor": "#2ea043", "paddingLeft": "36px", "paddingRight": "36px", "marginLeft": "40px", "justifyContent": "center", "alignItems": "center" },
  "pp-btn-text": { "color": "#ffffff", "fontSize": "24px", "fontWeight": "700", "lineHeight": "30px" }
} };
var render = function () {
  var _vm = this; var _c = _vm._self._c || _vm.$createElement;
  return _c('div', { staticClass: ["pp-root"] }, [
    _c('div', { staticClass: ["pp-col"] }, [
      _c('text', { staticClass: ["pp-title"] }, [_vm._v("电量 " + _vm._s(_vm.level) + "%")]),
      _c('text', { staticClass: ["pp-sub"] }, [_vm._v("点击右侧按钮刷新 · YdStore selftest")])
    ]),
    _c('div', { staticClass: ["pp-btn"], on: { click: function () { return _vm.refresh(); } } }, [
      _c('text', { staticClass: ["pp-btn-text"] }, [_vm._v("刷新")])
    ])
  ]);
};
render._withStripped = true;
const _exports = script;
_exports.render = render;
_exports.staticRenderFns = [];
_exports._compiled = true;
_exports._scopeId = 'data-v-pp';
_exports.themes = {};
_exports.style = Object.assign({}, style['_']);
_exports.__file = 'src/pages/index/index.vue';
export { _exports as default };
"""
        wr, _ = c.call("ydstore_write_file", {"project": "powerpill", "path": "a/index.js", "content": new_index})
        assert wr["ok"] and wr["path"] == "a/index.js"

        v, verr = c.call("ydstore_validate", {"project": "powerpill"})
        assert v["ok"] and not v["errors"], v
        assert (project / "a" / "manifest.json").is_file()
        print("validate OK (manifest.json generated); warnings:", v["warnings"])

        pk, perr = c.call("ydstore_pack", {"project": "powerpill"})
        assert not perr and pk["ok"], pk
        ydapp = Path(pk["ydapp"])
        assert ydapp.is_file() and ydapp.stat().st_size == pk["ydapp_size"] and pk["sha256"]
        with zipfile.ZipFile(ydapp) as z:
            znames = set(z.namelist())
            assert {"app.js", "index.js", "app_icon.png", "manifest.json", "libs/.keep"} <= znames, znames
            man = json.loads(z.read("manifest.json").decode("utf-8"))
            assert man["appid"] == appid and "index.js" in man["cert"] and man["cert"]["index.js"]["md5"]
        assert Path(pk["index"]).is_file() and pk["index_apps"] == 1
        assert pk["published_to_repo"] is False
        print("pack OK:", ydapp.name, pk["ydapp_size"], "bytes, sha256", pk["sha256"][:12], "->", pk["out_dir"])

        # 用官方 pack_app.py 再检查一次导出目录里的 .ydapp 是否可被独立校验/读取
        check = subprocess.run([sys.executable, str(REPO / "sdk" / "pack_app.py"), "--project", str(project), "--check"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
        assert check.returncode == 0, check.stdout + check.stderr
        print("independent pack_app.py --check OK")

        # 校验失败路径
        c.call("ydstore_write_file", {"project": "powerpill", "path": "meta.json", "content": json.dumps({"appid": "123", "name": "x", "version": "1", "tag": "不存在", "desc": "短", "features": [], "author": "a"}, ensure_ascii=False)})
        bad_v, bad_err = c.call("ydstore_validate", {"project": "powerpill"})
        assert bad_err and bad_v["ok"] is False and bad_v["errors"]
        print("validate failure path OK:", bad_v["errors"][0])

        # ping & unknown method
        assert c.send("ping", {})["result"] == {}
        unk = c.send("no/such/method", {})
        assert unk["error"]["code"] == -32601
        print("ping / unknown-method OK")

        print("\nALL MCP SELFTEST PASSED")
    finally:
        c.close()
        if not keep:
            shutil.rmtree(ws, ignore_errors=True)
        else:
            print("workspace kept:", ws)
    return 0


if __name__ == "__main__":
    sys.exit(main())
