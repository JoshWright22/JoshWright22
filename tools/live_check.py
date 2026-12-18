"""Checks the real profile at github.com/JoshWright22 after a push: every README image loads, each link points
where the site does, and screenshots at desktop and phone width in GitHub's dark and light themes.

    py -3.12 tools/live_check.py [outdir]
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\awsom\Downloads\site-redo-2026-12-18\live")
URL = "https://github.com/JoshWright22"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for theme in ("dark", "light"):
            for name, w, h in (("desktop", 1440, 900), ("mobile", 390, 844)):
                ctx = b.new_context(viewport={"width": w, "height": h}, color_scheme=theme,
                                    device_scale_factor=2 if name == "mobile" else 1)
                page = ctx.new_page()
                page.goto(URL, wait_until="domcontentloaded", timeout=60000)
                readme = page.locator("article.markdown-body").first
                readme.wait_for(timeout=20000)
                for y in range(0, 9000, 500):
                    page.evaluate(f"scrollTo(0, {y})")
                    page.wait_for_timeout(200)
                page.wait_for_timeout(1500)
                info = page.evaluate("""() => {
                    const a = document.querySelector('article.markdown-body');
                    const imgs = [...a.querySelectorAll('img')];
                    return { images: imgs.length, broken: imgs.filter(i => !i.complete || !i.naturalWidth).map(i => i.alt.slice(0, 40)),
                             links: [...a.querySelectorAll('a')].map(x => x.href).filter(h => !h.includes('camo.') && !h.includes('/blob/')) };
                }""")
                readme.screenshot(path=str(OUT / f"profile-{theme}-{name}.png"))
                print(f"{theme} {name}: {info['images']} images, broken {info['broken']}")
                if theme == "dark" and name == "desktop":
                    print("links:", *sorted(set(info["links"])), sep="\n  ")
                ctx.close()
        b.close()


if __name__ == "__main__":
    main()
