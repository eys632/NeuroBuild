"""Headless interaction checks on a private copy. No listening port or web server."""
import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import HERE, LAB, digest, private


def browser(chrome, root, width, height, source, action):
    temp = str(root)
    env = dict(os.environ, TEMP=temp, TMP=temp)
    cmd = [str(chrome), "--headless", "--disable-gpu", "--disable-background-networking",
           "--disable-sync", "--disable-component-update", "--disable-breakpad",
           "--disable-extensions", "--no-first-run", "--no-default-browser-check",
           "--disable-default-apps", "--host-resolver-rules=MAP * ~NOTFOUND",
           "--disable-features=OptimizationHints,MediaRouter", "--force-device-scale-factor=1",
           "--user-data-dir="+str(root / "chromium"), "--window-size="+str(width)+","+str(height),
           action, source.as_uri()]
    cp = subprocess.run(cmd, env=env, cwd=root, capture_output=True, timeout=90, check=True,
                        creationflags=subprocess.CREATE_NO_WINDOW)
    return cp.stdout.decode("utf-8")


def check(source, root, chrome):
    if not root.is_relative_to((LAB / "viewer-test").resolve()):
        raise ValueError("write browser checks under the private W2 viewer-test directory")
    root.mkdir(parents=True, exist_ok=False)
    raw = source.read_bytes()
    page = raw.decode()
    script = (HERE / "browser.js").read_text(encoding="utf-8")
    checked = page.replace("script-src ", "script-src 'sha256-"+digest(script)+"' ", 1)
    checked = checked.replace("</body>", "<script>"+script+"</script></body>", 1)
    copy = root / "check.html"
    copy.write_bytes(checked.encode())
    result = dict(sha256=hashlib.sha256(raw).hexdigest(), tests=[])
    for width, height in ((1440, 1280), (540, 1100)):
        dom = browser(chrome, root, width, height, copy, "--dump-dom")
        found = re.search(r'<output id="check">([^<]+)</output>', dom)
        if not found:
            raise RuntimeError("browser returned no test marker")
        test = json.loads(html.unescape(found.group(1)))
        print(test, flush=True)
        if not test["ok"] or test["comparisons"] != 4896:
            raise RuntimeError("browser check failed")
        screenshot = root / f"review-{width}.png"
        browser(chrome, root, width, height, source, "--screenshot="+str(screenshot))
        image = screenshot.read_bytes()
        if image[:8] != b"\x89PNG\r\n\x1a\n":
            raise RuntimeError("browser did not produce a screenshot")
        result["tests"].append(dict(**test, screenshot_sha256=hashlib.sha256(image).hexdigest()))
    (root / "checks.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source")
    parser.add_argument("new_directory")
    parser.add_argument("--browser", type=Path,
                        default=Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe")
    args = parser.parse_args()
    check(private(args.source), private(args.new_directory), args.browser.resolve(strict=True))
