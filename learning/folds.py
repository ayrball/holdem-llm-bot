"""Project two observational models onto the fold-eligible exercise subset."""
import json
import math
from pathlib import Path
from sources.build import features, NAMES

ROOT = Path(__file__).resolve().parents[1]/"data"


def cache():
    models = ROOT/"models"
    data = json.loads((ROOT/"external/model.json").read_text())
    if data["features"] != NAMES:
        raise ValueError("Mismatched features")
    output = {}
    for key,row in json.loads((models/"drills.json").read_text()).items():
        if "Fold" not in row["actions"]:
            continue
        x = features(dict(hole="".join(row["hole"]), board="".join(row["board"]),
                          position=("BB","SB")[row["seat"]], pot=row["pot"]))
        output[key] = {k:1/(1+math.exp(-math.sumprod(x,w))) for k,w in data["weights"].items()}
    (models/"fold_predictions.json").write_text(json.dumps(output,allow_nan=False))
    print("Fold comparisons",len(output))


if __name__=="__main__":
    cache()
