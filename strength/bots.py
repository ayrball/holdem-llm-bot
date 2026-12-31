"""The bots under test: the app bot, a changed copy for rehearsals, and locked candidates."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib

import riverlab
from learning import strategy
from strength import core

CANDIDATES = ("price01", "deep01")
BLEND = 0.2  # how much of the rehearsal bot is "call or check"

# The processor functions, as serve.py uses them. Kept before anything is patched.
PROCESSOR = dict(random_hand_equity=riverlab.random_hand_equity, cannot_lose=riverlab.cannot_lose)
_gpu, _users = None, 0


def _take_gpu():
    """Use the GPU for hand comparisons in this process, if there is one. Counted, so
    that closing one bot does not change the bot that is still open."""
    global _gpu, _users
    if not _users:
        try:
            from eval.cuda_equity import CudaEquity
            _gpu = CudaEquity()
        except (ImportError, RuntimeError):
            _gpu = None
        if _gpu:
            riverlab.random_hand_equity, riverlab.cannot_lose = _gpu.equity, _gpu.cannot_lose
    _users += 1


def _drop_gpu():
    global _gpu, _users
    _users -= 1
    if not _users:
        for name, function in PROCESSOR.items():
            setattr(riverlab, name, function)
        _gpu = None


@contextmanager
def processor_equity():
    """Put the processor functions back for a moment. The proof uses this for the app's path."""
    patched = {name: getattr(riverlab, name) for name in PROCESSOR}
    for name, function in PROCESSOR.items():
        setattr(riverlab, name, function)
    try:
        yield
    finally:
        for name, function in patched.items():
            setattr(riverlab, name, function)


def files() -> dict[str, str]:
    """Hashes of the files that make the app bot's moves."""
    paths = [strategy.MODEL.with_name("portable.json.gz")]
    paths += [core.ROOT/p for p in (
        "riverlab.py", "strength/bots.py", "strength/core.py", "engine/deal.py", "learning/strategy.py", "learning/portable.py", "engine/hand.py", "engine/menus.py",
        "engine/actions.py", "engine/cards.py", "oracle/preflop_tree.py", "oracle/preflop/hu200bb_tree.json",
        "oracle/preflop/hu200bb_minraise_tree.json", "eval/cuda_equity.py")]
    return {p.relative_to(core.ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def check_model():
    if strategy.BACKUP_ON_DAMAGE:
        raise RuntimeError("BACKUP_ON_DAMAGE is on. A test must stop on a damaged model.")
    if not strategy.ready():
        raise RuntimeError("The trained model is not ready")


class App(core.Player):
    """riverlab.decide and riverlab.pick, with no other code between them."""
    name = "app"

    def __init__(self):
        check_model()
        _take_gpu()
        self.open, self.gpu = True, _gpu is not None

    def revision(self):
        return dict(gpu_equity=self.gpu)

    def start(self, seed):
        check_model()  # the bot has no memory, so there is nothing else to forget

    def mix(self, s):
        mix, label, _ = riverlab.decide(s)
        return mix, label

    def act(self, s, u):
        mix, label = self.mix(s)
        return riverlab.pick(mix, u), label

    def close(self):
        if self.open:
            self.open = False
            _drop_gpu()


class Rehearsal(App):
    """Deliberately different: every mix is 80% the app bot and 20% "call or check"."""
    name = "rehearsal"

    def mix(self, s):
        mix, label = super().mix(s)
        passive = "check" if s.bounds.can_check else "call"
        out = {token: (1-BLEND)*p for token, p in mix.items()}
        out[passive] = out.get(passive, 0.) + BLEND
        return out, label


def make(name: str) -> core.Player:
    if name in CANDIDATES:
        # Step 4 loads them with eval.price_test.Assessment() for price01, and with
        # learning.large_pot.restore(eval.deep_match.baseline(), 3) for deep01, both
        # with the arm "calibrated" (cfrpair.py in the review evidence).
        raise RuntimeError(f"{name} is locked. A candidate may play only after the step 3 checkpoint.")
    if name in ("app", "app-copy"):
        bot = App()
        bot.name = name
        return bot
    if name == "rehearsal":
        return Rehearsal()
    raise ValueError(f"Unknown bot {name!r}")
