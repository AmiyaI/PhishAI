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
* prism-v2/prism-solo.png: the prism alone (no rays: the page draws the beam
  and rays itself), cropped square around the glass, shipped at 480 and 960.
* envelope-v2/envelope-solo.png: the envelope alone (the page draws the line,
  hook and scan ring), cropped to 1172x659 around it, shipped at 720 and 1172.
* channels-v2/channels-3d.png: the three channels, full frame, shipped at 720
  and 1440.
  These three have no alpha: each sits on its own black panel in both themes,
  so they ship as AVIF, WebP and JPEG.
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


def encode(img: Image.Image, out: Path, stem: str, width: int, fallback: str | None, q_avif: int, q_webp: int, alpha_q_webp: int = 90) -> None:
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
        webp_args = ['cwebp', '-q', str(q_webp), '-m', '6', '-sharp_yuv']
        if sized.mode == 'RGBA':
            webp_args += ['-alpha_q', str(alpha_q_webp), '-alpha_filter', 'best', '-exact']
        subprocess.run(webp_args + [str(png), '-o', str(webp)], check=True, capture_output=True)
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


def prism() -> Image.Image:
    # The glass spans x 125..1122, y 171..1044 of the 1254 square; an even margin around it.
    return Image.open(masters() / 'prism-v2' / 'prism-solo.png').convert('RGB').crop((93, 77, 1153, 1137))


def envelope() -> Image.Image:
    # The envelope spans x 495..1174, y 413..727 of the 1672x941 frame, seal centre
    # at x 839, y 577. Cropped to 1172x659 (still 16:9) so it fills more of its panel:
    # seal at x 589, y 477 of the crop, envelope top edge at y 315.
    return Image.open(masters() / 'envelope-v2' / 'envelope-solo.png').convert('RGB').crop((250, 100, 1422, 759))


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
    p = prism()
    for width in (480, 960):
        encode(p, out, 'prism', width, 'jpg', 56, 78)
    e = envelope()
    for width in (720, 1172):
        encode(e, out, 'trace-envelope', width, 'jpg', 52, 76)
    c = channels()
    for width in (720, 1440):
        encode(c, out, 'channels', width, 'jpg', 56, 78)
    # The nav and footer mark, same size as the old logo-mark.webp (shown at 43x32).
    if len(args) > 1:
        mark = f.resize((192, 144), Image.LANCZOS)
        buf = io.BytesIO()
        mark.save(buf, 'WEBP', quality=90, method=6)
        Path(args[1]).write_bytes(buf.getvalue())
        print('logo mark', len(buf.getvalue()), 'bytes')


if __name__ == '__main__':
    main()
