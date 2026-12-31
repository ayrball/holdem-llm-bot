"""Reduce short-history noise with a training-only principal direction and history dropout."""
import copy
import torch
from learning.pattern_train import ROOT,cp,pat,cm,prior,read,dataset,objectives,ROUNDS


def projection(x):
    # Keep the largest direction of profile variation. Preserve an exact zero history.
    h=x[:,cp.WIDTH:].double().cpu()
    c=h-h.mean(dim=0)
    _,v=torch.linalg.eigh(c.T@c)
    u=v[:,-1].float()
    return torch.outer(u,u).to(x.device)


def refine():
    torch.set_num_threads(1)
    if (ROOT/"holdout/adaptive").exists():
        raise RuntimeError("Already evaluating")
    old=read(ROOT/"selected.json")
    if len(old["development"])!=ROUNDS+1:
        raise RuntimeError("Already refined")
    cm.publish(ROOT/"before_refinement.json",old)
    train,dev,groups,total,losses=dataset(ROUNDS)
    torch.manual_seed(72315)
    net=pat.restore(prior(),old["round"]).model.cuda().train()
    proj=projection(train[0])
    w=net.shared[0].weight
    with torch.no_grad():
        w[:,cp.WIDTH:]=w[:,cp.WIDTH:]@proj
    opt=torch.optim.AdamW(net.parameters(),lr=.0008)
    best=float("inf")
    for epoch in range(17):
        if epoch:
            for ids in torch.randperm(len(train[0]),device="cuda").split(512):
                x,y,m,b=(t[ids] for t in train)
                x[:,cp.WIDTH:]*=(torch.rand((len(ids),1),device="cuda")>.2)
                opt.zero_grad(set_to_none=True)
                loss=objectives(net(x),y,m,b)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(net.parameters(),1.)
                opt.step()
                with torch.no_grad():
                    w[:,cp.WIDTH:]=w[:,cp.WIDTH:]@proj
        with torch.no_grad():
            val=float(objectives(net(dev[0]),*dev[1:]))
            if val<best:
                best=val
                saved=copy.deepcopy(net.state_dict())
                step=epoch
    net.load_state_dict(saved)
    with torch.no_grad():
        neutral=dev[0].clone()
        neutral[:,cp.WIDTH:]=0
        ablated=float(objectives(net(neutral),*dev[1:]))
        brier=float((net(dev[0])[:,2].sigmoid()-dev[1][:,2]).square().mean())
    path=ROOT/"r4"
    path.mkdir(exist_ok=True)
    torch.save(net.cpu().state_dict(),path/"model.pt")
    cm.publish(path/"fit.json",dict(round=4,epoch=step,train=len(train[0]),dev=len(dev[0]),
        hands=total,train_lost_hands=losses,groups=groups,dev_error=best,device=torch.cuda.get_device_name()))
    old["development"].append(dict(round=4,error=best,no_history=ablated,brier=brier))
    old["round"]=min(old["development"],key=lambda z:z["error"])["round"]
    cm.publish(ROOT/"selected.json",old)
    cm.publish(ROOT/"training.json",dict(message=f"Selected round {old['round']} for the 100,000-hand matches"))
    print(old,flush=True)


if __name__=="__main__":
    refine()
