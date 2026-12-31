"""Train a separate suit-invariant challenger. Never write production weights or use the test split."""
import json
import math
import numpy as np
import torch

from learning import strategy as st

OUT = st.MODEL.with_name("challenger.pt")


def ordered(x):
    # For a pair, order the two feature groups by the number of same-suit board cards.
    # With equal counts the groups may still differ by higher cards, so compare that too.
    a,b = x[:,-10:-5], x[:,-5:]
    swap = x[:,17].bool() & ((a[:,1]<b[:,1]) | ((a[:,1]==b[:,1]) & (a[:,4]<b[:,4])))
    new = x.clone()
    new[swap,-10:] = torch.cat([b[swap],a[swap]],1)
    return new


def load_split(split):
    if split not in ("train","validation"):
        raise ValueError("Research split only")
    root = st.ROOT/"clean"
    records = list(map(json.loads,(root/split/"manifest.jsonl").read_text().splitlines()))
    from oracle.clean_data import split_for, flop_class
    for r in records:
        assert split_for(flop_class(r["run"]["board"]))==split==r["split"] and r["file"].startswith(split+"/")
    if split=="train":
        return torch.from_numpy(st.examples(st.sample(split,records))).cuda(),None
    parts = []
    groups = []
    rng = st.random.Random(st.SEED+1)
    for r in records:
        data = st.examples((r["run"]["pot"],n) for n in st.sample_file(root/r["file"],rng))
        parts.append(data)
        groups.extend([r["flop_class"]]*len(data))
    return torch.from_numpy(np.concatenate(parts)).cuda(),np.array(groups)


@torch.no_grad()
def audit(incumbent, candidate, val, groups):
    x, mask, target, gap = st.unpack(val)
    def measure(model,x):
        p = model(x).masked_fill(~mask,-torch.inf).softmax(1)
        return torch.stack(((p*gap).sum(1), (p-target).abs().sum(1)/2),dim=1).cpu().numpy()
    before = measure(incumbent,x)
    after = measure(candidate,ordered(x))
    diff = after-before
    by_board = np.stack([diff[groups==k].mean(0) for k in sorted(set(groups))])
    boot = by_board[np.random.default_rng(718).integers(0,len(by_board),(10000,len(by_board)))].mean(1)
    ci = np.quantile(boot,[.025,.975],axis=0)
    slices = {}
    for key,i in (("flop",0),("turn",1),("river",2),("pocket_pair",17),("3bp",4)):
        take = x[:,i].bool().cpu().numpy()
        slices[key] = dict(before=before[take].mean(0).tolist(),after=after[take].mean(0).tolist())
    passes = bool((ci[1]<0).all() and all(s["after"][0] <= s["before"][0]+.0005 for s in slices.values()))
    return dict(rows=len(val),before=before.mean(0).tolist(),after=after.mean(0).tolist(),
                deltas=by_board.tolist(),ci=ci.tolist(),slices=slices,passes=passes)


def train(refine=False):
    out = OUT.with_name("refined.pt") if refine else OUT
    torch.set_num_threads(2)
    torch.manual_seed(299)
    train,_ = load_split("train")
    val,groups = load_split("validation")
    old = st._load().cuda()
    train[:,:54] = ordered(train[:,:54])
    tuned = val.clone()
    tuned[:,:54] = ordered(tuned[:,:54])
    model = st.network(54).cuda()
    if refine:
        model.load_state_dict(torch.load(OUT,weights_only=True)["state"])
    epochs = 28 if refine else 65
    opt = torch.optim.AdamW(model.parameters(), lr=.00065 if refine else .003)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(opt,epochs,eta_min=.00007 if refine else .0002)
    best = math.inf
    stale = 0
    for epoch in range(1,epochs+1):
        for ids in torch.randperm(len(train),device="cuda").split(4096):
            x,mask,target,gap = st.unpack(train[ids])
            lp = model(x).masked_fill(~mask,-1e9).log_softmax(1)
            loss = ((lp.exp()*gap*(1.2 if refine else 2)-target*lp).sum(1)).mean()
            opt.zero_grad(set_to_none=True)
            loss.backward()
            opt.step()
        scheduler.step()
        with torch.no_grad():
            x,mask,target,gap = st.unpack(tuned)
            p = model(x).masked_fill(~mask,-torch.inf).softmax(1)
            score = ((p*gap).sum(1)+(.09 if refine else .02)*(target-p).abs().sum(1)).mean().item()
        if score < best:
            best = score
            stale = 0
            torch.save(dict(width=54,epoch=epoch,state=model.state_dict(),invariant=True),out)
        else:
            stale += 1
        if epoch%5==0:
            print(epoch,score,flush=True)
        if stale>=8:
            break
    chosen = torch.load(out,weights_only=True)
    model.load_state_dict(chosen["state"])
    report = audit(old,model,val,groups)
    report.update(epoch=chosen["epoch"],train=len(train))
    out.with_suffix(".json").write_text(json.dumps(report,indent=2))
    print(report["passes"],report["ci"])


if __name__=="__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--refine",action="store_true")
    train(parser.parse_args().refine)
