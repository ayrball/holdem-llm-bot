"""Use software rendering in private browser checks. Leave the user's browser alone."""

CPU_FLAGS = (
    "--disable-gpu",
    "--disable-gpu-compositing",
    "--disable-accelerated-2d-canvas",
    "--disable-accelerated-video-decode",
    "--disable-webgl",
    "--disable-webgpu",
)


def launch_browser(pw):
    browser = pw.chromium.launch(headless=True, args=list(CPU_FLAGS))
    try:
        session = browser.new_browser_cdp_session()
        status = session.send("SystemInfo.getInfo")["gpu"]["featureStatus"]
        session.detach()
        features = ("2d_canvas", "gpu_compositing", "rasterization", "video_decode",
                    "video_encode", "opengl", "webgl", "webgpu")
        for name in features:
            value = status.get(name, "unknown")
            if not (value.startswith("disabled") or value.endswith("_software")):
                raise RuntimeError(f"Cannot verify software rendering for {name} ({value})")
    except Exception:
        browser.close()
        raise
    return browser
