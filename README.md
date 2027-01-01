# YdStore 官方源 · Y18 词典笔应用商店

这是 **YdStore（有道词典笔 Y18 应用商店，v0.12）** 的官方静态下载源：`index.json` + 应用包 `.ydapp` + 手机 App 自更新清单 `update.json`。
手机端 YdStore App 通过 USB（C-to-C）连接词典笔后，会自动解锁并把这些应用安装到词典笔桌面。

- 官网源：<https://r3n011.github.io/ydstore/>
- GitHub：<https://github.com/r3n011/ydstore> · Releases：<https://github.com/r3n011/ydstore/releases>
- 宣传片（62.3s / 1080p / 神经语音旁白）：[`promo/YdStore-promo-1080p.mp4`](promo/YdStore-promo-1080p.mp4) · 海报 [`promo/poster.png`](promo/poster.png) · 分镜 [`promo/storyboard.md`](promo/storyboard.md)
- 开发者文档：[docs/开发者入驻.md](docs/开发者入驻.md)（运行环境、渲染写法、JS API、踩坑清单、打包上架、审核规范、FAQ、**AI + MCP**）

## 源地址（Base URL，末尾拼 `index.json` / `update.json`）

| 方式 | Base URL | 说明 |
| --- | --- | --- |
| **GitHub Pages（官方源，推荐）** | `https://r3n011.github.io/ydstore/` | 已开启 Pages |
| jsDelivr CDN | `https://fastly.jsdelivr.net/gh/r3n011/ydstore@main/`（及 `gcore.jsdelivr.net` / `testingcf.jsdelivr.net` / `cdn.jsdelivr.net`） | 国内备选，自动缓存 |
| ghproxy 镜像 | `https://ghproxy.net/https://raw.githubusercontent.com/r3n011/ydstore/main/`、`https://gh-proxy.com/https://raw.githubusercontent.com/r3n011/ydstore/main/` | 国内加速 |
| GitHub Raw | `https://raw.githubusercontent.com/r3n011/ydstore/main/` | 备用 |

手机 App 的「自动加速」会并发竞速以上 8 个镜像（`index.json`、`update.json`、`.ydapp`、更新 APK 均支持）。

## 仓库结构

```
index.json                                     商店索引
update.json                                    YdStore 手机 App 自更新清单（versionCode / APK / sha256 / 更新说明）
apps/<appid>/<version>/<appid>-<version>.ydapp 应用包（zip，内容 = 词典笔的 a/ 目录）
apps/<appid>/<version>/icon.png                图标
apps/<appid>/<version>/cover.png               封面（936×280）
docs/开发者入驻.md                              开发者入驻 / 上架 / 规范 / FAQ / AI + MCP
sdk/pack_app.py                                校验 + 打包 + 写索引工具
sdk/template/                                  最小可运行工程模板（Hello YdStore）
mcp/                                           YdStore MCP Server（AI 直接开发 / 校验 / 打包 miniapp）
promo/                                         宣传片、海报、分镜与关键帧
```

## 应用列表（当前 5 个）

| appid | 名称 | 分类 | 说明 |
| --- | --- | --- | --- |
| 8099000000000001 | YDTOOL 工具箱 | 系统工具 | 设备状态面板（电量/存储/网络/型号/时间，两页切换） |
| 8099000000000002 | 计算器 | 效率 | 四则运算 / 百分比 / 连续计算，0.1+0.2=0.3 不出错 |
| 8099000000000003 | 音乐播放器 | 娱乐 | 封面 / 同步歌词 / 拼音搜索 / 随机播放 / 睡眠定时 |
| 8099000000000004 | R3n_011 特别主页 | 炫酷 | 彩虹故障标题 / 代码打字机 / 组件 / 动效 |
| 8099000000000101 | Hello YdStore | 其他 | 开发者模板示例（源码在 `sdk/template`） |

## 手机 App 自更新（GitHub Releases）

- 最新版本 **0.12**（versionCode 12）：`https://github.com/r3n011/ydstore/releases/download/v0.12/YdStore-0.12.apk`（1,178,056 字节，SHA-256 `7bbf49d39531f3cedbb683bd4548a663f7fbac79ebdb9b9aed305238a43665ed`）
- App 启动 5 秒后静默读取各镜像的 `update.json`，`versionCode` 更大时弹出「软件更新」面板 → 立即更新 → 下载（GitHub 直链 + ghproxy 镜像）→ 校验大小与 SHA-256 → 调起系统安装器；`update.json` 全部不可达时回退 GitHub Releases API。
- 发布脚本（工作区 `ydstore/`）：`python make_update.py`（上传 Release 资产 + 写 `update.json`）→ `python publish_github.py`（推送本仓库）。

## 提交你的应用

1. 复制 `sdk/template` 改 `meta.json` / `a/index.js` / `cover.png`（或让 AI 用 `mcp/` 里的 MCP Server 一键初始化）；
2. `python sdk/pack_app.py --project myapp --check` 校验通过；
3. `python sdk/pack_app.py --project myapp --out repo` 生成 `apps/...` 并更新 `index.json`；
4. 向本仓库提 PR（或 issue 附 `.ydapp`），审核合并后所有用户刷新即可看到。

**用 AI 开发**：把 `mcp/ydstore_mcp.py` 配置为 MCP 客户端（OpenCode / Claude Desktop / Cursor 等）的本地 stdio 服务，即可用自然语言完成 `init_app → write_file → validate → pack`；配置示例与工具列表见 [mcp/README.md](mcp/README.md) 与 [docs/开发者入驻.md](docs/开发者入驻.md) §8。

详细文档见 **[docs/开发者入驻.md](docs/开发者入驻.md)**（运行环境、页面写法、可用 JS API、踩坑清单、打包与自测、上架流程、审核规范、FAQ、MCP、宣传片）。
