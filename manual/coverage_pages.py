#!/usr/bin/env python3
"""Stricter check: PDF page N vs the Markdown between its page markers (multiset word recall)."""
import os, re, subprocess
from collections import Counter
PDF = os.environ.get('PC88_MANUAL_PDF', 'pc88-musicians-guide.pdf')  # path to the scanned manual
FIX = str.maketrans({'Þ': 'fi', 'Ò': '"', 'Ó': '"', 'Õ': "'", 'Ñ': '—', '¥': '•', '¡': '°', 'Ð': '-'})
HEADERS = {'musician', 's', 'guide', 'pc88'}  # running headers/footers the transcription skips
def words(t):
    return re.findall(r"[a-z0-9]+", t.translate(FIX).lower())
md = open('pc88-musicians-guide.md').read()
body = md[md.index('\n## Chapter 1:'):]
segs = re.split(r'<!-- p\. [^>]*-->', body)[:-1]   # text before each marker = that printed page
print('segments', len(segs))
for i, seg in enumerate(segs):
    pdfp = 9 + i
    t = subprocess.run(['pdftotext', '-layout', '-f', str(pdfp), '-l', str(pdfp), PDF, '-'],
                       capture_output=True, text=True).stdout
    pw = Counter(w for w in words(t) if w not in HEADERS)
    sw = Counter(words(seg))
    tot = sum(pw.values())
    if tot < 15: continue
    miss = pw - sw
    nm = sum(miss.values())
    if nm / tot > 0.03:
        print(f'pdf {pdfp:3d}: {nm}/{tot} words not in its section ->', ' '.join(sorted(miss.elements()))[:300])
