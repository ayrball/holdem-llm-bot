"""Run local browser math with Node, independent of Windows command length limits."""
import json
import subprocess


def run_js(script, data=None, *, timeout=15):
    """Supply testInput as JSON data and read one JSON result from the test script."""
    # Send even long source excerpts through stdin. A JSON string literal keeps
    # fixture text separate from program syntax and preserves keys like __proto__.
    payload = json.dumps(data, allow_nan=False, separators=(",", ":"))
    program = f"const testInput = JSON.parse({json.dumps(payload)});\n{script}\n"
    result = subprocess.run(["node", "-"], input=program, capture_output=True, text=True,
                            encoding="utf8", timeout=timeout)
    if result.returncode:
        raise AssertionError(f"Browser math failed ({result.returncode})\n{result.stderr[-3000:]}")
    return json.loads(result.stdout)

