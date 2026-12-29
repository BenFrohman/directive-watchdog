#!/usr/bin/env python3
"""Write a CI test report from pytest JUnit XML and fail on unsuccessful tests."""
import json
import os
import platform
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

xml_path, out_path = sys.argv[1:]
root = ET.parse(xml_path).getroot()
suites = [root] if root.tag == "testsuite" else list(root.findall("testsuite"))
counts = {k: sum(int(s.get(k, "0")) for s in suites)
          for k in ("tests", "failures", "errors", "skipped")}
report = {
    "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
    "python": platform.python_version(),
    "run_id": os.environ.get("GITHUB_RUN_ID"),
    "counts": counts,
}
Path(out_path).parent.mkdir(parents=True, exist_ok=True)
Path(out_path).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report, indent=2))
if counts["tests"] == 0 or any(counts[k] for k in ("failures", "errors", "skipped")):
    sys.exit(1)
