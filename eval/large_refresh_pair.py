"""Frozen deep01 vs deep02 pilot. Both seats, isolated histories and GPU equity."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from unittest.mock import patch

import torch

from eval import cycle_report as report, flop_pair as pilot, wiz_isolation as wiz
from eval.loss_audit import decisions
from learning import large_refresh as refresh

deep, cm, lp = refresh.deep, refresh.cm, refresh.lp
OUT = refresh.ROOT.parent / "deep02_pair01"
SEED, BLOCKS = 3181000000, 12
ARMS = ("deep01", "deep02")


def check_pause():
    refresh.check_pause()
    if (OUT / "PAUSE").exists():
        raise SystemExit("Paused between validation batches")


def signature():
    config = deep.read(refresh.ROOT / "inputs.json")
    if config != refresh.manifest() or deep.read(deep.ROOT / "choice.json")["round"] != 3:
        raise RuntimeError("Frozen parent or training inputs changed")
    if not deep.read(refresh.ROOT / "result.json")["passed"]:
        raise ValueError("Candidate did not pass the development screen")
    digest = sha256(str(sorted(config["parents"].items())).encode())
    for path in (__file__, pilot.__file__, wiz.__file__, report.__file__,
                 Path(__file__).with_name("wiz_cycle.py"), Path(__file__).with_name("loss_audit.py"),
                 refresh.ROOT / "candidate.pt", refresh.ROOT / "result.json"):
        digest.update(Path(path).read_bytes())
    return digest.hexdigest()


def verify(rows, seed):
    keys = pilot.expected_deals(seed)
    for arm in ARMS:
        report.check(rows[arm], seed, [arm])
        for j, row in enumerate(rows[arm]):
            i, leg = divmod(j, 2)
            if (row["deal"], row["seat"], row["prior_hands"]) != (keys[i], (i+leg)%2, i):
                raise ValueError("Unmatched deal, seat or history")
            if any(k.endswith(":short") and n for k, n in row["sources"].items()):
                raise ValueError("Incomplete opponent samples")
    diverged = [False, False]
    changed = 0
    for j, (a, b) in enumerate(zip(*(rows[arm] for arm in ARMS), strict=True)):
        if a["actions"] == b["actions"]:
            if a["chips"] != b["chips"]:
                raise ValueError("Identical actions with inconsistent totals")
            continue
        changed += 1
        leg = j % 2
        if diverged[leg]:
            continue
        # Before any difference in this history, only the specialist may change play.
        for d, left, right in zip(decisions(a["actions"]), a["actions"].split("/"), b["actions"].split("/")):
            if left != right:
                if (d["actor"] != a["seat"] or a["prior_hands"] < 4 or not d["street"]
                        or 2*(d["prior"]+d["call"]) < lp.MIN_POT):
                    raise ValueError(f"Uncontrolled first difference at {a['deal']}")
                diverged[leg] = True
                break
        else:
            raise ValueError("Truncated action sequence")
    return changed


def replay_wiz(rows, rival):
    count = 0
    for arm in ARMS:
        check_pause()
        for stream in wiz.replay(rows[arm], rival):
            for key, actor, seat, token, choice, _ in stream:
                if actor == seat:
                    if token != choice:
                        raise ValueError(f"WizGTO replay drift at {key}")
                    count += 1
    if not count:
        raise ValueError("No WizGTO decisions")
    return count


def summarize(stats):
    # At 100 chips per BB, mean chips per hand equals BB per 100 hands.
    totals = {}
    for arm in ARMS:
        values = [block[arm] for block in stats]
        hands = sum(v["hands"] for v in values)
        totals[arm] = {k: sum(v[k] for v in values) for k in ("wins", "losses", "ties", "net")}
        totals[arm].update(hands=hands, bb100=totals[arm]["net"]/hands)
    delta = torch.tensor([(r["deep02"]["net"]-r["deep01"]["net"])/(2*cm.BLOCK)
                          for r in stats], device="cuda", dtype=torch.float64)
    g = torch.Generator(device="cuda").manual_seed(318100)
    ids = torch.randint(len(stats), (10000, len(stats)), generator=g, device="cuda")
    limits = torch.tensor([.025, .975], dtype=delta.dtype, device="cuda")
    return dict(models=totals, blocks=len(stats), delta_bb100=delta.mean().item(),
                interval95=torch.quantile(delta[ids].mean(1), limits).tolist(),
                changed=sum(v["changed"] for v in stats),
                nonzero_blocks=int((delta != 0).sum()),
                replayed=sum(v["replayed"] for v in stats),
                gpu_comparisons=sum(v["comparisons"] for v in stats))


def run():
    check_pause()
    torch.set_num_threads(1)
    gpu = cm.CudaEquity()
    sig = signature()
    if (OUT / "report.json").exists():
        if deep.read(OUT / "report.json")["signature"] != sig:
            raise RuntimeError("Existing report uses different inputs")
        print("Already complete")
        return
    net = lp.Net()
    net.load_state_dict(torch.load(refresh.ROOT / "candidate.pt", map_location="cpu", weights_only=True))
    models = {"deep01": lp.restore(deep.baseline(), 3), "deep02": lp.Specialist(deep.baseline(), net)}
    result = dict(signature=sig, gpu=torch.cuda.get_device_name(), seed=SEED)
    for name in deep.NAMES:
        check_pause()
        stats = []
        print(result["gpu"], name, "loading", flush=True)
        with (closing(wiz.IsolatedWiz() if name == "wiz" else cm.opponent(name)) as rival,
              patch.object(cm.riverlab, "random_hand_equity", gpu.equity),
              patch.object(cm.riverlab, "cannot_lose", gpu.cannot_lose)):
            for i in range(BLOCKS):
                check_pause()
                seed = SEED + i
                path = OUT / f"{name}-{i:02d}.json"
                header = dict(signature=sig, seed=seed, opponent=name)
                fresh = not path.exists()
                if fresh:
                    rows = {}
                    start = gpu.samples
                    for arm in (ARMS if i % 2 == 0 else ARMS[::-1]):
                        check_pause()
                        rows[arm] = deep.pm.block(seed, models[arm], rival, arm)
                    comparisons = gpu.samples - start
                else:
                    saved = deep.read(path)
                    if saved["header"] != header:
                        raise RuntimeError("Incompatible validation block")
                    rows, comparisons = saved["rows"], saved["comparisons"]
                changed = verify(rows, seed)
                replayed = replay_wiz(rows, rival) if name == "wiz" else 0
                if comparisons <= 0:
                    raise ValueError("No GPU equity comparisons")
                check_pause()
                if fresh:
                    cm.publish(path, dict(header=header, rows=rows, comparisons=comparisons))
                stats.append(dict(changed=changed, replayed=replayed, comparisons=comparisons,
                                  **{a: report.score(rows[a])[0] for a in ARMS}))
                print(name, i+1, "/", BLOCKS, "changed", changed, "replayed", replayed, flush=True)
        result[name] = summarize(stats)
    check_pause()
    if signature() != sig:
        raise RuntimeError("Inputs changed during pilot")
    cm.publish(OUT / "report.json", result)
    print(result)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with cm.lt.pc.writer_lock(OUT):
        run()
