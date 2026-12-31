"""The five development opponents, the six exploit players, the two rehearsal scripts and the six exam styles."""
from __future__ import annotations

from functools import lru_cache
import json
import subprocess

from eval import hunl_rivals
from eval.wiz_cycle import LocalWiz
from strength import core

DEVELOPMENT = ("cfr", "wiz", "wiz75", "shove", "pressure")
EXAM = ("rock", "caller", "bluffer", "trapper", "oddsizes", "counter")
REHEARSAL = ("folder", "minbettor")
EXPLOIT = ("flop-half", "flop-pot", "turn-half", "turn-pot", "river-pot", "river-2pot")
STYLES = dict(rock="Rock", caller="Caller", bluffer="Bluffer", trapper="Trapper",
              oddsizes="OddSizes", counter="Counter")
HOSTED = dict(shove=("scripts", "Shove"), pressure=("scripts", "Pressure"),
              folder=("rehearsal", "Folder"), minbettor=("rehearsal", "MinBettor"),
              **{key: ("styles", cls) for key, cls in STYLES.items()})
WIZ75 = (0.75, 0.5)  # bet size in pots, extra bluff rate

_table = None
RIVALS = hunl_rivals.ROOT  # data/validation/hunl01


def _files(folder):
    return [p for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts]


@lru_cache(maxsize=1)
def wiz_sources() -> tuple:
    """Every file that the node process of WizGTO reads. The recorder cannot see them."""
    listing = subprocess.check_output(["node", str(core.ROOT/"strength/wiz.cjs"), "inputs"],
                                      cwd=core.ROOT, text=True)
    sources = [(core.ROOT/name).resolve() for name in json.loads(listing) if name != "<stdin>"]
    missing = [p for p in sources if not p.is_file()]
    if missing or not sources:
        raise RuntimeError(f"Cannot list the WizGTO sources: {missing[:3]}")
    found = set(sources)
    for source in sources:  # esbuild also reads these settings on its way up
        for folder in source.parents:
            if not folder.is_relative_to(RIVALS):
                break
            found.update(p for p in (folder/"package.json", folder/"tsconfig.json") if p.is_file())
    modules = RIVALS/"buildwiz/node_modules"
    found.update([modules/"esbuild/package.json", modules/"esbuild/lib/main.js"])
    found.update(p for p in _files(modules/"@esbuild") if p.suffix != ".md")
    return tuple(str(p) for p in sorted(found))


def cfr_table():
    """One CFR-NLHE table for this process: 27 seconds and 1.4 GB, read only after that."""
    global _table
    if _table is None:
        _table = hunl_rivals.Cfr()
    return _table


class CfrRival(core.Player):
    name = "cfr"

    def __init__(self, table=None):
        self.table = table

    def revision(self):
        return dict(name="CFR-NLHE", release="v0.5.5", commit=hunl_rivals.CFR)

    def files(self):
        """The model, the card tables and the native engine. Native code and memory maps
        read some of these, and the table loads only at the first decision."""
        folders = ("bundle", "bundle-model", "bundle-cache", "runtime/pokers")
        found = [p for name in folders for p in _files(RIVALS/name)]
        if not found:
            raise RuntimeError("The CFR-NLHE model files are missing")
        return [str(p) for p in sorted(found)]

    def rows(self, s):
        """(token, probability) in the menu order of CFR-NLHE, and its lookup mode."""
        if self.table is None:
            self.table = cfr_table()
        menu, p, _, info = self.table.model.distribution_with_telemetry(hunl_rivals.cfr_view(s))
        if abs(sum(p)-1) > 1e-6 or not all(0 <= x <= 1 for x in p):
            raise ValueError("Bad CFR distribution")
        rows = [(hunl_rivals.token(s, item.action.kind.value, item.action.raise_to), prob)
                for item, prob in zip(menu, p, strict=True)]
        if len({t for t, _ in rows}) != len(rows):
            raise ValueError(f"CFR gave one move twice: {rows}")
        self.info = info
        return rows, "cfr-"+info["mode"]

    def mix(self, s):
        rows, label = self.rows(s)
        return dict(rows), label

    def act(self, s, u):
        rows, label = self.rows(s)
        for token, prob in rows:  # the same cumulative rule as hunl_rivals.Cfr.act
            u -= prob
            if u < 0:
                break
        return token, label


class VariantWiz(LocalWiz):
    """WizGTO from strength/wiz.cjs with a changed bet size and extra bluffs."""

    def __init__(self, size, bluff):
        hunl_rivals.check("wiz", hunl_rivals.WIZ)
        self.proc = subprocess.Popen(["node", str(core.ROOT/"strength/wiz.cjs"), str(size), str(bluff)],
                                     text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.reset()


class WizRival(core.Player):
    """WizGTO with a new node process and an empty memory for every history."""

    def __init__(self, name="wiz", change=None):
        self.name, self.change, self.wiz, self.hands = name, change, None, 0

    def revision(self):
        size, bluff = self.change or (0.6, 0.0)
        return dict(name="WizGTO", commit=hunl_rivals.WIZ, bet_size=size, extra_bluffs=bluff)

    def files(self):
        bridge = core.ROOT/("strength/wiz.cjs" if self.change else "eval/wiz_cycle.cjs")
        return sorted({str(bridge), str(core.ROOT/"eval/wiz_cycle.cjs"), *wiz_sources()})

    def start(self, seed):
        # WizGTO takes its own draws from the hand number and its cards, so the seed is not used.
        self.close()
        self.wiz = VariantWiz(*self.change) if self.change else LocalWiz()
        self.hands = 0

    def act(self, s, u):
        token, label = self.wiz.act(s, "h", self.hands+1, u)
        if label.endswith(":short"):
            raise core.Void("WizGTO ran out of time in a decision")
        return token, label

    def finish(self, history, seat, number):
        self.wiz.finish(history, "h", seat, number)  # checks the hand count
        self.hands = number

    def close(self):
        if self.wiz:
            self.wiz.close()
            self.wiz.proc.stdout.close()
            self.wiz = None


def make(name: str) -> core.Player:
    if name == "cfr":
        return CfrRival()
    if name == "wiz":
        return WizRival()
    if name == "wiz75":
        return WizRival("wiz75", WIZ75)
    if name in EXPLOIT:
        from strength.exploit import Exploit
        return Exploit(name)
    if name not in HOSTED:
        raise ValueError(f"Unknown opponent {name!r}")
    player = core.Hosted(*HOSTED[name])
    player.name = name
    return player
