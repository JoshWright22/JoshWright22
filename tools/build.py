"""Builds the GitHub profile so it matches joshwright22.github.io: the same Apple-simple look, words, order and stats.

    py -3.12 tools/build.py [path to the site repo]

Everything comes from the site: script.js (tagline, About, links) and data/projects.json (order, summaries, stats),
plus the lighthouse photo and each project's video poster. Nothing is typed in here twice.

GitHub shows README images as plain <img>, which cannot load webfonts, so every word is drawn as Inter outlines with
HarfBuzz shaping and kerning. Inter is the site's typeface; the variable font file is found from INTER_FONT or the
copy that ships with Blender. Every image comes in a dark and a light version, chosen by the reader's GitHub theme
through <picture>, so nothing sits in a box that fights the page.
"""
import base64
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SITE = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / 'JoshWright22.github.io'
OUT = ROOT / 'assets'
SITE_URL = 'https://joshwright22.github.io'
EMAIL = 'joshwright0322@gmail.com'
FONT = Path(os.environ.get('INTER_FONT', r'C:\Users\awsom\Programs\blender-5.2.3-windows-x64\5.2\datafiles\fonts\Inter.woff2'))

# The site's tokens (web/src/styles.css), and their light-theme counterparts in Apple's light palette.
THEMES = {
    'dark': dict(fg='#f5f5f7', soft='#a1a1a6', grey='#86868b', sky='#4cb2ff', panel='#15171c', icon='#f5f5f7'),
    'light': dict(fg='#1d1d1f', soft='#6e6e73', grey='#86868b', sky='#0066cc', panel='#f5f5f7', icon='#1d1d1f'),
}
RADIUS = 18          # --radius-media
EASE = '0.25 0.1 0.25 1'

# ---------- Text as outlines ----------
_ttf = TTFont(str(FONT))
_buf = io.BytesIO()
_ttf.flavor = None
_ttf.save(_buf)
_face = hb.Face(hb.Blob(_buf.getvalue()))
UPEM = _face.upem
_fonts, _glyphs = {}, {}


def _font(weight, size):
    opsz = max(14, min(32, size))
    key = (weight, opsz)
    if key not in _fonts:
        f = hb.Font(_face)
        f.set_variations({'wght': weight, 'opsz': opsz})
        _fonts[key] = f
    return _fonts[key], key


class _G:
    def __init__(self, codepoint, x_advance=0, x_offset=0, y_offset=0):
        self.codepoint, self.x_advance, self.x_offset, self.y_offset = codepoint, x_advance, x_offset, y_offset


def _proportional(gid):
    # This build of Inter maps the hyphen and the digits to their tabular (.tf) forms. The site's Inter uses the
    # proportional ones, so those are swapped back in.
    name = _ttf.getGlyphName(gid)
    return _ttf.getGlyphID(name[:-3]) if name.endswith('.tf') and name[:-3] in _ttf.getGlyphOrder() else gid


def _shape(s, weight, size):
    f, key = _font(weight, size)
    buf = hb.Buffer()
    buf.add_str(s)
    buf.guess_segment_properties()
    hb.shape(f, buf, {'kern': True, 'liga': True})
    infos, pos = [], []
    for i, p in zip(buf.glyph_infos, buf.glyph_positions):
        g = _proportional(i.codepoint)
        infos.append(_G(g))
        adv = p.x_advance if g == i.codepoint else p.x_advance - f.get_glyph_h_advance(i.codepoint) + f.get_glyph_h_advance(g)
        pos.append(_G(g, adv, p.x_offset, p.y_offset))
    return f, key, infos, pos


def width(s, size, weight=400, track=0.0):
    _, _, infos, pos = _shape(s, weight, size)
    return (sum(p.x_advance for p in pos) / UPEM + track * len(infos)) * size


def _glyph(f, key, gid):
    if (key, gid) not in _glyphs:
        pen = SVGPathPen(None, ntos=lambda v: f'{v:.0f}')
        f.draw_glyph_with_pen(gid, pen)
        _glyphs[(key, gid)] = pen.getCommands()
    return _glyphs[(key, gid)]


def text(s, x, y, size, fill, weight=400, track=0.0, anchor='start'):
    """One line of text as a single path. x, y is the baseline; anchor is start, middle or end."""
    f, key, infos, pos = _shape(s, weight, size)
    w = width(s, size, weight, track)
    x0 = x - (w / 2 if anchor == 'middle' else w if anchor == 'end' else 0)
    k = size / UPEM
    parts, pen_x = [], 0.0
    for info, p in zip(infos, pos):
        d = _glyph(f, key, info.codepoint)
        if d:
            gx, gy = pen_x + p.x_offset, p.y_offset
            parts.append(f'<path transform="translate({gx:.0f} {-gy:.0f})" d="{d}"/>')
        pen_x += p.x_advance + track * UPEM
    return (f'<g fill="{fill}" transform="translate({x0:.2f} {y:.2f}) scale({k:.5f} {-k:.5f})">'
            + ''.join(parts) + '</g>'), w


def wrap(s, size, max_w, weight=400, track=0.0):
    lines, cur = [], ''
    for word in s.split():
        trial = f'{cur} {word}'.strip()
        if cur and width(trial, size, weight, track) > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    return lines + ([cur] if cur else [])


def clamp_lines(lines, n, size, max_w, weight=400):
    if len(lines) <= n:
        return lines
    last = lines[n - 1]
    while last and width(last + '…', size, weight) > max_w:
        last = last.rsplit(' ', 1)[0]
    return lines[:n - 1] + [last + '…']


# ---------- Data from the site ----------
SMALL = set('a an and as at but by for if in nor of on or per the to vs via'.split())


def title(s):
    """Chicago Title Case, the same rule as title() in the site's App.tsx."""
    words = s.split(' ')
    out = []
    for i, w in enumerate(words):
        if re.search(r'[A-Z]', w[1:]) or re.search(r'\.\S', w):
            out.append(w)
        elif 0 < i < len(words) - 1 and w.lower() in SMALL:
            out.append(w.lower())
        else:
            out.append('-'.join(p[:1].upper() + p[1:] for p in w.split('-')))
    return ' '.join(out)


def load_site():
    js = ("const c = require(process.argv[1]);"
          "process.stdout.write(JSON.stringify({tagline: c.tagline, about: c.about, links: c.links, projects: c.projects}))")
    out = subprocess.run(['node', '-e', js, str(SITE / 'script.js')], capture_output=True, text=True, encoding='utf-8', check=True)
    return json.loads(out.stdout)


def jpeg(path, w, h=None, q=84):
    im = Image.open(path).convert('RGB')
    h = h or round(im.height * w / im.width)
    im = im.resize((w, h), Image.LANCZOS)
    b = io.BytesIO()
    im.save(b, 'JPEG', quality=q, optimize=True, progressive=True)
    return 'data:image/jpeg;base64,' + base64.b64encode(b.getvalue()).decode()


# Brand logos from Simple Icons 16.39.0 (CC0), the same package the site uses.
ICONS = {
    'youtube': 'M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z',
    'github': 'M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12',
    'x': 'M14.234 10.162 22.977 0h-2.072l-7.591 8.824L7.251 0H.258l9.168 13.343L.258 24H2.33l8.016-9.318L16.749 24h6.993zm-2.837 3.299-.929-1.329L3.076 1.56h3.182l5.965 8.532.929 1.329 7.754 11.09h-3.182z',
    'instagram': 'M7.0301.084c-1.2768.0602-2.1487.264-2.911.5634-.7888.3075-1.4575.72-2.1228 1.3877-.6652.6677-1.075 1.3368-1.3802 2.127-.2954.7638-.4956 1.6365-.552 2.914-.0564 1.2775-.0689 1.6882-.0626 4.947.0062 3.2586.0206 3.6671.0825 4.9473.061 1.2765.264 2.1482.5635 2.9107.308.7889.72 1.4573 1.388 2.1228.6679.6655 1.3365 1.0743 2.1285 1.38.7632.295 1.6361.4961 2.9134.552 1.2773.056 1.6884.069 4.9462.0627 3.2578-.0062 3.668-.0207 4.9478-.0814 1.28-.0607 2.147-.2652 2.9098-.5633.7889-.3086 1.4578-.72 2.1228-1.3881.665-.6682 1.0745-1.3378 1.3795-2.1284.2957-.7632.4966-1.636.552-2.9124.056-1.2809.0692-1.6898.063-4.948-.0063-3.2583-.021-3.6668-.0817-4.9465-.0607-1.2797-.264-2.1487-.5633-2.9117-.3084-.7889-.72-1.4568-1.3876-2.1228C21.2982 1.33 20.628.9208 19.8378.6165 19.074.321 18.2017.1197 16.9244.0645 15.6471.0093 15.236-.005 11.977.0014 8.718.0076 8.31.0215 7.0301.0839m.1402 21.6932c-1.17-.0509-1.8053-.2453-2.2287-.408-.5606-.216-.96-.4771-1.3819-.895-.422-.4178-.6811-.8186-.9-1.378-.1644-.4234-.3624-1.058-.4171-2.228-.0595-1.2645-.072-1.6442-.079-4.848-.007-3.2037.0053-3.583.0607-4.848.05-1.169.2456-1.805.408-2.2282.216-.5613.4762-.96.895-1.3816.4188-.4217.8184-.6814 1.3783-.9003.423-.1651 1.0575-.3614 2.227-.4171 1.2655-.06 1.6447-.072 4.848-.079 3.2033-.007 3.5835.005 4.8495.0608 1.169.0508 1.8053.2445 2.228.408.5608.216.96.4754 1.3816.895.4217.4194.6816.8176.9005 1.3787.1653.4217.3617 1.056.4169 2.2263.0602 1.2655.0739 1.645.0796 4.848.0058 3.203-.0055 3.5834-.061 4.848-.051 1.17-.245 1.8055-.408 2.2294-.216.5604-.4763.96-.8954 1.3814-.419.4215-.8181.6811-1.3783.9-.4224.1649-1.0577.3617-2.2262.4174-1.2656.0595-1.6448.072-4.8493.079-3.2045.007-3.5825-.006-4.848-.0608M16.953 5.5864A1.44 1.44 0 1 0 18.39 4.144a1.44 1.44 0 0 0-1.437 1.4424M5.8385 12.012c.0067 3.4032 2.7706 6.1557 6.173 6.1493 3.4026-.0065 6.157-2.7701 6.1506-6.1733-.0065-3.4032-2.771-6.1565-6.174-6.1498-3.403.0067-6.156 2.771-6.1496 6.1738M8 12.0077a4 4 0 1 1 4.008 3.9921A3.9996 3.9996 0 0 1 8 12.0077',
}


# Clips where 40% lands on a bad frame get their own time in seconds. UNOMi's 40% frame cuts the performer's head off.
STILL_AT = {'unomi': 1.0}


def still(clip):
    """A frame from 40% into the clip. The site's posters are each loop's first frame, which for a crossfade loop can
    be nearly black; the README has no video, so it shows a frame from the middle instead."""
    if Path(clip).stem in STILL_AT:
        png = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(STILL_AT[Path(clip).stem]), '-i', str(clip), '-frames:v', '1',
                              '-f', 'image2pipe', '-vcodec', 'png', '-'], capture_output=True, check=True).stdout
        return io.BytesIO(png)
    length = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(clip)],
                                  capture_output=True, text=True, check=True).stdout.strip())
    png = subprocess.run(['ffmpeg', '-v', 'error', '-ss', f'{length * 0.4:.2f}', '-i', str(clip), '-frames:v', '1',
                          '-f', 'image2pipe', '-vcodec', 'png', '-'], capture_output=True, check=True).stdout
    return io.BytesIO(png)


def icon_path(name):
    return ICONS[name]


def svg(w, h, body, label):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
            f'aria-label="{esc(label)}"><title>{esc(label)}</title>{body}</svg>\n')


def esc(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def rise(inner, delay=0.0, dy=14):
    """Fades and rises a block into place once, on the site's curve, and ends at rest. The animation starts at time 0
    and holds the hidden state through its delay, so a viewer that runs no animation simply shows the block."""
    dur = delay + 0.9
    k = f'{delay / dur:.3f}'
    spl = f'calcMode="spline" keyTimes="0;{k};1" keySplines="0 0 1 1;{EASE}"'
    return (f'<g><animate attributeName="opacity" values="0;0;1" dur="{dur:.2f}s" fill="freeze" {spl}/>'
            f'<animateTransform attributeName="transform" type="translate" values="0 {dy};0 {dy};0 0" dur="{dur:.2f}s" '
            f'fill="freeze" {spl}/>{inner}</g>')


# ---------- The pieces ----------
def hero(t, data, photo):
    W, H = 1000, 540
    p = 220
    name, _ = text('Josh Wright', W / 2, 372, 92, t['fg'], 600, -0.015, 'middle')
    tag, _ = text(data['tagline'], W / 2, 436, 38, t['soft'], 400, -0.005, 'middle')
    site, _ = text('joshwright22.github.io ›', W / 2, 500, 24, t['sky'], 400, 0, 'middle')
    img = (f'<clipPath id="ph"><rect x="{(W - p) / 2}" y="40" width="{p}" height="{p}" rx="{p * 0.22:.1f}"/></clipPath>'
           f'<image href="{photo}" x="{(W - p) / 2}" y="40" width="{p}" height="{p}" clip-path="url(#ph)"/>')
    return svg(W, H, rise(img, 0) + rise(name, 0.12) + rise(tag, 0.24) + rise(site, 0.36), f"Josh Wright. {data['tagline']}")


def about(t, data):
    W, size, lh, maxw = 1000, 34, 1.5, 860
    lines = wrap(data['about'], size, maxw)
    top = 40
    body = ''.join(text(l, W / 2, top + size + i * size * lh, size, t['fg'], 400, -0.01, 'middle')[0]
                   for i, l in enumerate(lines))
    H = round(top + size + (len(lines) - 1) * size * lh + 48)
    return svg(W, H, rise(body, 0.1), data['about'])


def headline(t, words, label=None):
    W, H = 1000, 150
    h, _ = text(words, W / 2, 100, 64, t['fg'], 600, -0.009, 'middle')
    return svg(W, H, rise(h), label or words)


def stats_block(t, stats, x, y, col_w, vsize, lsize):
    """Stat values with their Title Case labels, side by side, each label wrapped to its column."""
    out, h = '', 0
    for i, s in enumerate(stats):
        cx = x + i * col_w
        v, _ = text(s['value'], cx, y + vsize, vsize, t['fg'], 600, -0.01)
        out += v
        lines = wrap(title(s['label']), lsize, col_w - 20)
        for j, l in enumerate(lines):
            out += text(l, cx, y + vsize + 14 + lsize + j * lsize * 1.3, lsize, t['grey'])[0]
        h = max(h, vsize + 14 + lsize + (len(lines) - 1) * lsize * 1.3)
    return out, h


def module(t, p, poster, idx):
    """A featured project: the video's poster on the left, what it is and its results on the right."""
    W = 1000
    pw, ph = 540, round(540 * 9 / 16)
    tx, tw = 600, 380
    parts, y = [], 0
    parts.append(text(title(p['category']), tx, y + 22, 22, t['grey'])[0]); y += 22 + 18
    tl = wrap(p['title'], 46, tw, 600, -0.009)
    for l in tl:
        parts.append(text(l, tx, y + 46, 46, t['fg'], 600, -0.009)[0]); y += 46 * 1.12
    y += 14
    sl = wrap(p['summary'], 26, tw)
    for l in sl:
        parts.append(text(l, tx, y + 26, 26, t['soft'])[0]); y += 26 * 1.4
    if p.get('stats'):
        y += 22
        sb, sh = stats_block(t, p['stats'], tx, y, tw / max(2, len(p['stats'])), 44, 18)
        parts.append(sb); y += sh
    y += 24
    parts.append(text('Learn More ›', tx, y + 22, 22, t['sky'])[0]); y += 22
    H = round(max(ph, y) + 56)
    ty = (H - y) / 2
    py = (H - ph) / 2
    media = (f'<clipPath id="m{idx}"><rect x="20" y="{py}" width="{pw}" height="{ph}" rx="{RADIUS}"/></clipPath>'
             f'<g clip-path="url(#m{idx})"><rect x="20" y="{py}" width="{pw}" height="{ph}" fill="{t["panel"]}"/>'
             f'<image href="{poster}" x="20" y="{py}" width="{pw}" height="{ph}" preserveAspectRatio="xMidYMid slice">'
             f'<animateTransform attributeName="transform" type="scale" values="1;1.04;1" dur="16s" repeatCount="indefinite" '
             f'additive="sum"/></image></g>')
    # The slow push-in hints at the video on the site; it zooms about the poster's center.
    body = rise(_centered_zoom(media, 20 + pw / 2, py + ph / 2), 0.05) + rise(f'<g transform="translate(0 {ty:.1f})">{"".join(parts)}</g>', 0.15)
    label = f"{p['title']}. {p['summary']}" + ''.join(f" {s['value']} {s['label']}." for s in p.get('stats', []))
    return svg(W, H, body, label)


def _centered_zoom(media, cx, cy):
    # Turns the poster's scale animation into a zoom about its center: translate to the center, scale, translate back.
    return media.replace(
        '<animateTransform attributeName="transform" type="scale" values="1;1.04;1" dur="16s" repeatCount="indefinite" additive="sum"/>',
        f'<animateTransform attributeName="transform" type="translate" values="0 0;{-cx * 0.04:.1f} {-cy * 0.04:.1f};0 0" '
        f'dur="16s" repeatCount="indefinite" calcMode="spline" keyTimes="0;0.5;1" keySplines="{EASE};{EASE}"/>'
        f'<animateTransform attributeName="transform" type="scale" values="1;1.04;1" dur="16s" repeatCount="indefinite" '
        f'additive="sum" calcMode="spline" keyTimes="0;0.5;1" keySplines="{EASE};{EASE}"/>')


def card(t, p, poster, idx, height=None):
    """A grid project on the site's card template: eyebrow, title, one-line summary, a fixed stat slot."""
    M, W = 10, 500
    mh = round(W * 9 / 16)
    pad, inner = 28, W - 56
    parts, y = [], mh + pad
    parts.append(text(title(p['category']), M + pad, y + 20, 20, t['grey'])[0]); y += 20 + 14
    tl = clamp_lines(wrap(p['title'], 32, inner, 600, -0.009), 2, 32, inner, 600)
    for l in tl:
        parts.append(text(l, M + pad, y + 32, 32, t['fg'], 600, -0.009)[0]); y += 32 * 1.15
    y += (2 - len(tl)) * 32 * 1.15 + 10
    sl = clamp_lines(wrap(p['summary'], 22, inner), 2, 22, inner)
    for l in sl:
        parts.append(text(l, M + pad, y + 22, 22, t['soft'])[0]); y += 22 * 1.4
    y += (2 - len(sl)) * 22 * 1.4 + 18
    if p.get('stats'):
        s = p['stats'][0]
        v, vw = text(s['value'], M + pad, y + 34, 34, t['fg'], 600, -0.01)
        parts.append(v)
        lab = clamp_lines(wrap(title(s['label']), 17, inner - vw - 12), 1, 17, inner - vw - 12)[0]
        parts.append(text(lab, M + pad + vw + 12, y + 34, 17, t['grey'])[0])
    y += 34 + pad
    H = height or round(y)
    body = (f'<clipPath id="c{idx}"><rect x="{M}" y="0" width="{W}" height="{H}" rx="{RADIUS}"/></clipPath>'
            f'<g clip-path="url(#c{idx})"><rect x="{M}" y="0" width="{W}" height="{H}" fill="{t["panel"]}"/>'
            f'<image href="{poster}" x="{M}" y="0" width="{W}" height="{mh}" preserveAspectRatio="xMidYMid slice"/></g>'
            + ''.join(parts))
    label = f"{p['title']}. {p['summary']}" + ''.join(f" {s['value']} {s['label']}." for s in p.get('stats', [])[:1])
    return svg(W + 2 * M, H + 2 * M, f'<g transform="translate(0 {M})">{rise(body, 0.05 * (idx % 2))}</g>', label), round(y)


def youtube_link(t):
    W, H = 1000, 150
    bw = 460
    x0 = (W - bw) / 2
    logo = icon_path('youtube')
    body = (f'<rect x="{x0}" y="15" width="{bw}" height="120" rx="{RADIUS}" fill="{t["panel"]}"/>'
            f'<g transform="translate({x0 + 36} 45) scale(2.5)" fill="#ff3b30"><path d="{logo}"/></g>'
            + text('YouTube', x0 + 130, 66, 18, t['grey'])[0]
            + text('Watch on YouTube ›', x0 + 130, 102, 30, t['fg'], 600, -0.01)[0])
    return svg(W, H, rise(body), 'Watch on YouTube')


def mail_icon(c):
    return (f'<g fill="none" stroke="{c}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
            '<rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/></g>')


def linkedin_icon(c):
    inside, _ = text('in', 12, 16.6, 11, c, 700, 0, 'middle')
    return f'<rect x="1.5" y="1.5" width="21" height="21" rx="4" fill="none" stroke="{c}" stroke-width="1.5"/>{inside}'


def globe_icon(c):
    return (f'<g fill="none" stroke="{c}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
            '<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20"/><path d="M2 12h20"/></g>')


def small_link(t, name, icon):
    W, H = 160, 150
    drawn = {'mail': mail_icon, 'linkedin': linkedin_icon, 'globe': globe_icon}
    glyph = drawn[icon](t['icon']) if icon in drawn else f'<path fill="{t["icon"]}" d="{icon_path(icon)}"/>'
    body = (f'<g opacity="0.6" transform="translate({W / 2 - 24} 30) scale(2)">{glyph}</g>'
            + text(name, W / 2, 120, 20, t['grey'], 400, 0, 'middle')[0])
    return svg(W, H, rise(body, 0.1), name)


# ---------- README ----------
def pic(name, alt, w):
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/dark/{name}.svg">'
            f'<img src="assets/light/{name}.svg" alt="{esc(alt)}" width="{w}"></picture>')


def main():
    data = load_site()
    projects = data['projects']
    links = {l['text']: l['url'] for l in data['links']}
    photo = jpeg(SITE / 'assets' / 'pfp-square.jpg', 440)
    posters = {p['slug']: jpeg(still(SITE / 'assets' / 'clips' / f"{p['slug']}.webm"), 720, 405, 82) for p in projects}
    featured = [p for p in projects if p.get('featured')]
    grid = [p for p in projects if not p.get('featured')]
    socials = [('GitHub', 'github', links['GitHub']), ('X', 'x', links['X']), ('Instagram', 'instagram', links['Instagram']),
               ('LinkedIn', 'linkedin', links['LinkedIn']), ('Email', 'mail', f'mailto:{EMAIL}'), ('Site', 'globe', SITE_URL + '/')]

    for old in OUT.glob('*.svg'):
        old.unlink()
    for theme, t in THEMES.items():
        d = OUT / theme
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob('*.svg'):
            old.unlink()
        (d / 'hero.svg').write_text(hero(t, data, photo), encoding='utf-8')
        (d / 'about.svg').write_text(about(t, data), encoding='utf-8')
        (d / 'projects.svg').write_text(headline(t, 'Projects.'), encoding='utf-8')
        (d / 'more.svg').write_text(headline(t, 'More Projects.'), encoding='utf-8')
        (d / 'hello.svg').write_text(headline(t, 'Say Hello.'), encoding='utf-8')
        for i, p in enumerate(featured):
            (d / f"module-{p['slug']}.svg").write_text(module(t, p, posters[p['slug']], i), encoding='utf-8')
        tallest = max(card(t, p, posters[p['slug']], i)[1] for i, p in enumerate(grid))
        for i, p in enumerate(grid):
            (d / f"card-{p['slug']}.svg").write_text(card(t, p, posters[p['slug']], i, tallest)[0], encoding='utf-8')
        (d / 'link-youtube.svg').write_text(youtube_link(t), encoding='utf-8')
        for name, icon, _ in socials:
            (d / f'link-{name.lower()}.svg').write_text(small_link(t, name, icon), encoding='utf-8')

    page = lambda slug: f'{SITE_URL}/projects/{slug}/'
    alt = lambda p: f"{p['title']}. {p['summary']}" + ''.join(f" {s['value']} {s['label']}." for s in p.get('stats', []))
    md = [f'<a href="{SITE_URL}/">{pic("hero", "Josh Wright. " + data["tagline"], "100%")}</a>',
          f'<a href="{SITE_URL}/#about">{pic("about", data["about"], "100%")}</a>',
          pic('projects', 'Projects.', '100%')]
    md += [f'<a href="{page(p["slug"])}">{pic("module-" + p["slug"], alt(p), "100%")}</a>' for p in featured]
    md.append(pic('more', 'More Projects.', '100%'))
    md.append('<p>' + ''.join(f'<a href="{page(p["slug"])}">{pic("card-" + p["slug"], alt(p), "49%")}</a>' for p in grid) + '</p>')
    md.append(pic('hello', 'Say Hello.', '100%'))
    md.append(f'<a href="{links["YouTube"]}">{pic("link-youtube", "YouTube", "100%")}</a>')
    md.append('<p align="center">' + ''.join(f'<a href="{url}">{pic("link-" + name.lower(), name, "15%")}</a>'
                                             for name, _, url in socials) + '</p>')
    (ROOT / 'README.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    total = sum(f.stat().st_size for f in OUT.rglob('*.svg'))
    print(f'{len(list(OUT.rglob("*.svg")))} images, {total / 1e6:.1f} MB, from {SITE}')


if __name__ == '__main__':
    main()
