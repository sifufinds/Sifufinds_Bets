#!/usr/bin/env python3
"""Wait until the live site serves a commit that contains SHA.

A publishing commit made by a workflow does not trigger the deploy by itself,
so this starts one and keeps checking the deploy stamp. Exit 1 on timeout.

Usage: wait_live.py SHA [--minutes 75]
"""
import argparse
import subprocess
import sys
import time

from verify_live import direct_stamp, probe_stamps

POLL_SECONDS = 180
REDISPATCH_SECONDS = 1200


def deployed_shas() -> set[str]:
    stamps = [direct_stamp() or ""]
    if not stamps[0]:
        stamps = [s for _, s in probe_stamps()]
    return {s.split()[1] for s in stamps if len(s.split()) == 2}


def contains(published: str, deployed: str) -> bool:
    subprocess.run(["git", "fetch", "-q", "origin", "main"], check=False)
    return subprocess.run(["git", "merge-base", "--is-ancestor", published, deployed],
                          capture_output=True).returncode == 0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("sha")
    parser.add_argument("--minutes", type=int, default=75)
    args = parser.parse_args()
    deadline = time.time() + args.minutes * 60
    dispatched = 0.0
    while time.time() < deadline:
        if any(contains(args.sha, d) for d in deployed_shas()):
            print(f"✅ live: {args.sha}")
            return
        if time.time() - dispatched >= REDISPATCH_SECONDS:
            subprocess.run(["gh", "workflow", "run", "deploy_hostinger.yml"], check=False)
            dispatched = time.time()
        time.sleep(POLL_SECONDS)
    sys.exit(f"✗ {args.sha} is still not live after {args.minutes} minutes")


if __name__ == "__main__":
    main()
