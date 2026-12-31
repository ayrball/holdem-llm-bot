"""Use the parity-tested evaluator with the pinned WizGTO decision code."""
from pathlib import Path
import subprocess
from eval.hunl_rivals import Wiz,WIZ,check


class LocalWiz(Wiz):
    def __init__(self):
        check("wiz",WIZ)
        self.proc=subprocess.Popen(["node",str(Path(__file__).with_suffix(".cjs"))],
                                   text=True,stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        self.reset()

