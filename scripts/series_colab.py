"""Bundle only solver examples and the three frozen starting networks."""
from hashlib import sha256
import json
from pathlib import Path
import shutil
import zipfile

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT/"data/models"
JOB = ROOT/"data/candidates/series01"
INPUT = JOB/"input"
DIST = ROOT/"dist"


def build():
    weights = json.loads((MODELS/"ensemble.json").read_text())["weights"]
    for name in ("strategy.pt","challenger.pt","refined.pt"):
        file = MODELS/name
        if sha256(file.read_bytes()).hexdigest()!=weights[name]:
            raise ValueError("Unexpected production checkpoint")
        shutil.copyfile(file, INPUT/name)
    for part in ("train.npz","validation.npz"):
        weights[part] = sha256((INPUT/part).read_bytes()).hexdigest()
    (INPUT/"hashes.json").write_text(json.dumps(weights,indent=2))
    DIST.mkdir(exist_ok=True)
    archive = DIST/"Riverlab-Training-Free.zip"
    with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for name in (*weights,"hashes.json"):
            z.write(INPUT/name,f"input/{name}")
        for name in ("strategy.py","series_train.py","challenge.py"):
            z.write(ROOT/"learning"/name,"learning/"+name)
        z.writestr("learning/__init__.py","")
        z.write(ROOT/"NOTICE","NOTICE")
        z.write(ROOT/"licenses/GTOpen-Apache-2.0.txt","licenses/GTOpen-Apache-2.0.txt")
    digest=sha256(archive.read_bytes()).hexdigest()
    nb=dict(nbformat=4,nbformat_minor=5,metadata=dict(accelerator="GPU",colab=dict(gpuType="T4"),
        kernelspec=dict(display_name="Python 3",name="python3",language="python")),cells=[])
    def add(key,source,kind="code"):
        cell=dict(id=key,cell_type=kind,metadata={},source=source.splitlines(True))
        if kind=="code":
            cell.update(execution_count=None,outputs=[])
        nb["cells"].append(cell)
    add("intro","""# Riverlab | Train a separate poker strategy

1. Select a free T4 GPU if available. Otherwise, select CPU.
2. Use the standard runtime. This job needs no paid upgrade.
3. Run each cell and select Riverlab-Training-Free.zip at the prompt.
4. Save the result archive before the runtime disconnects.

This notebook trains three rounds on solver decisions. Each round repeats the hardest 10% of training examples.
The report compares action frequencies and expected chip losses on separate boards.
The runtime receives solver examples and starting weights. No human hand logs or live match records enter training.
The notebook leaves your desktop matches and active model unchanged.
""","markdown")
    add("runtime",'''import hashlib, io, json, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path
import torch
print(torch.cuda.get_device_name(0) if torch.cuda.is_available() else "Training on CPU")
''')
    add("inputs",'''from google.colab import files
uploaded = files.upload()
if len(uploaded) != 1:
    raise ValueError("Select one input archive.")
payload = next(iter(uploaded.values()))
if hashlib.sha256(payload).hexdigest() != "DIGEST":
    raise ValueError("Select the matching Riverlab-Training-Free.zip file.")
job = Path(tempfile.mkdtemp(prefix="riverlab-"))
with zipfile.ZipFile(io.BytesIO(payload)) as archive:
    archive.extractall(job)
del payload, uploaded
'''.replace("DIGEST",digest))
    add("training",'''subprocess.run([sys.executable, "-u", "-m", "learning.series_train", "input", "candidate"],
               cwd=job, check=True)
report = json.loads((job/"candidate/report.json").read_text())
print("Training rows",report["train_rows"],"Validation rows",report["validation_rows"])
for r in report["rounds"]:
    gap, distance = r["after"]
    print(f"Round {r['round']}   Value gap {gap:.3%} of pot   Action error {distance:.3%}   Passed {r['passes']}")
''')
    add("save",'''result = shutil.make_archive(str(job/"Riverlab-candidate"), "zip", job/"candidate")
files.download(result)
''')
    out = DIST/"Riverlab-Training-Free.ipynb"
    out.write_text(json.dumps(nb,indent=1),encoding="utf8")
    return archive,out


if __name__=="__main__":
    print(build())
