#!/usr/bin/env python3
"""Review queue for scraped bookmaker offers.

  python3 scripts/offers.py list
  python3 scripts/offers.py approve "Odibets Kenya" [--offer "KSh 30 free bet"]
  python3 scripts/offers.py reject "Odibets Kenya"

Approve only after reading the offer on the operator's own page. Approved
offers go to data/countries_live.json and expire from the site after 14 days.
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUEUE = ROOT / "agents" / "python" / "offer_candidates.json"
LIVE = ROOT / "data" / "countries_live.json"


def _load(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _save(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["list", "approve", "reject"])
    ap.add_argument("name", nargs="?")
    ap.add_argument("--offer", help="corrected wording to publish instead of the scraped text")
    args = ap.parse_args()
    queue = _load(QUEUE)
    if args.action == "list":
        for name, c in sorted(queue.items()):
            print(f"{c['status']:<22} {name}: {c['offer']}  ({c['source']})")
        return
    if args.name not in queue:
        ap.error(f"no candidate called {args.name!r}; run 'list'")
    item = queue[args.name]
    if args.action == "approve":
        now = datetime.now(timezone.utc).isoformat()
        live = _load(LIVE)
        live.setdefault("bookmakers", {})[args.name] = {
            "top": args.offer or item["offer"], "url": item["source"],
            "last_verified": now, "status": "live"}
        live["updated"] = now
        _save(LIVE, live)
        item["status"] = "Approved"
    else:
        item["status"] = "Rejected"
    _save(QUEUE, queue)
    print(f"{item['status']}: {args.name}")


if __name__ == "__main__":
    main()
