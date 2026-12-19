import re, os
HERE = os.path.dirname(os.path.abspath(__file__))
MD = os.path.abspath(os.path.join(HERE, '..'))
secs = [f'sec0{i}_{n}.md' for i, n in [(1,'introduction'),(2,'related_work'),(3,'setting_protocol'),(4,'setup'),(5,'results1'),(6,'results2'),(7,'exploratory'),(8,'threats'),(9,'conclusion')]]
title = open(os.path.join(MD, secs[0]), encoding='utf-8').read().splitlines()[0].lstrip('# ').strip()
bodies = []
for i, f in enumerate(secs, 1):
    lines = open(os.path.join(MD, f), encoding='utf-8').read().splitlines()
    j = 0
    while j < len(lines) and not re.match(r'^## \d+ ', lines[j]):
        j += 1
    bodies.append('\n'.join(lines[j:]).strip())
atxt = open(os.path.join(MD, 'abstract.md'), encoding='utf-8').read()
m = re.search(r'^#+\s*Abstract[^\n]*\n+(.*?)\n\n\*\*Keywords', atxt, re.S | re.M)
abstract = m.group(1).strip()
kw_line = [l for l in atxt.splitlines() if l.startswith('**Keywords:**')][0]
kw = kw_line.replace('**Keywords:**', '').strip()
# lines below
rtxt = open(os.path.join(MD, 'references_numbered.md'), encoding='utf-8').read()
refs = [(int(m.group(1)), m.group(2)) for line in rtxt.splitlines() if (m := re.match(r'^(\d+)\.\s+(.*)$', line))]
out = [f'# {title}\n', '## Abstract\n\n' + abstract + '\n', '**Keywords:** ' + kw + '\n', '---\n',
       '\n\n---\n\n'.join(bodies), '\n---\n\n## References\n\n' + '\n\n'.join(f'{n}. {t}' for n, t in refs) + '\n']
open(os.path.join(MD, 'manuscript_v1.md'), 'w', encoding='utf-8', newline='\n').write('\n'.join(out))
print('assembled', len('\n'.join(out).split()), 'words;', len(refs), 'refs')
