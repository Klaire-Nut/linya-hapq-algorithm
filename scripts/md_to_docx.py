"""Convert a generated Markdown report to a styled Word file (needs `pandoc` and `python-docx`).

    python scripts/md_to_docx.py results/final/FINAL_RESULTS.md Final_Results_Report.docx
    python scripts/md_to_docx.py docs/FINAL_DESIGN.md LINYA_Final_Design.docx
Images are resolved relative to the Markdown file's folder.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


def convert(md: Path, out: Path) -> None:
    if shutil.which("pandoc") is None:
        sys.exit("pandoc is required (https://pandoc.org/installing.html)")
    raw = Path(tempfile.mkdtemp()) / "raw.docx"
    subprocess.run(["pandoc", md.name, "-f", "markdown", "-t", "docx", "-o", str(raw), "--resource-path=."],
                   cwd=md.parent, check=True)
    d = Document(raw)
    byname = {s.name.lower(): s for s in d.styles}
    sec = d.sections[0]
    sec.page_width, sec.page_height = Cm(21.0), Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(1.8)
    sec.top_margin = sec.bottom_margin = Cm(2.0)
    for n in ("normal", "body text", "first paragraph", "compact"):
        if n in byname:
            byname[n].font.name, byname[n].font.size = "Calibri", Pt(10)
    for n, sz in (("heading 1", 20), ("heading 2", 14), ("heading 3", 12)):
        if n in byname:
            st = byname[n]
            st.font.name, st.font.size, st.font.color.rgb = "Calibri", Pt(sz), RGBColor(0x1F, 0x3A, 0x5F)
    usable = sec.page_width - sec.left_margin - sec.right_margin
    for t in d.tables:
        b = OxmlElement("w:tblBorders")
        for e in ("top", "left", "bottom", "right", "insideH", "insideV"):
            x = OxmlElement(f"w:{e}")
            x.set(qn("w:val"), "single"); x.set(qn("w:sz"), "4"); x.set(qn("w:color"), "BFBFBF")
            b.append(x)
        t._tbl.tblPr.append(b)
        for ri, r in enumerate(t.rows):
            for c in r.cells:
                for p in c.paragraphs:
                    for run in p.runs:
                        run.font.size = Pt(8)
                        if ri == 0:
                            run.font.bold = True
                if ri == 0:
                    sh = OxmlElement("w:shd")
                    sh.set(qn("w:val"), "clear"); sh.set(qn("w:fill"), "E8EEF5")
                    c._tc.get_or_add_tcPr().append(sh)
    for s in d.inline_shapes:
        ratio = s.width / s.height
        s.width = int(min(s.width, usable))
        s.height = int(s.width / ratio)
    d.save(out)


if __name__ == "__main__":
    convert(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
