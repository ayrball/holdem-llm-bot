"""Read-only paired pilot review. Keep both seats together in each deal deletion."""
import torch
from eval import large_refresh_pair as pair

OUT = pair.OUT.parent / "deep02_review01"


def change(a, b, earlier):
    left, right = a["actions"].split("/"), b["actions"].split("/")
    j = next(i for i, (x, y) in enumerate(zip(left, right)) if x != y)
    d = pair.decisions(a["actions"])[j]
    return dict(deal=a["deal"], seat=a["seat"], history_changed_before=earlier,
                actor="Riverlab" if d["actor"] == a["seat"] else "opponent",
                street=("preflop", "flop", "turn", "river")[d["street"]],
                pot_if_called=2*(d["prior"]+d["call"]), call=d["call"],
                prefix="/".join(left[:j]), old=left[j], new=right[j],
                old_chips=a["chips"], new_chips=b["chips"], delta=b["chips"]-a["chips"])


def review(name, source):
    changes, chips, keys = [], [], []
    for i in range(pair.BLOCKS):
        pair.check_pause()
        seed = pair.SEED+i
        block = pair.deep.read(pair.OUT / f"{name}-{i:02d}.json")
        if block["header"] != dict(signature=source["signature"], seed=seed, opponent=name):
            raise ValueError("Unexpected block metadata")
        rows = block["rows"]
        pair.verify(rows, seed)
        prior = [False, False]
        for j, (a, b) in enumerate(zip(*(rows[k] for k in pair.ARMS), strict=True)):
            leg = j % 2
            if not leg:
                keys.append(a["deal"])
            chips.append([a["chips"], b["chips"]])
            if a["actions"] != b["actions"]:
                changes.append(change(a, b, prior[leg]))
                prior[leg] = True
    values = torch.tensor(chips, device="cuda", dtype=torch.int64)
    if len(set(keys)) != len(keys) or len(changes) != source[name]["changed"]:
        raise ValueError("Pilot count mismatch")
    for arm, total in zip(pair.ARMS, values.sum(0).tolist(), strict=True):
        if total != source[name]["models"][arm]["net"]:
            raise ValueError("Net payout mismatch")
    deltas = (values[:, 1] - values[:, 0]).view(-1, 2).sum(1)
    net = int(deltas.sum())
    if sum(c["delta"] for c in changes) != net:
        raise ValueError("Differences did not reconcile")
    reduced = (net - deltas).double() / (len(chips)-2)
    blocks = deltas.view(pair.BLOCKS, pair.cm.BLOCK).sum(1)
    without = (net - blocks).double() / (len(chips)-2*pair.cm.BLOCK)
    return dict(changes=changes, net_change=net,
                largest_absolute_change=keys[int(deltas.abs().argmax())] if deltas.any() else None,
                omit_deal_bb100=[float(reduced.min()), float(reduced.max())],
                omit_block_bb100=[float(without.min()), float(without.max())])


def run():
    pair.check_pause()
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required")
    source = pair.deep.read(pair.OUT / "report.json")
    if source["signature"] != pair.signature():
        raise ValueError("Pilot inputs changed")
    result = dict(source=source["signature"], gpu=torch.cuda.get_device_name())
    for name in pair.deep.NAMES:
        result[name] = review(name, source)
    pair.check_pause()
    path = OUT / "review.json"
    if path.exists():
        if pair.deep.read(path) != result:
            raise ValueError("Preserve the original review")
    else:
        pair.cm.publish(path, result)
    print(result)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with pair.cm.lt.pc.writer_lock(OUT):
        run()
