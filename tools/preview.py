"""Renders README.md through GitHub's markdown API and screenshots it in GitHub's dark and light themes, at desktop and
phone widths, before anything is pushed.

    py -3.12 tools/preview.py [outdir]
"""
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\awsom\Downloads\site-redo-2026-12-18\github-profile")
# The README column on github.com is about 830px wide on a desktop profile and the screen minus 32px on a phone.
SIZES = {"desktop": (1280, 830), "mobile": (390, 358)}
THEME = {"dark": ("#0d1117", "#f0f6fc"), "light": ("#ffffff", "#1f2328")}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    html = subprocess.run(["gh", "api", "markdown", "-f", f"text={(ROOT / 'README.md').read_text(encoding='utf-8')}",
                           "-f", "mode=gfm", "-f", "context=JoshWright22/JoshWright22"],
                          capture_output=True, text=True, encoding="utf-8", check=True).stdout
    shots = []
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        for theme, (bg, fg) in THEME.items():
            for size, (vw, col) in SIZES.items():
                page_file = ROOT / f"_preview-{theme}-{size}.html"
                page_file.write_text(f"""<!doctype html><meta charset="utf-8"><base href="{ROOT.as_uri()}/">
<style>body{{margin:0;background:{bg};color:{fg};font:16px -apple-system,'Segoe UI',sans-serif}}
article{{max-width:{col}px;margin:24px auto;padding:0}} img{{max-width:100%;box-sizing:content-box}} p{{margin:0 0 16px}}
a{{color:#4493f8}}</style><article class="markdown-body">{html}</article>""", encoding="utf-8")
                ctx = b.new_context(viewport={"width": vw, "height": 900}, color_scheme=theme, device_scale_factor=2 if size == "mobile" else 1)
                page = ctx.new_page()
                page.goto(page_file.as_uri())
                page.wait_for_timeout(1500)
                # Scroll through once so every image's entrance animation has run, as it does for a reader.
                h = page.evaluate("document.body.scrollHeight")
                for y in range(0, h, 400):
                    page.evaluate(f"scrollTo(0, {y})")
                    page.wait_for_timeout(250)
                page.evaluate("scrollTo(0, 0)")
                page.wait_for_timeout(1200)
                broken = page.evaluate("[...document.images].filter(i => !i.complete || !i.naturalWidth).map(i => i.currentSrc || i.src)")
                shot = OUT / f"readme-{theme}-{size}.png"
                page.screenshot(path=str(shot), full_page=True)
                shots.append(shot)
                print(f"{theme} {size}: {len(broken)} broken images {broken[:3]} -> {shot}")
                ctx.close()
                page_file.unlink()
        b.close()


if __name__ == "__main__":
    main()
