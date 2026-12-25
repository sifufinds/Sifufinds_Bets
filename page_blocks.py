"""Shared blocks for the country page generators: real listing counts and
contextual "keep exploring" links (only to pages that exist in the repo)."""
import json
import os
import re

import prerender_bookmakers

BASE = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(BASE, 'data', 'hidden_brands.json'), encoding='utf-8') as _f:
    _data = json.load(_f)
_HIDDEN = [p for b in _data['brands'] for p in b.get('patterns', [])]
_HIDDEN_RE = re.compile(r'(?<![A-Za-z0-9])(?:' + '|'.join(_HIDDEN) + r')(?![A-Za-z])', re.I)

# payment-method keyword -> existing guide directory under betting/
_PAY_GUIDES = [
    ('m-pesa', 'mpesa-betting-sites', 'M-Pesa betting guide'),
    ('mtn', 'mtn-momo-betting-sites', 'MTN MoMo betting guide'),
    ('airtel', 'airtel-money-betting', 'Airtel Money betting guide'),
    ('opay', 'opay-betting-sites', 'OPay betting guide'),
    ('orange', 'orange-money-betting', 'Orange Money betting guide'),
    ('vodacom', 'vodacom-betting-sites', 'Vodacom betting guide'),
    ('ecocash', 'ecocash-betting', 'EcoCash betting guide'),
    ('telebirr', 'telebirr-betting', 'Telebirr betting guide'),
    ('bank', 'bank-transfer-betting', 'Bank transfer betting guide'),
    ('eft', 'bank-transfer-betting', 'Bank transfer betting guide'),
]


def listed_count(code, fallback=0):
    """Number of bookmakers the page actually lists (hidden brands excluded)."""
    books = prerender_bookmakers._books().get(code) or []
    n = sum(1 for b in books if not _HIDDEN_RE.search(f"{b.get('name', '')} {b.get('url', '')}"))
    return n or fallback


def _links(items):
    return ''.join(f'<a class="pay-chip" href="../{href}">{label}</a>' for href, label in items
                   if os.path.isfile(os.path.join(BASE, href, 'index.html')))


def related_block(name, slug, payments, sibling):
    """sibling is ('best-bonus-in-' | 'best-betting-in-', link label) or None."""
    pay, seen = [], set()
    for method in payments:
        for key, folder, label in _PAY_GUIDES:
            if key in method.lower() and folder not in seen:
                seen.add(folder)
                pay.append((f'betting/{folder}/', label))
    local = [(f'{sibling[0]}{slug}/', sibling[1])] if sibling else []
    groups = [
        (f'{name}', local + [('sports/', 'African sports hub'), ('leagues/', 'Fixtures and league tables'), ('tips/', 'Match previews and tips')]),
        ('Payments', pay + [('guides/how-to-withdraw-betting-winnings/', 'How withdrawals work')]),
        ('Calculators', [('tools/free-bet-calculator/', 'Free bet and returns calculator'),
                         ('tools/odds-calculator/', 'Odds converter'),
                         ('tools/parlay-calculator/', 'Accumulator calculator')]),
        ('Learn', [('guides/what-is-accumulator-betting/', 'Accumulators explained'),
                   ('guides/how-to-bet-on-football/', 'How football betting works'),
                   ('guides/responsible-gambling/', 'Responsible gambling')]),
    ]
    out = [f'  <div class="cbox2">\n    <h2>Keep Exploring: Betting in {name}</h2>']
    for title, items in groups:
        links = _links(items)
        if links:
            out.append(f'    <div class="sec-lbl" style="margin-top:10px">{title}</div>\n    <div class="pay-grid">{links}</div>')
    out.append('  </div>\n')
    return '\n'.join(out)
