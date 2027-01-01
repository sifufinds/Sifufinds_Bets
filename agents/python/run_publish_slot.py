#!/usr/bin/env python3
"""Publish one queue slot safely on a CI checkout.

Each attempt starts from a fresh origin/main, so a bot that pushes first only
costs a retry. An article that breaks a deploy gate is marked failed and the
next approved one is tried. If the gates fail even without the article, the
site is at fault and nothing is blamed on the article.

This discards local changes (git reset --hard), so it refuses to run outside CI.

Usage: run_publish_slot.py --slot 1|2|3|due
"due" tries every slot whose time has passed today, so a late or dropped
scheduled run is made up by the next one. An empty slot is reported, not failed.
Exit codes: 0 published or nothing to do, 1 error, 3 slot could not be filled.
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
MAX_ATTEMPTS = 6
UNFILLED = 3
SLOT_HOURS = {1: 7, 2: 12, 3: 17}  # UTC
SITE_PATHS = ("agents/content_queue", "blog", "assets/og", "sitemap*.xml")
BUILD = (
    "gen_blog_post_pages.py",
    "scripts/heal_blog_gates.py",
    "gen_sitemap.py",
    "scripts/validate_site.py",
    "scripts/audit_titles.py",
    "scripts/check_indexability.py",
    "scripts/seo_check.py",
    "scripts/compliance_check.py",
    "scripts/check_country_count.py",
)


def due_slots(at: datetime) -> list[int]:
    return [slot for slot, hour in SLOT_HOURS.items() if at.hour >= hour]


def run_due(runner, slots: list[int]) -> tuple[int, str, list[str], list[int]]:
    """Returns (exit code, last published sha or '', failed ids, unfilled slots)."""
    sha, failed, unfilled = "", [], []
    for slot in slots:
        code, published, bad = runner.run(slot)
        sha, failed = published or sha, failed + bad
        if code == UNFILLED:
            unfilled.append(slot)
        elif code:
            return code, sha, failed, unfilled
    return 0, sha, failed, unfilled


class Runner:
    def __init__(self, root: Path = REPO_ROOT, build=BUILD):
        self.root, self.build = root, build

    def git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=self.root, check=check, text=True, capture_output=True)

    def queue(self, *args: str) -> int:
        script = self.root / "agents" / "python" / "publish_queue.py"
        return subprocess.run([sys.executable, str(script), *args], cwd=self.root).returncode

    def statuses(self) -> dict[str, str]:
        folder = self.root / "agents" / "content_queue" / "items"
        return {p.stem: json.loads(p.read_text(encoding="utf-8"))["status"] for p in folder.glob("*.json")}

    def fresh_main(self) -> None:
        self.git("fetch", "-q", "origin", "main")
        self.git("reset", "-q", "--hard", "origin/main")
        self.git("clean", "-qfd", "--", "blog", "assets/og", "agents/content_queue")

    def gates_pass(self) -> bool:
        return all(subprocess.run([sys.executable, s], cwd=self.root).returncode == 0 for s in self.build)

    def posts_changed(self) -> bool:
        return self.git("diff", "--quiet", "--", "blog/posts.json", check=False).returncode != 0

    def commit_and_push(self, message: str) -> bool:
        for path in SITE_PATHS:
            self.git("add", "-A", "--", path, check=False)
        if self.git("diff", "--cached", "--quiet", check=False).returncode == 0:
            return True
        self.git("commit", "-qm", message)
        return self.git("push", "-q", "origin", "HEAD:main", check=False).returncode == 0

    def run(self, slot: int) -> tuple[int, str, list[str]]:
        """Returns (exit code, published commit sha or '', ids marked failed)."""
        failed: list[str] = []
        for attempt in range(1, MAX_ATTEMPTS + 1):
            print(f"── attempt {attempt} ──", flush=True)
            self.fresh_main()
            before = self.statuses()
            code = self.queue("publish", "--slot", str(slot))
            after = self.statuses()
            changed = {i: s for i, s in after.items() if before.get(i) != s}
            newly_failed = [i for i, s in changed.items() if s == "failed"]
            published = [i for i, s in changed.items() if s == "published"]
            has_post = self.posts_changed()

            if has_post and not self.gates_pass():
                self.fresh_main()
                if not self.gates_pass():
                    print("site gates fail without the article: fix the site first")
                    return 1, "", failed
                for item_id in published:
                    self.queue("fail", item_id, "--reason", "breaks a deploy gate")
                    failed.append(item_id)
                self.commit_and_push("content: park an article that fails deploy gates")
                continue

            if code not in (0, UNFILLED):
                return 1, "", failed
            if not self.commit_and_push("content: publishing queue update"):
                print("push rejected, retrying from the new main")
                continue
            failed += newly_failed
            sha = self.git("rev-parse", "HEAD").stdout.strip() if has_post else ""
            return code, sha, failed
        print("gave up after repeated conflicts or failures")
        return 1, "", failed


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--slot", choices=("1", "2", "3", "due"), required=True)
    slot = parser.parse_args().slot
    if not os.getenv("CI"):
        sys.exit("refusing to run outside CI: this resets the working copy")
    unfilled: list[int] = []
    if slot == "due":
        code, sha, failed, unfilled = run_due(Runner(), due_slots(datetime.now(timezone.utc)))
    else:
        code, sha, failed = Runner().run(int(slot))
    if os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.write(f"published_sha={sha}\nfailed_items={' '.join(failed)}\n"
                      f"unfilled={' '.join(map(str, unfilled))}\n")
    sys.exit(code)


if __name__ == "__main__":
    main()
