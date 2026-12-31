"""Fixed, no-fit price-band forecast audit on fresh paired validation sessions."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from unittest.mock import patch

import torch

from eval import forecast_deals as f, loss_audit, check_raise_ranges
from learning.patterns import PRIORS
from oracle.precompute import writer_lock

PROJECT = Path(__file__).resolve().parents[1]
ROOT = f.ROOT.parent / "price_forecast01"
SEED, BLOCKS, DRAWS = 3205000000, 24, 5000
NAMES = ("cfr", "wiz")
EVENTS = ("fold", "raise")
BANDS = ("all", "below_25", "at_least_25")
METHODS = ("fixed", "pooled", "price")
RATES = (.43, .12)
MASS, WARMUP, MIN_POT = 8, 4, 2000
CONFIG, COMPLETE, REPORT = (ROOT / name for name in ("config.json", "complete.json", "report.json"))
FILES = {(name, i): ROOT / f"{name}-{i:02d}.json" for name in NAMES for i in range(BLOCKS)}

# Frozen deep01 model and opponent fingerprints. No previous match rows enter this audit.
PARENTS = {
    "cfr": "384b3eb26d8af5aff6f067f5435b745d2c37f4226df7a1c168843620b427abbf",
    "wiz": "a93f37a2fe0b3bf0ee4632f774102e11a91916ffcfe2a83c7fbdf475e3455fc2",
}
PARSER = "20f9590644bbfa64903eb2bf313d06b11e6b7c125f7f83dc188e162df12127e3"
RUNNER = "a982bad7443477b89a089a463de6f1208fe8003d24733f41f3967c5d6e55bb3c"


def pause():
    f.check_pause()
    if (PROJECT / "PAUSE").exists() or (ROOT / "PAUSE").exists():
        raise SystemExit("Paused price forecast")


def inputs():
    cfg = f.config()
    parser = sha256(Path(loss_audit.__file__).read_bytes()).hexdigest()
    if (f.ROOT != ROOT or cfg["seed"] != SEED or cfg["blocks"] != BLOCKS
            or cfg["runner"] != RUNNER or cfg["parents"] != PARENTS or parser != PARSER
            or f.deep.NAMES != NAMES or f.cm.BLOCK != 100
            or f.deep.read(f.deep.ROOT / "choice.json")["round"] != 3
            or f.deep.read(f.deep.pm.ROOT / "selected.json")["round"] != 4
            or any(PRIORS[k + "_bet"] != (p, MASS) for k, p in zip(EVENTS, RATES, strict=True))):
        raise ValueError("Changed validation design, policy, runner or action parser")
    files = ("eval/price_forecast.py", "eval/check_raise_ranges.py", "eval/flop_pair.py", "eval/cycle_report.py",
             "eval/wiz_cycle.py", "eval/matches.py", "oracle/clean_data.py",
             "engine/cards.py", "engine/actions.py")
    return dict(collection=cfg, parser=parser, opponents=dict(cfr=f.cm.CFR, wiz=f.cm.WIZ),
                code={name: sha256((PROJECT / name).read_bytes()).hexdigest() for name in files},
                prior=dict(zip(EVENTS, RATES)), prior_opportunities=MASS, warmup_hands=WARMUP,
                minimum_pot_after_call=MIN_POT, high_price="4 * call >= pot after calling",
                primary="price minus pooled Brier loss", draws=DRAWS, bootstrap_seed=SEED)


def encode(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def publish(path, data):
    """Commit a whole file without replacing another writer's output."""
    pause()
    if path.parent != ROOT or path.exists():
        raise FileExistsError(path)
    with NamedTemporaryFile(dir=ROOT, delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        temp.write_bytes(encode(data))
        pause()
        os.link(temp, path)
    finally:
        temp.unlink()


def signed(path, data, plan):
    return sha256(encode([plan, path.name, data])).hexdigest()


def read(path, plan):
    data = json.loads(path.read_bytes())
    signature = data.pop("signature")
    if signature != signed(path, data, plan):
        raise ValueError(f"Changed checkpoint or inputs: {path}")
    return data


def collect(config, plan):
    # Only patch the original runner inside this process. Bind every checkpoint
    # to its filename and the full plan at first publication, including on resume.
    original_read, original_play = f.deep.read, f.cm.play
    replay_pause = f.pilot.check_pause

    def load(path):
        if path.parent != ROOT:
            return original_read(path)
        return read(path, plan)

    def save(path, data):
        pause()
        if path == CONFIG:
            if data != config["collection"]:
                raise ValueError("Changed collection inputs")
        elif path == COMPLETE:
            data = dict(data, blocks=block_hashes(plan))
        elif path not in FILES.values():
            raise ValueError(f"Unexpected collection output {path}")
        # Never sign a new block with a plan that changed while the hands ran.
        if inputs() != config or (path != CONFIG and read(CONFIG, plan) != config["collection"]):
            raise ValueError(f"Inputs changed before signing {path.name}")
        publish(path, dict(data, signature=signed(path, data, plan)))

    def opponent(name):
        pause()
        if name != "cfr":
            raise ValueError("WizGTO requires the isolated runner")
        # Require the installed model and cache before the release loader opens them.
        return check_raise_ranges.policy()

    def play(*args, **kwargs):
        pause()
        return original_play(*args, **kwargs)

    def check_replay():
        pause()
        replay_pause()

    with (patch.object(f, "pause", pause), patch.object(f.cm, "opponent", opponent),
          patch.object(f.deep, "read", load), patch.object(f.cm, "publish", save),
          patch.object(f.cm, "play", play), patch.object(f.pilot, "check_pause", check_replay)):
        f.run()


def block_hashes(plan):
    hashes = {}
    for path in FILES.values():
        pause()
        hashes[path.name] = signed(path, read(path, plan), plan)
    return hashes


def records(rows):
    """One scored reply per event. Histories include small pots and warm-up hands."""
    for leg in (0, 1):
        counts, hits = Counter(), Counter()
        for i, row in enumerate(rows[leg::2]):
            if row["prior_hands"] != i or row["seat"] != (i + leg) % 2:
                raise ValueError("Wrong hand or seat rotation")
            pending = []
            for d in loss_audit.decisions(row["actions"]):
                if d["actor"] != 1-row["seat"] or not d["street"] or not d["call"]:
                    continue
                pot = 2 * (d["prior"] + d["call"])
                high = int(4 * d["call"] >= pot)
                for event, hit in enumerate((d["kind"] == "fold", d["kind"] in ("raise", "allin"))):
                    # Equal starting stacks. A call to 20,000 leaves no legal raise.
                    if event == 1 and pot >= 40000:
                        continue
                    key = (event, high)
                    if i >= WARMUP and pot >= MIN_POT:
                        yield (event, high, int(hit), counts[event], hits[event], counts[key], hits[key])
                    pending.append((event, key, hit))
            # Even a second decision on this river sees only earlier completed hands.
            for event, key, hit in pending:
                for k in (event, key):
                    counts[k] += 1
                    hits[k] += hit


def totals(records_by_block):
    """CUDA table indexed by block, event and price band, with both legs together."""
    data = torch.tensor(records_by_block, device="cuda", dtype=torch.float64)
    block, event, high, y, n, h, band_n, band_h = data.T
    fixed = data.new_tensor(RATES)[event.long()]
    pooled = (h + MASS * fixed) / (n + MASS)
    price = (band_h + MASS * fixed) / (band_n + MASS)
    p = torch.stack((fixed, pooled, price), dim=1)
    if not ((p >= 0) & (p <= 1)).all():
        raise ValueError("Invalid forecast")
    values = torch.cat((torch.ones_like(y[:, None]), y[:, None], p, (p - y[:, None]).square()), dim=1)
    groups = (block * 4 + event * 2 + high).long()
    membership = torch.nn.functional.one_hot(groups, BLOCKS * 4).double()
    table = (membership.T @ values).view(BLOCKS, 2, 2, 8)
    return torch.cat((table.sum(2, keepdim=True), table), dim=2)


def describe(total, draws):
    n = int(total[0])
    result = dict(opportunities=n, hits=int(total[1]))
    if not n:
        return result
    means = total / n
    result.update(observed=float(means[1]), mean_probability=dict(zip(METHODS, means[2:5].tolist())),
                  brier=dict(zip(METHODS, means[5:].tolist())))
    usable = draws[draws[:, 0] > 0]
    result["usable_draws"] = len(usable)
    for name, left, right in (("price_minus_pooled", 7, 6), ("price_minus_fixed", 7, 5),
                              ("pooled_minus_fixed", 6, 5)):
        delta = (usable[:, left] - usable[:, right]) / usable[:, 0]
        result[name] = dict(difference=float(means[left] - means[right]),
                            exploratory95=torch.quantile(delta, total.new_tensor([.025, .975])).tolist())
    return result


def score(name, plan, ids):
    rows = []
    comparisons = 0
    for i in range(BLOCKS):
        pause()
        batch = read(FILES[name, i], plan)
        f.verify(batch, name, i)
        comparisons += batch["comparisons"]
        rows.extend((i, *entry) for entry in records(batch["rows"]))
    table = totals(rows)
    # Each draw keeps all paired seats and histories. Divide by the number
    # of opportunities in the draw, not by the number of blocks.
    samples = table[ids].sum(1)
    pooled = table.sum(0)
    scores = {}
    for e, event in enumerate(EVENTS):
        pause()
        scores[event] = {band: describe(pooled[e, b], samples[:, e, b])
                         for b, band in enumerate(BANDS)}
    return dict(comparisons=comparisons, scores=scores, block_totals=table.tolist())


def audit():
    config = inputs()
    plan = sha256(encode(config)).hexdigest()
    if not CONFIG.exists() and (COMPLETE.exists() or any(p.exists() for p in FILES.values())):
        raise ValueError("Missing original configuration")
    if REPORT.exists() and not COMPLETE.exists():
        raise ValueError("Report without a completed collection")
    if not COMPLETE.exists():
        collect(config, plan)
    pause()
    done = read(COMPLETE, plan)
    if (read(CONFIG, plan) != config["collection"] or not done["wiz"]["replayed"]
            or done["blocks"] != block_hashes(plan)
            or any(done[name]["hands"] != 2 * BLOCKS * f.cm.BLOCK for name in NAMES)):
        raise ValueError("Incomplete validation or altered blocks")
    if REPORT.exists():
        saved = read(REPORT, plan)
        if saved["inputs"] != config or saved["collection"] != done:
            raise ValueError("Existing report has different inputs")
        print("Verified existing report", REPORT)
        return
    rng = torch.Generator(device="cuda").manual_seed(SEED)
    ids = torch.randint(BLOCKS, (DRAWS, BLOCKS), generator=rng, device="cuda")
    results = {name: score(name, plan, ids) for name in NAMES}
    if (any(results[k]["comparisons"] != done[k]["comparisons"] for k in NAMES)
            or inputs() != config or read(CONFIG, plan) != config["collection"]
            or read(COMPLETE, plan) != done or block_hashes(plan) != done["blocks"]):
        raise ValueError("Changed inputs or incomplete GPU comparison")
    report = dict(inputs=config, collection=done, results=results,
                  block_axes=["seed in ascending order", EVENTS, BANDS],
                  columns=["opportunities", "hits", "fixed_sum", "pooled_sum", "price_sum",
                           "fixed_loss_sum", "pooled_loss_sum", "price_loss_sum"],
                  notes=["Lower Brier loss is better. Negative price minus pooled favors price bands.",
                         "Intervals use paired whole-block resampling and the 2.5% and 97.5% quantiles.",
                         "All intervals are exploratory. Empty draws do not contribute."])
    publish(REPORT, dict(report, signature=signed(REPORT, report, plan)))
    print(REPORT)
    for name in NAMES:
        for event in EVENTS:
            print(name, event, results[name]["scores"][event]["all"])


def run():
    pause()
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required for price forecasts")
    torch.set_num_threads(1)
    ROOT.mkdir(parents=True, exist_ok=True)
    with (writer_lock(ROOT), patch.object(f, "ROOT", ROOT), patch.object(f, "SEED", SEED),
          patch.object(f, "BLOCKS", BLOCKS)):
        audit()


if __name__ == "__main__":
    run()
