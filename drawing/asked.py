"""What goes on a drawing only when a person asked for it (DRAWING-RULES 40b; the owner, 2027-01-01: "You don't do this kind of thing unless
asked. You show the models. You show exploded views").

Spec `asked_for`: {'build_steps': 'AB'}: what was asked for, and the initials of the person who asked, never an agent's.
"""
import settings

WHAT = {
    'build_steps': ('build step sheets (stage_sheets)', 'take stage_sheets out: an assembly drawing shows the model and its exploded views', '40b'),
    'bought_part': ('a drawing of a bought part', 'no drawing is needed: a bought part is a row of the parts list', '40c'),
    'finish': ('a finish note picked from the finish list', 'take the finish out: none prints unless the engineer wants one', '43a'),
    'assembly_notes': ('a note on how the parts go together (head first, install before)', 'leave it out: the views show it', '40d'),
}


class NotAskedFor(ValueError):
    """something is on the spec that nobody asked for."""


def wants(spec, key):
    """does the spec say that somebody asked for `key`? need() then checks who."""
    return bool((spec.get('asked_for') or {}).get(key))


def need(spec, key):
    """the initials of the person who asked for `key`; raises NotAskedFor when nobody did."""
    what, else_, rule = WHAT[key]
    who = (spec.get('asked_for') or {}).get(key)
    why = settings.bad_initials(who)
    if why:
        said = 'nobody is named as asking for it' if why == 'blank' else f'who asked: {why}'
        raise NotAskedFor(f"{spec.get('pn')}: {what}: {said}. Only when a person asks: then set spec 'asked_for': {{'{key}': '<their initials>'}}. Else {else_} (DRAWING-RULES {rule})")
    return str(who).strip().upper()


def report(spec, **used):
    """the check report's `asked_for`: {what: initials} for what is on this drawing."""
    return dict(asked_for={k: need(spec, k) for k, on in used.items() if on})
