"""Prepare solver-only inputs for the separate GPU training job."""
import json
from pathlib import Path
from random import Random
import numpy as np

from learning import strategy as st
from oracle.clean_data import flop_class, split_for


def prepare(split, destination, seed):
    if split not in ("train","validation"):
        raise ValueError("Only development partitions are allowed")
    root = st.ROOT / "clean"
    rng = Random(seed)
    parts, groups, seen = [], [], set()
    for line in (root/split/"manifest.jsonl").read_text().splitlines():
        record = json.loads(line)
        run = record["run"]
        group = flop_class(run["board"])
        path = (root / record["file"]).resolve()
        if (split_for(group)!=split or record["split"]!=split or group!=record["flop_class"]
                or not path.is_relative_to((root/split).resolve()) or path in seen
                or path.name!=run["board"]+".jsonl.gz" or run["menu"]!="v1g"
                or {"srp200_lab":500,"3bp200_lab":1750}.get(run["pot_type"])!=run["pot"]):
            raise ValueError("Invalid solver record")
        seen.add(path)
        nodes = st.sample_file(path, rng)
        rows = st.examples((run["pot"],n) for n in nodes)
        if rows.shape[1]!=63 or not np.isfinite(rows).all():
            raise ValueError("Invalid model inputs")
        groups.extend([group]*len(rows))
        parts.append(rows)
        if len(seen)%20==0:
            print(split,len(seen),"files",len(groups),"examples",flush=True)
    with (destination/f"{split}.npz").open("xb") as f:
        np.savez_compressed(f,rows=np.concatenate(parts),groups=np.array(groups),seed=seed)
    print(split, len(groups), "examples saved",flush=True)
    return set(groups)


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("destination",type=Path)
    dest=parser.parse_args().destination
    dest.mkdir(parents=True,exist_ok=False)
    train=prepare("train",dest,71437)
    validation=prepare("validation",dest,st.SEED+1)
    if train & validation:
        raise ValueError("Overlapping boards")
