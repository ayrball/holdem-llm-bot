"""Generate validation-only GPU solves for an extra flop size after check."""
import argparse
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from engine.menus import V1G
from oracle import precompute as pc
from oracle.clean_data import flop_class, split_for

# Fixed before scoring. Both pot types use the same six new validation boards.
BOARDS = ("Kc7d2c", "Kc9d6c", "7c5d4h", "AcKdJd", "Ac6c4c", "6c5d3h")
ROOT = pc.ROOT / "data" / "validation"


def menu_for(pot_type, pct):
    if pot_type not in pc.LAB_KEYS or not 33 < pct < 75 or type(pct) is not int:
        raise ValueError("Unsupported probe")
    # A third bet in the single-raised tree exceeds the available GPU memory.
    sizes = ("33", str(pct), "75") if pot_type == "3bp200_lab" else (str(pct), "75")
    if pot_type == "minraise200_lab":
        sizes = (str(pct),)
    return replace(V1G, menu_id=f"probe_{pot_type}_{pct}",
                   ip=(replace(V1G.ip[0], bet=sizes), *V1G.ip[1:]))


def generate(folder, pct, boards=BOARDS, *, minraise=False):
    if not folder.isalnum():
        raise ValueError("Choose a short validation run name")
    groups = [flop_class(board) for board in boards]
    if not groups or len(set(groups)) != len(groups) or any(split_for(g) != "validation" for g in groups):
        raise ValueError("Need distinct validation boards")
    for pot_type in (("minraise200_lab",) if minraise else ("3bp200_lab", "srp200_lab")):
        menu = menu_for(pot_type, pct)
        pc.MENUS[menu.menu_id] = menu.gtopen_spot_sizes()
        args = SimpleNamespace(pot_type=pot_type, range_cutoff=.05, menu=menu.menu_id,
                               target=.5, max_iter=3000, max_nodes=6, turn_cards=1,
                               river_cards=1, port=3739, gpu_mem_mb=12800)
        out = ROOT / folder / menu.menu_id
        out.mkdir(parents=True, exist_ok=True)
        with pc.writer_lock(out):
            pc.run(args, out, boards=boards)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--pct", type=int, default=50)
    parser.add_argument("--minraise", action="store_true")
    options = parser.parse_args()
    generate(options.run, options.pct, minraise=options.minraise)
