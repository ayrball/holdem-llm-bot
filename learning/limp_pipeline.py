"""Run the isolated, resumable solve stages before CUDA training and audit."""
import json
import subprocess
import sys
import time

from learning.limp_solve import ROOT, pc


def launch(name, *args):
    if (ROOT / "PAUSE").exists():
        raise SystemExit("Paused before "+name)
    print(time.ctime(),name,*args,flush=True)
    subprocess.run([sys.executable,"-u","-m",name,*args],check=True,cwd=pc.ROOT)


def main():
    run = "pilot24"
    report = ROOT / run / "report.json"
    if not json.loads((ROOT / "pilotA/report.json").read_text()).get("complete"):
        raise RuntimeError("Incomplete smoke run")
    launch("learning.limp_solve","--reference")
    launch("learning.limp_solve","--limit","24")
    if not report.exists():
        launch("learning.limp_train","--count","8","--epochs","12","--name",run)
    if not json.loads(report.read_text()).get("complete"):
        raise RuntimeError("Incomplete training. Preserve failed run and use a fresh name.")
    launch("eval.limp_compare","--name",run)
    print("Finished offline pilot. No deployment.",flush=True)


if __name__ == "__main__":
    with pc.writer_lock(ROOT / "preflop"):
        main()

