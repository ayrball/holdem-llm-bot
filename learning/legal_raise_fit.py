"""Compare two six-parameter corrections to frozen deep01 on fresh public histories."""
from collections import Counter
from hashlib import sha256
import math
from pathlib import Path

import torch
from eval.loss_audit import decisions
from learning import legal_raise_deals as deals
from learning.large_refresh import cm, deep, lp, pt, NAMES

ROOT = deals.ROOT
KEYS = ("raise_bet", "check_raise")
INDEX = [list(pt.pat.PRIORS).index(key) for key in KEYS]


class Legal(pt.pat.Profile):
    """Count opportunities in this equal-stack, 20,000-chip experiment only."""
    def update(self, line, villain):
        checked = None
        for d in decisions(line):
            if d["actor"] != villain or not d["street"]:
                continue
            if d["call"] and d["prior"] + d["call"] < 20000:
                raised = d["kind"] in ("raise", "allin")
                self.add("raise_bet", raised)
                if checked == d["street"]:
                    self.add("check_raise", raised)
            checked = d["street"] if d["kind"] == "check" else None
        self.n += 1


def inputs(profile):
    values = profile.vector()
    return [values[i] for i in INDEX]


def extract():
    parts, opportunities, seen = {}, {}, set()
    comparisons = 0
    digest = sha256()
    for k, (split, count) in enumerate(deals.BLOCKS.items()):
        for idx, name in enumerate(NAMES):
            totals, rows = Counter(), []
            for i in range(count):
                deals.pause()
                path = ROOT / f"{split}-{name}-{i:02d}.json"
                digest.update(sha256(path.read_bytes()).digest())
                batch = deep.read(path)
                seed = deals.SEED + k*1000 + idx*100 + i
                if seed != batch["seed"] or len(batch["rows"]) != 100 or not batch["samples"]:
                    raise ValueError(path)
                comparisons += batch["samples"]
                old, legal = pt.pat.Profile(), Legal()
                for j, h in enumerate(batch["rows"]):
                    key, seat = h["deal"], h["seat"]
                    actual, index = map(int, key.split(":"))
                    d = pt.make_deal(actual, index)
                    if (actual != seed or key in seen or seat != j % 2 or h["split"] != split
                            or pt.cp.bucket(cm.flop_class("".join(d.flop))) != split
                            or h["profile"] != old.vector() or legal.n != old.n
                            or pt.settle(key, seat, h["actions"]) != h["chips"]):
                        raise ValueError(key)
                    seen.add(key)
                    for s in h["samples"]:
                        pot = s["scale"]
                        if j < 4 or pot < lp.MIN_POT:
                            continue
                        x = lp.encode(s["features"], h["profile"], s["prefix"], seat, pot)
                        base, call, raise_value = s["returns"]
                        y = [max(-2., min(2., (v-base)/pot)) if v is not None else 0.
                             for v in (call, raise_value)]
                        mask = [call is not None, raise_value is not None]
                        weight = min(3., math.sqrt(pot / lp.MIN_POT))
                        rows.append((x, inputs(old), inputs(legal), y + [h["win"]], mask, weight))
                    old.update(h["actions"], 1-seat)
                    legal.update(h["actions"], 1-seat)
                for key in KEYS:
                    if not (0 <= legal.hits[key] <= legal.ops[key] <= old.ops[key]
                            and legal.hits[key] <= old.hits[key]):
                        raise ValueError("Inconsistent counts")
                    totals["old_"+key] += old.ops[key]
                    totals["legal_"+key] += legal.ops[key]
            if not rows:
                raise ValueError("Empty split")
            opportunities[f"{split}_{name}"] = dict(totals)
            parts[split, name] = [torch.tensor(t, device="cuda", dtype=torch.float32)
                                  for t in zip(*rows)]
    if comparisons != deep.read(ROOT / "collected.json")["comparisons"]:
        raise ValueError("Collection changed")
    return parts, opportunities, digest.hexdigest()


def corrected(pred, head, z):
    return pred + 0.10 * torch.tanh(head(z))


def run():
    deals.pause()
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required")
    torch.set_num_threads(1)
    result = ROOT / "result.json"
    if result.exists():
        print(deep.read(result))
        return
    plan = deals.config()
    if not (ROOT / "collected.json").exists() or deep.read(ROOT / "inputs.json") != plan:
        raise RuntimeError("Missing collection or changed sources")
    parent = lp.restore(deep.baseline(), 3).net.cuda().eval().requires_grad_(False)
    parts, counts, digest = extract()
    for t in parts.values():
        t[0] = parent(t[0])
    train = [torch.cat(group) for group in zip(*(parts["train", n] for n in NAMES))]
    heads = {}
    for col, tag in enumerate(["control", "candidate"], 1):
        head = torch.nn.Linear(2, 3, bias=False, device="cuda")
        torch.nn.init.zeros_(head.weight)
        opt = torch.optim.AdamW(head.parameters(), lr=0.02)
        for step in range(50):
            if step % 10 == 0:
                deals.pause()
            opt.zero_grad(set_to_none=True)
            loss = pt.objectives(corrected(train[0], head, train[col]), *train[3:])
            loss.backward()
            torch.nn.utils.clip_grad_norm_(head.parameters(), 1., error_if_nonfinite=True)
            opt.step()
        heads[tag] = head.eval().requires_grad_(False)
    scores = {}
    for name in NAMES:
        t = parts["dev", name]
        scores[name] = {"parent": float(pt.objectives(t[0], *t[3:]))}
        for col, (tag, head) in enumerate(heads.items(), 1):
            scores[name][tag] = float(pt.objectives(corrected(t[0], head, t[col]), *t[3:]))
    if not all(math.isfinite(v) for s in scores.values() for v in s.values()) or deals.config() != plan:
        raise RuntimeError("Nonfinite loss or changed sources")
    deals.pause()
    for tag, head in heads.items():
        temp = ROOT / f"{tag}.tmp"
        torch.save(head.cpu().state_dict(), temp)
        temp.replace(ROOT / f"{tag}.pt")
    report = dict(gpu=plan["gpu"], dataset=digest, fit=sha256(Path(__file__).read_bytes()).hexdigest(),
                  opportunities=counts, scores=scores,
                  decisions={f"{s}_{n}": len(t[0]) for (s,n), t in parts.items()},
                  passed=all(s["candidate"] < min(s["control"], s["parent"]) for s in scores.values()))
    cm.publish(result, report)
    print(report)


if __name__ == "__main__":
    with cm.lt.pc.writer_lock(ROOT):
        run()
