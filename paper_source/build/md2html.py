"""Convert manuscript_v1.md to clean HTML for the tencent-docx html-to-docx engine."""
import re, os, html, sys

MD = os.path.join(os.path.dirname(__file__), '..', 'manuscript_v1.md')
OUT = os.path.join(os.path.dirname(__file__), 'manuscript_v1.html')
FIGS = os.path.join(os.path.dirname(__file__), 'figs')


def inline(text):
    text = html.escape(text, quote=False)
    text = re.sub(r'`([^`]+)`', r'<code>\1</code>', text)
    text = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', text)
    text = re.sub(r'(?<!\*)\*([^*]+)\*(?!\*)', r'<em>\1</em>', text)
    return text


def parse_table(lines):
    rows = []
    for ln in lines:
        if re.match(r'^\|[\s\-:|]+\|?\s*$', ln):
            continue
        safe = ln.strip().strip('|').replace('\\|', '\u0001')
        cells = [c.strip().replace('\u0001', '|') for c in safe.split('|')]
        rows.append(cells)
    if not rows:
        return ''
    ncol = max(len(r) for r in rows)
    out = ['<table>', '<thead><tr>']
    head = rows[0] + [''] * (ncol - len(rows[0]))
    for c in head:
        out.append(f'<th>{inline(c)}</th>')
    out.append('</tr></thead><tbody>')
    for r in rows[1:]:
        r = r + [''] * (ncol - len(r))
        out.append('<tr>' + ''.join(f'<td>{inline(c)}</td>' for c in r) + '</tr>')
    out.append('</tbody></table>')
    return '\n'.join(out)


def convert(md_text):
    lines = md_text.splitlines()
    out = []
    para = []
    i = 0
    n = len(lines)

    def flush():
        nonlocal para
        if para:
            txt = ' '.join(x.strip() for x in para).strip()
            if txt:
                cls = ''
                if re.match(r'^\*\*Table (?:\d+[A-Z]?|[A-Z]\d+)\.\*\*', txt):
                    cls = ' class="tcap"'
                elif re.match(r'^\*\*Fig\. \d+\.?\*\*', txt):
                    cls = ' class="fcap"'
                out.append(f'<p{cls}>{inline(txt)}</p>')
            para = []

    while i < n:
        ln = lines[i]
        s = ln.strip()
        if not s:
            flush(); i += 1; continue
        if s == '---':
            flush(); i += 1; continue
        if s.startswith('|'):
            flush()
            block = []
            while i < n and lines[i].strip().startswith('|'):
                block.append(lines[i].strip()); i += 1
            out.append(parse_table(block))
            continue
        if s.startswith('- '):
            flush()
            items = []
            while i < n and lines[i].strip().startswith('- '):
                items.append(lines[i].strip()[2:].strip()); i += 1
            out.append('<ul>' + ''.join(f'<li>{inline(x)}</li>' for x in items) + '</ul>')
            continue
        m = re.match(r'^(#{1,4})\s+(.*)$', s)
        if m:
            flush()
            lvl = len(m.group(1)) - 1  # # -> h1, ## -> h2, ### -> h3
            lvl = max(1, min(lvl, 4))
            tag = f'h{lvl}'
            cls = ''
            if lvl == 1:
                cls = ' class="doctitle"'
            out.append(f'<{tag}{cls}>{inline(m.group(2))}</{tag}>')
            i += 1
            continue
        if s.startswith('**Keywords:**'):
            flush()
            out.append(f'<p class="kw">{inline(s)}</p>')
            i += 1
            continue
        # figure image before its caption
        fm = re.match(r'^\*\*Fig\. (\d+)\.?\*\*', s)
        if fm:
            flush()
            num = fm.group(1)
            img = os.path.join(FIGS, f'fig{num}.png')
            if os.path.exists(img):
                rel = os.path.relpath(img, os.path.dirname(OUT)).replace('\\', '/')
                out.append(f'<p class="figimg"><img src="{rel}" style="width:16cm"></p>')
            para.append(ln)
            i += 1
            continue
        para.append(ln)
        i += 1
    flush()
    return '\n'.join(out)


def main():
    md = open(MD, encoding='utf-8').read()
    body = convert(md)
    style = """
    body { font-family: 'Times New Roman'; font-size: 11.5pt; color: #000000; }
    h1.doctitle { font-family: 'Times New Roman'; font-size: 17pt; font-weight: bold; text-align: center; margin-bottom: 6pt; }
    h2 { font-family: 'Times New Roman'; font-size: 13.5pt; font-weight: bold; margin-top: 14pt; margin-bottom: 6pt; color: #000000; }
    h3 { font-family: 'Times New Roman'; font-size: 11.5pt; font-weight: bold; margin-top: 10pt; margin-bottom: 4pt; color: #000000; }
    p { font-family: 'Times New Roman'; font-size: 11.5pt; text-align: justify; margin-bottom: 6pt; line-height: 1.4; }
    p.tcap { font-size: 9.5pt; margin-top: 8pt; margin-bottom: 3pt; text-align: left; }
    p.fcap { font-size: 9.5pt; margin-top: 3pt; margin-bottom: 10pt; text-align: left; }
    p.kw { font-size: 10.5pt; margin-bottom: 10pt; }
    p.figimg { text-align: center; margin-top: 8pt; margin-bottom: 2pt; }
    ul { margin-top: 2pt; margin-bottom: 6pt; }
    li { font-family: 'Times New Roman'; font-size: 11.5pt; margin-bottom: 2pt; }
    table { border-collapse: collapse; border-top: 1pt solid #000000; border-bottom: 1pt solid #000000; width: 100%; margin-bottom: 10pt; }
    th { font-family: 'Times New Roman'; font-size: 8.5pt; font-weight: bold; border-bottom: 0.75pt solid #000000; padding: 2pt 3pt; text-align: left; vertical-align: bottom; }
    td { font-family: 'Times New Roman'; font-size: 8.5pt; padding: 2pt 3pt; vertical-align: top; }
    code { font-family: 'Consolas'; font-size: 9.5pt; }
    """
    doc = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Manuscript</title>
<style>{style}</style></head>
<body>
{body}
</body></html>"""
    open(OUT, 'w', encoding='utf-8').write(doc)
    print('html written', OUT, len(doc))


if __name__ == '__main__':
    main()
