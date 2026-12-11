#!/usr/bin/env python3
"""For each PDF page, how much of its extracted text appears in the Markdown transcription.
Measures recall of word 3-grams (shingles) from `pdftotext -layout` per page."""
import os, re, subprocess, sys
from collections import Counter
PDF = os.environ.get('PC88_MANUAL_PDF', 'pc88-musicians-guide.pdf')  # path to the scanned manual
FIX = str.maketrans({'Þ': 'fi', 'Ò': '"', 'Ó': '"', 'Õ': "'", 'Ñ': '—', '¥': '•', '¡': '°', 'Ð': '-'})

def words(t):
    t = t.translate(FIX).lower()
    t = re.sub(r'<!--.*?-->', ' ', t, flags=re.S)
    t = t.replace('fi', 'fi')
    return re.findall(r"[a-z0-9]+", t)

md = open('pc88-musicians-guide.md').read()
mdw = words(md)
grams = set(zip(mdw, mdw[1:], mdw[2:]))
mdset = Counter(mdw)
rows = []
for page in range(1, 111):
    t = subprocess.run(['pdftotext', '-layout', '-f', str(page), '-l', str(page), PDF, '-'],
                       capture_output=True, text=True).stdout
    w = words(t)
    g = list(zip(w, w[1:], w[2:]))
    if len(w) < 15:
        rows.append((page, len(w), None, None)); continue
    rec3 = sum(x in grams for x in g) / len(g)
    rec1 = sum(x in mdset for x in w) / len(w)
    rows.append((page, len(w), rec1, rec3))
for p, n, r1, r3 in rows:
    flag = '' if r1 is None or (r1 > 0.97 and r3 > 0.85) else '  <-- check'
    print(f'pdf {p:3d} words {n:4d} ' + ('(near empty)' if r1 is None else f'word {r1:.2f} 3gram {r3:.2f}') + flag)
