"""The what's-left checklist: `checklist(imp, src, result, guessed=(), volumes=None, notes=())` lists what the student
still has to settle.

Each `Item` has a `level` ("todo" is work left, "check" is worth a look, "error" is a problem that makes the part
wrong), a plain-words `text`, and a `target` the GUI selects when the item is clicked: `{"kind": "piece" | "body" |
"frame", "keys": [...]}` where keys are piece keys or body names (none for the frame). Order: pieces still guessed as
aluminum (one item per body, or one for them all from GUESSED_TOGETHER bodies up), pieces with no volume, guessed re-import matches, the joints, couplings and loops
suggested from an Inventor export and not confirmed yet (one each), the suggestion engine's notes (`notes`:
inventor_suggest.Note, kept by the session; one each, on their pieces), welded bodies (one item), jointed bodies with
no motor, an unconfirmed robot frame, then the build's own messages. Unconfirmed suggestions build as they are.

Left-out pieces are never listed. "Guessed as aluminum" means no material chosen yet (`material` is None; picking aluminum explicitly settles it), with no typed weight on the piece or
its body. `guessed` is the piece keys `reimport` matched by shape (its messages say "matched by shape; check it"); the
checklist can't see those messages, so the caller passes the keys. `volumes` (piece key -> volume in cubic meters)
is what the caller already worked out for each piece; without it the checklist works out each piece's volume itself,
which is slow on a big assembly.
"""

from dataclasses import dataclass
from typing import Iterable, Mapping

import numpy as np

from .. import i18n
from .build import BuildResult
from .frame import to_robot
from .mass import mesh_inertial
from .settings import ImportFile
from .source import Source

GUESSED_TOGETHER = 3   # this many bodies with pieces still guessed as aluminum make one checklist item


@dataclass
class Item:
    level: str          # "todo" | "check" | "error"
    text: str
    target: dict        # {"kind": "piece" | "body" | "frame", "keys": [...]}


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else i18n.t("{names} and {last}", names=", ".join(names[:-1]), last=names[-1])


def _axis_words(imp: ImportFile, axis) -> str:
    """A CAD axis in the robot frame: "z (up)" (with a minus sign when it points the other way) along a robot axis,
    else its three numbers."""
    d = to_robot(imp.frame)[0] @ np.asarray(axis, float)
    d = d / np.linalg.norm(d)
    i = int(np.argmax(np.abs(d)))
    if abs(d[i]) > 0.999:
        words = (i18n.t("x (forward)"), i18n.t("y (left)"), i18n.t("z (up)"))[i]
        return ("−" if d[i] < 0 else "") + words
    return "({:.2f}, {:.2f}, {:.2f})".format(*d)


def _target(imp: ImportFile, note) -> dict:
    """What a build message is about (build.Note.about, not its words: spec L3): its body or piece, a part's root
    bodies, else the robot frame."""
    kind, name = getattr(note, "about", None) or (None, None)
    if kind == "part":
        if name in imp.bodies:       # a part is named by its root body unless it was given a name
            return {"kind": "body", "keys": [name]}
        roots = [n for n, b in imp.bodies.items() if b.part == name]
        if roots:
            return {"kind": "body", "keys": roots}
    if kind == "body" and name in imp.bodies or kind == "piece" and name in imp.pieces:
        return {"kind": kind, "keys": [name]}
    return {"kind": "frame", "keys": []}


def checklist(imp: ImportFile, src: Source, result: BuildResult, guessed: Iterable[str] = (),
              volumes: Mapping[str, float] | None = None, notes: Iterable = ()) -> list[Item]:
    items: list[Item] = []
    by_key = {p.key: p for p in src.pieces}

    def volume(k: str) -> float:
        if volumes is not None and k in volumes:
            return volumes[k]
        return mesh_inertial(by_key[k].v, by_key[k].f, 1.0).mass
    live = [(k, ps) for k, ps in imp.pieces.items() if not ps.left_out and ps.body in imp.bodies]

    # still guessed as aluminum, per body (a typed weight on the piece or its body settles it); GUESSED_TOGETHER or more
    # bodies make one item naming them, so a fresh import's list isn't all this one line
    guesses = []
    for name, bs in imp.bodies.items():
        if bs.mass:
            continue
        keys = [k for k, ps in live if ps.body == name and ps.material is None and not ps.mass]
        if keys:
            guesses.append((name, keys))
    if len(guesses) >= GUESSED_TOGETHER:
        keys = [k for _, ks in guesses for k in ks]
        items.append(Item("todo", i18n.t("{count} pieces in {bodies} bodies are still guessed as aluminum: {names}",
                                         count=len(keys), bodies=len(guesses), names=_and([n for n, _ in guesses])),
                          {"kind": "piece", "keys": keys}))
    else:
        for name, keys in guesses:
            items.append(Item("todo", i18n.tn("{count} piece in {body} is still guessed as aluminum",
                                              "{count} pieces in {body} are still guessed as aluminum", len(keys), body=name),
                              {"kind": "piece", "keys": keys}))

    # no volume (open surfaces) and no typed weight to stand in for it
    for name, bs in imp.bodies.items():
        if bs.mass:
            continue
        keys = [k for k, ps in live if ps.body == name and not ps.mass and k in by_key
                and volume(k) <= 0]
        if keys:
            items.append(Item("error", i18n.tn("{count} piece in {body} has no volume: type a weight or leave it out",
                                               "{count} pieces in {body} have no volume: type a weight or leave them out",
                                               len(keys), body=name), {"kind": "piece", "keys": keys}))

    for k in guessed:
        items.append(Item("check", i18n.t("{piece} was matched by shape after re-importing: check it", piece=k),
                          {"kind": "piece", "keys": [k]}))

    # guessed from Inventor, not confirmed yet ("Looks right", or any change to it, confirms it)
    for n, b in imp.bodies.items():
        if b.joint is not None and b.joint.suggested:
            words = _axis_words(imp, b.joint.axis)
            text = (i18n.t("Check the hinge Scrimmage guessed from Inventor: {body} turns about {axis}", body=n,
                           axis=words) if b.joint.kind == "hinge" else
                    i18n.t("Check the slide Scrimmage guessed from Inventor: {body} slides along {axis}", body=n,
                           axis=words))
            items.append(Item("check", text, {"kind": "body", "keys": [n]}))
    for c in imp.couplings:
        if c.get("suggested"):
            items.append(Item("check", i18n.t("Check the coupling Scrimmage guessed from Inventor between {a} and {b}",
                                              a=c.get("a"), b=c.get("b")),
                              {"kind": "body", "keys": [c.get("a"), c.get("b")]}))
    for c in imp.loops:
        if c.get("suggested"):
            items.append(Item("check", i18n.t("Check the loop Scrimmage guessed from Inventor between {a} and {b}",
                                              a=c.get("body1"), b=c.get("body2")),
                              {"kind": "body", "keys": [c.get("body1"), c.get("body2")]}))
    for note in notes:
        keys = [k for k in note.keys if k in imp.pieces]
        items.append(Item("check", note.text, {"kind": "piece", "keys": keys} if keys else {"kind": "frame", "keys": []}))

    welded = [n for n, b in imp.bodies.items() if b.parent is not None and b.joint is None]
    if welded:
        parents = {imp.bodies[n].parent for n in welded}
        if len(welded) == 1:
            text = i18n.t("{body} is welded to {parent}: give it a joint if it moves", body=welded[0], parent=parents.pop())
        elif len(parents) == 1:
            text = i18n.t("{bodies} are welded to {parent}: give them a joint if they move", bodies=_and(welded),
                          parent=parents.pop())
        else:
            text = i18n.t("{bodies} are welded to the body they hang on: give them a joint if they move", bodies=_and(welded))
        items.append(Item("check", text, {"kind": "body", "keys": welded}))

    for n, b in imp.bodies.items():
        if b.joint is not None and b.motor is None:
            items.append(Item("todo", i18n.t("{body} has a joint but no motor: add one, or leave it to move freely", body=n),
                              {"kind": "body", "keys": [n]}))

    if not imp.frame.confirmed:
        items.append(Item("todo", i18n.t("Check which way is up and forward for the robot"), {"kind": "frame", "keys": []}))

    for m in result.messages:
        items.append(Item("error" if getattr(m, "error", False) else "check", str(m), _target(imp, m)))
    return items
