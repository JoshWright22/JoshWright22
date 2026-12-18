"""Builds the GitHub profile so it matches joshwright22.github.io: the same Apple-simple look, words, order and stats.

    py -3.12 tools/build.py [path to the site repo]

Everything comes from the site: script.js (tagline, links) and data/projects.json (order, titles, summaries), plus the
each project's hand-picked poster. Nothing is typed in here twice.

Josh 12/18: "its just too long" and "I shouldnt have to scroll to see my github projects". The README is one row with the name, tagline and links,
then every project as a short card three across in the site's order with its title and summary, so the pinned repos sit right under it.

GitHub shows README images as plain <img>, which cannot load webfonts, so every word is drawn as Inter outlines with
HarfBuzz shaping and kerning. Inter is the site's typeface; the variable font file is found from INTER_FONT or the
copy that ships with Blender. Every image comes in a dark and a light version, chosen by the reader's GitHub theme
through <picture>, so nothing sits in a box that fights the page.
"""
import base64
import hashlib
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
# The site's working copy with the newest build. JoshWright22.github.io's own checkout may sit on an older branch.
SITE = Path(sys.argv[1]) if len(sys.argv) > 1 else next(p for p in (ROOT.parent / 'site-opus', ROOT.parent / 'JoshWright22.github.io') if p.exists())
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
    """A link icon with no label, sized to sit in the banner row. The link's name is its alt text."""
    W, H = 100, 120
    drawn = {'mail': mail_icon, 'linkedin': linkedin_icon, 'globe': globe_icon}
    glyph = drawn[icon](t['icon']) if icon in drawn else f'<path fill="{'#ff3b30' if icon == 'youtube' else t["icon"]}" d="{icon_path(icon)}"/>'
    body = f'<g opacity="{1 if icon == 'youtube' else 0.7}" transform="translate({W / 2 - 24} {H / 2 - 24}) scale(2)">{glyph}</g>'
    return svg(W, H, rise(body, 0.1), name)


def banner(t, data):
    """The name and tagline, small enough to share one row with the link icons. GitHub's sidebar already shows the
    photo, so the banner leaves it out."""
    W, H = 560, 120
    name, _ = text('Josh Wright', 4, 60, 52, t['fg'], 600, -0.015)
    tag, _ = text(data['tagline'], 6, 102, 28, t['soft'], 400, -0.005)
    return svg(W, H, rise(name, 0) + rise(tag, 0.1), f"Josh Wright. {data['tagline']}")


def tile(t, p, poster, idx, height=None):
    """A project as a short card, three across: the poster on the left, the title and the one-sentence summary beside
    it. Short enough that all projects and the pinned repos fit one screen (Josh 12/18: "I shouldnt have to scroll to
    see my github projects"). No numbers on the README (Josh 12/18: "need to have the cards and the dsecription no need
    for numbers on the readme")."""
    M, W, P = 8, 800, 16
    tw, th = 352, 198
    x0 = P + tw + 22
    inner = W - x0 - 20
    parts, y = [], P + 4
    for l in clamp_lines(wrap(p['title'], 34, inner, 600, -0.009), 2, 34, inner, 600):
        parts.append(text(l, M + x0, y + 34, 34, t['fg'], 600, -0.009)[0]); y += 34 * 1.18
    y += 8
    for l in clamp_lines(wrap(p['summary'], 28, inner), 4, 28, inner):
        parts.append(text(l, M + x0, y + 28, 28, t['soft'])[0]); y += 28 * 1.3
    y = max(y + P, th + 2 * P)
    H = height or round(y)
    ty = (H - th) / 2
    body = (f'<rect x="{M}" y="0" width="{W}" height="{H}" rx="{RADIUS}" fill="{t["panel"]}"/>'
            f'<clipPath id="t{idx}"><rect x="{M + P}" y="{ty}" width="{tw}" height="{th}" rx="{RADIUS * 0.6:.1f}"/></clipPath>'
            f'<image href="{poster}" x="{M + P}" y="{ty}" width="{tw}" height="{th}" clip-path="url(#t{idx})" '
            f'preserveAspectRatio="xMidYMid slice"/>' + ''.join(parts))
    return svg(W + 2 * M, H + 2 * M, f'<g transform="translate(0 {M})">{rise(body, 0.04 * (idx % 3))}</g>',
               f"{p['title']}. {p['summary']}"), round(y)


# ---------- README ----------
HASHED = {}   # (theme, name) -> file name with its content hash, filled by main()


def pic(name, alt, w):
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/dark/{HASHED["dark", name]}">'
            f'<img src="assets/light/{HASHED["light", name]}" alt="{esc(alt)}" width="{w}"></picture>')


def main():
    data = load_site()
    projects = data['projects']
    links = {l['text']: l['url'] for l in data['links']}
    posters = {p['slug']: jpeg(SITE / 'assets' / 'clips' / f"{p['slug']}-poster.jpg", 480, 270, 82) for p in projects}
    # Josh's order, as on the site: the featured projects first, then the rest.
    ordered = [p for p in projects if p.get('featured')] + [p for p in projects if not p.get('featured')]
    socials = [('YouTube', 'youtube', links['YouTube']), ('GitHub', 'github', links['GitHub']), ('X', 'x', links['X']), ('Instagram', 'instagram', links['Instagram']),
               ('LinkedIn', 'linkedin', links['LinkedIn']), ('Email', 'mail', f'mailto:{EMAIL}'), ('Site', 'globe', SITE_URL + '/')]

    for old in OUT.glob('*.svg'):
        old.unlink()
    for theme, t in THEMES.items():
        d = OUT / theme
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob('*.svg'):
            old.unlink()
        (d / 'banner.svg').write_text(banner(t, data), encoding='utf-8')
        tallest = max(tile(t, p, posters[p['slug']], i)[1] for i, p in enumerate(ordered))
        for i, p in enumerate(ordered):
            (d / f"card-{p['slug']}.svg").write_text(tile(t, p, posters[p['slug']], i, tallest)[0], encoding='utf-8')
        for name, icon, _ in socials:
            (d / f'link-{name.lower()}.svg').write_text(small_link(t, name, icon), encoding='utf-8')

    # GitHub's image CDN keeps an old copy for minutes and ignores query strings, so each file name carries a hash of
    # its content and a changed image always gets a new URL.
    for theme in THEMES:
        for svg_file in sorted((OUT / theme).glob('*.svg')):
            named = f"{svg_file.stem}-{hashlib.sha1(svg_file.read_bytes()).hexdigest()[:8]}.svg"
            svg_file.rename(svg_file.with_name(named))
            HASHED[theme, svg_file.stem] = named

    page = lambda slug: f'{SITE_URL}/projects/{slug}/'
    alt = lambda p: f"{p['title']}. {p['summary']}"
    # One short row on top, the name and tagline then the links, YouTube first; then every project.
    md = [f'<p><a href="{SITE_URL}/">{pic("banner", "Josh Wright. " + data["tagline"], "48%")}</a>'
          + ''.join(f'<a href="{url}">{pic("link-" + name.lower(), name, "7%")}</a>' for name, _, url in socials) + '</p>',
          '<p>' + ''.join(f'<a href="{page(p["slug"])}">{pic("card-" + p["slug"], alt(p), "32%")}</a>' for p in ordered) + '</p>']
    (ROOT / 'README.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    total = sum(f.stat().st_size for f in OUT.rglob('*.svg'))
    print(f'{len(list(OUT.rglob("*.svg")))} images, {total / 1e6:.1f} MB, from {SITE}')


if __name__ == '__main__':
    main()
