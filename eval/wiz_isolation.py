"""Check WizGTO decisions against identical prefixes. Leave the historical adapters intact."""
from contextlib import ExitStack, closing

from engine.deal import make_deal
from engine.hand import Hand, V1G
from eval.wiz_cycle import LocalWiz
from eval import flop_pair as pilot


class IsolatedWiz:
    """One Node process per independent sequence, including across resets."""

    def __init__(self, factory=LocalWiz):
        self.factory = factory
        self.workers = {}
        self.stack = ExitStack()

    def reset(self):
        self.workers.clear()
        self.stack.close()

    close = reset

    def worker(self, key):
        if key not in self.workers:
            self.workers[key] = self.stack.enter_context(closing(self.factory()))
        return self.workers[key]

    def act(self, state, key, number, u):
        return self.worker(key).act(state, key, number, u)

    def finish(self, history, key, seat, number):
        self.worker(key).finish(history, key, seat, number)


def replay(rows, rival):
    """Log decisions but continue with the recorded actions to hold later inputs fixed."""
    rival.reset()
    trace = [[], []]
    for i, row in enumerate(rows):
        if i % 20 == 0:
            pilot.check_pause()
        leg = i % 2
        number = i//2 + 1
        key = f"leg{leg}"
        seat = 1-row["seat"]
        deal = make_deal(*map(int, row["deal"].split(":")))
        g = Hand(deal, 20000, V1G, action_key=f"hunl01/{deal.deal_key}/{row['seat']}")
        for token in row["actions"].split("/"):
            actor = g.actor
            choice, mode = None, None
            if actor == seat:
                choice, mode = rival.act(g.snapshot(actor), key, number, g.rng_u())
                if mode.endswith(":short"):
                    raise ValueError("Incomplete sampling during replay")
            # Compare answers before considering the recorded action at this node.
            trace[leg].append((row["deal"], actor, seat, token, choice, mode))
            g.apply(token)
        if not g.over or g.payoffs()[row["seat"]] != row["chips"]:
            raise ValueError("Replayed hand did not settle identically")
        rival.finish(g.history, key, seat, number)
    return trace


def compare(left, right):
    """Count matched-input decisions only until the first recorded change per leg."""
    shared = differences = 0
    first = []
    for a, b in zip(left, right, strict=True):
        changed = False
        for x, y in zip(a, b):
            if x[:3] != y[:3]:
                raise ValueError("Different input histories")
            if x[1] == x[2]:
                shared += 1
                if x[4:] != y[4:]:
                    differences += 1
                    if not changed:
                        first.append(dict(deal=x[0], left=x[4], right=y[4]))
                        changed = True
            if x[3] != y[3]:
                break
        else:
            if len(a) != len(b):
                raise ValueError("Truncated stream")
    return dict(shared=shared, differences=differences, first=first)


def run():
    pilot.check_pause()
    result = {}
    sig = pilot.signature("wiz")
    for i in (7, 11):
        doc = pilot.deep.read(pilot.ROOT / "wiz" / f"pair{i:02d}.json")
        if (doc["signature"], doc["opponent"], doc["seed"]) != (sig, "wiz", pilot.SEED+i):
            raise ValueError("Pilot identity changed")
        rows = doc["rows"]
        pilot.audit(rows, pilot.SEED+i)
        result[i] = {}
        for name, factory in (("shared", LocalWiz), ("isolated", IsolatedWiz)):
            with closing(factory()) as rival:
                a = replay(rows["skip"], rival)
                b = replay(rows["control"], rival)
                repeated = replay(rows["skip"], rival)
                comparison = dict(paired=compare(a,b), identical=compare(a,repeated))
                print(i, name, comparison, flush=True)
                if name == "isolated" and any(v["differences"] for v in comparison.values()):
                    raise ValueError("Unexpected independent replay difference")
                result[i][name] = comparison
    dest = pilot.ROOT.parent / "wiz_replay01"
    dest.mkdir(exist_ok=True)
    pilot.cm.publish(dest / "report.json", result)


if __name__ == "__main__":
    run()

