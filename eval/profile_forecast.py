"""Forecast opponent actions from earlier hands and audit squared errors on CUDA."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

import torch
from eval import forecast_deals as f
from eval.loss_audit import decisions
from learning.legal_raise_fit import Legal, KEYS
from learning.patterns import Profile, PRIORS


def counts(rows):
    """Per group: number of opportunities, hits, predictions, and three squared losses."""
    totals = defaultdict(list)
    for leg in (0,1):
        profile, legal = Profile(), Legal()
        for i, row in enumerate(rows[leg::2]):
            if i != profile.n or i != legal.n or i != row["prior_hands"]:
                raise ValueError("History leak")
            line, opponent = row["actions"], 1-row["seat"]
            # Convert the centered features back to estimated fractions before observing this hand.
            old = {k: PRIORS[k][0]+z/3 for k,z in zip(PRIORS, profile.vector(), strict=True)}
            corrected = {k: PRIORS[k][0]+z/3 for k,z in zip(PRIORS, legal.vector(), strict=True)}
            before = {k: (profile.ops[k],profile.hits[k]) for k in PRIORS}
            before_legal = {k: (legal.ops[k],legal.hits[k]) for k in KEYS}
            profile.update(line, opponent)
            legal.update(line, opponent)
            if i < 4:
                continue

            def record(group, key, n, hits):
                if not 0 <= hits <= n:
                    raise ValueError("Invalid count")
                if n:
                    p, q = old[key], corrected[key] if key in KEYS else old[key]
                    totals[group].append([n, hits, PRIORS[key][0], p, q])

            for k, (n, hits) in before.items():
                if k not in KEYS:
                    record(k, k, profile.ops[k]-n, profile.hits[k]-hits)
            for k, (n, hits) in before_legal.items():
                record(k, k, legal.ops[k]-n, legal.hits[k]-hits)

            # Independent legal counts, including the first check-raise only.
            trace = decisions(line)
            observed = {k: [] for k in KEYS}
            for j, d in enumerate(trace):
                if d["actor"] != opponent or not d["street"] or not d["call"]:
                    continue
                matched = d["prior"]+d["call"]
                big = matched*2 >= f.lp.BIG_POT
                if big:
                    record("large_fold", "fold_bet", 1, int(d["kind"]=="fold"))
                if matched >= 20000:
                    continue
                hit = int(d["kind"] in ("raise","allin"))
                observed["raise_bet"].append(hit)
                if j>=2 and trace[j-2]["street"]==d["street"] and trace[j-2]["kind"]=="check":
                    observed["check_raise"].append(hit)
                if big:
                    record("large_raise", "raise_bet", 1, hit)
            for k, events in observed.items():
                n, hits = before_legal[k]
                if (legal.ops[k]-n, legal.hits[k]-hits) != (len(events), sum(events)):
                    raise ValueError("Opportunity mismatch")
    return totals


def score(name, data_hash):
    keys = [*PRIORS, "large_fold", "large_raise"]
    records = []
    for i in range(f.BLOCKS):
        f.pause()
        path = f.ROOT / f"{name}-{i:02d}.json"
        data_hash.update(sha256(path.read_bytes()).digest())
        batch = f.deep.read(path)
        f.verify(batch, name, i)
        for k, entries in counts(batch["rows"]).items():
            records.extend([[i, keys.index(k), *entry] for entry in entries])

    data = torch.tensor(records, dtype=torch.float64, device="cuda")
    n, hits, prob = data[:,2:3], data[:,3:4], data[:,4:]
    if not ((prob >= 0) & (prob <= 1)).all():
        raise ValueError("Probability out of range")
    loss = (n-hits)*prob.square() + hits*(1-prob).square()
    values = torch.cat([n,hits,n*prob[:,1:3],loss], dim=1)
    table = data.new_zeros((f.BLOCKS*len(keys), values.shape[1]))
    table.index_add_(0,(data[:,0]*len(keys)+data[:,1]).long(),values)
    table = table.view(f.BLOCKS, len(keys), -1)
    # Draw whole groups. Each group includes both seats and their two independent histories.
    rng = torch.Generator(device="cuda").manual_seed(f.SEED)
    ids = torch.randint(f.BLOCKS, (5000, f.BLOCKS), device="cuda", generator=rng)
    draws = data.new_zeros(ids.shape)
    draws.scatter_add_(1, ids, torch.ones_like(draws))
    pooled = table.sum(0)
    samples = (draws @ table.flatten(1)).view(len(ids),len(keys),-1)
    bounds = data.new_tensor([.025,.975])
    result = {}
    for j,k in enumerate(keys):
        size = int(pooled[j,0])
        if not size:
            raise ValueError("No observations for "+k)
        actual, est, legal, base, original, adjusted = (pooled[j,1:]/size).tolist()
        sample = samples[:,j,:]
        sample = sample[sample[:,0]>0]
        def interval(left, right):
            return torch.quantile((sample[:,left]-sample[:,right])/sample[:,0], bounds).tolist()
        result[k] = dict(opportunities=size, hits=int(pooled[j,1]), observed=actual,
                         forecast=est, fixed_loss=base, history_loss=original,
                         history_minus_fixed95=interval(5,4), usable_draws=len(sample))
        if k in (*KEYS, "large_raise"):
            result[k].update(legal_forecast=legal, legal_loss=adjusted,
                             legal_minus_history95=interval(6,5))
    return result


def run():
    f.pause()
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required")
    torch.set_num_threads(1)
    out = f.ROOT / "forecast.json"
    cfg = f.deep.read(f.ROOT / "config.json")
    if cfg != f.config():
        raise ValueError("Changed sources")
    completed = f.deep.read(f.ROOT / "complete.json")
    if out.exists():
        print("Preserving previous forecast")
        return
    digest = sha256()
    scores = {name:score(name, digest) for name in f.deep.NAMES}
    f.pause()
    f.cm.publish(out, dict(collection=completed, dataset=digest.hexdigest(), gpu=cfg["gpu"],
                          script=sha256(Path(__file__).read_bytes()).hexdigest(), scores=scores))
    for name, groups in scores.items():
        print(name)
        for k in ["open", "raise_bet", "check_raise", "large_fold", "large_raise"]:
            print(k, groups[k])


if __name__ == "__main__":
    with f.cm.lt.pc.writer_lock(f.ROOT):
        run()
