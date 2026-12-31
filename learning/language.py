"""Adapt the last four Qwen blocks to predict a legal mixed strategy for review."""
from pathlib import Path
import json
import random
import torch
from peft import LoraConfig, PeftModel, get_peft_model
from transformers import AutoModel, AutoTokenizer

from learning.corpus import MODELS
from learning.fetch_base import BASE, REV

DEST = MODELS / "qwen-practice"
BATCH = 24


def base():
    model = AutoModel.from_pretrained(BASE, local_files_only=True, dtype=torch.bfloat16).cuda()
    model.config.use_cache = False
    return model


class Policy:
    def __init__(self, train=False):
        self.tokenizer = AutoTokenizer.from_pretrained(BASE, local_files_only=True, padding_side="left")
        raw = base()
        if train:
            config = LoraConfig(r=16, lora_alpha=32, target_modules=r"layers[.]2[4-7][.]self_attn[.][qv]_proj")
            self.net = get_peft_model(raw, config)
        else:
            self.net = PeftModel.from_pretrained(raw, DEST)
        self.net.eval()
        self.head = torch.nn.Sequential(torch.nn.LayerNorm(1024), torch.nn.Linear(1024,3)).cuda()
        if not train:
            self.head.load_state_dict(torch.load(DEST/"head.pt", map_location="cuda", weights_only=True))

    def encode(self, rows):
        return [(self.tokenizer.encode(x), y + [0.]*(3-len(y)), ev+[0.]*(3-len(ev)),len(y)) for x,y,ev in rows]

    def forward(self, batch):
        width = max(len(b[0]) for b in batch)
        ids = torch.tensor([[self.tokenizer.pad_token_id]*(width-len(b[0]))+b[0] for b in batch], device="cuda")
        hidden = self.net(input_ids=ids, attention_mask=ids.ne(self.tokenizer.pad_token_id).long()).last_hidden_state
        logits = self.head(hidden[:,-1].float())
        counts = torch.tensor([r[3] for r in batch], device="cuda")
        logits = logits.masked_fill(torch.arange(3, device="cuda")[None,:] >= counts[:,None], -1e5)
        target = torch.tensor([r[1] for r in batch], device="cuda")
        return logits, -(target * logits.log_softmax(-1)).sum(-1)


def batches(rows):
    for i in range(0,len(rows),BATCH):
        yield rows[i:i+BATCH]


@torch.no_grad()
def metrics(policy, rows):
    losses, gaps, uniform = [], [], []
    for batch in batches(rows):
        logits, loss = policy.forward(batch)
        losses.extend(loss.tolist())
        for (_,_,values,n), p in zip(batch, logits.softmax(-1).tolist()):
            best = max(values[:n])
            gaps.append((best - sum(a*b for a,b in zip(p,values)))/100)
            uniform.append((best-sum(values[:n])/n)/100)
    return dict(rows=len(losses), cross_entropy=sum(losses)/len(losses),
                gap_bb=sum(gaps)/len(gaps), uniform_gap_bb=sum(uniform)/len(uniform))


def train():
    random.seed(591)
    torch.manual_seed(591)
    torch.set_num_threads(2)
    policy = Policy(train=True)
    def read(split):
        lines = (MODELS/f"lm-{split}.jsonl").read_text().splitlines()
        return policy.encode(map(json.loads,lines))
    rows = read("train")
    val = read("validation")
    opt = torch.optim.AdamW([{"params":[p for p in policy.net.parameters() if p.requires_grad], "lr":.00015},
                             {"params":policy.head.parameters(), "lr":.001}])
    best = float("inf")
    report = {"base":REV,"train":len(rows),"validation":[]}
    replay = []
    for epoch in range(3):
        policy.net.train()
        order = rows + replay
        random.shuffle(order)
        scored = []
        for i,batch in enumerate(batches(order)):
            opt.zero_grad(set_to_none=True)
            _, loss = policy.forward(batch)
            loss.mean().backward()
            torch.nn.utils.clip_grad_norm_([p for group in opt.param_groups for p in group["params"]], 1.)
            opt.step()
            # High divergence from the teacher, excluding the teacher's own entropy.
            y = torch.tensor([r[1] for r in batch], device="cuda")
            kl = loss.detach() + (y*y.clamp_min(1e-9).log()).sum(-1)
            scored.extend(zip(kl.tolist(), batch))
            if i%100==0:
                print(epoch,i,loss.mean().item(),flush=True)
        replay = [r for _,r in sorted(scored,key=lambda p:-p[0])[:len(rows)//10]]
        policy.net.eval()
        result = metrics(policy,val)
        print(result,flush=True)
        report["validation"].append(result)
        if result["cross_entropy"] < best:
            best = result["cross_entropy"]
            policy.net.save_pretrained(DEST, save_embedding_layers=False)
            torch.save(policy.head.state_dict(),DEST/"head.pt")
            report["selected_epoch"] = epoch+1
    selected = Policy()
    report["test"] = metrics(selected,read("test"))
    (DEST/"evaluation.json").write_text(json.dumps(report,indent=2))
    print(report)


if __name__ == "__main__":
    train()
