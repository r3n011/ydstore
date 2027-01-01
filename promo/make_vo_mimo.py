#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YdStore 宣传片中文旁白生成：优先 小米 MiMo TTS，失败自动回退 微软 Edge 神经语音。

MiMo TTS（默认，限时免费/按量计费，OpenAI Chat 兼容）：
  接口  https://api.xiaomimimo.com/v1/chat/completions
  模型  mimo-v2.5-tts（预置音色：mimo_default / 冰糖 / 茉莉 / 苏打 / 白桦 / Mia / Chloe / Milo / Dean）
  鉴权  Header `api-key: $MIMO_API_KEY`（或 Authorization: Bearer）
  用法  待朗读文本放在 assistant 消息；user 消息写自然语言风格/情绪指令；audio: {format: wav, voice: ...}
  注意  API Key 只从环境变量 MIMO_API_KEY 或 --key-file 读取，不要把 key 写进脚本或仓库。

Edge 神经语音（MiMo 余额不足/不可用时回退，需要 `pip install edge-tts`）：
  zh-CN-YunyangNeural（专业沉稳男声）/ zh-CN-YunjianNeural / zh-CN-XiaoxiaoNeural 等，24kHz 单声道 WAV。

用法：
  set MIMO_API_KEY=sk-...
  python make_vo_mimo.py                      # auto：MiMo 优先；402/失败时回退 Edge
  python make_vo_mimo.py --engine mimo        # 只用 MiMo（失败直接报错）
  python make_vo_mimo.py --engine edge        # 只用 Edge 神经语音
  python make_vo_mimo.py --voice 苏打 --only 07_dev
  python make_promo.py                        # 重新渲染整片（音频、时长自动重排）

产物：vo/01_hero.wav … vo/08_outro.wav（24kHz 单声道 PCM16，make_promo.py 会自动重采样到 48kHz）+ vo/meta.json
"""
import argparse
import asyncio
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VO_DIR = ROOT / "vo"
TMP_DIR = VO_DIR / "_tmp"

MIMO_URL = "https://api.xiaomimimo.com/v1/chat/completions"
MIMO_MODEL = "mimo-v2.5-tts"
MIMO_VOICES = ["mimo_default", "冰糖", "茉莉", "苏打", "白桦", "Mia", "Chloe", "Milo", "Dean"]
# 科技品牌宣传片旁白：沉稳、松弛、有质感，不要播音腔
MIMO_STYLE = (
    "你是科技品牌宣传片的旁白：声音沉稳、松弛、有质感，像在从容地讲述一件自己真正喜欢的产品。"
    "语速中等偏慢，吐字清晰；英文词（Y D Store、Material You、root、C to C、AI、MCP、GitHub）自然连读；"
    "每个分句间有自然停顿，重点词稍作强调；不要播音腔，不要夸张煽情，句尾自然收束。"
)

EDGE_VOICE = "zh-CN-YunyangNeural"
EDGE_RATE = "+4%"
EDGE_PITCH = "-2Hz"

# 语音用文本（英文缩写写成可清晰朗读的形式；画面字幕仍是 YdStore / MCP）
LINES = [
    ("01_hero", "Y D Store，为有道词典笔 Y18 而生的应用商店。"),
    ("02_pain", "词典笔很好用，可桌面上的应用，总是那么几个。"),
    ("03_solution", "现在，把商店装进手机。Y D Store 从你的壁纸取色，Material You 风格，顺滑、克制、好看。"),
    ("04_connect", "一根 C to C 数据线连上词典笔，自动完成握手与解锁。无需 root，也不碰其它设备。"),
    ("05_install", "在手机上点一下安装：下载、校验、推送，几秒钟，应用就出现在词典笔桌面上。"),
    ("06_showcase", "工具箱、计算器、音乐播放器、炫酷主页，还有更多，等你来上架。"),
    ("07_dev", "开发者，用 AI 就够了。接入 Y D Store M C P，从建工程、写页面、校验到打包，一条链路完成。"),
    ("08_outro", "Y D Store。官方源与开发者文档都在 GitHub。现在，来上架你的第一个应用。"),
]


def log(*a):
    print(*a, flush=True)


def ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def wav_info(path):
    with wave.open(str(path), "rb") as w:
        return {"ch": w.getnchannels(), "sr": w.getframerate(), "sw": w.getsampwidth(),
                "dur": round(w.getnframes() / float(w.getframerate()), 3)}


def to_pcm_wav(src, dst, sr=24000):
    """用 ffmpeg 统一转成 24kHz 单声道 PCM16 WAV。"""
    exe = ffmpeg_exe()
    subprocess.run([exe, "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", str(sr), "-c:a", "pcm_s16le", str(dst)], check=True)


# ------------------------------------------------------------------ MiMo TTS
def mimo_synth(key, text, voice="白桦", style=MIMO_STYLE, model=MIMO_MODEL, timeout=180):
    msgs = []
    if style:
        msgs.append({"role": "user", "content": style})
    msgs.append({"role": "assistant", "content": text})
    body = {"model": model, "messages": msgs, "audio": {"format": "wav", "voice": voice}, "stream": False}
    req = urllib.request.Request(
        MIMO_URL, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), method="POST",
        headers={"api-key": key, "Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        msg = raw
        try:
            j = json.loads(raw)
            err = j.get("error") or {}
            msg = "%s: %s" % (err.get("type") or e.code, err.get("message") or raw)
        except Exception:
            pass
        raise RuntimeError("MiMo TTS HTTP %d（%s）" % (e.code, msg[:200]))
    except Exception as e:
        raise RuntimeError("MiMo TTS 网络错误：%s" % e)
    j = json.loads(raw)
    try:
        audio = j["choices"][0]["message"]["audio"]["data"]
    except Exception:
        raise RuntimeError("MiMo TTS 响应缺少 choices[0].message.audio.data：%s" % raw[:200])
    return base64.b64decode(audio), j


def synth_mimo_one(key, name, text, args, out_dir):
    last = None
    for attempt in range(1, 4):
        try:
            data, j = mimo_synth(key, text, voice=args.voice, style=args.style if args.style is not None else MIMO_STYLE)
            raw_path = out_dir / "_tmp" / (name + "_mimo.wav")
            raw_path.parent.mkdir(parents=True, exist_ok=True)
            raw_path.write_bytes(data)
            dst = out_dir / (name + ".wav")
            to_pcm_wav(raw_path, dst, 24000)
            return dst, {"engine": "mimo", "voice": args.voice, "model": MIMO_MODEL, "usage": j.get("usage")}
        except RuntimeError as e:
            last = e
            s = str(e)
            if "HTTP 402" in s or "HTTP 401" in s or "HTTP 403" in s or "HTTP 400" in s:
                break  # 余额/鉴权/参数错误：重试无意义
            time.sleep(1.5 * attempt)
    raise last


# ------------------------------------------------------------------ Edge TTS（回退）
async def _edge_save(text, voice, rate, pitch, mp3):
    import edge_tts
    comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
    await comm.save(str(mp3))


def synth_edge_one(name, text, args, out_dir):
    mp3 = out_dir / "_tmp" / (name + "_edge.mp3")
    mp3.parent.mkdir(parents=True, exist_ok=True)
    try:
        asyncio.run(_edge_save(text, args.edge_voice, args.edge_rate, args.edge_pitch, mp3))
    except Exception as e:
        raise RuntimeError("Edge TTS 失败：%s（需要 pip install edge-tts 且能访问微软语音服务）" % e)
    dst = out_dir / (name + ".wav")
    to_pcm_wav(mp3, dst, 24000)
    if not args.keep_mp3:
        try:
            mp3.unlink()
        except Exception:
            pass
    return dst, {"engine": "edge", "voice": args.edge_voice, "rate": args.edge_rate, "pitch": args.edge_pitch}


# ------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description="YdStore 宣传片旁白（MiMo TTS 优先，Edge 神经语音回退）")
    ap.add_argument("--engine", choices=["auto", "mimo", "edge"], default="auto", help="auto=MiMo 优先失败回退 Edge；默认 auto")
    ap.add_argument("--voice", default="白桦", help="MiMo 预置音色：%s" % " / ".join(MIMO_VOICES))
    ap.add_argument("--style", default=None, help="MiMo 风格指令（user 消息）；默认使用内置科技宣传片旁白风格")
    ap.add_argument("--key-file", default=None, help="从文件读取 MiMo API Key（默认读环境变量 MIMO_API_KEY）")
    ap.add_argument("--edge-voice", default=EDGE_VOICE, help="Edge 神经语音（默认 %s）" % EDGE_VOICE)
    ap.add_argument("--edge-rate", default=EDGE_RATE, help="Edge 语速，如 +4%% / -5%%")
    ap.add_argument("--edge-pitch", default=EDGE_PITCH, help="Edge 音高，如 -2Hz / +0Hz")
    ap.add_argument("--only", nargs="*", default=None, help="只重做指定条目（如 07_dev 或 01）")
    ap.add_argument("--no-keep-mp3", dest="keep_mp3", action="store_false", help="不保留 Edge 生成的中间 mp3")
    ap.add_argument("--out-dir", default=str(VO_DIR), help="输出目录（默认 promo/vo）")
    args = ap.parse_args(argv)
    args.keep_mp3 = getattr(args, "keep_mp3", True)

    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    meta_path = out_dir / "meta.json"
    meta = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}

    key = os.environ.get("MIMO_API_KEY", "").strip()
    if args.key_file:
        key = Path(args.key_file).read_text(encoding="utf-8").strip()
    todo = [(n, t) for (n, t) in LINES if not args.only or n in args.only or any(n.startswith(o) for o in args.only)]

    engine = args.engine
    fallback_reason = None
    if engine == "mimo" and not key:
        log("ERROR: 未设置 MIMO_API_KEY（或 --key-file）")
        return 2
    if engine == "auto" and not key:
        log("[vo] 未设置 MIMO_API_KEY：跳过 MiMo，使用 Edge 神经语音")
        engine = "edge"
        fallback_reason = "未设置 MIMO_API_KEY"

    results = []
    for i, (name, text) in enumerate(todo):
        dst = out_dir / (name + ".wav")
        info = None
        if engine in ("mimo", "auto"):
            try:
                dst, info = synth_mimo_one(key, name, text, args, out_dir)
                info.update({"text": text, "chars": len(text)})
                log("[mimo] %s ok  voice=%s  %.1fKB" % (name, args.voice, dst.stat().st_size / 1024))
            except RuntimeError as e:
                msg = str(e)
                log("[mimo] %s 失败：%s" % (name, msg))
                if engine == "mimo":
                    if args.engine == "auto" and i == 0:
                        engine = "edge"
                        fallback_reason = msg
                        log("[vo] 自动回退 Edge 神经语音（%s）" % args.edge_voice)
                    else:
                        return 1
                else:
                    if i != 0:
                        return 1
                    engine = "edge"
                    fallback_reason = msg
                    log("[vo] 自动回退 Edge 神经语音（%s）" % args.edge_voice)
        if engine == "edge":
            try:
                dst, info = synth_edge_one(name, text, args, out_dir)
            except RuntimeError as e:
                log("[edge] %s 失败：%s" % (name, e))
                return 1
            info.update({"text": text, "chars": len(text)})
            log("[edge] %s ok  voice=%s  %.1fKB" % (name, args.edge_voice, dst.stat().st_size / 1024))
        info.update(wav_info(dst))
        info["file"] = dst.name
        results.append((name, info))

    # 写 meta（保留其它条目）
    meta.setdefault("lines", {})
    for name, info in results:
        meta["lines"][name] = info
    meta["updatedAt"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    meta["fallbackReason"] = fallback_reason
    engines = sorted({v.get("engine") for v in meta["lines"].values() if v.get("engine")})
    meta["engine"] = engines[0] if len(engines) == 1 else "mixed:" + "+".join(engines)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")

    log("")
    log("engine=%s  fallback=%s" % (meta["engine"], fallback_reason or "-"))
    for name, info in results:
        log("  %-12s %-5s %-22s %5.2fs  %s" % (name, info["engine"], info.get("voice", ""), info["dur"], info["chars"]))
    log("meta ->", meta_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
