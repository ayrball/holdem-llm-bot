"""How much did cards after an all-in change the paired deep02 comparison?"""
from functools import lru_cache

import torch
from eval import history_runouts as cards, large_refresh_payments as payments

source, pair = payments.source, payments.pair
OUT = source.OUT.parent / "deep02_runouts01"


def pause():
    payments.pause()
    if (OUT / "PAUSE").exists():
        raise SystemExit("Paused card review")


def analyze(record, gpu):
    before = gpu.samples
    blocks = [[0, 0] for _ in range(source.BLOCKS)]
    adjusted = []

    @lru_cache(maxsize=None)
    def estimate(known):
        return cards.payout(gpu.compare, known)

    # Identical actions have the same observed and adjusted payoff in both arms.
    # Keep their zero differences in the denominator, including all unchanged blocks.
    for row in record["rows"]:
        pause()
        block = int(row["deal"].split(":")[0]) - source.SEED
        if not 0 <= block < source.BLOCKS:
            raise ValueError("Outside confirmation sample")
        results = []
        for arm in ("baseline", "candidate"):
            h = dict(deal=row["deal"], seat=row["seat"], actions=row[arm]["line"], chips=row[arm]["net"])
            results.append(cards.stream([h], estimate))
        correction = results[1]["correction"] - results[0]["correction"]
        delta = results[1]["chips"] - results[0]["chips"]
        if delta != row["delta"]:
            raise ValueError("Payment mismatch")
        blocks[block][0] += delta
        blocks[block][1] += delta*cards.UNITS + correction
        if any(s[k] for s in results for k in cards.STREETS):
            adjusted.append(dict(deal=row["deal"], seat=row["seat"], actual=delta,
                                 average=delta + correction/cards.UNITS,
                                 baseline=dict(results[0]), candidate=dict(results[1])))
    values = torch.tensor(blocks, dtype=torch.float64, device="cuda")
    if values[:, 0].sum().item() != record["all"]["delta"] or gpu.samples <= before:
        raise ValueError("Incomplete comparison")
    values[:, 1] /= cards.UNITS
    values /= 2*pair.cm.BLOCK
    rng = torch.Generator(device="cuda").manual_seed(318100)
    ids = torch.randint(len(values), (10000, len(values)), device="cuda", generator=rng)
    means = values[ids, 1].mean(1)
    bounds = torch.tensor([.025, .975], device="cuda", dtype=torch.float64)
    return dict(actual_bb100=values[:, 0].mean().item(), adjusted_bb100=values[:, 1].mean().item(),
                adjusted_interval95=torch.quantile(means, bounds).tolist(),
                evaluated_boards=gpu.samples-before, changed_early_allins=len(adjusted), details=adjusted)


def run():
    pause()
    gpu = pair.cm.CudaEquity()
    src = pair.deep.read(payments.OUT / "report.json")
    original = pair.deep.read(source.OUT / "report.json")
    if src["signature"] != original["signature"] or src["seed"] != source.SEED or original["seed"] != source.SEED:
        raise ValueError("Incompatible source")
    result = dict(seed=source.SEED, gpu=torch.cuda.get_device_name(), signature=src["signature"])
    for name in pair.deep.NAMES:
        result[name] = analyze(src[name], gpu)
        if abs(result[name]["actual_bb100"] - original[name]["delta_bb100"]) > 1e-9:
            raise ValueError("Incorrect comparison denominator")
        print(name, {k:v for k,v in result[name].items() if k != "details"}, flush=True)
    pause()
    path = OUT / "report.json"
    if not path.exists():
        pair.cm.publish(path, result)
    elif pair.deep.read(path) != result:
        raise ValueError("Preserve existing card review")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True, parents=True)
    with pair.cm.lt.pc.writer_lock(OUT):
        run()
