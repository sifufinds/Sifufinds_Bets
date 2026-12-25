#!/usr/bin/env python3
"""Exit 1 and list anything that needs re-verifying."""
import datetime
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
today = datetime.date.today().isoformat()
due = []

registers = json.loads((ROOT / "data" / "licence_register.json").read_text(encoding="utf-8"))["registers"]
shared = (ROOT / "assets" / "shared.js").read_text(encoding="utf-8")
for code, reg in registers.items():
    if today > reg["valid_to"]:
        due.append(f"{reg['regulator']}: list expired {reg['valid_to']}, cards now show unverified. Check {reg['source']}")
    elif today >= reg["review_by"]:
        due.append(f"{reg['regulator']}: review due {reg['review_by']}. Check {reg['source']}")
    m = re.search(code + r":\{validTo:'([0-9-]+)',names:(\[[^\]]*\])", shared)
    if not m or m.group(1) != reg["valid_to"] or json.loads(m.group(2)) != reg["names"]:
        due.append(f"{code}: LICENCE_REGISTER in assets/shared.js differs from data/licence_register.json")

queue_file = ROOT / "agents" / "python" / "offer_candidates.json"
if queue_file.exists():
    pending = [n for n, c in json.loads(queue_file.read_text(encoding="utf-8")).items()
               if c["status"] == "Verification pending"]
    if pending:
        due.append(f"{len(pending)} offer candidate(s) waiting: python3 scripts/offers.py list")

print("\n".join(f"- {d}" for d in due) or "Nothing due.")
sys.exit(1 if due else 0)
