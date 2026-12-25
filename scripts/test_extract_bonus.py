#!/usr/bin/env python3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from update_countries import extract_bonus  # noqa: E402

assert extract_bonus("Refer A Friend And Get A R100 bonus when they register") is None
assert extract_bonus("Every new player stands a chance to win a reward worth Ksh 5,000 in cash") is None
assert extract_bonus("Win up to KSh 50,000 every week") is None
assert extract_bonus("Welcome offer: get up to R5,000 on your first deposit") == "R5,000"
assert extract_bonus("100% First Deposit Bonus for new customers") == "100% First Deposit"
print("ok")
