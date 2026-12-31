#!/usr/bin/env python3
"""Confirm what the live site is serving, despite the CDN country block.

GitHub runners are in the US, which Hostinger's CDN answers with 403, so a plain
curl can never confirm a deploy. Fall back to Globalping (free, no key) probes in
allowed countries. Exit 0 if /deploy-stamp.txt contains EXPECTED, else 1.

Usage: verify_live.py EXPECTED
"""
import json
import sys
import time
import urllib.request

SITE = "sifufinds.com"
STAMP_PATH = "/deploy-stamp.txt"
PROBE_COUNTRIES = ("GB", "ZA", "NG")
API = "https://api.globalping.io/v1/measurements"
TIMEOUT = 20


def _get(url, data=None):
    req = urllib.request.Request(url, data=data, headers={
        "User-Agent": "deploy-verify", "Content-Type": "application/json", "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read().decode("utf-8", "replace")


def direct_stamp():
    try:
        return _get(f"https://{SITE}{STAMP_PATH}?nc={time.time_ns()}").strip()
    except OSError as exc:
        print(f"  direct check unavailable: {exc}")
        return None


def probe_stamps():
    body = {"type": "http", "target": SITE,
            "locations": [{"country": c} for c in PROBE_COUNTRIES],
            "measurementOptions": {"protocol": "HTTPS", "request": {
                "method": "GET", "path": STAMP_PATH, "query": f"nc={time.time_ns()}"}}}
    try:
        mid = json.loads(_get(API, json.dumps(body).encode()))["id"]
        for _ in range(10):
            time.sleep(3)
            result = json.loads(_get(f"{API}/{mid}"))
            if result["status"] != "in-progress":
                break
        return [(r["probe"]["country"], (r["result"].get("rawBody") or "").strip())
                for r in result["results"] if r["result"].get("statusCode") == 200]
    except (OSError, KeyError, ValueError) as exc:
        print(f"  probe check unavailable: {exc}")
        return []


def main():
    if len(sys.argv) != 2 or not sys.argv[1]:
        sys.exit("usage: verify_live.py EXPECTED")
    expected = sys.argv[1]
    if expected in (direct_stamp() or ""):
        print(f"✅ live (direct): {expected}")
        return
    seen = probe_stamps()
    if any(expected in stamp for _, stamp in seen):
        print(f"✅ live (probe): {expected}")
        return
    print(f"✗ not live yet; probes saw {seen or 'nothing'}")
    sys.exit(1)


if __name__ == "__main__":
    main()
