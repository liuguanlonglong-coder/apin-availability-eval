"""Post-process the html-to-docx output into a clean academic manuscript."""
import os, sys, copy, re
import docx
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'manuscript_v1_raw.docx')
DST = os.path.abspath(os.path.join(HERE, '..', 'manuscript_v1.docx'))

FONT = 'Times New Roman'


def set_run_font(run, size=None, bold=None, italic=None, name=FONT):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn('w:rFonts'))
    if rfonts is None:
        rfonts = OxmlElement('w:rFonts'); rpr.append(rfonts)
    for a in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
        rfonts.set(qn(a), name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic


def set_cell_border(cell, **kwargs):
    tcPr = cell._tc.get_or_add_tcPr()
    tcB = tcPr.find(qn('w:tcBorders'))
    if tcB is None:
        tcB = OxmlElement('w:tcBorders'); tcPr.append(tcB)
    for edge in ('top', 'bottom', 'insideH', 'insideV', 'left', 'right'):
        if edge in kwargs:
            d = kwargs[edge]
            el = tcB.find(qn('w:' + edge))
            if el is None:
                el = OxmlElement('w:' + edge); tcB.append(el)
            for k in ('sz', 'val', 'color', 'space'):
                if k in d:
                    el.set(qn('w:' + k), str(d[k]))


def set_table_borders(table, top=12, bottom=12):
    tbl = table._tbl
    tblPr = tbl.tblPr
    borders = OxmlElement('w:tblBorders')
    for edge, sz in (('top', top), ('bottom', bottom), ('left', 0), ('right', 0), ('insideH', 0), ('insideV', 0)):
        el = OxmlElement('w:' + edge)
        el.set(qn('w:val'), 'single' if sz else 'none')
        el.set(qn('w:sz'), str(sz))
        el.set(qn('w:space'), '0')
        el.set(qn('w:color'), '000000')
        borders.append(el)
    old = tblPr.find(qn('w:tblBorders'))
    if old is not None:
        tblPr.remove(old)
    tblPr.append(borders)
    # full width, autofit
    tblW = tblPr.find(qn('w:tblW'))
    if tblW is None:
        tblW = OxmlElement('w:tblW'); tblPr.append(tblW)
    tblW.set(qn('w:w'), '5000'); tblW.set(qn('w:type'), 'pct')
    layout = OxmlElement('w:tblLayout'); layout.set(qn('w:type'), 'autofit')
    old = tblPr.find(qn('w:tblLayout'))
    if old is not None:
        tblPr.remove(old)
    tblPr.append(layout)
    # cell margins
    mar = OxmlElement('w:tblCellMar')
    for side, w in (('top', 20), ('bottom', 20), ('left', 60), ('right', 60)):
        el = OxmlElement('w:' + side); el.set(qn('w:w'), str(w)); el.set(qn('w:type'), 'dxa'); mar.append(el)
    old = tblPr.find(qn('w:tblCellMar'))
    if old is not None:
        tblPr.remove(old)
    tblPr.append(mar)


def mark_header_row(row):
    trPr = row._tr.get_or_add_trPr()
    h = OxmlElement('w:tblHeader'); h.set(qn('w:val'), 'true'); trPr.append(h)
    cant = OxmlElement('w:cantSplit'); cant.set(qn('w:val'), 'true'); trPr.append(cant)


def add_page_field(paragraph):
    run = paragraph.add_run()
    fld1 = OxmlElement('w:fldChar'); fld1.set(qn('w:fldCharType'), 'begin')
    instr = OxmlElement('w:instrText'); instr.set(qn('xml:space'), 'preserve'); instr.text = ' PAGE '
    fld2 = OxmlElement('w:fldChar'); fld2.set(qn('w:fldCharType'), 'end')
    run._r.append(fld1); run._r.append(instr); run._r.append(fld2)


def main():
    d = docx.Document(SRC)
    # --- page setup A4
    for s in d.sections:
        s.page_width = Cm(21.0); s.page_height = Cm(29.7)
        s.top_margin = Cm(2.4); s.bottom_margin = Cm(2.4)
        s.left_margin = Cm(2.3); s.right_margin = Cm(2.3)
        s.header_distance = Cm(1.2); s.footer_distance = Cm(1.2)

    # --- base styles
    normal = d.styles['Normal']
    normal.font.name = FONT
    normal.font.size = Pt(11)
    rpr = normal.element.get_or_add_rPr()
    rf = rpr.find(qn('w:rFonts'))
    if rf is None:
        rf = OxmlElement('w:rFonts'); rpr.append(rf)
    for a in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
        rf.set(qn(a), FONT)
    pf = normal.paragraph_format
    pf.line_spacing = 1.35
    pf.space_after = Pt(5)
    pf.space_before = Pt(0)
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    pf.widow_control = True

    for name, size in (('Heading 1', 13.5), ('Heading 2', 11.5), ('List Bullet', 11)):
        st = d.styles[name]
        st.font.name = FONT
        st.font.size = Pt(size)
        st.font.bold = name.startswith('Heading')
        st.font.italic = (name == 'Heading 2')
        st.font.color.rgb = RGBColor(0, 0, 0)
        rpr = st.element.get_or_add_rPr()
        rf = rpr.find(qn('w:rFonts'))
        if rf is None:
            rf = OxmlElement('w:rFonts'); rpr.append(rf)
        for a in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
            rf.set(qn(a), FONT)
        pf = st.paragraph_format
        pf.keep_with_next = name.startswith('Heading')
        pf.space_before = Pt(14 if name == 'Heading 1' else 10)
        pf.space_after = Pt(5 if name == 'Heading 1' else 3)
        pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
        pf.line_spacing = 1.2

    # --- header / footer
    sec = d.sections[0]
    hp = sec.header.paragraphs[0]
    hp.text = ''
    hr = hp.add_run('Manuscript draft — Availability-aware evaluation of LLM-based multi-source SQL composition')
    set_run_font(hr, 8.5, False, True)
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    fp = sec.footer.paragraphs[0]
    fp.text = ''
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_page_field(fp)
    for r in fp.runs:
        set_run_font(r, 9)

    # --- paragraphs
    first = True
    in_refs = False
    for p in d.paragraphs:
        style = p.style.name
        txt = p.text.strip()
        if style == 'Heading 1' and first:
            first = False
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(16)
            for r in p.runs:
                set_run_font(r, 17, True)
                r.font.color.rgb = RGBColor(0, 0, 0)
            continue
        if style in ('Heading 1', 'Heading 2'):
            for r in p.runs:
                set_run_font(r, 13.5 if style == 'Heading 1' else 11.5, True, style == 'Heading 2')
                r.font.color.rgb = RGBColor(0, 0, 0)
            if txt == 'References':
                in_refs = True
                p.paragraph_format.space_before = Pt(16)
            continue
        if style == 'List Bullet':
            for r in p.runs:
                set_run_font(r, 11)
            p.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_after = Pt(2)
            continue
        if in_refs:
            pf = p.paragraph_format
            pf.left_indent = Cm(0.85); pf.first_line_indent = Cm(-0.85)
            pf.space_after = Pt(2); pf.line_spacing = 1.15
            pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
            for r in p.runs:
                set_run_font(r, 9.5)
            continue
        # captions
        if txt.startswith('Table ') and '.' in txt[:14]:
            pf = p.paragraph_format
            pf.space_before = Pt(8); pf.space_after = Pt(3)
            pf.keep_with_next = True
            pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
            for r in p.runs:
                set_run_font(r, 9.5)
            continue
        if txt.startswith('Fig. '):
            pf = p.paragraph_format
            pf.space_before = Pt(2); pf.space_after = Pt(10)
            pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
            for r in p.runs:
                set_run_font(r, 9.5)
            continue
        if txt.startswith('Keywords:'):
            p.paragraph_format.space_before = Pt(2); p.paragraph_format.space_after = Pt(10)
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            for r in p.runs:
                set_run_font(r, 10.5)
            continue
        # abstract body: paragraph right after Abstract heading
        for r in p.runs:
            set_run_font(r, 11)

    # mark abstract paragraph slightly smaller
    paras = d.paragraphs
    for i, p in enumerate(paras):
        if p.style.name == 'Heading 1' and p.text.strip() == 'Abstract':
            if i + 1 < len(paras):
                q = paras[i + 1]
                for r in q.runs:
                    set_run_font(r, 10.5)
            break

    # --- tables
    for t in d.tables:
        set_table_borders(t)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for ri, row in enumerate(t.rows):
            if ri == 0:
                mark_header_row(row)
            for cell in row.cells:
                if ri == 0:
                    set_cell_border(cell, bottom={'sz': 6, 'val': 'single', 'color': '000000', 'space': 0})
                for p in cell.paragraphs:
                    p.style = d.styles['Normal']
                    pf = p.paragraph_format
                    pf.space_before = Pt(0); pf.space_after = Pt(0); pf.line_spacing = 1.0
                    pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
                    for r in p.runs:
                        set_run_font(r, 8.5, bold=(ri == 0 or None) if ri != 0 else True)

    # html4docx does not embed <img>; insert the frozen PNGs before their captions
    figs = os.path.join(HERE, 'figs')
    inserted = []
    for p in list(d.paragraphs):
        m = re.match(r'^Fig\.\s*(\d+)\.', p.text.strip())
        if not m:
            continue
        img = os.path.join(figs, 'fig%s.png' % m.group(1))
        if not os.path.exists(img):
            print('MISSING FIGURE', img)
            continue
        ip = p.insert_paragraph_before()
        ip.alignment = WD_ALIGN_PARAGRAPH.CENTER
        ip.paragraph_format.space_before = Pt(6)
        ip.paragraph_format.space_after = Pt(2)
        ip.add_run().add_picture(img, width=Cm(16))
        inserted.append(m.group(1))

    # constrain embedded figures to the text width
    for shp in d.inline_shapes:
        w = shp.width
        if w and w > Cm(16):
            ratio = Cm(16) / w
            shp.width = Cm(16)
            shp.height = int(shp.height * ratio)
    print('embedded figures:', ','.join(inserted) or 'none')
    d.save(DST)
    print('saved', DST, os.path.getsize(DST))


if __name__ == '__main__':
    main()
