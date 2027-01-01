# YdStore 宣传片（0.12）

| 文件 | 说明 |
| --- | --- |
| `YdStore-promo-1080p.mp4` | 成片：1920×1080 · 30fps · H.264 High + AAC 立体声 · 71.7 秒 · 中文旁白 + 合成配乐 · 约 20 MB |
| `poster.png` | 1920×1080 封面海报（片头主视觉） |
| `storyboard.md` | 分镜表：8 个场景、起止时间、旁白全文 |

在线观看 / 下载：

- 视频：<https://r3n011.github.io/ydstore/promo/YdStore-promo-1080p.mp4>
- 海报：<https://r3n011.github.io/ydstore/promo/poster.png>

生成源码与素材在工作区的 `ydstore/promo/`：`make_promo.py`（Pillow + numpy + imageio-ffmpeg）、`make_vo.ps1`（Windows SAPI 中文旁白）、`assets/`（0.11 真机截图、极光笔尖图标、应用预览图）。

重新生成：

```powershell
pwsh -File ydstore\promo\make_vo.ps1      # 生成旁白（vo/*.wav）
python ydstore\promo\make_promo.py        # 渲染成片 + 海报 + 分镜（约 5 分钟）
```

分镜概览：片头 → 痛点 → 手机商店（壁纸取色）→ 连接与解锁 → 安装与卸载（真机日志）→ 应用库轮播 → 开发者入驻（AI + MCP）→ 片尾信息卡。详见 [storyboard.md](storyboard.md) 与 [开发者入驻文档](../docs/开发者入驻.md) §9。
