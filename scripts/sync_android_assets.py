"""Sync unified frontend/ files into android/app/src/main/assets/www/ for APK bundling."""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend"
DST = ROOT / "android" / "app" / "src" / "main" / "assets" / "www"
DST.mkdir(parents=True, exist_ok=True)

for name in ("styles.css", "pages.js", "app.js"):
    shutil.copy2(SRC / name, DST / name)

html = (SRC / "index.html").read_text(encoding="utf-8")
html = html.replace('href="/static/styles.css"', 'href="./styles.css"')
html = html.replace(
    '<script src="/static/pages.js"></script>',
    '<script src="./local-engine.js"></script>\n  <script src="./pages.js"></script>',
)
html = html.replace('src="/static/app.js"', 'src="./app.js"')
# Inject clean Remote Backend URL note into Settings if inside standalone APK
(DST / "index.html").write_text(html, encoding="utf-8")
print("Synced frontend -> android/app/src/main/assets/www/")
