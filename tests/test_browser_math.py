import shutil

import pytest

from tests.browser_math import run_js


pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Requires Node")


def test_large_source_and_input_stay_off_command_line():
    script = "/*" + "x"*50000 + "*/\nconsole.log(JSON.stringify(testInput));"
    data = {"__proto__": None, "cards": ["As","2h"]*10000,
            "comment": '"); throw Error("data"); //\n' + "\u2665" + "\\end"}
    assert run_js(script, data) == data


def test_failed_checks_keep_node_error():
    with pytest.raises(AssertionError, match="deliberate test failure"):
        run_js('throw Error("deliberate test failure");')

