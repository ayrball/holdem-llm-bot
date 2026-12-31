"""Paired validation for a fixed, suit-invariant logit ensemble."""
import json
import torch
from learning.portable import digests
from learning.challenge import OUT, audit, load_split, ordered
from learning import strategy as st


def evaluate():
    torch.set_num_threads(2)
    hashes = digests()
    old=st._load().cuda()
    members=[]
    for path in [OUT,OUT.with_name("refined.pt")]:
        member=st.network(54).cuda()
        member.load_state_dict(torch.load(path,weights_only=True)["state"])
        members.append(member.eval())

    def ensemble(x):
        reversed_x=x.clone()
        pair=x[:,17].bool()
        reversed_x[pair,-10:]=torch.cat((x[pair,-5:],x[pair,-10:-5]),1)
        return (old(x)+old(reversed_x)+members[0](x)+members[1](x))*.25

    val,groups=load_split("validation")
    report=audit(old,ensemble,val,groups)
    if hashes != digests():
        raise RuntimeError("Weights changed during validation")
    report["weights"] = hashes
    OUT.with_name("ensemble.json").write_text(json.dumps(report,indent=2))
    print(report["passes"],report["after"],report["ci"])


if __name__=="__main__":
    evaluate()
