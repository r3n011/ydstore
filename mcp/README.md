# YdStore MCP Server

让 AI（Claude Desktop / Claude Code / OpenCode / Cursor 等支持 MCP 的客户端）直接开发、校验并打包 **YdStore miniapp**（有道词典笔 Y18，936×280 横屏）。

- 纯 Python 3.9+ 标准库实现（Pillow 可选，用来生成占位封面/图标），零第三方依赖
- 传输：MCP stdio（JSON-RPC 2.0 逐行 JSON，兼容 Content-Length 帧）
- 文件：`ydstore_mcp.py`（服务端）、`selftest.py`（自测脚本）
- 发布到 GitHub 仓库后，本目录位于源仓库的 `mcp/`（功能相同，默认仓库根自动识别）

## 启动

```powershell
# 以下路径按你的实际位置替换（工作区源码在 ydstore\mcp\，GitHub 仓库里在 <clone>\mcp\）
python C:\ydstore\mcp\ydstore_mcp.py
# 可选参数
python C:\ydstore\mcp\ydstore_mcp.py --workspace D:\YdStoreProjects --repo C:\ydstore\repo
python C:\ydstore\mcp\ydstore_mcp.py --check-env     # 打印工作区 / 源仓库 / 模板 / 文档路径
python C:\ydstore\mcp\ydstore_mcp.py --version
```

| 环境变量 | 说明 | 默认值 |
| --- | --- | --- |
| `YDSTORE_WORKSPACE` | AI 创建/读写 miniapp 工程的工作区（工具只能访问这个目录） | `ydstore/mcp/workspace/`（或 `repo/mcp/workspace/`） |
| `YDSTORE_REPO` | 静态源仓库目录（读取 `index.json`、`docs/`、`sdk/`；`publish=true` 时写入这里） | 自动识别 `ydstore/repo/` 或仓库根 |

## 客户端配置

### OpenCode（`opencode.json`，V2 配置：服务在 `mcp.servers` 下）

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "ydstore": {
        "type": "local",
        "command": ["python", "C:\\ydstore\\mcp\\ydstore_mcp.py"],
        "protocol": "legacy",
        "cwd": "C:\\ydstore",
        "environment": {
          "YDSTORE_WORKSPACE": "D:\\YdStoreProjects"
        }
      }
    }
  }
}
```

> 把 `C:\ydstore` 换成实际位置（用 GitHub 仓库副本时脚本在 `<clone>\mcp\ydstore_mcp.py`，`--repo` 可省略）。`protocol: "legacy"` 让 OpenCode 直接走经典 `initialize` 握手（不先探测 2026-07-28 的 `server/discover`），启动更快；不写也能回退兼容。改完配置保存即生效（OpenCode 会自动重载 MCP）。

### Claude Desktop（`claude_desktop_config.json`）

```json
{
  "mcpServers": {
    "ydstore": {
      "command": "python",
      "args": ["C:\\ydstore\\mcp\\ydstore_mcp.py"],
      "env": {
        "YDSTORE_WORKSPACE": "D:\\YdStoreProjects"
      }
    }
  }
}
```

### Cursor / 其它 MCP 客户端

```json
{
  "mcpServers": {
    "ydstore": {
      "command": "python",
      "args": ["C:\\ydstore\\mcp\\ydstore_mcp.py", "--workspace", "D:\\YdStoreProjects"]
    }
  }
}
```

> 把 `C:\ydstore` 换成实际位置。没有系统 `python` 时把 `python` 换成 `py` 或 Python 解释器的绝对路径。Windows 下路径分隔符用 `\\`。

## 工具（10 个）

| 工具 | 作用 | 关键参数 |
| --- | --- | --- |
| `ydstore_get_guide` | 读开发者入驻文档 / 指定章节 / 速查表 | `section`（如 `quickstart`、`2.5`、`踩坑`、`上架`、`FAQ`、`MCP`） |
| `ydstore_list_template` | 列出官方模板文件并返回 `meta.json`、`a/app.js`、`a/index.js` 内容 | — |
| `ydstore_suggest_appid` | 分配空闲 `8099` 号段 appid，或校验指定 appid 格式/是否被占用 | `appid?` |
| `ydstore_init_app` | 从模板创建工程：写 `meta.json`、改写 `a/app.js` / `a/index.js` 名称与版本、生成 936×280 占位封面与 256×256 占位图标、补 `a/libs/.keep` | `name`（必填）、`dir`、`appid`、`version`、`tag`、`author`、`desc`、`features` |
| `ydstore_read_file` | 读取工程内文本文件（≤400KB，可带行号） | `project`、`path`、`offset?`、`limit?` |
| `ydstore_write_file` | 覆盖 / 追加写工程文件（自动建目录；禁止写 `a/manifest.json`） | `project`、`path`、`content`、`append?` |
| `ydstore_list_files` | 列出工程文件与 `meta.json` | `project` |
| `ydstore_validate` | 调用官方 `sdk/pack_app.py --check`：字段/体积/`.js.bin`/PNG 校验，并生成 `a/manifest.json` | `project` |
| `ydstore_pack` | 校验并打包 `.ydapp`；默认输出到工作区 `dist/`（不动官方源），`publish=true` 或 `out="repo"` 才写入 `repo/` 并更新官方 `index.json` | `project`、`publish?`、`out?` |
| `ydstore_list_apps` | 查询官方源 `index.json` 应用列表（关键字 / 分类过滤） | `query?`、`tag?` |

### 资源（resources）

`ydstore://quickstart`、`ydstore://docs/developer-guide`、`ydstore://docs/repo-readme`、`ydstore://index.json`、`ydstore://update.json`、`ydstore://template/meta.json`、`ydstore://template/a/app.js`、`ydstore://template/a/index.js`

### 提示词（prompts）

- `develop-miniapp(idea, name?)`：初始化 → 读模板/文档 → 写页面 → 校验 → 打包的完整流程
- `review-miniapp(project)`：按踩坑清单与审核规范审查已有工程

## 典型 AI 开发闭环

```
ydstore_get_guide(section="quickstart")
  → ydstore_init_app(name="电池胶囊", dir="batterypill")
  → ydstore_read_file(project, "a/index.js") / ydstore_list_template
  → ydstore_write_file(project, "a/index.js", <936×280 手写 render 页面>)
  → ydstore_validate(project)      # 自动生成 a/manifest.json，修复 errors
  → ydstore_pack(project)          # 输出 <workspace>/dist/apps/<appid>/<version>/*.ydapp
  → 本地测试：python -m http.server 8790 --directory <workspace>/dist
             手机 YdStore → 设备 → 下载源 → 自建源… 填 http://<电脑IP>:8790/
  → 上架：ydstore_pack(project, publish=true) 后运行 python publish_github.py 或提 PR
```

## 安全与边界

- 所有文件操作都被限制在 `--workspace` 目录内：拒绝 `../`、绝对路径越界、符号链接逃逸
- 禁止 AI 手写 `a/manifest.json`（必须由 `pack_app.py` 生成 cert 表）
- 只有显式 `publish=true` / `out="repo"` 才会改动官方 `repo/`；默认打包到工作区 `dist/`
- 单次写入上限 600KB、读取上限 400KB（JS 单文件需 ≤300KB，由校验器检查）
- 工具输出统一为 JSON 文本；stdout 只输出 JSON-RPC，日志走 stderr

## 自测

```powershell
python C:\ydstore\mcp\selftest.py
```

自测覆盖：`initialize` → `tools/list` → `resources/list|read` → `prompts/list|get` → `get_guide` → `list_template` → `list_apps` → `suggest_appid` → `init_app`（含重复目录/越界写入/`manifest.json` 守卫）→ `read_file` / `write_file` → `validate`（成功 + 失败路径）→ `pack`（生成 `.ydapp` 并用 `pack_app.py` 独立复检 zip 内容与 `index.json`）→ `ping` / 未知方法。
