"""The finish list (DRAWING-RULES 43a). The owner, 2027-01-01: the finish note is "optional, chosen from the finish list, requested by the
engineer, never auto applied". The wordings are SR Drawing's, as that project sent them 2026-12-30.

Spec `finish`: {'pick': '<a name below>', '<detail>': '<value>', ...} prints one numbered note, `FINISH: ...`, and needs
`asked_for: {'finish': '<the engineer's initials>'}` (asked.py). A detail in {curly} brackets must be given; one in <...> prints only when it
is given. The choices are what the list offers; any other value the engineer types prints as typed. On every finish: `keep_free` (an area:
KEEP ... FREE OF FINISH) and `extra` (words of their own). `python drawing/finishes.py` prints the list.
"""
import re

COLORS = ('BLACK', 'WHITE', 'GRAY') + tuple(f'{n} NO. {k} PER AMS-STD-595' for n, ks in (
    ('BLACK', (17038, 27038, 37038)), ('WHITE', (17875, 27875, 37875)), ('GRAY', (16187, 26231, 36231)), ('RED', (11120,)), ('ORANGE', (12300,)),
    ('YELLOW', (13591,)), ('GREEN', (14120,)), ('BLUE', (15092,)), ('OLIVE DRAB', (34088,))) for k in ks)
LISTS = {
    'color': COLORS,
    'gloss': ('GLOSS', 'SEMIGLOSS', 'LUSTERLESS'),
    'first': ('CHEMICAL CONVERSION COAT PER MIL-DTL-5541, TYPE II, CLASS 1A', 'ZINC PHOSPHATE PER TT-C-490, TYPE I', 'ABRASIVE BLAST'),
    'dye': ('BLACK', 'BLUE', 'RED', 'GOLD', 'GREEN'),
}
KEEP_FREE = ('THREADED HOLES', 'ALL THREADS', 'GROUND CONTACT AREAS')
# {name:a|b} a detail that must be given, with what the list offers ({name:~x}: typed, x is an example); <...> is left out when its detail is
WORDINGS = {
    'powder coat': '<{first}, THEN >POWDER COAT, COLOR {color}<, {gloss}><, {thick:~.004 TO .010 IN} THICK>',
    'powder coat mil-prf-24712': '<{first}, THEN >POWDER COAT PER MIL-PRF-24712, {type:TYPE III|TYPE I|TYPE II|TYPE IV}, {class:CLASS 3|CLASS 4|CLASS 1|CLASS 2}, COLOR {color}<, {gloss}><, {thick:~.004 TO .010 IN} THICK>',
    'paint': '<{first}, THEN ><PRIME WITH {primer:EPOXY PRIMER|ZINC-RICH PRIMER}, >{paint:PAINT|EPOXY PAINT|POLYURETHANE PAINT|ENAMEL PAINT}, COLOR {color}<, {gloss}><, {thick:~} THICK>',
    'epoxy primer and polyurethane topcoat': '<{first}, THEN >EPOXY PRIMER PER MIL-PRF-23377, {primer_type:TYPE I|TYPE II}, {primer_class:CLASS N|CLASS C1|CLASS C2}, THEN POLYURETHANE TOPCOAT PER MIL-PRF-85285, {type:TYPE I|TYPE II|TYPE III|TYPE IV}, {class:CLASS H|CLASS W}, COLOR {color}<, {gloss}>',
    'chemical agent resistant coating': '<{first}, THEN >CHEMICAL AGENT RESISTANT COATING SYSTEM PER MIL-DTL-53072, COLOR {color}',
    'anodize type ii class 1': 'ANODIZE PER MIL-PRF-8625, TYPE II, CLASS 1<, {thick:~} THICK>',
    'anodize type ii class 2': 'ANODIZE PER MIL-PRF-8625, TYPE II, CLASS 2, COLOR {dye}<, {thick:~} THICK>',
    'hard anodize class 1': 'HARD ANODIZE PER MIL-PRF-8625, TYPE III, CLASS 1<, {thick:~.002 ±.0004 IN} THICK>',
    'hard anodize class 2': 'HARD ANODIZE PER MIL-PRF-8625, TYPE III, CLASS 2, COLOR {dye}<, {thick:~.002 ±.0004 IN} THICK>',
    'anodize other types': 'ANODIZE PER MIL-PRF-8625, {type:TYPE IIB|TYPE IC|TYPE I|TYPE IB}, CLASS 1',
    'chemical conversion coat colorless': 'CHEMICAL CONVERSION COAT PER MIL-DTL-5541, {type:TYPE II|TYPE I}, {class:CLASS 1A|CLASS 3}, COLORLESS',
    'chemical conversion coat': 'CHEMICAL CONVERSION COAT PER MIL-DTL-5541, {type:TYPE II|TYPE I}, {class:CLASS 1A|CLASS 3}',
    'black oxide': 'BLACK OXIDE PER MIL-DTL-13924, {class:CLASS 1|CLASS 4|CLASS 2|CLASS 3}<, WITH {with:SUPPLEMENTARY PRESERVATIVE PER MIL-PRF-16173, GRADE 3|OIL}>',
    'phosphate coat': 'PHOSPHATE COAT PER MIL-DTL-16232, {type:TYPE Z|TYPE M}, {class:CLASS 2|CLASS 3|CLASS 1|CLASS 4}',
    'zinc electroplate': 'ZINC ELECTROPLATE PER ASTM B633, {type:TYPE III|TYPE II|TYPE V|TYPE VI|TYPE I|TYPE IV}, {grade:FE/ZN 5 (SC 1)|FE/ZN 8 (SC 2)|FE/ZN 12 (SC 3)|FE/ZN 25 (SC 4)}',
    'zinc-nickel plate': 'ZINC-NICKEL PLATE PER AMS 2417, {thick:~.0004 TO .0007 IN} THICK<, WITH {with:CHROMATE TREATMENT|PHOSPHATE TREATMENT}>',
    'cadmium plate': 'CADMIUM PLATE PER AMS-QQ-P-416, {type:TYPE II|TYPE I|TYPE III}, {class:CLASS 1|CLASS 2|CLASS 3}',
    'hot-dip galvanize': 'HOT-DIP GALVANIZE PER {standard:ASTM A123|ASTM A153}',
    'passivate astm a967': 'PASSIVATE PER ASTM A967<, {method:~NITRIC 1-5, CITRIC 1-5}>',
    'passivate ams 2700': 'PASSIVATE PER AMS 2700, {method:~METHOD 1}<, {class:~CLASS 4}>',
    'electropolish': 'ELECTROPOLISH PER ASTM B912',
    'electroless nickel plate': 'ELECTROLESS NICKEL PLATE PER ASTM B733, {service:SC 1|SC 2|SC 3|SC 4|SC 0}, {class:CLASS 1|CLASS 2|CLASS 3|CLASS 4|CLASS 5|CLASS 6}',
    'nickel plate class 1': 'NICKEL PLATE PER AMS-QQ-N-290, CLASS 1, {grade:GRADE C|GRADE A|GRADE B|GRADE D|GRADE E|GRADE F|GRADE G}',
    'nickel plate class 2': 'NICKEL PLATE PER AMS-QQ-N-290, CLASS 2, {thick:~} THICK',
    'chrome plate': 'CHROME PLATE PER AMS 2460, CLASS 1, {type:TYPE I|TYPE II}',
    'hard chrome plate': 'HARD CHROME PLATE PER AMS 2460, CLASS 2, {thick:~} THICK',
    'copper plate': 'COPPER PLATE PER AMS 2418, {class:CLASS 1|CLASS 2|CLASS 3|CLASS 4}',
    'tin plate': 'TIN PLATE PER ASTM B545, {thick:~} THICK',
    'silver plate': 'SILVER PLATE PER ASTM B700, {type:TYPE 1|TYPE 2|TYPE 3}, {grade:GRADE A|GRADE B|GRADE C|GRADE D}, {class:CLASS S|CLASS N}, {thick:~} THICK',
    'gold plate': 'GOLD PLATE PER MIL-DTL-45204, {type:TYPE II|TYPE I|TYPE III}, {grade:GRADE C|GRADE A|GRADE B|GRADE D}, {class:CLASS 1|CLASS 00|CLASS 0|CLASS 2|CLASS 3|CLASS 4|CLASS 5|CLASS 6}',
    'bead blast': 'BEAD BLAST TO A UNIFORM NON-DIRECTIONAL FINISH<, {with:~beads or roughness}>',
    'no. 4': 'NO. 4 FINISH PER ASTM A480<, GRAIN {grain:PARALLEL TO THE LONG EDGE|PARALLEL TO THE SHORT EDGE}>',
    'solid film lubricant': 'HEAT-CURED SOLID FILM LUBRICANT PER MIL-PRF-46010<, COLOR {color_typed:~}>',
    'typed': '{text:~}',
}
SLOT = re.compile(r'\{(\w+)(?::([^}]*))?\}')


class FinishError(ValueError):
    """a picked finish that is not on the list, or lacks a detail only the engineer can give."""


def details(pick):
    """[(name, needed, what the list offers, an example)] of one wording."""
    out = []
    t = WORDINGS[pick]
    for m in SLOT.finditer(t):
        n, v = m[1], m[2]; opts = LISTS.get(n, ()) if v is None else () if v.startswith('~') else tuple(v.split('|'))
        out.append((n, t[:m.start()].count('<') == t[:m.start()].count('>'), opts, v[1:] if v and v.startswith('~') else ''))
    return out


def text(finish):
    """the finish in words: a picked one built from the list, a typed one as typed, '' for none."""
    if not isinstance(finish, dict):
        return ' '.join(str(finish or '').split())
    pick = ' '.join(str(finish.get('pick') or '').lower().split())
    if pick not in WORDINGS:
        raise FinishError(f"finish {finish.get('pick')!r} is not on the finish list. Pick one of: {'; '.join(WORDINGS)} (DRAWING-RULES 43a)")
    got = {k: ' '.join(str(v).split()).strip() for k, v in finish.items() if k not in ('pick', 'keep_free', 'extra') and v not in (None, '')}
    slots = details(pick)
    if odd := [k for k in got if k not in {s[0] for s in slots}]:
        raise FinishError(f"finish {pick!r} has no detail {', '.join(odd)}: it takes {', '.join(s[0] for s in slots) or 'none'}, keep_free and extra (DRAWING-RULES 43a)")
    if miss := [s for s in slots if s[1] and s[0] not in got]:
        say = lambda s: s[0] + (f" ({' | '.join(s[2])})" if s[2] else f" (typed{', such as ' + s[3] if s[3] else ''})")
        raise FinishError(f"finish {pick!r} needs, from the engineer: {'; '.join(say(s) for s in miss)}. Nothing is filled in for them (DRAWING-RULES 43a)")
    fill = lambda t: SLOT.sub(lambda m: got[m[1]], t)
    t = re.sub(r'<([^>]*)>', lambda m: fill(m[1]) if all(s[1] in got for s in SLOT.finditer(m[1])) else '', WORDINGS[pick]); t = fill(t)
    if finish.get('keep_free'):
        t += f", KEEP {' '.join(str(finish['keep_free']).upper().split())} FREE OF FINISH"
    if finish.get('extra'):
        t += f", {' '.join(str(finish['extra']).split())}"
    return t


def main():
    print('The finish list (DRAWING-RULES 43a). <...>: only when that detail is given. On every finish: keep_free (' + ', '.join(KEEP_FREE).lower() + ') and extra.')
    for k, t in WORDINGS.items():
        print(f'\n{k}\n    FINISH: ' + re.sub(r'\{(\w+)[^}]*\}', r'{\1}', t))
        for n, need, opts, eg in details(k):
            print(f"    {n}{'' if need else ' (optional)'}: {' | '.join(opts) or 'typed' + (', such as ' + eg if eg else '')}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
