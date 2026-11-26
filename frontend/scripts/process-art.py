"""Turns the approved AI renders (the masters) into PhishAI's production art.

Run with Python 3.12+ with numpy and Pillow, plus avifenc (libavif) and cwebp
(libwebp) on PATH:

    python scripts/process-art.py <masters folder> src/features/landing/art public/brand/logo-mark.webp

The masters live outside the repository, so they never reach the bundle; the
art README (src/features/landing/art/README.md) says where. The output is
deterministic for the same masters and encoder versions.

* fish-hero.png: alpha cleaned (stray alpha 1 noise to 0, the near opaque body
  to fully opaque), cropped to the fish with an even margin at 4:3, shipped at
  480, 800 and 1200 wide as AVIF and WebP with alpha, plus an 8 bit PNG
  fallback, and a 192x144 nav mark.
* conduits-dark.png: black background converted to alpha by un-premultiplying
  against black (alpha = brightest channel, colour = rgb / alpha). Over black
  it is pixel for pixel the original; over white it reads as saturated tubes
  with a soft glow, so one file serves both themes.
* channels-v2/channels-3d.png: the three channels, full frame, shipped at 720
  and 1440. No alpha: it sits on its own black panel in both themes, so it
  ships as AVIF and WebP. No JPEG: every browser the site's build supports
  (Vite's default target) decodes WebP, so a JPEG was a file none fetched.

* prism-fish/fish-prism.png: the PhishAI fish as a thick glass crystal, on
  black (1448x1086, the largest the image model gives). Its black becomes
  transparency the same way as the conduits' (un-premultiplied against black),
  so over black it is the render pixel for pixel and over the light panel it
  reads as clear, iridescent glass; one file serves both themes. Cropped to
  the fish with an even 4% margin (x 118..1330, y 72..995 of the master,
  1212x923), shipped at 430 and 860 wide as AVIF with alpha, and at 860 as
  WebP for the browsers without AVIF. The fish shows at most 400 CSS pixels
  wide (280 on phones), so 860 covers desktops at 2x and phones at 3x in
  either format. Its alpha carries the glass's light, and lossy alpha bands,
  so the WebP's alpha is lossless, stepped to 128 levels first (a step of 2
  in 255 no eye can see on the glass, and it brings the file from 166 KB to
  137 KB). No PNG: every supported browser decodes WebP. Never upscaled.

The tagline's envelope scene is not a render: the page draws it
(TraceSection.tsx), so it is sharp at any pixel density. Its old master, and
the first prism's, are kept with the design assets for reference.
"""
import io
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent


def masters() -> Path:
    # The masters folder when given first (it holds fish-hero.png), else this script's own folder.
    first = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    return first.resolve() if first.joinpath('fish-hero.png').exists() else HERE


def step_alpha(img: Image.Image, step: int) -> Image.Image:
    # Alpha in steps of `step` (kept 0 where it was 0), so lossless alpha codes smaller without visible bands.
    rgba = np.asarray(img).copy()
    alpha = rgba[..., 3].astype(np.int32)
    rgba[..., 3] = np.where(alpha > 0, np.minimum(255, (alpha // step) * step + step // 2), 0).astype(np.uint8)
    return Image.fromarray(rgba, 'RGBA')


def encode(img: Image.Image, out: Path, stem: str, width: int, fallback: str | None, q_avif: int, q_webp: int | None, alpha_q_webp: int = 90, alpha_step: int = 1) -> None:
    height = round(img.height * width / img.width)
    sized = img.resize((width, height), Image.LANCZOS)
    with tempfile.TemporaryDirectory() as tmp:
        png = Path(tmp) / 'in.png'
        sized.save(png)
        avif = out / f'{stem}-{width}.avif'
        webp = out / f'{stem}-{width}.webp'
        args = ['avifenc', '-q', str(q_avif), '-s', '3', '-j', '8', '--yuv', '444' if sized.mode == 'RGBA' else '420']
        if sized.mode == 'RGBA':
            args += ['--qalpha', str(min(100, q_avif + 15))]
        subprocess.run(args + [str(png), str(avif)], check=True, capture_output=True)
        # q_webp None: no WebP at this width (the prism fish's 430, see main()).
        if q_webp is not None:
            webp_in = png
            if alpha_step > 1:
                webp_in = Path(tmp) / 'stepped.png'
                step_alpha(sized, alpha_step).save(webp_in)
            webp_args = ['cwebp', '-q', str(q_webp), '-m', '6', '-sharp_yuv']
            if sized.mode == 'RGBA':
                webp_args += ['-alpha_q', str(alpha_q_webp), '-alpha_filter', 'best', '-exact']
            subprocess.run(webp_args + [str(webp_in), '-o', str(webp)], check=True, capture_output=True)
    if fallback == 'jpg':
        sized.convert('RGB').save(out / f'{stem}-{width}.jpg', quality=70, optimize=True, progressive=True)
    elif fallback == 'png':
        sized.quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.FLOYDSTEINBERG).save(
            out / f'{stem}-{width}.png', optimize=True
        )
    print(f'{stem}-{width}: {width}x{height}')


def fish() -> Image.Image:
    rgba = np.asarray(Image.open(masters() / 'fish-hero.png').convert('RGBA')).copy()
    alpha = rgba[..., 3]
    alpha[alpha < 8] = 0
    alpha[alpha >= 245] = 255
    rgba[..., 3] = alpha
    rgba[alpha == 0, :3] = 0
    img = Image.fromarray(rgba, 'RGBA')
    # The fish spans x 166..1284, y 122..945. Centre it in a 4:3 box with an even margin.
    cx, cy, w, h = 725, 534, 1228, 921
    return img.crop((cx - w // 2, cy - h // 2, cx - w // 2 + w, cy - h // 2 + h))


def conduits() -> Image.Image:
    src = np.asarray(Image.open(masters() / 'conduits-dark.png').convert('RGB')).astype(np.float32) / 255
    alpha = src.max(axis=2)
    alpha = np.where(alpha < 6 / 255, 0, alpha)
    colour = np.where(alpha[..., None] > 0, src / np.maximum(alpha[..., None], 1e-6), 0)
    rgba = np.dstack([np.clip(colour, 0, 1), alpha])
    return Image.fromarray((rgba * 255 + 0.5).astype(np.uint8), 'RGBA')


def unpremultiply(src: np.ndarray) -> Image.Image:
    # Alpha is the brightest channel, colour is rgb / alpha, and near black (under 6/255) is dropped.
    alpha = src.max(axis=2)
    alpha = np.where(alpha < 6 / 255, 0, alpha)
    colour = np.where(alpha[..., None] > 0, src / np.maximum(alpha[..., None], 1e-6), 0)
    rgba = np.dstack([np.clip(colour, 0, 1), alpha])
    return Image.fromarray((rgba * 255 + 0.5).astype(np.uint8), 'RGBA')


def prism_fish() -> Image.Image:
    src = np.asarray(Image.open(masters() / 'prism-fish' / 'fish-prism.png').convert('RGB')).astype(np.float32) / 255
    # The fish spans x 163..1284, y 117..949 (alpha 40 and up). A 45px margin, 4% of its width, all round.
    return unpremultiply(src).crop((118, 72, 1330, 995))


def channels() -> Image.Image:
    return Image.open(masters() / 'channels-v2' / 'channels-3d.png').convert('RGB')


def main() -> None:
    # process.py <out> [<logo mark>] beside the masters, or <masters> <out> [<logo mark>] from the repository.
    args = sys.argv[1:] if len(sys.argv) <= 2 or not Path(sys.argv[1]).joinpath('fish-hero.png').exists() else sys.argv[2:]
    out = Path(args[0]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    f = fish()
    for width in (480, 800, 1200):
        encode(f, out, 'hero-fish', width, 'png' if width == 480 else None, 62, 82)
    c = conduits()
    for width in (836, 1672):
        encode(c, out, 'hero-conduits', width, 'png' if width == 836 else None, 34, 40, 30)
    c = channels()
    for width in (720, 1440):
        encode(c, out, 'channels', width, None, 56, 78)
    p = prism_fish()
    # Its alpha carries the glass's light, so lossy alpha bands: the WebP's alpha is lossless, in steps of 2.
    # One WebP, at 860, covers every screen for the browsers without AVIF; AVIF browsers take 430 or 860.
    encode(p, out, 'prism-fish', 430, None, 46, None)
    encode(p, out, 'prism-fish', 860, None, 46, 60, 100, alpha_step=2)
    # The nav and footer mark, same size as the old logo-mark.webp (shown at 43x32).
    if len(args) > 1:
        mark = f.resize((192, 144), Image.LANCZOS)
        buf = io.BytesIO()
        mark.save(buf, 'WEBP', quality=90, method=6)
        Path(args[1]).write_bytes(buf.getvalue())
        print('logo mark', len(buf.getvalue()), 'bytes')


if __name__ == '__main__':
    main()
