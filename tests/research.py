"""Dependencies of the frozen paired-match runner, separate from the playable app."""
from pathlib import Path

import pytest


def require_match_runtime(*, module=False):
    pytest.importorskip("torch", reason="The paired-match runner requires PyTorch")
    # The pinned runner loads this board exclusion list at import time.
    plan = Path(__file__).resolve().parents[1]/"data/candidates/limp01/boards.json"
    if not plan.is_file():
        pytest.skip("The frozen match runner needs the local pilot board list", allow_module_level=module)

