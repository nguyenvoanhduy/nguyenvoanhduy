"""Build the animated SVG artwork for the GitHub profile README.

All text is converted to outlines (Space Grotesk + Be Vietnam Pro, both SIL OFL), so the
images look the same on every OS. Animations use SMIL only, which GitHub keeps when it
serves an SVG through <img>.

    pip install -r scripts/requirements.txt
    python -X utf8 scripts/build_profile.py

Fonts are downloaded once from google/fonts into scripts/.fonts (git-ignored).
Brand icons in scripts/icons.json come from simple-icons (CC0).
"""
from __future__ import annotations

import base64
import io
import json
import math
import random
import unicodedata
import urllib.request
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'assets'
FONT_DIR = ROOT / 'scripts' / '.fonts'
GF = 'https://raw.githubusercontent.com/google/fonts/main/ofl/'

# palette shared with nguyenvoanhduy.github.io
BG = '#080a12'
TEXT = '#eff0f8'
MUTED = '#a0a5bc'
SOFT = '#c9cce0'
VIOLET = '#b4a0ff'
MINT = '#bbf8de'
CYAN = '#7fd8ff'
PINK = '#ff9ad5'
LIVE = '#5ee0a0'


# --------------------------------------------------------------------------- fonts
def font_file(rel: str) -> Path:
    FONT_DIR.mkdir(parents=True, exist_ok=True)
    path = FONT_DIR / rel.split('/')[-1].replace('%5B', '[').replace('%5D', ']')
    if not path.exists():
        with urllib.request.urlopen(GF + rel, timeout=60) as r:
            path.write_bytes(r.read())
    return path


def num(v: float) -> str:
    s = f'{v:.1f}'.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


GLYPHS: dict[tuple[int, str], tuple[str, str]] = {}


class Font:
    def __init__(self, rel: str, wght: int | None = None, fallback: 'Font | None' = None):
        f = TTFont(font_file(rel))
        if wght is not None:
            f = instantiateVariableFont(f, {'wght': wght})
        self.upm = f['head'].unitsPerEm
        self.cmap = f.getBestCmap()
        self.gs = f.getGlyphSet()
        self.adv = {name: f['hmtx'][name][0] for name in f.getGlyphOrder()}
        self.fallback = fallback

    def glyph(self, ch: str) -> tuple['Font', str]:
        g = self.cmap.get(ord(ch))
        if g is not None:
            return self, g
        if self.fallback is not None:
            return self.fallback.glyph(ch)
        raise KeyError(f'glyph missing: {ch!r}')

    def advance(self, ch: str, size: float) -> float:
        f, g = self.glyph(ch)
        return f.adv[g] * size / f.upm

    def width(self, text: str, size: float, ls: float = 0) -> float:
        text = unicodedata.normalize('NFC', text)
        if not text:
            return 0
        return sum(self.advance(c, size) for c in text) + ls * (len(text) - 1)

    def d(self, text: str, x: float, y: float, size: float, ls: float = 0, anchor: str = 'start') -> str:
        text = unicodedata.normalize('NFC', text)
        w = self.width(text, size, ls)
        x -= {'start': 0, 'middle': w / 2, 'end': w}[anchor]
        parts = []
        for c in text:
            f, g = self.glyph(c)
            s = size / f.upm
            pen = SVGPathPen(f.gs, ntos=num)
            f.gs[g].draw(TransformPen(pen, (s, 0, 0, -s, x, y)))
            parts.append(pen.getCommands())
            x += f.adv[g] * s + ls
        return ''.join(parts)

    def glyph_id(self, g: str) -> str:
        key = (id(self), g)
        if key not in GLYPHS:
            pen = SVGPathPen(self.gs, ntos=lambda v: str(round(v)))
            self.gs[g].draw(pen)
            GLYPHS[key] = (f'g{len(GLYPHS)}', pen.getCommands())
        return GLYPHS[key][0]

    def text(self, text, x, y, size, fill, ls=0, anchor='start', extra=''):
        """Solid fills reuse one <path> per glyph through <use>; gradient fills are inlined
        (a userSpaceOnUse gradient would otherwise resolve in glyph units)."""
        if fill.startswith('url('):
            return f'<path d="{self.d(text, x, y, size, ls, anchor)}" fill="{fill}"{extra}/>'
        text = unicodedata.normalize('NFC', text)
        w = self.width(text, size, ls)
        x -= {'start': 0, 'middle': w / 2, 'end': w}[anchor]
        s = size / self.upm
        uses, cur = [], 0.0
        for c in text:
            f, g = self.glyph(c)
            if f.upm != self.upm:
                raise ValueError('fallback font must share units per em')
            if not c.isspace():
                uses.append(f'<use href="#{f.glyph_id(g)}" x="{round(cur)}"/>')
            cur += f.adv[g] + ls / s
        return (f'<g fill="{fill}" transform="translate({num(x)} {num(y)}) scale({s:.5g} {-s:.5g})"{extra}>'
                + ''.join(uses) + '</g>')

    def wrap(self, text: str, size: float, max_w: float) -> list[str]:
        lines, cur = [], ''
        for word in text.split():
            trial = f'{cur} {word}'.strip()
            if cur and self.width(trial, size) > max_w:
                lines.append(cur)
                cur = word
            else:
                cur = trial
        if cur:
            lines.append(cur)
        return lines


DISPLAY = Font('spacegrotesk/SpaceGrotesk%5Bwght%5D.ttf', 700)
DISPLAY_MED = Font('spacegrotesk/SpaceGrotesk%5Bwght%5D.ttf', 500)
DISPLAY_SEMI = Font('spacegrotesk/SpaceGrotesk%5Bwght%5D.ttf', 600)
BODY = Font('bevietnampro/BeVietnamPro-Regular.ttf', fallback=DISPLAY_MED)
BODY_MED = Font('bevietnampro/BeVietnamPro-Medium.ttf', fallback=DISPLAY_MED)
BODY_SEMI = Font('bevietnampro/BeVietnamPro-SemiBold.ttf', fallback=DISPLAY_SEMI)


# --------------------------------------------------------------------------- helpers
def mix(a: str, b: str, t: float) -> str:
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return '#' + ''.join(f'{round(x + (y - x) * t):02x}' for x, y in zip(pa, pb))


def ramp(stops: list[tuple[float, str]], t: float) -> str:
    t = max(0.0, min(1.0, t))
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        if t <= t1:
            return mix(c0, c1, (t - t0) / (t1 - t0 or 1))
    return stops[-1][1]


def svg_doc(w: int, h: int, title: str, body: str, defs: str = '') -> str:
    defs += ''.join(f'<path id="{gid}" d="{d}"/>' for gid, d in GLYPHS.values())
    GLYPHS.clear()
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{title}"><title>{title}</title><defs>{defs}</defs>{body}</svg>\n')


def star4(x, y, r, fill, extra=''):
    k = r * 0.28
    return (f'<path d="M{num(x)} {num(y - r)}Q{num(x + k)} {num(y - k)} {num(x + r)} {num(y)}'
            f'Q{num(x + k)} {num(y + k)} {num(x)} {num(y + r)}Q{num(x - k)} {num(y + k)} {num(x - r)} {num(y)}'
            f'Q{num(x - k)} {num(y - k)} {num(x)} {num(y - r)}Z" fill="{fill}"{extra}/>')


def dots_by_bucket(points) -> str:
    """points: (x, y, size, color, opacity) -> one stroked path per bucket (tiny + fast)."""
    buckets: dict[tuple, list[str]] = {}
    for x, y, s, c, o in points:
        key = (round(s * 2) / 2, c, round(o * 5) / 5 if o > 0.2 else round(o, 2))
        buckets.setdefault(key, []).append(f'M{num(x)} {num(y)}h0')
    out = []
    for (s, c, o), segs in sorted(buckets.items()):
        out.append(f'<path d="{"".join(segs)}" stroke="{c}" stroke-width="{num(s)}" '
                   f'stroke-linecap="round" opacity="{num(o)}"/>')
    return ''.join(out)


def starfield(rng, w, h, n, twinkle, avoid=()) -> str:
    pts, tw = [], []
    for i in range(n):
        x, y = rng.uniform(6, w - 6), rng.uniform(6, h - 6)
        if any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in avoid):
            continue
        c = rng.choice(['#ffffff', '#dfe4ff', '#c4d2ff', '#d9fff0', '#ffe9d6'])
        if i < twinkle:
            r = rng.choice([1.1, 1.3, 1.6])
            dur = rng.uniform(2.4, 6.5)
            tw.append(f'<circle cx="{num(x)}" cy="{num(y)}" r="{r}" fill="{c}"><animate attributeName="opacity" '
                      f'values=".15;1;.15" dur="{dur:.2f}s" begin="-{rng.uniform(0, dur):.2f}s" repeatCount="indefinite"/></circle>')
        else:
            pts.append((x, y, rng.choice([0.9, 1.1, 1.4, 1.8]), c, rng.uniform(0.25, 0.85)))
    return dots_by_bucket(pts) + ''.join(tw)


def rounded_frame(w, h, rx, stroke_id):
    return f'<rect x=".75" y=".75" width="{w - 1.5}" height="{h - 1.5}" rx="{rx}" fill="none" stroke="url(#{stroke_id})" stroke-width="1.5"/>'


def frame_defs(stroke_id, a=VIOLET, b=MINT):
    return (f'<linearGradient id="{stroke_id}" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0" stop-color="{a}" stop-opacity=".55"/><stop offset=".45" stop-color="#ffffff" stop-opacity=".06"/>'
            f'<stop offset="1" stop-color="{b}" stop-opacity=".4"/></linearGradient>')


def pill(x, y, label, font, size, fg, bg, stroke, pad=12, h=28, extra_left=0):
    w = font.width(label, size) + pad * 2 + extra_left
    return (f'<rect x="{num(x)}" y="{num(y)}" width="{num(w)}" height="{h}" rx="{h / 2}" fill="{bg}" stroke="{stroke}"/>'
            + font.text(label, x + pad + extra_left, y + h / 2 + size * 0.36, size, fg)), w


# --------------------------------------------------------------------------- hero
def galaxy(rng, cx, cy, R, tilt, squash) -> tuple[str, str]:
    """A tilted two-armed spiral galaxy. Returns (defs, body)."""
    defs = (
        '<radialGradient id="gDisc"><stop offset="0" stop-color="#9b84ff" stop-opacity=".42"/>'
        '<stop offset=".35" stop-color="#6b54d8" stop-opacity=".2"/><stop offset=".7" stop-color="#3a7bd5" stop-opacity=".07"/>'
        '<stop offset="1" stop-color="#3a7bd5" stop-opacity="0"/></radialGradient>'
        '<radialGradient id="gCore"><stop offset="0" stop-color="#fffaf0"/><stop offset=".18" stop-color="#ffe4b8" stop-opacity=".95"/>'
        '<stop offset=".45" stop-color="#ffb98a" stop-opacity=".45"/><stop offset=".75" stop-color="#c38cff" stop-opacity=".14"/>'
        '<stop offset="1" stop-color="#c38cff" stop-opacity="0"/></radialGradient>'
        '<radialGradient id="gHalo"><stop offset="0" stop-color="#ffd7a8" stop-opacity=".5"/>'
        '<stop offset=".4" stop-color="#b48cff" stop-opacity=".16"/><stop offset="1" stop-color="#b48cff" stop-opacity="0"/></radialGradient>'
        + ''.join(f'<radialGradient id="{i}"><stop offset="0" stop-color="{c}" stop-opacity=".22"/><stop offset="1" stop-color="{c}" stop-opacity="0"/></radialGradient>'
                  for i, c in (('gHazeW', '#ffcf9a'), ('gHazeV', '#a48cff'), ('gHazeC', '#6fc8ff'))) +
        '<radialGradient id="gKnotP"><stop offset="0" stop-color="#ffc2ea"/><stop offset=".3" stop-color="#ff7ccb" stop-opacity=".7"/>'
        '<stop offset="1" stop-color="#ff7ccb" stop-opacity="0"/></radialGradient>'
        '<radialGradient id="gKnotB"><stop offset="0" stop-color="#e3f6ff"/><stop offset=".3" stop-color="#6fc8ff" stop-opacity=".65"/>'
        '<stop offset="1" stop-color="#6fc8ff" stop-opacity="0"/></radialGradient>'
    )
    stops = [(0, '#fff3dc'), (0.12, '#ffd9a6'), (0.3, '#d9c2ff'), (0.55, '#a592ff'), (0.8, '#7fb4ff'), (1, '#7fe6ff')]
    arms, b, r0 = 2, 1 / math.tan(math.radians(15.5)), R * 0.11
    pts, knots = [], []
    for _ in range(3400):
        u = rng.random()
        r = R * (0.06 + 0.94 * u ** 1.25)
        t = r / R
        if rng.random() < 0.14:   # diffuse disc
            a = rng.uniform(0, math.tau)
        else:
            arm = rng.randrange(arms) * math.tau / arms
            a = arm + b * math.log(r / r0) * 0.62 + rng.gauss(0, 0.11 + 0.14 * (1 - t))
        r += rng.gauss(0, 3 + r * 0.035)
        x, y = r * math.cos(a), r * math.sin(a)
        size = rng.choice([1.1, 1.4, 1.8, 2.2, 2.8, 3.4]) * (1.2 - 0.4 * t)
        op = rng.uniform(0.4, 1) * (1 - 0.35 * t)
        pts.append((x, y, size, ramp(stops, round((t + rng.gauss(0, 0.06)) * 10) / 10), op))
    for _ in range(26):
        r = rng.uniform(0.3, 0.92) * R
        arm = rng.randrange(arms) * math.tau / arms
        a = arm + b * math.log(r / r0) * 0.62 + rng.gauss(0, 0.12)
        g = 'gKnotP' if rng.random() < 0.6 else 'gKnotB'
        knots.append(f'<circle cx="{num(r * math.cos(a))}" cy="{num(r * math.sin(a))}" r="{num(rng.uniform(5, 13))}" fill="url(#{g})"/>')
    haze = []   # big faint dots along the arms: a cheap glow without SVG filters
    for _ in range(240):
        r = R * rng.uniform(0.12, 1.0)
        t = r / R
        arm = rng.randrange(arms) * math.tau / arms
        a = arm + b * math.log(r / r0) * 0.62 + rng.gauss(0, 0.12)
        g = 'gHazeW' if t < 0.3 else 'gHazeV' if t < 0.7 else 'gHazeC'
        haze.append(f'<circle cx="{num(r * math.cos(a))}" cy="{num(r * math.sin(a))}" r="{rng.choice([16, 22, 30])}" fill="url(#{g})"/>')
    core = []
    for _ in range(420):
        r = abs(rng.gauss(0, R * 0.12))
        a = rng.uniform(0, math.tau)
        core.append((r * math.cos(a), r * math.sin(a), rng.choice([1.2, 1.6, 2.2]),
                     ramp(stops, round(r / R * 14) / 10), rng.uniform(0.5, 1)))
    body = (
        f'<g transform="translate({cx} {cy}) rotate({tilt})">'
        f'<ellipse rx="{R * 1.25}" ry="{num(R * 1.25 * squash)}" fill="url(#gDisc)">'
        '<animate attributeName="opacity" values=".8;1;.8" dur="9s" repeatCount="indefinite"/></ellipse>'
        f'<g transform="scale(1 {squash})">'
        f'<g>{"".join(haze)}{"".join(knots)}{dots_by_bucket(pts)}'
        '<animateTransform attributeName="transform" type="rotate" from="0" to="-360" dur="150s" repeatCount="indefinite"/></g>'
        f'<g>{dots_by_bucket(core)}'
        '<animateTransform attributeName="transform" type="rotate" from="0" to="-360" dur="48s" repeatCount="indefinite"/></g>'
        '</g>'
        f'<ellipse rx="{num(R * 0.62)}" ry="{num(R * 0.42)}" fill="url(#gHalo)"/>'
        f'<ellipse rx="{num(R * 0.24)}" ry="{num(R * 0.17)}" fill="url(#gCore)">'
        '<animate attributeName="opacity" values=".85;1;.85" dur="5s" repeatCount="indefinite"/></ellipse>'
        '</g>'
    )
    return defs, body


def typed_line(x, y, size, prefix, phrases, fill_prefix, fill_phrase):
    """'I build <phrase>' with a typing / deleting caret, discrete SMIL timeline."""
    font = DISPLAY
    pre_w = BODY_MED.width(prefix + ' ', size)
    px = x + pre_w
    events = []  # (time, phrase index, chars)
    t = 0.0
    for i, p in enumerate(phrases):
        for k in range(len(p) + 1):
            events.append((t, i, k))
            t += 0.075
        t += 1.9
        for k in range(len(p) - 1, -1, -1):
            events.append((t, i, k))
            t += 0.032
        t += 0.25
    total = t
    keys = ';'.join(f'{e[0] / total:.4f}' for e in events)
    widths = ';'.join(num(font.width(phrases[i][:k], size) + (0 if k == 0 else 1)) for _, i, k in events)
    carets = ';'.join(num(px + font.width(phrases[i][:k], size) + 3) for _, i, k in events)
    out = [BODY_MED.text(prefix, x, y, size, fill_prefix)]
    out.append(f'<clipPath id="typeClip"><rect x="{num(px)}" y="{num(y - size * 1.1)}" width="0" height="{num(size * 1.5)}">'
               f'<animate attributeName="width" values="{widths}" keyTimes="{keys}" calcMode="discrete" dur="{total:.2f}s" repeatCount="indefinite"/>'
               '</rect></clipPath>')
    out.append('<g clip-path="url(#typeClip)">')
    for i, p in enumerate(phrases):
        vis = ';'.join('1' if e[1] == i else '0' for e in events)
        out.append(f'<g opacity="0">{font.text(p, px, y, size, fill_phrase)}'
                   f'<animate attributeName="opacity" values="{vis}" keyTimes="{keys}" calcMode="discrete" dur="{total:.2f}s" repeatCount="indefinite"/></g>')
    out.append('</g>')
    out.append(f'<rect x="{num(px)}" y="{num(y - size * 0.82)}" width="2.5" height="{num(size * 1.02)}" rx="1" fill="{MINT}">'
               f'<animate attributeName="x" values="{carets}" keyTimes="{keys}" calcMode="discrete" dur="{total:.2f}s" repeatCount="indefinite"/>'
               '<animate attributeName="opacity" values="1;0" dur="1s" calcMode="discrete" repeatCount="indefinite"/></rect>')
    return ''.join(out)


def build_hero(stats):
    W, H = 1200, 520
    rng = random.Random(20261216)
    gdefs, gbody = galaxy(rng, 862, 262, 262, -24, 0.54)
    defs = (
        '<linearGradient id="hBg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#05060f"/>'
        '<stop offset=".55" stop-color="#0b0c22"/><stop offset="1" stop-color="#070814"/></linearGradient>'
        '<radialGradient id="nV"><stop offset="0" stop-color="#7b5cff" stop-opacity=".34"/><stop offset="1" stop-color="#7b5cff" stop-opacity="0"/></radialGradient>'
        '<radialGradient id="nC"><stop offset="0" stop-color="#1fb5d6" stop-opacity=".2"/><stop offset="1" stop-color="#1fb5d6" stop-opacity="0"/></radialGradient>'
        '<radialGradient id="nP"><stop offset="0" stop-color="#ff6fc4" stop-opacity=".16"/><stop offset="1" stop-color="#ff6fc4" stop-opacity="0"/></radialGradient>'
        '<radialGradient id="vig" cx=".5" cy=".5" r=".75"><stop offset=".6" stop-color="#000" stop-opacity="0"/><stop offset="1" stop-color="#000" stop-opacity=".55"/></radialGradient>'
        f'<linearGradient id="nameGrad" x1="64" y1="0" x2="330" y2="0" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="{VIOLET}"/>'
        f'<stop offset=".55" stop-color="{CYAN}"/><stop offset="1" stop-color="{MINT}"/></linearGradient>'
        '<radialGradient id="pl1" cx=".3" cy=".3" r=".8"><stop offset="0" stop-color="#d9fff1"/><stop offset=".45" stop-color="#5fd0b4"/><stop offset="1" stop-color="#123a44"/></radialGradient>'
        '<radialGradient id="pl2" cx=".3" cy=".3" r=".8"><stop offset="0" stop-color="#ffe0f3"/><stop offset=".45" stop-color="#c07cff"/><stop offset="1" stop-color="#2a1752"/></radialGradient>'
        '<linearGradient id="meteor" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset="1" stop-color="#fff"/></linearGradient>'
        '<clipPath id="hClip"><rect width="1200" height="520" rx="24"/></clipPath>'
        + frame_defs('hFrame') + gdefs
    )
    orbit1 = 'M542 262a320 118 0 1 0 640 0a320 118 0 1 0-640 0'
    orbit2 = 'M652 262a210 80 0 1 0 420 0a210 80 0 1 0-420 0'
    meteors = []
    for i, (x, y, dur, begin) in enumerate([(380, 40, 9, 1.5), (720, 20, 11, 5.5), (1000, 70, 13, 8)]):
        meteors.append(f'<g opacity="0"><path d="M0 0h-90" stroke="url(#meteor)" stroke-width="1.6" stroke-linecap="round" transform="rotate(205)"/>'
                       f'<animateTransform attributeName="transform" type="translate" values="{x} {y};{x - 230} {y + 108}" keyTimes="0;1" dur="1.1s" begin="{begin}s;m{i}.end+{dur}s" id="m{i}" fill="freeze"/>'
                       f'<animate attributeName="opacity" values="0;1;0" dur="1.1s" begin="{begin}s;m{i}.end+{dur}s"/></g>')
    # copy -------------------------------------------------------------------------------
    copy = [star4(70, 106, 6, MINT),
            DISPLAY_MED.text('ONE JOURNEY, MANY IDEAS', 86, 111, 13, MINT, ls=3.2, extra=' opacity=".9"'),
            DISPLAY.text('ANH', 60, 208, 104, TEXT, ls=-3),
            DISPLAY.text('DUY', 60, 306, 104, 'url(#nameGrad)', ls=-3)]
    dot_x = 60 + DISPLAY.width('DUY', 104, -3) + 4
    copy.append(f'<circle cx="{num(dot_x + 8)}" cy="298" r="9" fill="{MINT}"><animate attributeName="opacity" values="1;.45;1" dur="2.6s" repeatCount="indefinite"/></circle>')
    copy.append(typed_line(64, 364, 26, 'I build', ['web apps.', 'AI agents.', 'desktop apps.', 'ideas into products.'], SOFT, MINT))
    copy.append(BODY.text('From a small idea to something people use every day.', 64, 404, 16.5, MUTED))
    x = 64
    for n, label in stats:
        nw = DISPLAY.width(n, 17)
        lw = BODY_MED.width(label, 13.5)
        w = 16 + nw + 8 + lw + 16
        copy.append(f'<rect x="{x}" y="430" width="{num(w)}" height="36" rx="18" fill="#ffffff" fill-opacity=".05" stroke="#ffffff" stroke-opacity=".12"/>')
        copy.append(DISPLAY.text(n, x + 16, 454, 17, TEXT))
        copy.append(BODY_MED.text(label, x + 16 + nw + 8, 453, 13.5, MUTED))
        x += w + 10
    copy.append(DISPLAY_MED.text('NGUYENVOANHDUY.GITHUB.IO', 1140, 52, 11.5, MUTED, ls=2.4, anchor='end', extra=' opacity=".85"'))
    copy.append(DISPLAY_MED.text('GALAXY PORTFOLIO · 3D', 1140, 490, 11, MUTED, ls=2.4, anchor='end', extra=' opacity=".6"'))
    body = (
        '<g clip-path="url(#hClip)">'
        '<rect width="1200" height="520" fill="url(#hBg)"/>'
        '<ellipse cx="860" cy="230" rx="520" ry="300" fill="url(#nV)"><animate attributeName="opacity" values=".75;1;.75" dur="14s" repeatCount="indefinite"/></ellipse>'
        '<ellipse cx="1080" cy="470" rx="380" ry="220" fill="url(#nC)"/>'
        '<ellipse cx="560" cy="60" rx="360" ry="170" fill="url(#nP)"><animate attributeName="opacity" values="1;.6;1" dur="11s" repeatCount="indefinite"/></ellipse>'
        + starfield(rng, W, H, 300, 46, avoid=[(50, 80, 520, 470)])
        + ''.join(meteors)
        + f'<path d="{orbit1}" fill="none" stroke="{VIOLET}" stroke-opacity=".14" stroke-dasharray="2 7" transform="rotate(-24 862 262)"/>'
        + f'<path d="{orbit2}" fill="none" stroke="{MINT}" stroke-opacity=".1" transform="rotate(-24 862 262)"/>'
        + gbody
        + f'<g transform="rotate(-24 862 262)"><g><circle r="11" fill="url(#pl2)"/><ellipse rx="19" ry="5" fill="none" stroke="#e8d9ff" stroke-opacity=".55" stroke-width="1.6" transform="rotate(-18)"/>'
        f'<animateMotion path="{orbit1}" dur="38s" repeatCount="indefinite"/></g>'
        f'<g><circle r="6.5" fill="url(#pl1)"/><animateMotion path="{orbit2}" dur="21s" begin="-8s" repeatCount="indefinite"/></g></g>'
        + '<rect width="1200" height="520" fill="url(#vig)"/>'
        + ''.join(copy)
        + '</g>' + rounded_frame(W, H, 24, 'hFrame')
    )
    return svg_doc(W, H, 'Anh Duy: I build web apps, AI agents and desktop apps.', body, defs)


# --------------------------------------------------------------------------- planets / cards
def planet(cx, cy, r, c1, c2, c3, ring=True, uid='p'):
    defs = (f'<radialGradient id="{uid}S" cx=".32" cy=".28" r=".85"><stop offset="0" stop-color="{c1}"/>'
            f'<stop offset=".5" stop-color="{c2}"/><stop offset="1" stop-color="{c3}"/></radialGradient>'
            f'<radialGradient id="{uid}G"><stop offset=".55" stop-color="{c2}" stop-opacity=".35"/><stop offset="1" stop-color="{c2}" stop-opacity="0"/></radialGradient>')
    ring_back = ring_front = ''
    if ring:
        e = f'cx="{cx}" cy="{cy}" rx="{num(r * 1.75)}" ry="{num(r * 0.42)}" fill="none" stroke="{c1}" stroke-width="{num(r * 0.09)}" transform="rotate(-16 {cx} {cy})"'
        ring_back = f'<ellipse {e} stroke-opacity=".28"/>'
        ring_front = (f'<path d="M{num(cx - r * 1.75)} {cy}a{num(r * 1.75)} {num(r * 0.42)} 0 0 0 {num(r * 3.5)} 0" fill="none" stroke="{c1}" '
                      f'stroke-opacity=".7" stroke-width="{num(r * 0.09)}" transform="rotate(-16 {cx} {cy})"/>')
    moon = (f'<g><circle r="{num(max(2.5, r * 0.1))}" fill="{c1}"/>'
            f'<animateMotion path="M{num(cx - r * 2.3)} {cy}a{num(r * 2.3)} {num(r * 0.75)} 0 1 0 {num(r * 4.6)} 0a{num(r * 2.3)} {num(r * 0.75)} 0 1 0 {num(-r * 4.6)} 0" dur="9s" repeatCount="indefinite"/></g>')
    body = (f'<circle cx="{cx}" cy="{cy}" r="{num(r * 2.1)}" fill="url(#{uid}G)"><animate attributeName="opacity" values=".7;1;.7" dur="5s" repeatCount="indefinite"/></circle>'
            + ring_back + f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="url(#{uid}S)"/>' + ring_front + moon)
    return defs, body


def tags_row(x, y, tags, accent, max_x):
    out, cx = [], x
    for tag in tags:
        w = BODY_MED.width(tag, 12.5) + 22
        if cx + w > max_x:
            break
        out.append(f'<rect x="{num(cx)}" y="{y}" width="{num(w)}" height="26" rx="8" fill="{accent}" fill-opacity=".09" stroke="{accent}" stroke-opacity=".3"/>')
        out.append(BODY_MED.text(tag, cx + 11, y + 17.5, 12.5, SOFT))
        cx += w + 7
    return ''.join(out)


def cta(x_right, y, label, accent):
    w = BODY_SEMI.width(label, 14) + 30
    x = x_right - w
    return (f'<rect x="{num(x)}" y="{y}" width="{num(w)}" height="34" rx="17" fill="{accent}" fill-opacity=".14" stroke="{accent}" stroke-opacity=".55"/>'
            + BODY_SEMI.text(label, x + 15, y + 22, 14, accent)), w


def card(p, idx):
    W, H = 600, 300
    rng = random.Random(idx * 101)
    acc = p['accent']
    pdefs, pbody = planet(512, 84, 30, *p['planet'], ring=p.get('ring', True), uid=f'c{idx}')
    defs = (f'<linearGradient id="cBg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#11142c"/><stop offset="1" stop-color="#090b17"/></linearGradient>'
            f'<radialGradient id="cGlow" cx=".86" cy=".2" r=".7"><stop offset="0" stop-color="{acc}" stop-opacity=".2"/><stop offset="1" stop-color="{acc}" stop-opacity="0"/></radialGradient>'
            f'<clipPath id="cClip"><rect width="{W}" height="{H}" rx="22"/></clipPath>' + frame_defs('cFrame', acc, VIOLET) + pdefs)
    out = ['<g clip-path="url(#cClip)">', f'<rect width="{W}" height="{H}" fill="url(#cBg)"/>',
           f'<rect width="{W}" height="{H}" fill="url(#cGlow)"/>', starfield(rng, W, H, 60, 8, avoid=[(24, 28, 470, 280)]), pbody]
    out.append(DISPLAY_MED.text(f'{idx:02d}', 32, 50, 13, MUTED, ls=2))
    cx = 32 + DISPLAY_MED.width(f'{idx:02d}', 13, 2) + 12
    out.append(f'<rect x="{num(cx)}" y="41" width="18" height="1.5" fill="{acc}" opacity=".7"/>')
    out.append(DISPLAY_MED.text(p['cat'], cx + 28, 50, 12, acc, ls=2.4))
    if p.get('live'):
        lx = cx + 28 + DISPLAY_MED.width(p['cat'], 12, 2.4) + 16
        out.append(f'<circle cx="{num(lx)}" cy="45.5" r="4" fill="{LIVE}"><animate attributeName="opacity" values="1;.3;1" dur="1.8s" repeatCount="indefinite"/></circle>')
        out.append(DISPLAY_MED.text('LIVE', lx + 10, 50, 12, LIVE, ls=2.4))
    out.append(DISPLAY.text(p['title'], 30, 104, 36, TEXT, ls=-0.5))
    for i, line in enumerate(BODY.wrap(p['desc'], 15, 440)[:3]):
        out.append(BODY.text(line, 32, 142 + i * 24, 15, '#b6bad0'))
    c, cw = cta(W - 28, 240, p['cta'] + '  →', acc)
    out.append(tags_row(32, 244, p['tags'], acc, W - 28 - cw - 14))
    out.append(c)
    out.append('</g>' + rounded_frame(W, H, 22, 'cFrame'))
    return svg_doc(W, H, f"{p['title']}: {p['desc']}", ''.join(out), defs)


def nhan_card(shot_webp: bytes):
    W, H = 1200, 380
    rng = random.Random(7)
    acc = '#5aa2ff'
    defs = ('<linearGradient id="nBg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0d1530"/><stop offset=".6" stop-color="#0a0d1d"/><stop offset="1" stop-color="#080a14"/></linearGradient>'
            '<radialGradient id="nGlow" cx=".75" cy=".45" r=".6"><stop offset="0" stop-color="#2f7bff" stop-opacity=".32"/><stop offset="1" stop-color="#2f7bff" stop-opacity="0"/></radialGradient>'
            '<radialGradient id="nGlow2" cx=".05" cy="0" r=".6"><stop offset="0" stop-color="#9b84ff" stop-opacity=".18"/><stop offset="1" stop-color="#9b84ff" stop-opacity="0"/></radialGradient>'
            '<linearGradient id="lg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3b8cff"/><stop offset="1" stop-color="#0050d6"/></linearGradient>'
            '<linearGradient id="li" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1a78ff"/><stop offset="1" stop-color="#0050d6"/></linearGradient>'
            '<clipPath id="nClip"><rect width="1200" height="380" rx="24"/></clipPath>'
            '<clipPath id="shotClip"><rect x="0" y="28" width="530" height="317"/></clipPath>'
            '<filter id="shadow" x="-20%" y="-20%" width="140%" height="160%"><feGaussianBlur stdDeviation="18"/></filter>'
            '<linearGradient id="shine" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".09"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
            + frame_defs('nFrame', acc, MINT))
    b64 = base64.b64encode(shot_webp).decode()
    out = ['<g clip-path="url(#nClip)">', '<rect width="1200" height="380" fill="url(#nBg)"/>',
           '<rect width="1200" height="380" fill="url(#nGlow)"/><rect width="1200" height="380" fill="url(#nGlow2)"/>',
           starfield(rng, W, H, 110, 14, avoid=[(30, 30, 600, 350)])]
    # logo
    out.append('<g transform="translate(44 44) scale(.125)"><rect width="512" height="512" rx="120" fill="url(#lg)"/>'
               '<g fill="#fff"><rect x="100" y="118" width="312" height="244" rx="122"/><path d="M150 318C150 360 136 386 112 404C152 402 188 388 212 356Z"/></g>'
               '<g fill="none" stroke="url(#li)" stroke-linecap="round"><path d="M190 248Q256 326 322 248" stroke-width="30"/><path d="M244 204L280 158" stroke-width="28"/></g></g>')
    out.append(DISPLAY_MED.text('FEATURED · OPEN SOURCE · MIT', 124, 70, 12.5, acc, ls=2.6))
    out.append(DISPLAY_MED.text('DESKTOP APP · v0.1', 124, 96, 12.5, MUTED, ls=2.6))
    out.append(DISPLAY.text('Nhắn', 42, 170, 58, TEXT, ls=-1))
    out.append(BODY_MED.text('An open-source Zalo desktop client, written in Rust.', 44, 206, 18, '#d6daf0'))
    desc = ('Chat with your personal Zalo account on Windows, macOS and Linux. Messages stay on your '
            'computer with full-text search, a native app of about 10 MB.')
    for i, line in enumerate(BODY.wrap(desc, 15, 520)[:3]):
        out.append(BODY.text(line, 44, 240 + i * 24, 15, '#aeb3ca'))
    # platform chips + CTA
    x = 44
    for label in ['Windows', 'macOS', 'Linux']:
        w = BODY_MED.width(label, 13) + 26
        out.append(f'<rect x="{num(x)}" y="306" width="{num(w)}" height="30" rx="15" fill="#ffffff" fill-opacity=".05" stroke="#ffffff" stroke-opacity=".14"/>')
        out.append(BODY_MED.text(label, x + 13, 326, 13, SOFT))
        x += w + 8
    w = BODY_SEMI.width('Download  →', 15) + 36
    out.append(f'<rect x="{num(x + 8)}" y="302" width="{num(w)}" height="38" rx="19" fill="{acc}"/>')
    out.append(f'<clipPath id="btnClip"><rect x="{num(x + 8)}" y="302" width="{num(w)}" height="38" rx="19"/></clipPath>'
               f'<rect x="{num(x - 120)}" y="302" width="100" height="38" fill="url(#shine)" clip-path="url(#btnClip)">'
               f'<animate attributeName="x" values="{num(x - 120)};{num(x + w + 20)};{num(x + w + 20)}" keyTimes="0;.5;1" dur="4s" repeatCount="indefinite"/></rect>')
    out.append(BODY_SEMI.text('Download  →', x + 26, 326, 15, '#ffffff'))
    # app window with real screenshot
    win = ('<g transform="translate(628 26)">'
           '<rect x="14" y="26" width="530" height="317" rx="14" fill="#000" opacity=".55" filter="url(#shadow)"/>'
           '<rect width="530" height="345" rx="14" fill="#1a1d2b" stroke="#ffffff" stroke-opacity=".14"/>'
           '<circle cx="20" cy="14" r="5" fill="#ff5f57"/><circle cx="37" cy="14" r="5" fill="#febc2e"/><circle cx="54" cy="14" r="5" fill="#28c840"/>'
           + BODY_MED.text('Nhắn', 265, 18.5, 11.5, MUTED, anchor='middle') +
           f'<image href="data:image/webp;base64,{b64}" x="0" y="28" width="530" height="317" preserveAspectRatio="xMidYMin slice" clip-path="url(#shotClip)"/>'
           '<animateTransform attributeName="transform" type="translate" values="628 26;628 19;628 26" dur="7s" repeatCount="indefinite"/></g>')
    out.append(win)
    out.append('</g>' + rounded_frame(W, H, 24, 'nFrame'))
    return svg_doc(W, H, 'Nhắn: an open-source Zalo desktop client for Windows, macOS and Linux, written in Rust.', ''.join(out), defs)


# --------------------------------------------------------------------------- tech station
def build_tech(icons):
    W, H = 1200, 400
    rng = random.Random(3)
    groups = [('INTERFACE & APPS', ['React', 'Next.js', 'TypeScript', 'Tailwind CSS', 'Three.js', 'Rust']),
              ('BACKEND & AI', ['Node.js', 'NestJS', 'Express', 'Python', 'FastAPI', 'Gemini']),
              ('DATA & OPERATIONS', ['PostgreSQL', 'SQLite', 'Redis', 'Docker', 'n8n', 'GitHub Actions'])]
    labels = {'Rust': 'Rust · Dioxus', 'Gemini': 'LLM · Gemini'}
    defs = ('<linearGradient id="tBg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0e1126"/><stop offset="1" stop-color="#080a14"/></linearGradient>'
            '<radialGradient id="tGlow" cx=".5" cy="0" r=".8"><stop offset="0" stop-color="#7b5cff" stop-opacity=".16"/><stop offset="1" stop-color="#7b5cff" stop-opacity="0"/></radialGradient>'
            '<linearGradient id="sweep" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fff" stop-opacity=".06"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
            '<clipPath id="tClip"><rect width="1200" height="400" rx="24"/></clipPath>' + frame_defs('tFrame'))
    out = ['<g clip-path="url(#tClip)">', '<rect width="1200" height="400" fill="url(#tBg)"/><rect width="1200" height="400" fill="url(#tGlow)"/>',
           starfield(rng, W, H, 90, 10, avoid=[(30, 30, 1170, 380)]),
           star4(46, 52, 6, MINT), DISPLAY_MED.text('TECH STATION', 62, 57, 13, MINT, ls=3.2),
           BODY.text('The tools that travel with me across projects.', 1156, 57, 14.5, MUTED, anchor='end')]
    col_w, tile, gap = 360, 108, 18
    for gi, (name, items) in enumerate(groups):
        x0 = 40 + gi * (col_w + 20)
        out.append(DISPLAY_MED.text(name, x0, 106, 12, VIOLET, ls=2.4))
        out.append(f'<rect x="{x0}" y="118" width="{col_w}" height="1" fill="#ffffff" opacity=".08"/>')
        for i, item in enumerate(items):
            r, c = divmod(i, 3)
            tx, ty = x0 + c * (tile + gap) + 3, 136 + r * (tile + gap)
            ic = icons[item]
            hexc = '#' + ic['hex']
            lum = sum(int(hexc[k:k + 2], 16) * w for k, w in ((1, .299), (3, .587), (5, .114)))
            color = TEXT if lum < 70 else hexc
            delay = (gi * 6 + i) * 0.35
            out.append(f'<g><rect x="{tx}" y="{ty}" width="{tile}" height="{tile}" rx="20" fill="#ffffff" fill-opacity=".04" stroke="#ffffff" stroke-opacity=".1"/>'
                       f'<rect x="{tx}" y="{ty}" width="{tile}" height="{tile}" rx="20" fill="none" stroke="{color}" stroke-opacity="0">'
                       f'<animate attributeName="stroke-opacity" values="0;.55;0" dur="2.4s" begin="{delay:.2f}s;{delay + 6.3:.2f}s" /></rect>'
                       f'<g transform="translate({tx + tile / 2 - 17} {ty + 22}) scale(1.4167)"><path d="{ic["path"]}" fill="{color}"/></g>'
                       + BODY_MED.text(labels.get(item, item), tx + tile / 2, ty + 86, 12, SOFT, anchor='middle') + '</g>')
    out.append('<rect x="-400" y="0" width="300" height="400" fill="url(#sweep)" transform="skewX(-20)">'
               '<animate attributeName="x" values="-400;1500" dur="6s" repeatCount="indefinite"/></rect>')
    out.append('</g>' + rounded_frame(W, H, 24, 'tFrame'))
    return svg_doc(W, H, 'Tech station: React, Next.js, TypeScript, Tailwind CSS, Three.js, Rust, Node.js, NestJS, Express, Python, FastAPI, Gemini, PostgreSQL, SQLite, Redis, Docker, n8n, GitHub Actions.', ''.join(out), defs)


# --------------------------------------------------------------------------- beyond github
def build_beyond(cols):
    W, H = 1200, 360
    rng = random.Random(11)
    total = sum(len(c[2]) for c in cols)
    defs = ('<linearGradient id="bBg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0f1029"/><stop offset="1" stop-color="#080a14"/></linearGradient>'
            '<radialGradient id="bGlow" cx="1" cy="0" r=".9"><stop offset="0" stop-color="#3fd6b0" stop-opacity=".13"/><stop offset="1" stop-color="#3fd6b0" stop-opacity="0"/></radialGradient>'
            '<clipPath id="bClip"><rect width="1200" height="360" rx="24"/></clipPath>' + frame_defs('bFrame', MINT, VIOLET))
    out = ['<g clip-path="url(#bClip)">', '<rect width="1200" height="360" fill="url(#bBg)"/><rect width="1200" height="360" fill="url(#bGlow)"/>',
           starfield(rng, W, H, 90, 10, avoid=[(30, 30, 1170, 340)]),
           star4(46, 52, 6, MINT), DISPLAY_MED.text('BEYOND GITHUB', 62, 57, 13, MINT, ls=3.2),
           DISPLAY.text(f'{total} more projects, most of them running for real businesses.', 40, 100, 26, TEXT, ls=-0.3),
           BODY.text('Private code, so you will find the details in the project portfolio  →', 40, 130, 15, MUTED)]
    cw = 266
    for i, (title, accent, items) in enumerate(cols):
        x = 40 + i * (cw + 18)
        out.append(f'<rect x="{x}" y="160" width="{cw}" height="170" rx="18" fill="#ffffff" fill-opacity=".035" stroke="{accent}" stroke-opacity=".22"/>')
        out.append(f'<circle cx="{x + 24}" cy="186" r="5" fill="{accent}"><animate attributeName="r" values="4;6;4" dur="{2.6 + i * .4:.1f}s" repeatCount="indefinite"/></circle>')
        out.append(DISPLAY.text(title, x + 38, 191, 16, TEXT))
        out.append(DISPLAY.text(str(len(items)), x + cw - 20, 192, 20, accent, anchor='end'))
        y = 220
        for item in items:
            out.append(f'<circle cx="{x + 25}" cy="{y - 4.5}" r="1.8" fill="{accent}" opacity=".8"/>')
            assert BODY.width(item, 13) < cw - 50, item
            out.append(BODY.text(item, x + 36, y, 13, '#b6bad0'))
            y += 22
    out.append('</g>' + rounded_frame(W, H, 24, 'bFrame'))
    return svg_doc(W, H, f'Beyond GitHub: {total} more projects running for real businesses.', ''.join(out), defs)


# --------------------------------------------------------------------------- footer
def build_footer():
    W, H = 1200, 150
    rng = random.Random(5)
    defs = ('<linearGradient id="fBg" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#0b0c20"/><stop offset=".5" stop-color="#121332"/><stop offset="1" stop-color="#0b0c20"/></linearGradient>'
            f'<linearGradient id="fText" x1="400" x2="800" gradientUnits="userSpaceOnUse"><stop offset="0" stop-color="{VIOLET}"/><stop offset=".5" stop-color="{CYAN}"/><stop offset="1" stop-color="{MINT}"/></linearGradient>'
            '<radialGradient id="fGlow" cx=".5" cy="1" r=".6"><stop offset="0" stop-color="#7b5cff" stop-opacity=".3"/><stop offset="1" stop-color="#7b5cff" stop-opacity="0"/></radialGradient>'
            '<clipPath id="fClip"><rect width="1200" height="150" rx="24"/></clipPath>' + frame_defs('fFrame'))
    out = ['<g clip-path="url(#fClip)">', '<rect width="1200" height="150" fill="url(#fBg)"/><rect width="1200" height="150" fill="url(#fGlow)"/>',
           starfield(rng, W, H, 80, 14, avoid=[(370, 30, 830, 115)]),
           DISPLAY_MED.text('THE JOURNEY CONTINUES', 600, 54, 12, MUTED, ls=3.2, anchor='middle'),
           DISPLAY.text('See you at the next idea.', 600, 100, 34, 'url(#fText)', ls=-0.5, anchor='middle'),
           '<g><circle r="3" fill="#fff"/><animateMotion path="M140 132Q600 112 1060 132" dur="8s" repeatCount="indefinite"/>'
           '<animate attributeName="opacity" values="0;1;1;0" keyTimes="0;.1;.9;1" dur="8s" repeatCount="indefinite"/></g>',
           f'<path d="M140 132Q600 112 1060 132" fill="none" stroke="{VIOLET}" stroke-opacity=".12" stroke-dasharray="2 8"/>',
           '</g>', rounded_frame(W, H, 24, 'fFrame')]
    return svg_doc(W, H, 'See you at the next idea.', ''.join(out), defs)


# --------------------------------------------------------------------------- data
PROJECTS = [
    dict(slug='balii', title='Balii E-commerce', cat='E-COMMERCE', live=True, accent='#ffb37a', planet=('#ffe3c7', '#ff9a5a', '#4a1d12'),
         desc='An online sleepwear store with a storefront and an admin side: catalog, cart, checkout and accounts. My graduation project, built in a team of two.',
         tags=['Next.js', 'NestJS', 'PostgreSQL', 'Redis', 'Docker'], cta='Open site'),
    dict(slug='ngu-hanh', title='Sân Đình Ngũ Hành', cat='3D WEB GAME', live=True, accent='#ffd166', planet=('#fff3c4', '#e2a93b', '#4a2a06'),
         desc='A multiplayer 3D web game in a low-poly village courtyard: your Vietnamese zodiac, element and destiny, plus compatibility with other players.',
         tags=['TypeScript', 'React Three Fiber', 'Socket.IO'], cta='Play now'),
    dict(slug='chatboxai', title='ChatBoxAI', cat='AI & EDUCATION', accent=VIOLET, planet=('#efe8ff', '#9b84ff', '#1f1450'),
         desc='An AI assistant that helps students look up information and class schedules, and answers their study questions.',
         tags=['React', 'Express', 'MySQL', 'Gemini AI'], cta='Source'),
    dict(slug='qr', title='QR Code Generator', cat='WEB TOOL', accent=MINT, planet=('#f0fff8', '#5fd0b4', '#0d3a35'), ring=False,
         desc='Turn a link into a QR code. A small web tool focused on one simple, useful action.',
         tags=['HTML', 'JavaScript', 'QR Code'], cta='Source'),
]

BEYOND = [
    ('Chatbots', '#7fd8ff', ['Growing-area registration agent', 'Sales bots on Zalo & Facebook', 'Soil-care advisor bot',
                             'Contract & payment-form bot', 'Zalo Viewer: one inbox for all bots']),
    ('AI & data', VIOLET, ['PomeloTrace AI crop journal', 'Facebook content on autopilot', 'Social listening & market intel']),
    ('Business systems', '#ffb37a', ['Quotation assistant', 'Farm-produce trading platform', 'Shared Facebook inbox', 'Sales lead assignment']),
    ('Apps & web', MINT, ['CameraAI poultry counting', 'Lesson-video automation', 'Temple community website', 'Memory match game']),
]


def main():
    from PIL import Image

    ASSETS.mkdir(exist_ok=True)
    (ASSETS / 'cards').mkdir(exist_ok=True)
    icons = json.loads((ROOT / 'scripts' / 'icons.json').read_text(encoding='utf-8'))
    shot = Image.open(ROOT / 'scripts' / 'nhan-chat-dark.webp').convert('RGB')
    shot = shot.resize((800, round(800 * shot.height / shot.width)), Image.LANCZOS)
    buf = io.BytesIO()
    shot.save(buf, 'WEBP', quality=80, method=6)
    files = {
        'hero.svg': build_hero([('21', 'projects'), ('7', 'live systems'), ('1', 'open-source app')]),
        'cards/nhan.svg': nhan_card(buf.getvalue()),
        'tech.svg': build_tech(icons),
        'beyond.svg': build_beyond(BEYOND),
        'footer.svg': build_footer(),
    }
    for i, p in enumerate(PROJECTS, 2):
        files[f'cards/{p["slug"]}.svg'] = card(p, i)
    for name, svg in files.items():
        (ASSETS / name).write_text(svg, encoding='utf-8')
        print(f'{name:22s} {len(svg.encode()) / 1024:7.1f} KiB')


if __name__ == '__main__':
    main()
