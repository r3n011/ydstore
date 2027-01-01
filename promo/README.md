# YdStore 宣传片（0.12）

| 文件 | 说明 |
| --- | --- |
| `YdStore-promo-1080p.mp4` | 成片：1920×1080 · 30fps · H.264 High + AAC 立体声 · 62.3 秒 · 中文旁白（微软 Edge 神经语音 `zh-CN-YunyangNeural`）+ 合成配乐 · 约 18 MB |
| `poster.png` | 1920×1080 封面海报（片头主视觉） |
| `storyboard.md` | 分镜表：8 个场景、起止时间、旁白全文 |
| `stills/` | 8 张场景关键帧 |
| `make_promo.py` | 渲染脚本（Pillow + numpy + imageio-ffmpeg；`--stills` 只出关键帧，`--mux-only` 只重做混音与封装） |
| `make_vo_mimo.py` | 旁白生成：小米 MiMo TTS（`mimo-v2.5-tts`，`MIMO_API_KEY` 环境变量鉴权）优先，402/失败自动回退 Edge 神经语音 |
| `视频简介.md` | 视频发布用简介：标题参考、长简介（含 8 步开发者入驻教程）、短视频短版、一句话极简版、章节时间轴 |

在线观看 / 下载：

- 视频：<https://r3n011.github.io/ydstore/promo/YdStore-promo-1080p.mp4>
- 海报：<https://r3n011.github.io/ydstore/promo/poster.png>

重新生成（在工作区 `ydstore/promo/` 下）：

```powershell
$env:MIMO_API_KEY = "sk-..."            # 小米 MiMo 开放平台 Key（不写进文件）
python make_vo_mimo.py                  # 旁白：MiMo TTS 优先，失败回退 Edge 神经语音 → vo/*.wav + vo/meta.json
python make_promo.py                    # 按旁白时长重排时间轴并整片渲染（约 5 分钟）
```

分镜概览：片头 → 痛点 → 手机商店（壁纸取色）→ 连接与解锁 → 安装与卸载（真机日志）→ 应用库轮播 → 开发者入驻（AI + MCP）→ 片尾信息卡。详见 [storyboard.md](storyboard.md) 与 [开发者入驻文档](../docs/开发者入驻.md) §9。
