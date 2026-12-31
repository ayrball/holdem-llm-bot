"""Cache model comparisons for practice. No model runtime is required by the browser."""
import json
import torch
from learning.language import Policy, batches
from learning.corpus import MODELS, prompt


def cache():
    model = Policy()
    bank = json.loads((MODELS/"drills.json").read_text())
    result = {}
    with torch.inference_mode():
        for keys in batches(list(bank)):
            examples = []
            for key in keys:
                d = bank[key]
                x = prompt(d["hole"], d["board"], d["seat"], d["pot"], d["actions"], d["pot_type"]=="3bp200_lab")
                examples.append((x,[0.]*len(d["actions"]),[0.]*len(d["actions"])))
            logits,_ = model.forward(model.encode(examples))
            for key,p in zip(keys,logits.softmax(-1).tolist()):
                actions = bank[key]["actions"]
                result[key] = dict(actions=actions,mix=p[:len(actions)])
    out = MODELS/"drill_predictions.json"
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(result,allow_nan=False))
    tmp.replace(out)
    print(len(result),"cached comparisons")


if __name__=="__main__":
    cache()
