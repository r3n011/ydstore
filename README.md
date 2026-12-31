# YdStore 官方源 · Y18 词典笔应用商店

这是 **YdStore（有道词典笔 Y18 应用商店）** 的官方静态下载源：`index.json` + 应用包 `.ydapp`。
手机端 YdStore App 通过 USB（C-to-C）连接词典笔后，会自动解锁并把这些应用安装到词典笔桌面。

## 源地址（Base URL，末尾拼 `index.json`）

| 方式 | URL |
| --- | --- |
| **GitHub Pages（官方源，推荐）** | `https://r3n011.github.io/ydstore/index.json` |
| jsDelivr（国内备选） | `https://cdn.jsdelivr.net/gh/r3n011/ydstore@main/index.json` |
| GitHub Raw（备用） | `https://raw.githubusercontent.com/r3n011/ydstore/main/index.json` |

## 仓库结构

```
index.json                                     商店索引
apps/<appid>/<version>/<appid>-<version>.ydapp 应用包（zip，内容 = 词典笔的 a/ 目录）
apps/<appid>/<version>/icon.png                图标
apps/<appid>/<version>/cover.png               封面（936×280）
docs/开发者入驻.md                              开发者入驻 / 上架 / 规范 / FAQ
sdk/pack_app.py                                校验 + 打包 + 写索引工具
sdk/template/                                  最小可运行工程模板（Hello YdStore）
```

## 应用列表

| appid | 名称 | 分类 | 说明 |
| --- | --- | --- | --- |
| 8099000000000001 | YDTOOL 工具箱 | 系统工具 | 设备状态面板（电量/存储/网络/型号） |
| 8099000000000002 | 计算器 | 效率 | 四则运算 / 百分比 / 连续计算 |
| 8099000000000003 | 音乐播放器 | 娱乐 | 封面 / 同步歌词 / 拼音搜索 / 随机播放 / 睡眠定时 |
| 8099000000000004 | R3n_011 特别主页 | 炫酷 | 彩虹故障标题 / 代码打字机 / 组件 / 动效 |
| 8099000000000101 | Hello YdStore | 其他 | 开发者模板示例（源码在 `sdk/template`） |

## 提交你的应用

1. 复制 `sdk/template` 改 `meta.json` / `a/index.js` / `cover.png`；
2. `python sdk/pack_app.py --project myapp --check` 校验通过；
3. `python sdk/pack_app.py --project myapp --out repo` 生成 `apps/...` 并更新 `index.json`；
4. 向本仓库提 PR（或 issue 附 `.ydapp`），审核合并后所有用户刷新即可看到。

详细文档见 **[docs/开发者入驻.md](docs/开发者入驻.md)**（运行环境、页面写法、可用 JS API、踩坑清单、审核规范、FAQ）。
