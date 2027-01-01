#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YdStore 0.12 宣传片生成器（纯本地：Pillow + numpy + imageio-ffmpeg，无外部素材服务）。

产物（ydstore/promo/）：
  YdStore-promo-1080p.mp4      1920×1080 / 30fps / H.264 + AAC（中文旁白 + 合成配乐）
  poster.png                   1920×1080 封面
  stills/*.png                 各场景关键帧
  audio_mix.wav                旁白 + 配乐混音（48kHz 立体声）
  storyboard.md                分镜与文案

旁白：先运行 `python make_vo_mimo.py`（小米 MiMo TTS 优先，余额不足/失败自动回退微软 Edge 神经语音）
      生成 vo/01_hero.wav … vo/08_outro.wav，再跑本脚本重排时间轴。
运行：python make_promo.py            （完整渲染）
      python make_promo.py --stills   （只出关键帧，检查画面）
      python make_promo.py --mux-only （只重做混音 + 封装 + 分镜，复用 _video_only.mp4）
"""
import json
import math
import os
import sys
import time
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
VO_DIR = ROOT / "vo"
STILLS = ROOT / "stills"
VIDEO_ONLY = ROOT / "_video_only.mp4"
FINAL = ROOT / "YdStore-promo-1080p.mp4"
POSTER = ROOT / "poster.png"
MIX_WAV = ROOT / "audio_mix.wav"

W, H, FPS = 1920, 1080, 30
SR = 48000

# ---------------------------------------------------------------- palette
ROSE = (255, 122, 102)
CORAL = (255, 94, 110)
AMBER = (255, 184, 102)
MINT = (124, 224, 196)
CREAM = (255, 243, 234)
MUTED = (206, 182, 175)
DIM = (150, 126, 122)
BG0 = (15, 8, 13)


def f3(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


# ---------------------------------------------------------------- easing
def clamp01(x):
    return 0.0 if x < 0 else (1.0 if x > 1 else x)


def ease_out(x):
    x = clamp01(x)
    return 1 - (1 - x) ** 3


def ease_io(x):
    x = clamp01(x)
    return x * x * (3 - 2 * x)


def ease_back(x):
    x = clamp01(x)
    c1, c3 = 1.70158, 2.70158
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def prog(t, t0, dur):
    return clamp01((t - t0) / max(1e-6, dur))


def appear(t, t0, dur=0.55):
    """0→1 透明度 + 上滑 24px 的通用入场。"""
    return ease_out(prog(t, t0, dur))


# ---------------------------------------------------------------- fonts
FONT_FILES = {
    "brand": "bahnschrift.ttf",
    "bold": "msyhbd.ttc",
    "reg": "msyh.ttc",
    "light": "msyhl.ttc",
    "mono": "consola.ttf",
    "monob": "consolab.ttf",
    "latin": "segoeuib.ttf",
    "latinsb": "seguisb.ttf",
}


@lru_cache(maxsize=128)
def F(kind, size):
    return ImageFont.truetype(os.path.join(r"C:\Windows\Fonts", FONT_FILES[kind]), size)


def text_w(d, s, font):
    return d.textlength(s, font=font)


# ---------------------------------------------------------------- background
_BG_LOW_W, _BG_LOW_H = 480, 270
_YY, _XX = np.mgrid[0:_BG_LOW_H, 0:_BG_LOW_W].astype(np.float32)
_NX = (_XX + 0.5) / _BG_LOW_W
_NY = (_YY + 0.5) / _BG_LOW_H
_RNG = np.random.default_rng(20270101)
_GRAIN = _RNG.normal(0, 0.007, (_BG_LOW_H, _BG_LOW_W, 1)).astype(np.float32)
_VIG = np.clip((np.sqrt((_NX - 0.5) ** 2 + (_NY - 0.5) ** 2) - 0.44) / 0.40, 0, 1)
_VIG = (_VIG ** 1.5)[:, :, None]
_DITHER = (_RNG.random((_BG_LOW_H, _BG_LOW_W, 1)).astype(np.float32) - 0.5) / 255.0

BG_VARIANTS = {
    "hero": dict(top="#1a0c14", bot="#0a0508", blobs=[
        (0.20, 0.14, 0.44, 0.42, "#FF4F60", 0.50, 0.0),
        (0.84, 0.88, 0.42, 0.46, "#FF9440", 0.38, 1.3),
        (0.78, 0.08, 0.30, 0.30, "#6A45FF", 0.16, 2.1),
        (0.50, 0.52, 0.34, 0.34, "#FF7B68", 0.18, 3.0),
    ]),
    "pain": dict(top="#12090f", bot="#070406", blobs=[
        (0.10, 0.90, 0.40, 0.40, "#FF4F60", 0.24, 0.4),
        (0.95, 0.10, 0.36, 0.36, "#FF9440", 0.16, 1.8),
    ]),
    "solution": dict(top="#170b13", bot="#090509", blobs=[
        (0.12, 0.20, 0.42, 0.44, "#FF4F60", 0.36, 0.2),
        (0.90, 0.82, 0.40, 0.42, "#FF9440", 0.30, 1.4),
        (0.60, 0.10, 0.28, 0.28, "#6A45FF", 0.12, 2.4),
    ]),
    "connect": dict(top="#140b13", bot="#080509", blobs=[
        (0.06, 0.80, 0.40, 0.42, "#FF9440", 0.24, 0.8),
        (0.88, 0.24, 0.42, 0.42, "#FF4F60", 0.30, 2.0),
    ]),
    "install": dict(top="#170c13", bot="#090509", blobs=[
        (0.10, 0.30, 0.40, 0.42, "#FF4F60", 0.30, 0.5),
        (0.94, 0.86, 0.38, 0.40, "#FF9440", 0.24, 1.9),
        (0.62, 0.64, 0.26, 0.26, "#7CE0C4", 0.06, 2.7),
    ]),
    "showcase": dict(top="#150b13", bot="#080509", blobs=[
        (0.50, 0.05, 0.50, 0.34, "#FF4F60", 0.26, 0.3),
        (0.82, 0.92, 0.40, 0.40, "#FF9440", 0.24, 1.1),
        (0.10, 0.80, 0.34, 0.38, "#6A45FF", 0.14, 2.5),
    ]),
    "dev": dict(top="#130a12", bot="#070408", blobs=[
        (0.90, 0.16, 0.40, 0.40, "#FF4F60", 0.28, 0.6),
        (0.06, 0.90, 0.36, 0.40, "#FF9440", 0.20, 1.7),
        (0.70, 0.80, 0.26, 0.26, "#7CE0C4", 0.05, 2.9),
    ]),
    "outro": dict(top="#1c0c15", bot="#0a0508", blobs=[
        (0.16, 0.12, 0.46, 0.44, "#FF4F60", 0.44, 0.0),
        (0.86, 0.86, 0.44, 0.46, "#FF9440", 0.34, 1.2),
        (0.80, 0.06, 0.28, 0.28, "#6A45FF", 0.14, 2.2),
        (0.50, 0.40, 0.30, 0.30, "#FF7B68", 0.14, 3.1),
    ]),
}

_BG_CACHE = {}


def bg_frame(t, variant):
    cfg = BG_VARIANTS[variant]
    key = (variant, round(t * 10))  # 每 0.1 秒复用一次低频背景（缓慢漂移足够平滑）
    if key in _BG_CACHE:
        return _BG_CACHE[key].copy()
    top = np.array(f3(cfg["top"]), dtype=np.float32)
    bot = np.array(f3(cfg["bot"]), dtype=np.float32)
    img = top[None, None, :] * (1 - _NY[:, :, None]) + bot[None, None, :] * _NY[:, :, None]
    for (bx, by, rx, ry, col, strength, ph) in cfg["blobs"]:
        cx = bx + 0.05 * math.sin(t * 0.23 + ph)
        cy = by + 0.04 * math.cos(t * 0.19 + ph * 1.7)
        d2 = ((_NX - cx) / rx) ** 2 + ((_NY - cy) / ry) ** 2
        g = np.exp(-d2 * 1.9) * strength
        g = np.clip(g, 0, 1)[:, :, None]
        img = 1 - (1 - img) * (1 - g * np.array(f3(col), dtype=np.float32)[None, None, :])
    img = img * (1 - 0.46 * _VIG) + _GRAIN
    img = np.clip(img, 0, 1) + _DITHER
    pil = Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8), "RGB").resize((W, H), Image.BICUBIC)
    if len(_BG_CACHE) > 400:
        _BG_CACHE.clear()
    _BG_CACHE[key] = pil
    return pil.copy()


# ---------------------------------------------------------------- layer compositing
def apply_alpha(im, alpha):
    if alpha >= 0.999:
        return im
    a = np.array(im, dtype=np.uint8)
    a[..., 3] = (a[..., 3].astype(np.float32) * max(0.0, alpha) + 0.5).astype(np.uint8)
    return Image.fromarray(a, "RGBA")


def paste(canvas, layer, x, y, alpha=1.0, scale=1.0, anchor="lt"):
    if alpha <= 0.004 or scale <= 0.01:
        return
    im = layer
    if abs(scale - 1.0) > 1e-4:
        nw, nh = max(1, int(round(im.width * scale))), max(1, int(round(im.height * scale)))
        im = im.resize((nw, nh), Image.BILINEAR)
    im = apply_alpha(im, alpha)
    ax = anchor[0] if len(anchor) > 0 else "l"
    ay = anchor[1] if len(anchor) > 1 else "t"
    px = x if ax == "l" else (x - im.width / 2 if ax == "c" else x - im.width)
    py = y if ay == "t" else (y - im.height / 2 if ay == "m" else y - im.height)
    px, py = int(round(px)), int(round(py))
    sx0 = max(0, -px)
    sy0 = max(0, -py)
    dx0 = max(0, px)
    dy0 = max(0, py)
    ex = min(W, px + im.width)
    ey = min(H, py + im.height)
    if ex <= dx0 or ey <= dy0:
        return
    crop = im.crop((sx0, sy0, sx0 + (ex - dx0), sy0 + (ey - dy0)))
    canvas.alpha_composite(crop, (dx0, dy0))


def new_overlay():
    return Image.new("RGBA", (W, H), (0, 0, 0, 0))


def tdraw(d, xy, s, font, rgb, alpha=1.0, anchor="la"):
    if alpha <= 0.004:
        return
    d.text(xy, s, font=font, fill=(rgb[0], rgb[1], rgb[2], int(round(255 * clamp01(alpha)))), anchor=anchor)


def sh_draw(d, fn):
    """在形状 overlay 上绘制。"""
    fn(d)


def rounded(d, box, r, fill=None, outline=None, width=1):
    d.rounded_rectangle([int(round(v)) for v in box], radius=r, fill=fill, outline=outline, width=width)


def pill(canvas_shapes, x, y, text, font, fg, bg=None, outline=None, pad_x=22, h=48, anchor="lm", alpha=1.0, dot=None):
    """在形状 overlay 上画胶囊并返回文字绘制信息：返回 (text_x, text_y, text_w)。"""
    d = ImageDraw.Draw(canvas_shapes)
    tw = d.textlength(text, font=font)
    w = int(tw + pad_x * 2 + (22 if dot else 0))
    if anchor[0] == "l":
        x0 = x
    elif anchor[0] == "c":
        x0 = x - w / 2
    else:
        x0 = x - w
    y0 = y - h / 2
    a = int(255 * clamp01(alpha))
    bgc = None if bg is None else (bg[0], bg[1], bg[2], int(bg[3] * clamp01(alpha)) if len(bg) > 3 else a)
    olc = None if outline is None else (outline[0], outline[1], outline[2], int(outline[3] * clamp01(alpha)) if len(outline) > 3 else a)
    rounded(d, (x0, y0, x0 + w, y0 + h), h // 2, fill=bgc, outline=olc, width=2 if olc else 1)
    if dot is not None:
        cx, cy = x0 + pad_x + 4, y
        d.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill=(dot[0], dot[1], dot[2], a))
    tx = x0 + pad_x + (22 if dot else 0)
    return tx, y, tw, w


# ---------------------------------------------------------------- cached layers
@lru_cache(maxsize=32)
def radial_glow(size, rgb, peak=0.55, power=1.8):
    n = 240
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    dd = np.sqrt((xx - n / 2) ** 2 + (yy - n / 2) ** 2) / (n / 2)
    g = np.clip(1 - dd, 0, 1) ** power * peak
    arr = np.zeros((n, n, 4), dtype=np.float32)
    arr[..., 0], arr[..., 1], arr[..., 2] = rgb
    arr[..., 3] = g * 255
    return Image.fromarray(arr.astype(np.uint8), "RGBA").resize((size, size), Image.BICUBIC)


@lru_cache(maxsize=32)
def grad_text(s, kind, size, c_top, c_bot):
    font = F(kind, size)
    tmp = Image.new("L", (8, 8))
    bb = ImageDraw.Draw(tmp).textbbox((0, 0), s, font=font, anchor="la")
    w, h = bb[2] - bb[0] + 8, bb[3] - bb[1] + 8
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).text((4 - bb[0], 4 - bb[1]), s, font=font, fill=255, anchor="la")
    a = np.array(mask, dtype=np.uint8)
    ys = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    ct = np.array(c_top, dtype=np.float32)
    cb = np.array(c_bot, dtype=np.float32)
    if ct.max() > 1.5:
        ct = ct / 255.0
    if cb.max() > 1.5:
        cb = cb / 255.0
    rgb = ct[None, :] * (1 - ys) + cb[None, :] * ys
    arr = np.zeros((h, w, 4), dtype=np.uint8)
    arr[..., :3] = np.broadcast_to((rgb[:, None, :] * 255 + 0.5).astype(np.uint8), (h, w, 3))
    arr[..., 3] = a
    return Image.fromarray(arr, "RGBA")


@lru_cache(maxsize=16)
def icon_layer(size):
    im = Image.open(ASSETS / "icon_master.png").convert("RGBA")
    return im.resize((size, size), Image.LANCZOS)


@lru_cache(maxsize=16)
def app_icon_layer(name, size):
    im = Image.open(ASSETS / name).convert("RGBA").resize((size, size), Image.LANCZOS)
    return im


@lru_cache(maxsize=16)
def phone_layer(shot, height):
    """手机样机：圆角边框 + 投影 + 真实截图。返回 (layer, meta)。"""
    shot_img = Image.open(ASSETS / shot).convert("RGB")
    orig_w, orig_h = shot_img.size
    w = int(round(orig_w * height / orig_h))
    shot_img = shot_img.resize((w, height), Image.LANCZOS)
    pad = 15
    ow, oh = w + pad * 2, height + pad * 2
    outer_r = int(w * 0.118) + pad
    inner_r = int(w * 0.118)
    off = 110  # 投影留白
    layer = Image.new("RGBA", (ow + off * 2, oh + off * 2), (0, 0, 0, 0))
    # 阴影
    sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([off + 6, off + 30, off + ow + 6, off + oh + 30], outer_r, fill=(0, 0, 0, 170))
    layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(38)))
    # 机身
    body = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    bd = ImageDraw.Draw(body)
    bd.rounded_rectangle([off, off, off + ow - 1, off + oh - 1], outer_r, fill=(9, 6, 8, 255))
    bd.rounded_rectangle([off, off, off + ow - 1, off + oh - 1], outer_r, outline=(86, 66, 70, 255), width=2)
    # 侧键
    bd.rounded_rectangle([off - 4, off + int(oh * 0.20), off + 3, off + int(oh * 0.30)], 4, fill=(30, 22, 24, 255))
    bd.rounded_rectangle([off + ow - 4, off + int(oh * 0.24), off + ow + 3, off + int(oh * 0.38)], 4, fill=(30, 22, 24, 255))
    layer.alpha_composite(body)
    # 截图
    mask = Image.new("L", (w, height), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, height - 1], inner_r, fill=255)
    sc = shot_img.convert("RGBA")
    sc.putalpha(mask)
    layer.alpha_composite(sc, (off + pad, off + pad))
    meta = {"w": w, "h": height, "pad": pad, "off": off, "outer_w": ow, "outer_h": oh,
            "sx": w / orig_w, "sy": height / orig_h}
    return layer, meta


@lru_cache(maxsize=16)
def screen_layer(name, width=1000):
    """词典笔屏幕样机：点击区预览图（936×280）嵌在圆角玻璃框里。"""
    img = Image.open(ASSETS / name).convert("RGB")
    h = int(round(img.height * width / img.width))
    img = img.resize((width, h), Image.LANCZOS)
    pad = 12
    ow, oh = width + pad * 2, h + pad * 2
    r_outer, r_inner = 30, 20
    off = 80
    layer = Image.new("RGBA", (ow + off * 2, oh + off * 2), (0, 0, 0, 0))
    sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([off + 4, off + 22, off + ow + 4, off + oh + 22], r_outer, fill=(0, 0, 0, 180))
    layer.alpha_composite(sh.filter(ImageFilter.GaussianBlur(30)))
    body = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    bd = ImageDraw.Draw(body)
    bd.rounded_rectangle([off, off, off + ow - 1, off + oh - 1], r_outer, fill=(7, 5, 9, 255))
    bd.rounded_rectangle([off, off, off + ow - 1, off + oh - 1], r_outer, outline=(255, 190, 170, 46), width=2)
    layer.alpha_composite(body)
    mask = Image.new("L", (width, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, width - 1, h - 1], r_inner, fill=255)
    sc = img.convert("RGBA")
    sc.putalpha(mask)
    layer.alpha_composite(sc, (off + pad, off + pad))
    return layer


def check_badge(overlay_draw, cx, cy, r, alpha=1.0):
    if alpha <= 0.004:
        return
    a = int(255 * clamp01(alpha))
    overlay_draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(ROSE[0], ROSE[1], ROSE[2], int(a * 0.22)), outline=(ROSE[0], ROSE[1], ROSE[2], a), width=2)
    # 对勾
    pts = [(cx - r * 0.38, cy + r * 0.02), (cx - r * 0.08, cy + r * 0.32), (cx + r * 0.42, cy - r * 0.28)]
    overlay_draw.line(pts, fill=(CREAM[0], CREAM[1], CREAM[2], a), width=max(3, int(r * 0.2)), joint="curve")


def particles(overlay_draw, t, n=34, alpha=0.55):
    rng = np.random.default_rng(7)
    for i in range(n):
        x0 = rng.random()
        y0 = rng.random()
        sp = 0.004 + rng.random() * 0.010
        ph = rng.random() * 6.283
        r = 1.4 + rng.random() * 3.2
        x = ((x0 + sp * t) % 1.12 - 0.06) * W
        y = (y0 + 0.012 * math.sin(t * 0.55 + ph)) * H
        a = (0.18 + 0.30 * (0.5 + 0.5 * math.sin(t * 1.1 + ph * 2.3))) * alpha
        overlay_draw.ellipse([x - r, y - r, x + r, y + r], fill=(255, 214, 196, int(255 * a)))


def watermark(d, alpha=0.5):
    tdraw(d, (W - 52, H - 40), "YdStore 0.12", F("latinsb", 22), (255, 220, 205), 0.46 * alpha, "rs")


# ================================================================ scenes
def scene_hero(t, D, vo_d, ctx):
    cv = bg_frame(t, "hero").convert("RGBA")
    cx = W // 2
    # 背景光晕
    a_in = ease_out(prog(t, 0.05, 1.0))
    paste(cv, ctx["glow_rose"], cx, 372, 0.82 * a_in, 1.9 + 0.12 * math.sin(t * 0.8), "cm")
    paste(cv, ctx["glow_amber"], cx + 260, 760, 0.30 * a_in, 1.4, "cm")
    ov = new_overlay()
    d = ImageDraw.Draw(ov)
    particles(d, t)
    # 图标
    sc = 0.78 + 0.22 * ease_back(prog(t, 0.1, 1.15))
    paste(cv, icon_layer(430), cx, 372 + 8 * math.sin(t * 0.85), ease_out(prog(t, 0.1, 0.7)), sc, "cm")
    # 品牌字
    paste(cv, grad_text("YdStore", "brand", 182, (255, 250, 244), (255, 168, 140)), cx, 700,
          ease_out(prog(t, 0.55, 0.8)), 1.0 + 0.02 * math.sin(t * 0.7), "cm")
    # 副标题
    a = ease_out(prog(t, 1.1, 0.8))
    tdraw(d, (cx, 838 + (1 - a) * 18), "为有道词典笔 Y18 而生的应用商店", F("light", 40), CREAM, 0.92 * a, "mm")
    # 底部胶囊
    chips = ["极光笔尖 · 全新图标", "Material You 动态取色", "应用内自更新"]
    fonts = F("reg", 25)
    widths = [d.textlength(c, font=fonts) + 48 for c in chips]
    gap = 20
    total = sum(widths) + gap * (len(chips) - 1)
    x = cx - total / 2
    for i, c in enumerate(chips):
        ca = ease_out(prog(t, 1.7 + i * 0.16, 0.55))
        yy = 956 + (1 - ca) * 16
        if ca > 0.01:
            rounded(d, (x, yy - 25, x + widths[i], yy + 25), 25, fill=(255, 243, 234, int(16 * ca)), outline=(255, 210, 190, int(70 * ca)), width=2)
            tdraw(d, (x + widths[i] / 2, yy), c, fonts, (255, 226, 214), 0.88 * ca, "mm")
        x += widths[i] + gap
    cv.alpha_composite(ov)
    return cv


def scene_pain(t, D, vo_d, ctx):
    cv = bg_frame(t, "pain").convert("RGBA")
    sh = new_overlay()
    sd = ImageDraw.Draw(sh)
    tx = new_overlay()
    d = ImageDraw.Draw(tx)
    particles(d, t, 22, 0.4)
    # 左侧文案
    x0 = 150
    a0 = appear(t, 0.15)
    sd.rounded_rectangle([x0, 318 + (1 - a0) * 20, x0 + 72, 326 + (1 - a0) * 20], 4, fill=(ROSE[0], ROSE[1], ROSE[2], int(235 * a0)))
    tdraw(d, (x0, 360 + (1 - a0) * 24), "词典笔很好用", F("bold", 94), CREAM, 0.98 * a0, "la")
    a1 = ease_out(prog(t, 1.75, 0.75))
    paste(cv, grad_text("但应用，太少了。", "bold", 118, (255, 150, 128), (255, 205, 150)), x0 - 4, 500 + (1 - a1) * 34,
          a1, 1.0 + (1 - ease_out(prog(t, 1.75, 0.9))) * 0.04, "lt")
    a2 = appear(t, 3.2)
    tdraw(d, (x0, 692 + (1 - a2) * 16), "桌面上的应用总是那么几个，想折腾，也没有地方下载。", F("light", 34), MUTED, 0.95 * a2, "la")
    a3 = appear(t, 3.8)
    tdraw(d, (x0, 764 + (1 - a3) * 16), "官方源之外，还有一整片空白。", F("light", 34), DIM, 0.95 * a3, "la")
    # 右侧应用格子
    gx, gy, cell, gap = 1156, 176, 124, 30
    icons = ["icon_ydtool.png", "icon_calc.png", "icon_music.png", "icon_r3n.png"]
    idx = 0
    for r in range(3):
        for c in range(3):
            px = gx + c * (cell + gap)
            py = gy + r * (cell + gap)
            aa = ease_out(prog(t, 0.5 + (r * 3 + c) * 0.07, 0.5))
            if idx < 4:
                float_y = 6 * math.sin(t * 1.1 + idx * 1.3)
                paste(cv, app_icon_layer(icons[idx], cell), px, py + float_y + (1 - aa) * 26, aa, 1.0, "lt")
            else:
                pulse = 0.42 + 0.30 * math.sin(t * 1.9 + idx * 0.9)
                pa = aa * pulse
                if pa > 0.01:
                    rounded(sd, (px, py, px + cell, py + cell), 30, fill=(255, 243, 234, int(10 * aa)), outline=(255, 226, 214, int(120 * pa)), width=3)
                    ccx, ccy = px + cell / 2, py + cell / 2
                    tdraw(d, (ccx, ccy), "+", F("light", 54), (255, 226, 214), 0.55 * pa, "mm")
            idx += 1
    a4 = appear(t, 2.3)
    tdraw(d, (gx + (cell * 3 + gap * 2) / 2, gy + 3 * cell + 2 * gap + 40), "4 个已安装  ·  5 个空位", F("reg", 27), MUTED, 0.9 * a4, "mm")
    watermark(d)
    cv.alpha_composite(sh)
    cv.alpha_composite(tx)
    return cv


def scene_solution(t, D, vo_d, ctx):
    cv = bg_frame(t, "solution").convert("RGBA")
    sh = new_overlay()
    sd = ImageDraw.Draw(sh)
    tx = new_overlay()
    d = ImageDraw.Draw(tx)
    particles(d, t, 26, 0.5)
    x0 = 142
    # eyebrow
    a_e = appear(t, 0.25)
    tdraw(d, (x0, 150 + (1 - a_e) * 12), "YDSTORE  0.12", F("monob", 27), ROSE, 0.95 * a_e, "la")
    sd.rounded_rectangle([x0 + 232, 162, x0 + 232 + 64, 165], 1, fill=(ROSE[0], ROSE[1], ROSE[2], int(170 * a_e)))
    # headline
    a_h = appear(t, 0.45, 0.7)
    tdraw(d, (x0, 196 + (1 - a_h) * 26), "把应用商店", F("bold", 116), CREAM, 0.98 * a_h, "la")
    paste(cv, grad_text("装进手机", "bold", 116, (255, 150, 128), (255, 205, 150)), x0 - 2, 328 + (1 - appear(t, 0.75, 0.7)) * 26, appear(t, 0.75, 0.7), 1.0, "lt")
    a_s = appear(t, 1.5)
    tdraw(d, (x0, 500 + (1 - a_s) * 14), "安卓手机上的一站式词典笔应用商店", F("light", 35), MUTED, 0.95 * a_s, "la")
    # bullets
    bullets = [
        ("壁纸取色 · Material You 动态配色", "跟随系统壁纸生成整套路色，深浅色自动适配"),
        ("OronBox 设计语言 · 暗色玻璃质感", "发现 / 设备 / 日志 三页，卡片、弹窗与动效细腻统一"),
        ("多镜像并发加速 · 记住最近可用节点", "GitHub Pages / jsDelivr / ghproxy 等 8 个镜像自动竞速"),
    ]
    ys = [606, 708, 810]
    starts = [max(2.4, vo_d * 0.30), vo_d * 0.50, vo_d * 0.66]
    for i, (title, desc) in enumerate(bullets):
        ab = ease_out(prog(t, starts[i], 0.55))
        if ab <= 0.01:
            continue
        yy = ys[i] + (1 - ab) * 20
        check_badge(sd, x0 + 19, yy + 19, 19, ab)
        tdraw(d, (x0 + 56, yy - 2), title, F("bold", 35), CREAM, 0.98 * ab, "la")
        tdraw(d, (x0 + 56, yy + 44), desc, F("light", 25), MUTED, 0.90 * ab, "la")
    a_f = appear(t, max(5.0, vo_d * 0.74))
    tdraw(d, (x0, 940), "下拉刷新、搜索筛选、应用详情、卸载重装，都在一个 App 里。", F("light", 25), DIM, 0.85 * a_f, "la")
    watermark(d)
    cv.alpha_composite(sh)
    cv.alpha_composite(tx)
    # 右侧手机
    layer, meta = phone_layer("phone_discover.png", 900)
    a_ph = ease_out(prog(t, 0.15, 0.95))
    px = 1428 + (1 - a_ph) * 170
    py = 562 + 9 * math.sin(t * 0.9)
    paste(cv, ctx["glow_amber"], px, py + 10, 0.48 * a_ph, 1.65, "cm")
    paste(cv, ctx["glow_rose"], px - 30, py + 40, 0.30 * a_ph, 1.25, "cm")
    paste(cv, layer, px, py, a_ph, 1.0, "cm")
    return cv


def scene_connect(t, D, vo_d, ctx):
    cv = bg_frame(t, "connect").convert("RGBA")
    sh = new_overlay()
    sd = ImageDraw.Draw(sh)
    tx = new_overlay()
    d = ImageDraw.Draw(tx)
    particles(d, t, 26, 0.5)
    # 左侧手机
    layer, meta = phone_layer("phone_device.png", 880)
    a_ph = ease_out(prog(t, 0.1, 0.95))
    px = 392 - (1 - a_ph) * 150
    py = 562 + 8 * math.sin(t * 0.85)
    paste(cv, ctx["glow_amber"], px, py + 20, 0.40 * a_ph, 1.55, "cm")
    paste(cv, layer, px, py, a_ph, 1.0, "cm")
    # 右侧文案
    x0 = 800
    a_e = appear(t, 0.25)
    tdraw(d, (x0, 128 + (1 - a_e) * 10), "连接与解锁", F("bold", 28), ROSE, 0.95 * a_e, "la")
    a_h = appear(t, 0.4, 0.7)
    tdraw(d, (x0, 170 + (1 - a_h) * 26), "一根线，就够了", F("bold", 100), CREAM, 0.98 * a_h, "la")
    steps = [
        ("C to C 直连", "插上数据线即可，支持 Android USB Host，无需电脑"),
        ("纯 Java adb 协议", "App 内 bulkTransfer 实现握包、sync 文件传输与 shell"),
        ("自动解锁 root shell", "sync 推送空标记文件，不 root、不刷机、不碰其它设备"),
    ]
    ys = [352, 468, 584]
    starts = [max(1.2, vo_d * 0.16), vo_d * 0.34, vo_d * 0.52]
    for i, (title, desc) in enumerate(steps):
        ab = ease_out(prog(t, starts[i], 0.55))
        if ab <= 0.01:
            continue
        yy = ys[i] + (1 - ab) * 20
        sd.ellipse([x0, yy + 2, x0 + 46, yy + 48], fill=(ROSE[0], ROSE[1], ROSE[2], int(34 * ab)), outline=(ROSE[0], ROSE[1], ROSE[2], int(220 * ab)), width=2)
        tdraw(d, (x0 + 23, yy + 24), str(i + 1), F("brand", 28), CREAM, ab, "mm")
        tdraw(d, (x0 + 66, yy - 2), title, F("bold", 38), CREAM, 0.98 * ab, "la")
        tdraw(d, (x0 + 66, yy + 46), desc, F("light", 26), MUTED, 0.90 * ab, "la")
    # 真实日志卡片
    ca = ease_out(prog(t, vo_d * 0.66, 0.6))
    if ca > 0.01:
        cy0 = 708 + (1 - ca) * 24
        rounded(sd, (x0, cy0, 1800, cy0 + 242), 26, fill=(16, 10, 15, int(205 * ca)), outline=(255, 190, 170, int(52 * ca)), width=2)
        sd.rounded_rectangle([x0, cy0 + 28, x0 + 5, cy0 + 198], 3, fill=(MINT[0], MINT[1], MINT[2], int(200 * ca)))
        lines = [
            ("② 验证 shell：id -u = 0 → root shell 已放行 √ 解锁成功", MINT),
            ("[USB] 已打开 USB 设备（VID 18d1 / PID 11），adb 接口 #1", CREAM),
            ("miniapp 已重启（新 PID 3080），等待桌面加载…", MUTED),
        ]
        for i, (ln, col) in enumerate(lines):
            la = ease_out(prog(t, vo_d * 0.66 + 0.25 + i * 0.38, 0.45))
            tdraw(d, (x0 + 30, cy0 + 32 + i * 48), ln, F("reg", 25), col, (0.96 if i == 0 else 0.82) * la, "la")
        tdraw(d, (x0 + 30, cy0 + 204), "— YdStore 0.11 真机日志（Y18 · 固件 4.61.0）", F("light", 21), DIM, 0.8 * ca, "la")
    watermark(d)
    cv.alpha_composite(sh)
    cv.alpha_composite(tx)
    return cv


def scene_install(t, D, vo_d, ctx):
    cv = bg_frame(t, "install").convert("RGBA")
    sh = new_overlay()
    sd = ImageDraw.Draw(sh)
    tx = new_overlay()
    d = ImageDraw.Draw(tx)
    particles(d, t, 24, 0.48)
    # 左侧手机（应用详情）
    height = 900
    layer, meta = phone_layer("phone_detail.png", height)
    a_ph = ease_out(prog(t, 0.1, 0.9))
    px = 390 - (1 - a_ph) * 140
    py = 566 + 8 * math.sin(t * 0.85)
    paste(cv, ctx["glow_rose"], px + 20, py + 30, 0.42 * a_ph, 1.45, "cm")
    paste(cv, layer, px, py, a_ph, 1.0, "cm")
    # 点击涟漪（重新安装按钮：截图坐标 612, 1385，即红色按钮中心）
    tapx = px - layer.width / 2 + meta["off"] + meta["pad"] + 612 * meta["sx"]
    tapy = py - layer.height / 2 + meta["off"] + meta["pad"] + 1385 * meta["sy"]
    for t0 in (1.25, 2.25):
        rt = t - t0
        if 0 <= rt <= 0.75:
            rr = 16 + 78 * ease_out(rt / 0.75)
            ra = (1 - rt / 0.75) * 0.85
            sd.ellipse([tapx - rr, tapy - rr, tapx + rr, tapy + rr], outline=(255, 236, 224, int(255 * ra)), width=4)
            rr2 = 10 + 34 * ease_out(rt / 0.5)
            sd.ellipse([tapx - rr2, tapy - rr2, tapx + rr2, tapy + rr2], fill=(255, 236, 224, int(70 * (1 - min(1, rt / 0.5)))))
    # 右侧
    x0 = 760
    a_e = appear(t, 0.25)
    tdraw(d, (x0, 102 + (1 - a_e) * 10), "安装与卸载", F("bold", 28), ROSE, 0.95 * a_e, "la")
    a_h = appear(t, 0.4, 0.7)
    tdraw(d, (x0, 142 + (1 - a_h) * 22), "点一下，几秒后出现在词典笔上", F("bold", 58), CREAM, 0.98 * a_h, "la")
    # 屏幕样机
    sc = screen_layer("preview_ydtool.png", 980)
    a_sc = ease_out(prog(t, 0.55, 0.8))
    paste(cv, sc, 1324, 398 + (1 - a_sc) * 40 + 5 * math.sin(t * 0.9), a_sc, 1.0, "cm")
    # 步骤胶囊
    steps = ["下载 .ydapp", "校验 SHA-256", "推送 6 个文件", "重启并启动"]
    sf = F("reg", 25)
    sx = x0
    sy = 618
    t_steps = [0.7, 2.3, 3.5, 4.8]
    t_done = [2.1, 3.3, 4.6, 6.1]
    for i, sname in enumerate(steps):
        tw = d.textlength(sname, font=sf)
        w = int(tw + 44)
        aa = ease_out(prog(t, 0.5 + i * 0.1, 0.5))
        active = t >= t_steps[i] and t < t_done[i]
        done = t >= t_done[i]
        if aa > 0.01:
            if active:
                rounded(sd, (sx, sy - 24, sx + w, sy + 24), 24, fill=(ROSE[0], ROSE[1], ROSE[2], int(230 * aa)))
                tdraw(d, (sx + w / 2, sy), sname, sf, (26, 12, 14), aa, "mm")
            elif done:
                rounded(sd, (sx, sy - 24, sx + w, sy + 24), 24, fill=(MINT[0], MINT[1], MINT[2], int(22 * aa)), outline=(MINT[0], MINT[1], MINT[2], int(210 * aa)), width=2)
                tdraw(d, (sx + w / 2, sy), sname, sf, MINT, 0.96 * aa, "mm")
            else:
                rounded(sd, (sx, sy - 24, sx + w, sy + 24), 24, fill=(255, 243, 234, int(14 * aa)), outline=(255, 226, 214, int(60 * aa)), width=2)
                tdraw(d, (sx + w / 2, sy), sname, sf, MUTED, 0.85 * aa, "mm")
        sx += w
        if i < len(steps) - 1:
            tdraw(d, (sx + 17, sy), "→", F("reg", 25), DIM, 0.8 * aa, "mm")
            sx += 36
    # 日志卡片
    ca = ease_out(prog(t, 1.4, 0.6))
    if ca > 0.01:
        cy0 = 674 + (1 - ca) * 22
        rounded(sd, (x0, cy0, 1860, cy0 + 214), 26, fill=(16, 10, 15, int(205 * ca)), outline=(255, 190, 170, int(52 * ca)), width=2)
        sd.rounded_rectangle([x0, cy0 + 26, x0 + 5, cy0 + 188], 3, fill=(MINT[0], MINT[1], MINT[2], int(200 * ca)))
        lines = [
            ("已获取 8099000000000002-1.0.0.ydapp（13.8 KB），sha256 校验 √", MINT, 1.9),
            ("推送应用文件 → /userdata/…/pkg/8099000000000002/a.stage（6 个文件）", CREAM, 3.2),
            ("miniapp 已重启（新 PID 3080），等待桌面加载…", MUTED, 4.5),
            ("「计算器」安装完成，已在词典笔上启动 √", MINT, 6.0),
        ]
        for i, (ln, col, t0) in enumerate(lines):
            la = ease_out(prog(t, t0, 0.45))
            tdraw(d, (x0 + 30, cy0 + 30 + i * 42), ln, F("reg", 24), col, (0.96 if col is MINT else 0.84) * la, "la")
        tdraw(d, (x0, cy0 + 236), "真实设备 · 卸载 + 重装全流程验证通过（0.11 真机日志 · Y18 / 4.61.0）", F("light", 22), DIM, 0.82 * ca, "la")
    watermark(d)
    cv.alpha_composite(sh)
    cv.alpha_composite(tx)
    return cv


SHOWCASE = [
    ("preview_ydtool.png", "YDTOOL 工具箱", "系统工具", "r3n011 · v1.0.0", "设备状态面板：电量、存储、网络、型号、时间，两页可切换"),
    ("preview_calc.png", "计算器", "效率", "r3n011 · v1.0.0", "四则运算、百分比、连续计算，0.1+0.2=0.3 不会出错"),
    ("preview_music.png", "音乐播放器", "娱乐", "r3n011 · v1.0.0", "专辑封面、同步歌词、拼音首字母搜索、随机播放与睡眠定时"),
    ("preview_r3n.png", "R3n_011", "炫酷", "r3n011 · v1.0.0", "彩虹故障标题、代码打字机、矩阵粒子与均衡器动效"),
]


def scene_showcase(t, D, vo_d, ctx):
    cv = bg_frame(t, "showcase").convert("RGBA")
    sh = new_overlay()
    sd = ImageDraw.Draw(sh)
    tx = new_overlay()
    d = ImageDraw.Draw(tx)
    particles(d, t, 24, 0.45)
    # 顶部标题
    a_t = appear(t, 0.2)
    tdraw(d, (W / 2, 96 + (1 - a_t) * 10), "应用库 · 持续上新", F("bold", 46), CREAM, 0.96 * a_t, "mm")
    tdraw(d, (W / 2, 146), "已上架 5 个应用 · 全部兼容 有道词典笔 Y18 / 固件 4.61.0", F("light", 25), MUTED, 0.85 * a_t, "mm")
    # 轮播
    n = len(SHOWCASE)
    t_first = 0.55
    t_last_end = D - 0.45
    slot = (t_last_end - t_first) / n
    cy = 422
    for i, (img, name, tag, author, desc) in enumerate(SHOWCASE):
        ts = t_first + i * slot
        tt = t - ts
        if i < n - 1:
            a_in = ease_out(clamp01(tt / 0.4))
            a_out = clamp01((slot + 0.12 - tt) / 0.32)
            alpha = a_in * a_out
        else:
            a_in = ease_out(clamp01(tt / 0.4))
            alpha = a_in * clamp01((D - 0.3 - t) / 0.4)
        if alpha <= 0.01:
            continue
        dy = (1 - ease_out(clamp01(tt / 0.5))) * 30 - (1 - clamp01((slot - tt) / 0.3)) * 16 * (1 if i < n - 1 else 0)
        layer = screen_layer(img, 1090)
        # 淡入淡出用 alpha；位移保持轻微
        paste(cv, layer, W / 2, cy + dy, alpha, 1.0, "cm")
        # 文字
        ty0 = 662
        tdraw(d, (W / 2, ty0), name, F("bold", 64), CREAM, 0.98 * alpha, "mm")
        # tag 胶囊 + 作者
        tw = d.textlength(name, font=F("bold", 64))
        # 胶囊放名字下方居中：tag + author
        pfont = F("reg", 26)
        tag_w = int(d.textlength(tag, font=pfont) + 36)
        au_w = d.textlength(author, font=pfont)
        total = tag_w + 20 + au_w
        px = W / 2 - total / 2
        rounded(sd, (px, 742, px + tag_w, 786), 22, fill=(ROSE[0], ROSE[1], ROSE[2], int(42 * alpha)), outline=(ROSE[0], ROSE[1], ROSE[2], int(190 * alpha)), width=2)
        tdraw(d, (px + tag_w / 2, 764), tag, pfont, (255, 196, 178), alpha, "mm")
        tdraw(d, (px + tag_w + 20, 764), author, pfont, MUTED, 0.92 * alpha, "lm")
        tdraw(d, (W / 2, 838), desc, F("light", 30), MUTED, 0.92 * alpha, "mm")
    # 指示点
    dot_y = 932
    for i in range(n):
        cx = W / 2 + (i - (n - 1) / 2) * 34
        ts = t_first + i * slot
        active = ts <= t < ts + slot
        sd.ellipse([cx - (9 if active else 5), dot_y - (9 if active else 5), cx + (9 if active else 5), dot_y + (9 if active else 5)],
                   fill=(ROSE[0], ROSE[1], ROSE[2], 235) if active else (255, 226, 214, 80))
    watermark(d)
    cv.alpha_composite(sh)
    cv.alpha_composite(tx)
    return cv


def scene_dev(t, D, vo_d, ctx):
    cv = bg_frame(t, "dev").convert("RGBA")
    sh = new_overlay()
    sd = ImageDraw.Draw(sh)
    tx = new_overlay()
    d = ImageDraw.Draw(tx)
    particles(d, t, 24, 0.45)
    x0 = 118
    a_e = appear(t, 0.2)
    tdraw(d, (x0, 128 + (1 - a_e) * 10), "开发者入驻", F("bold", 28), ROSE, 0.95 * a_e, "la")
    a_h = appear(t, 0.35, 0.7)
    tdraw(d, (x0, 170 + (1 - a_h) * 24), "用 AI，", F("bold", 108), CREAM, 0.98 * a_h, "la")
    paste(cv, grad_text("直接开发", "bold", 108, (255, 150, 128), (255, 205, 150)), x0 - 2, 296 + (1 - appear(t, 0.6, 0.7)) * 24, appear(t, 0.6, 0.7), 1.0, "lt")
    a_s = appear(t, 1.1)
    tdraw(d, (x0, 452 + (1 - a_s) * 14), "YdStore MCP Server：把开发闭环交给 AI", F("light", 33), MUTED, 0.95 * a_s, "la")
    bullets = [
        ("YdStore MCP · 10 个工具", 1.5),
        ("建工程 · 写页面 · 校验 · 打包 一条链路", 3.9),
        ("模板 + 校验打包 + 文档 + 审核规范", 6.2),
    ]
    ys = [548, 640, 732]
    for i, (title, t0) in enumerate(bullets):
        ab = ease_out(prog(t, t0, 0.55))
        if ab <= 0.01:
            continue
        yy = ys[i] + (1 - ab) * 18
        check_badge(sd, x0 + 19, yy + 19, 19, ab)
        tdraw(d, (x0 + 56, yy), title, F("bold", 34), CREAM, 0.96 * ab, "la")
    # 客户端胶囊
    ap = appear(t, 2.1)
    if ap > 0.01:
        cxs = x0
        for cname in ["Claude", "OpenCode", "Cursor", "任意 MCP 客户端"]:
            pfont = F("reg", 23)
            tw = d.textlength(cname, font=pfont) + 40
            rounded(sd, (cxs, 842, cxs + tw, 886), 22, fill=(255, 243, 234, int(14 * ap)), outline=(255, 210, 190, int(64 * ap)), width=2)
            tdraw(d, (cxs + tw / 2, 864), cname, pfont, (255, 226, 214), 0.86 * ap, "mm")
            cxs += tw + 14
    tdraw(d, (x0, 944), "一句提示词：describe → init → write → validate → pack", F("light", 24), DIM, 0.85 * appear(t, 2.6), "la")
    # 终端卡片
    bx0, by0, bx1, by1 = 836, 150, 1834, 902
    ta = ease_out(prog(t, 0.35, 0.7))
    ty = (1 - ta) * 36
    if ta > 0.01:
        rounded(sd, (bx0, by0 + ty, bx1, by1 + ty), 28, fill=(15, 9, 14, int(228 * ta)), outline=(255, 170, 150, int(62 * ta)), width=2)
        # 标题栏
        for i, col in enumerate([(255, 110, 100), (255, 190, 110), (124, 224, 196)]):
            sd.ellipse([bx0 + 30 + i * 26, by0 + ty + 27, bx0 + 44 + i * 26, by0 + ty + 41], fill=(col[0], col[1], col[2], int(230 * ta)))
        tdraw(d, (bx0 + 126, by0 + ty + 34), "YdStore MCP  ·  AI 开发终端", F("reg", 24), MUTED, 0.9 * ta, "lm")
        sd.line([bx0 + 1, by0 + ty + 68, bx1 - 1, by0 + ty + 68], fill=(255, 200, 180, int(36 * ta)), width=1)
        # 行定义
        cmd_font = F("bold", 26)
        res_font = F("reg", 25)
        base_y = by0 + ty + 118
        lh = 50
        # 计算时间线
        cmd_rate = 0.036
        lines = [
            ("cmd", "$ ydstore_init_app  name=\"电池胶囊\""),
            ("res", "  √ appid 8099•••••••••••  →  workspace/batterypill"),
            ("cmd", "$ ydstore_write_file  a/index.js  (936×280)"),
            ("cmd", "$ ydstore_validate"),
            ("res", "  VALID OK: batterypill  ·  0 errors  ·  0 warnings"),
            ("cmd", "$ ydstore_pack"),
            ("res", "  OK  电池胶囊  v1.0.0  ·  14.2 KB  ·  sha256 5b604c75…"),
            ("res", "  → dist/apps/8099…/1.0.0/8099…-1.0.0.ydapp"),
        ]
        # 每条命令的开始时间
        starts = []
        tt = 0.75
        i = 0
        while i < len(lines):
            kind, text = lines[i]
            if kind == "cmd":
                # 该命令含前面 "$ " 一起逐字出现
                dur = len(text) * cmd_rate
                starts.append((tt, tt + dur))
                tt += dur + 0.28
                if i + 1 < len(lines) and lines[i + 1][0] == "res":
                    starts.append((tt, tt))  # 结果在命令结束后立即淡入
                    tt += 0.42
                    i += 1
            else:
                starts.append((tt, tt))
                tt += 0.42
            i += 1
        for idx, (kind, text) in enumerate(lines):
            st, en = starts[idx]
            yy = base_y + idx * lh
            if kind == "cmd":
                if t < st:
                    continue
                nshow = min(len(text), int((t - st) / cmd_rate) + 1)
                shown = text[:nshow]
                # "$ " 用玫瑰色，其余奶油色
                if shown.startswith("$ "):
                    tdraw(d, (bx0 + 40, yy), "$", cmd_font, ROSE, ta, "la")
                    tdraw(d, (bx0 + 40 + d.textlength("$ ", font=cmd_font), yy), shown[2:], cmd_font, CREAM, 0.96 * ta, "la")
                else:
                    tdraw(d, (bx0 + 40, yy), shown, cmd_font, CREAM, 0.96 * ta, "la")
                typing = st <= t < en + 0.12
                if typing and (int(t * 8) % 2 == 0):
                    cx = bx0 + 40 + d.textlength(shown, font=cmd_font) + 5
                    sd.rectangle([cx, yy + 3, cx + 11, yy + 30], fill=(CREAM[0], CREAM[1], CREAM[2], int(210 * ta)))
            else:
                a = ease_out(prog(t, st, 0.3))
                if a <= 0.01:
                    continue
                col = MUTED if text.strip().startswith("→") else MINT
                tdraw(d, (bx0 + 40, yy + (1 - a) * 6), text, res_font, col, (0.95 if col is MINT else 0.85) * a * ta, "la")
        # 底部成功提示
        last_end = starts[-1][0]
        ap2 = ease_out(prog(t, last_end + 0.45, 0.5))
        if ap2 > 0.01:
            py = by1 + ty - 98
            pw = 660
            pxx = bx0 + 40
            rounded(sd, (pxx, py - 26 * ap2, pxx + pw, py + 26 * ap2), 26, fill=(MINT[0], MINT[1], MINT[2], int(26 * ap2)), outline=(MINT[0], MINT[1], MINT[2], int(210 * ap2)), width=2)
            tdraw(d, (pxx + pw / 2, py), "√ 打包完成  ·  上架只需一次 PR 或自建源", F("bold", 25), MINT, 0.96 * ap2, "mm")
    watermark(d)
    cv.alpha_composite(sh)
    cv.alpha_composite(tx)
    return cv


def scene_outro(t, D, vo_d, ctx):
    cv = bg_frame(t, "outro").convert("RGBA")
    sh = new_overlay()
    sd = ImageDraw.Draw(sh)
    tx = new_overlay()
    d = ImageDraw.Draw(tx)
    particles(d, t, 34, 0.55)
    cx = W // 2
    a0 = ease_out(prog(t, 0.1, 0.9))
    paste(cv, ctx["glow_rose"], cx, 226, 0.70 * a0, 1.25 + 0.05 * math.sin(t * 0.8), "cm")
    paste(cv, icon_layer(214), cx, 226 + 5 * math.sin(t * 0.9), a0, 0.86 + 0.14 * ease_back(prog(t, 0.1, 1.0)), "cm")
    paste(cv, grad_text("YdStore", "brand", 136, (255, 250, 244), (255, 168, 140)), cx, 386, ease_out(prog(t, 0.4, 0.7)), 1.0, "cm")
    a_t = appear(t, 0.9, 0.7)
    tdraw(d, (cx, 500 + (1 - a_t) * 16), "把词典笔的应用生态，交给所有人。", F("light", 44), CREAM, 0.94 * a_t, "mm")
    # 信息卡
    cw, ch = 880, 268
    bx0, by0 = cx - cw / 2, 574
    ac = ease_out(prog(t, 1.5, 0.7))
    rounded(sd, (bx0, by0 + (1 - ac) * 26, bx0 + cw, by0 + ch + (1 - ac) * 26), 30, fill=(255, 243, 234, int(16 * ac)), outline=(255, 190, 170, int(58 * ac)), width=2)
    rows = [
        ("官方源", "r3n011.github.io/ydstore", 1.9),
        ("GitHub", "github.com/r3n011/ydstore", 2.25),
        ("开发者文档", "docs/开发者入驻.md  ·  AI 开发：mcp/", 2.6),
    ]
    for i, (lab, val, t0) in enumerate(rows):
        ar = ease_out(prog(t, t0, 0.5))
        yy = by0 + 54 + i * 80 + (1 - ar) * 14
        tdraw(d, (bx0 + 64, yy), lab, F("reg", 28), MUTED, 0.9 * ar, "la")
        tdraw(d, (bx0 + 250, yy - 2), val, F("bold", 32), CREAM, 0.98 * ar, "la")
        if i < len(rows) - 1:
            sd.line([bx0 + 64, yy + 58, bx0 + cw - 64, yy + 58], fill=(255, 220, 205, int(26 * ar)), width=1)
    # 底部胶囊
    chips = ["v0.12 · 应用内自更新", "Material You 壁纸取色", "AI + MCP 开发者生态"]
    pfont = F("reg", 25)
    widths = [d.textlength(c, font=pfont) + 48 for c in chips]
    gap = 18
    total = sum(widths) + gap * (len(chips) - 1)
    x = cx - total / 2
    for i, c in enumerate(chips):
        ca = ease_out(prog(t, 3.15 + i * 0.15, 0.55))
        yy = 928 + (1 - ca) * 14
        if ca > 0.01:
            rounded(sd, (x, yy - 25, x + widths[i], yy + 25), 25, fill=(255, 243, 234, int(16 * ca)), outline=(255, 210, 190, int(70 * ca)), width=2)
            tdraw(d, (x + widths[i] / 2, yy), c, pfont, (255, 226, 214), 0.88 * ca, "mm")
        x += widths[i] + gap
    cv.alpha_composite(sh)
    cv.alpha_composite(tx)
    return cv


SCENES = [
    # name, variant, draw, lead(vo 开始), tail(vo 结束留白), min_d, fade_out
    ("hero", "hero", scene_hero, 0.55, 1.05, 5.5, 0.38),
    ("pain", "pain", scene_pain, 0.55, 0.85, 5.5, 0.36),
    ("solution", "solution", scene_solution, 0.60, 0.80, 8.0, 0.36),
    ("connect", "connect", scene_connect, 0.60, 0.80, 7.0, 0.36),
    ("install", "install", scene_install, 0.60, 0.95, 7.0, 0.36),
    ("showcase", "showcase", scene_showcase, 0.55, 0.85, 6.5, 0.36),
    ("dev", "dev", scene_dev, 0.60, 1.00, 8.0, 0.36),
    ("outro", "outro", scene_outro, 0.65, 1.55, 7.0, 0.85),
]


# ================================================================ audio
def load_wav_mono(path):
    w = wave.open(str(path), "rb")
    n = w.getnframes()
    sr = w.getframerate()
    ch = w.getnchannels()
    a = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
    w.close()
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    return a, sr


def resample(a, sr, dst=SR):
    n = int(round(len(a) * dst / sr))
    x = np.linspace(0, len(a) - 1, n)
    return np.interp(x, np.arange(len(a)), a).astype(np.float32)


def trim_silence(a, sr, thresh=0.012, pad=0.05):
    idx = np.where(np.abs(a) > thresh)[0]
    if len(idx) == 0:
        return a
    s = max(0, idx[0] - int(pad * sr))
    e = min(len(a), idx[-1] + int(pad * sr))
    return a[s:e]


VO_FILES = {
    "hero": "01_hero", "pain": "02_pain", "solution": "03_solution", "connect": "04_connect",
    "install": "05_install", "showcase": "06_showcase", "dev": "07_dev", "outro": "08_outro",
}
VO_TEXTS = {
    "hero": "YdStore，为有道词典笔 Y18 而生的应用商店。",
    "pain": "词典笔很好用，可桌面上的应用，总是那么几个。",
    "solution": "现在，把商店装进手机。YdStore 从你的壁纸取色，Material You 风格，顺滑、克制、好看。",
    "connect": "一根 C to C 数据线连上词典笔，自动完成握手与解锁。无需 root，也不碰其它设备。",
    "install": "在手机上点一下安装：下载、校验、推送，几秒钟，应用就出现在词典笔桌面上。",
    "showcase": "工具箱、计算器、音乐播放器、炫酷主页，还有更多，等你来上架。",
    "dev": "开发者，用 AI 就够了。接入 YdStore MCP，从建工程、写页面、校验到打包，一条链路完成。",
    "outro": "YdStore。官方源与开发者文档都在 GitHub。现在，来上架你的第一个应用。",
}


def load_vo(name):
    a, sr = load_wav_mono(VO_DIR / (VO_FILES.get(name, name) + ".wav"))
    a = resample(a, sr)
    a = trim_silence(a, SR)
    # 首尾 20ms 淡入淡出，避免爆音
    f = int(0.02 * SR)
    if len(a) > 2 * f:
        a[:f] *= np.linspace(0, 1, f, dtype=np.float32)
        a[-f:] *= np.linspace(1, 0, f, dtype=np.float32)
    rms = float(np.sqrt(np.mean(a * a)) + 1e-9)
    a = a * (0.092 / rms)
    return a


def midi_hz(m):
    return 440.0 * 2 ** ((m - 69) / 12.0)


def synth_pad(notes, dur, sr=SR):
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float32) / sr
    out = np.zeros((n, 2), dtype=np.float32)
    for k, m in enumerate(notes):
        f = midi_hz(m)
        for ch, det in ((0, -0.0025), (1, 0.0025)):
            ff = f * (1 + det)
            ph = 0.7 * k + 0.4 * ch
            w = (np.sin(2 * np.pi * ff * t + ph) + 0.28 * np.sin(2 * np.pi * 2 * ff * t + ph * 1.3) + 0.10 * np.sin(2 * np.pi * 3 * ff * t + ph * 0.7))
            out[:, ch] += w * (0.055 / math.sqrt(len(notes)))
    # 慢起慢落包络（与相邻和弦交叠，形成连续 pad）
    env = np.ones(n, dtype=np.float32)
    a = int(min(1.6, dur * 0.35) * sr)
    r = int(min(2.0, dur * 0.35) * sr)
    env[:a] = np.linspace(0, 1, a) ** 1.5
    env[-r:] = np.linspace(1, 0, r) ** 1.5
    return out * env[:, None]


def synth_pluck(freq, dur, sr=SR):
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float32) / sr
    env = np.exp(-t * 9.0) * np.minimum(1.0, t * 500.0)
    w = np.sin(2 * np.pi * freq * t) + 0.35 * np.sin(2 * np.pi * 2 * freq * t) * np.exp(-t * 16.0)
    return (w * env).astype(np.float32)


def make_bgm(total_dur, scene_bounds):
    total = int((total_dur + 0.5) * SR)
    L = np.zeros(total, dtype=np.float32)
    R = np.zeros(total, dtype=np.float32)
    bpm = 84.0
    beat = 60.0 / bpm
    bar = beat * 4
    # 4 小节循环：Dm9 → Bbmaj7 → Fmaj9 → C6/9
    chords = [
        ([50, 57, 60, 64, 65, 69], 38),   # Dm9, bass D2
        ([46, 53, 57, 62, 65, 69], 34),   # Bbmaj7, bass Bb1
        ([41, 48, 53, 57, 60, 67], 29),   # Fmaj9, bass F1
        ([48, 52, 55, 62, 69, 72], 36),   # C6/9, bass C2
    ]
    # pad + bass
    tpos = 0.0
    ci = 0
    while tpos < total_dur + 2:
        notes, bass = chords[ci % 4]
        seg = synth_pad(notes, bar + 1.0)
        s = int(max(0, tpos - 0.20) * SR)
        e = min(total, s + len(seg))
        if e > s:
            L[s:e] += seg[: e - s, 0] * 1.0
            R[s:e] += seg[: e - s, 1] * 1.0
        # 低音
        n = int(bar * SR)
        tb = np.arange(n, dtype=np.float32) / SR
        f = midi_hz(bass)
        bw = np.sin(2 * np.pi * f * tb) * 0.11 * (0.7 + 0.3 * np.exp(-tb * 1.2))
        envb = np.minimum(1, tb * 18) * np.minimum(1, (bar - tb) * 6)
        s2 = int(tpos * SR)
        e2 = min(total, s2 + n)
        if e2 > s2:
            L[s2:e2] += (bw * envb)[: e2 - s2]
            R[s2:e2] += (bw * envb)[: e2 - s2]
        tpos += bar
        ci += 1
    # 琶音拨弦（八分音符），前 1.2 秒不进入
    pattern = [0, 2, 1, 3, 2, 4, 3, 1]
    tb = 0.0
    step = beat / 2
    k = 0
    while tb < total_dur:
        bar_i = int(tb // bar) % 4
        notes, _ = chords[bar_i]
        m = notes[1 + pattern[k % 8] % (len(notes) - 1)] + 12
        p = synth_pluck(midi_hz(m), 0.9)
        s = int(tb * SR)
        e = min(total, s + len(p))
        if e > s and tb > 0.7:
            pan = 0.34 + 0.32 * (0.5 + 0.5 * math.sin(k * 1.7))
            vol = 0.085 * (0.75 if (k % 4 == 0) else 0.55)
            L[s:e] += p[: e - s] * vol * (1 - pan)
            R[s:e] += p[: e - s] * vol * pan
            # 简单延迟回声
            for dly, g in ((step * 2, 0.30), (step * 4, 0.14)):
                s3 = s + int(dly * SR)
                e3 = min(total, s3 + len(p))
                if e3 > s3:
                    L[s3:e3] += p[: e3 - s3] * vol * g * (1 - pan)
                    R[s3:e3] += p[: e3 - s3] * vol * g * pan
        tb += step
        k += 1
    # 柔和底鼓（第 1、3 拍）与沙锤（反拍 8 分）
    rng = np.random.default_rng(99)
    beat_i = 0
    while beat_i * beat < total_dur:
        t0 = beat_i * beat
        if beat_i % 2 == 0:
            n = int(0.22 * SR)
            tk = np.arange(n, dtype=np.float32) / SR
            f = 92 * np.exp(-tk * 14) + 44
            phase = 2 * np.pi * np.cumsum(f) / SR
            kick = np.sin(phase) * np.exp(-tk * 16) * np.minimum(1, tk * 300) * 0.085
            s = int(t0 * SR)
            e = min(total, s + n)
            if e > s:
                L[s:e] += kick[: e - s]
                R[s:e] += kick[: e - s]
        for off in (0.25, 0.75):
            t1 = (beat_i + off) * beat
            n = int(0.05 * SR)
            noise = rng.normal(0, 1, n).astype(np.float32)
            noise = np.diff(noise, prepend=0)
            sh = noise * np.exp(-np.arange(n, dtype=np.float32) / SR * 95) * 0.014
            s = int(t1 * SR)
            e = min(total, s + n)
            if e > s and t1 < total_dur - 2.5:
                pan = 0.35 if off < 0.5 else 0.65
                L[s:e] += sh[: e - s] * (1 - pan)
                R[s:e] += sh[: e - s] * pan
        beat_i += 1
    # 场景切换的轻柔 whoosh
    for (name, t0, t1) in scene_bounds[1:]:
        n = int(0.7 * SR)
        nz = rng.normal(0, 1, n).astype(np.float32)
        # 简易低通
        nz = np.convolve(nz, np.ones(24, dtype=np.float32) / 24, mode="same")
        env = np.sin(np.linspace(0, np.pi, n, dtype=np.float32)) ** 2
        w = nz * env * 0.045
        s = int(max(0, t0 - 0.42) * SR)
        e = min(total, s + n)
        if e > s:
            L[s:e] += w[: e - s]
            R[s:e] += w[: e - s] * 0.9
    mix = np.stack([L, R], axis=1)
    # 整体淡入淡出
    fi = int(1.2 * SR)
    fo = int(3.2 * SR)
    mix[:fi] *= np.linspace(0, 1, fi, dtype=np.float32)[:, None] ** 1.5
    mix[-fo:] *= np.linspace(1, 0, fo, dtype=np.float32)[:, None] ** 1.3
    # 归一化到较安静的背景电平
    rms = float(np.sqrt(np.mean(mix[: int(total_dur * SR)] ** 2)) + 1e-9)
    mix = mix * (0.040 / rms)
    return mix[: int(total_dur * SR)]


def write_wav(path, stereo):
    x = np.clip(stereo, -1.0, 1.0)
    pcm = (x * 32767.0 + 0.5).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


# ================================================================ timeline / render
def build_timeline():
    vo = {}
    timeline = []
    t0 = 0.0
    for (name, variant, fn, lead, tail, min_d, fade) in SCENES:
        a = load_vo(name)
        vo[name] = a
        d = len(a) / SR
        D = max(min_d, lead + d + tail)
        timeline.append(dict(name=name, variant=variant, fn=fn, start=t0, dur=D, vo_lead=lead, vo=a, vo_d=d, fade_out=fade))
        t0 += D
    return timeline, t0


def make_ctx():
    return {
        "glow_rose": radial_glow(900, (1.0, 0.36, 0.34), 0.62, 2.0),
        "glow_amber": radial_glow(900, (1.0, 0.60, 0.30), 0.55, 2.0),
    }


def render_frame(tg, timeline, ctx, T0=0.0):
    seg = None
    for s in timeline:
        if s["start"] <= tg < s["start"] + s["dur"]:
            seg = s
            break
    if seg is None:
        seg = timeline[-1]
    t = tg - seg["start"]
    D = seg["dur"]
    frame = seg["fn"](t, D, seg["vo_d"], ctx)
    rgb = frame.convert("RGB")
    a_in = ease_out(clamp01(t / 0.32))
    a_out = ease_out(clamp01((D - t) / seg["fade_out"]))
    a = min(a_in, a_out)
    if a < 0.999:
        rgb = Image.blend(Image.new("RGB", (W, H), BG0), rgb, a)
    return rgb


def render_stills(timeline, ctx):
    STILLS.mkdir(exist_ok=True)
    shots = {
        "01_hero.png": ("hero", 2.9),
        "02_pain.png": ("pain", 4.6),
        "03_solution.png": ("solution", 6.5),
        "04_connect.png": ("connect", 7.6),
        "05_install.png": ("install", 6.6),
        "06_showcase.png": ("showcase", 2.4),
        "07_dev.png": ("dev", 9.6),
        "08_outro.png": ("outro", 5.2),
    }
    for fn, (name, local_t) in shots.items():
        seg = next(s for s in timeline if s["name"] == name)
        img = render_frame(seg["start"] + min(local_t, seg["dur"] - 0.5), timeline, ctx)
        img.save(STILLS / fn, optimize=True)
        print("still:", fn, img.size)
    # poster = hero 帧
    seg = next(s for s in timeline if s["name"] == "hero")
    render_frame(seg["start"] + min(3.0, seg["dur"] - 0.5), timeline, ctx).save(POSTER, optimize=True)
    print("poster:", POSTER)


def render_video(timeline, ctx, total):
    import imageio_ffmpeg
    exe = imageio_ffmpeg.get_ffmpeg_exe()
    nframes = int(round(total * FPS))
    cmd = [exe, "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
           "-profile:v", "high", "-level", "4.1", "-movflags", "+faststart", str(VIDEO_ONLY)]
    proc = __import__("subprocess").Popen(cmd, stdin=__import__("subprocess").PIPE, stdout=__import__("subprocess").DEVNULL, stderr=__import__("subprocess").PIPE)
    t_start = time.time()
    try:
        for i in range(nframes):
            tg = i / FPS
            img = render_frame(tg, timeline, ctx)
            proc.stdin.write(img.tobytes())
            if i % 90 == 0:
                el = time.time() - t_start
                print(f"frame {i}/{nframes}  t={tg:6.2f}s  elapsed={el:5.1f}s  ({i / max(el, 1e-6):.1f} fps)", flush=True)
        proc.stdin.close()
        err = proc.stderr.read().decode("utf-8", "replace")
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError("ffmpeg video failed: " + err[-1500:])
    finally:
        if proc.poll() is None:
            proc.kill()
    print("video-only done:", VIDEO_ONLY, f"{VIDEO_ONLY.stat().st_size} bytes", f"in {time.time() - t_start:.1f}s")
    return exe


def build_audio(timeline, total):
    n = int(round(total * SR))
    vo_track = np.zeros(n, dtype=np.float32)
    for s in timeline:
        a = s["vo"]
        start = int(round((s["start"] + s["vo_lead"]) * SR))
        e = min(n, start + len(a))
        vo_track[start:e] += a[: e - start]
    bounds = [(s["name"], s["start"], s["start"] + s["dur"]) for s in timeline]
    bgm = make_bgm(total, bounds)
    if len(bgm) < n:
        bgm = np.vstack([bgm, np.zeros((n - len(bgm), 2), dtype=np.float32)])
    bgm = bgm[:n]
    # 旁白期间压低配乐（侧链简化：80ms 窗口包络）
    env = np.abs(vo_track)
    win = int(0.08 * SR)
    kern = np.ones(win, dtype=np.float32) / win
    env = np.convolve(env, kern, mode="same")
    env = np.clip(env / 0.03, 0, 1)
    gain = 1.0 - 0.38 * env
    bgm = bgm[:n] * gain[:, None]
    mix = bgm + np.stack([vo_track, vo_track], axis=1) * 0.98
    # 柔和限幅（留 ~1.5dB 余量，避免 AAC 编码后削波）
    mix = np.tanh(mix * 1.05) * 0.88
    peak = float(np.abs(mix).max())
    if peak > 0.90:
        mix *= 0.90 / peak
    write_wav(MIX_WAV, mix)
    print("audio mix:", MIX_WAV, f"{n / SR:.2f}s", f"peak={peak:.3f}")
    return MIX_WAV


def mux(exe, total):
    import subprocess
    tmp_out = FINAL.with_name("_mux_tmp.mp4")
    cmd = [exe, "-y", "-i", str(VIDEO_ONLY), "-i", str(MIX_WAV), "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
           "-t", f"{total:.3f}", "-movflags", "+faststart", str(tmp_out)]
    p = subprocess.run(cmd, capture_output=True)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg mux failed: " + p.stderr.decode("utf-8", "replace")[-1200:])
    try:
        os.replace(str(tmp_out), str(FINAL))
    except PermissionError:
        # 目标文件被播放器占用：保留新文件为 -new.mp4 并提示
        alt = FINAL.with_name(FINAL.stem + "-new" + FINAL.suffix)
        if alt.exists():
            alt.unlink()
        os.replace(str(tmp_out), str(alt))
        print("WARN: %s 被占用，新成片已保存为 %s（关闭播放器后可手动替换）" % (FINAL.name, alt.name))
        print("final:", alt, f"{alt.stat().st_size} bytes")
        return
    print("final:", FINAL, f"{FINAL.stat().st_size} bytes")


def write_storyboard(timeline, total):
    meta = {}
    try:
        meta = json.loads((VO_DIR / "meta.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    engine = meta.get("engine", "?")
    voices = sorted({v.get("voice", "") for v in meta.get("lines", {}).values() if v.get("voice")})
    v = "/".join(voices) or "?"
    if engine == "mimo":
        vo_desc = f"小米 MiMo TTS（`mimo-v2.5-tts`，音色 {v}，自然语言风格指令）"
    elif engine == "edge":
        vo_desc = f"微软 Edge 神经语音（`{v}`）"
    else:
        vo_desc = f"混合：{engine}（{v}）"
    lines = ["# YdStore 宣传片分镜（0.12）", "", f"- 成片：`YdStore-promo-1080p.mp4` · 1920×1080 · 30fps · H.264 + AAC · 时长 {total:.1f}s",
             f"- 旁白：{vo_desc} · `make_vo_mimo.py`（小米 MiMo TTS 优先，余额不足/失败自动回退 Edge 神经语音）",
             "- 渲染：`make_promo.py`（Pillow + numpy + imageio-ffmpeg；`--mux-only` 只重做混音与封装）", "", "| # | 时间 | 场景 | 旁白 |", "| --- | --- | --- | --- |"]
    titles = {"hero": "片头：极光笔尖新图标 + YdStore 品牌", "pain": "痛点：词典笔应用太少", "solution": "手机商店：壁纸取色 Material You", "connect": "C to C 直连 · 自动解锁", "install": "真实安装 / 卸载（0.11 真机日志）", "showcase": "已上架应用轮播", "dev": "开发者入驻：AI + MCP 终端的开发闭环", "outro": "片尾：官方源 / GitHub / 文档与 MCP"}
    for i, s in enumerate(timeline, 1):
        a, b = s["start"], s["start"] + s["dur"]
        lines.append(f"| {i} | {a:05.1f}s – {b:05.1f}s | {titles.get(s['name'], s['name'])} | {VO_TEXTS.get(s['name'], '')} |")
    lines += ["", "## 旁白全文", ""]
    for s in timeline:
        lines.append(f"- **{titles.get(s['name'], s['name'])}**（{s['start'] + s['vo_lead']:.1f}s）：{VO_TEXTS.get(s['name'], '')}")
    (ROOT / "storyboard.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    t0 = time.time()
    timeline, total = build_timeline()
    print(f"timeline: {total:.2f}s, {sum(1 for _ in timeline)} scenes")
    for s in timeline:
        print(f"  {s['name']:9s} start={s['start']:6.2f} dur={s['dur']:5.2f} vo={s['vo_d']:5.2f}")
    ctx = make_ctx()
    if mode == "--stills":
        render_stills(timeline, ctx)
        return 0
    if mode in ("--audio-only", "--mux-only"):
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        build_audio(timeline, total)
        mux(exe, total)
        write_storyboard(timeline, total)
        print(f"audio + mux done in {time.time() - t0:.1f}s -> {FINAL}")
        return 0
    STILLS.mkdir(exist_ok=True)
    render_stills(timeline, ctx)
    exe = render_video(timeline, ctx, total)
    build_audio(timeline, total)
    mux(exe, total)
    write_storyboard(timeline, total)
    print(f"ALL DONE in {time.time() - t0:.1f}s -> {FINAL}")


if __name__ == "__main__":
    sys.exit(main())
