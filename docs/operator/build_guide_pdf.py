"""Build ConstitutionX-Operations-Guide.pdf from the Markdown guide (no AI, no internet needed).

    python docs/operator/build_guide_pdf.py

Needs the ``markdown`` Python package (``python -m pip install markdown``) and Microsoft Edge
(present on Windows). Writes the HTML and the PDF next to the Markdown file.
"""

import subprocess
import sys
from pathlib import Path

import markdown

HERE = Path(__file__).parent
SOURCE = HERE / "ConstitutionX-Operations-Guide.md"
HTML = HERE / "ConstitutionX-Operations-Guide.html"
PDF = HERE / "ConstitutionX-Operations-Guide.pdf"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

STYLE = """
body { font-family: 'Segoe UI', Arial, sans-serif; color: #1b2433; max-width: 46rem; margin: auto;
       line-height: 1.5; font-size: 11pt; }
h1 { font-family: Georgia, serif; color: #13264A; border-bottom: 3px solid #C9A55A; padding-bottom: .3rem; }
h2 { font-family: Georgia, serif; color: #13264A; margin-top: 2rem; page-break-after: avoid; }
h3 { color: #13264A; page-break-after: avoid; }
code { background: #f3eee4; padding: 1px 4px; border-radius: 3px; font-size: 9.5pt; }
pre { background: #f3eee4; padding: .7rem; border-radius: 6px; white-space: pre-wrap; font-size: 9pt;
      page-break-inside: avoid; }
pre code { background: none; padding: 0; }
table { border-collapse: collapse; width: 100%; font-size: 9.5pt; page-break-inside: avoid; }
th, td { border: 1px solid #d8cfbd; padding: 4px 6px; vertical-align: top; }
th { background: #13264A; color: #fff; }
blockquote { border-left: 4px solid #C9A55A; margin: 0; padding: .3rem .8rem; background: #faf6ee; }
img { max-width: 48%; border: 1px solid #d8cfbd; border-radius: 8px; margin: 4px; }
"""


def main() -> int:
    body = markdown.markdown(SOURCE.read_text(encoding="utf-8"), extensions=["tables", "fenced_code"])
    HTML.write_text(
        f"<!doctype html><meta charset='utf-8'><title>ConstitutionX Operations Guide</title>"
        f"<style>{STYLE}</style>{body}",
        encoding="utf-8",
    )
    if not EDGE.exists():
        sys.stderr.write("Microsoft Edge not found: open the HTML file and print it to PDF\n")
        return 1
    subprocess.run(
        [str(EDGE), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
         f"--print-to-pdf={PDF}", HTML.resolve().as_uri()],
        check=True, timeout=180,
    )  # fmt: skip
    print(f"wrote {PDF.name} ({PDF.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
