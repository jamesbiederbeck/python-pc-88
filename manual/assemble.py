#!/usr/bin/env python3
"""Assemble the PC88 manual: front matter + table of contents from the skeleton, then parts/*.md.

    python3 assemble.py            # check parts, write pc88-musicians-guide.md
    python3 assemble.py --check    # only report problems

The skeleton is kept as skeleton.md (created on first run from the current main doc).
"""
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).parent
MAIN = HERE / 'pc88-musicians-guide.md'
SKELETON = HERE / 'skeleton.md'
PARTS = ['01-ch01.md', '02-ch02.md', '03-ch03-04.md', '05a-ch05.md', '05b-ch05.md', '06-ch06-07.md',
         '08-ch08-09.md', '10-ch10.md', '11-app-a-d.md', '12-app-e.md', '13-app-f-g.md']
REQUIRED = ['## Chapter 1: Introducing the PC88', '## Chapter 2: Setup, Connections, and Controls',
            '## Chapter 3: Internal Voices', '## Chapter 4: Setups and Zones', '## Chapter 5: Zone Parameters',
            '## Chapter 6: The Arpeggiator', '## Chapter 7: Effects Editing', '## Chapter 8: MIDI Receive',
            '## Chapter 9: Global Parameters', '## Chapter 10: PC88 in the Real World',
            '## Appendix A: Internal Voices', '## Appendix B: VGM Board Voices', '## Appendix C: Drum Sounds',
            '## Appendix D: Effects Algorithms', '## Appendix E: MIDI Setups',
            '## Appendix F: Continuous Controllers in the MIDI Specification',
            '## Appendix G: PC88 Internal Diagnostics']
GLYPHS = 'ÞÒÓÕÑ¥¡Ð'


def main(check_only):
    if not SKELETON.exists():
        shutil.copy(MAIN, SKELETON)
    skel = SKELETON.read_text()
    front = skel[:skel.index('\n## Chapter 1: Introducing the PC88')].rstrip() + '\n\n'
    problems, bodies = [], []
    for name in PARTS:
        p = HERE / 'parts' / name
        if not p.exists() or not p.read_text().strip():
            problems.append(f'missing or empty part: {name}')
            continue
        text = p.read_text().strip()
        bad = sorted({c for c in text if c in GLYPHS})
        if bad:
            problems.append(f'{name}: unfixed PDF glyphs {"".join(bad)}')
        if 'Status: TODO' in text:
            problems.append(f'{name}: still contains a TODO stub')
        bodies.append(text)
    body = '\n\n'.join(bodies)
    for h in REQUIRED:
        if not re.search('^' + re.escape(h) + r'\s*$', body, re.M):
            problems.append(f'heading not found: {h}')
    markers = re.findall(r'<!-- p\. ([0-9A-G]+-\d+) -->', body)
    print(f'{len(bodies)}/{len(PARTS)} parts, {len(body.splitlines())} lines, {len(markers)} page markers')
    for pr in problems:
        print('PROBLEM:', pr)
    if check_only or any(pr.startswith('missing') for pr in problems):
        return 1 if problems else 0
    MAIN.write_text(front + body + '\n')
    print('wrote', MAIN)
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main('--check' in sys.argv))
