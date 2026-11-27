"""Package a read-only preview; the production application renders the same pages."""
import argparse
from shutil import copytree
from urllib.parse import urlsplit
from site_pages import ROOT, PUBLIC, PAGES, LEGAL, render, robots, sitemap

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--origin", required=True)
    origin = parser.parse_args().origin.rstrip("/")
    if urlsplit(origin).scheme not in {"https", "http"}:
        raise SystemExit("Expected an absolute origin")
    target = ROOT / "dist"
    copytree(PUBLIC / "assets", target / "assets", dirs_exist_ok=True)
    for path in [*PAGES, *LEGAL]:
        folder = target / path.strip("/")
        folder.mkdir(parents=True, exist_ok=True)
        page = render(path,origin,"preview")
        # Link directly to generated documents on static hosts without directory indexes.
        for route in [*PAGES[1:], *LEGAL]:
            page = page.replace(f'href="{route}"', f'href="{route}index.html"')
        (folder / "index.html").write_text(page, encoding="utf-8")
    (target / "robots.txt").write_text(robots(origin,"preview"),encoding="utf-8")
    (target / "sitemap.xml").write_text(sitemap(origin),encoding="utf-8")
