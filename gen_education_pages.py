#!/usr/bin/env python3
"""Education guides and the sports hub. Plain evergreen content: no fixtures,
results, odds or operator claims are invented here."""
import json
import os
import re

from seo_meta import current_month_year

BASE = os.path.dirname(os.path.abspath(__file__))
DOMAIN = 'https://sifufinds.com'
BB = 'https://bettingbrainiac.com/blog-post/?post='


def table(head, rows):
    h = ''.join(f'<th>{c}</th>' for c in head)
    r = ''.join('<tr>' + ''.join(f'<td>{c}</td>' for c in row) + '</tr>' for row in rows)
    return f'<div style="overflow-x:auto"><table class="cmp-table"><thead><tr>{h}</tr></thead><tbody>{r}</tbody></table></div>'


def section(title, body):
    return f'<div class="cbox2"><h2>{title}</h2>{body}</div>'


GUIDES = [
    {'slug': 'guides/decimal-odds-explained', 'title': 'Decimal Odds Explained | SifuFinds',
     'h1': 'Decimal Odds Explained',
     'desc': 'How decimal odds work, how to work out returns and profit, and what implied probability tells you. With local currency examples. 18+.',
     'intro': 'Decimal odds show your total return for each unit staked, including the stake. A KSh 100 bet at 2.50 returns KSh 250 if it wins: KSh 150 profit plus your KSh 100.',
     'sections': [
         ('The calculation', '<p>Return = stake × odds. Profit = return − stake. The same arithmetic works in naira, cedis, shillings or rand.</p>' +
          table(['Stake', 'Odds', 'Return', 'Profit'], [['₦1,000', '1.50', '₦1,500', '₦500'], ['GH₵20', '2.00', 'GH₵40', 'GH₵20'], ['KSh 100', '2.50', 'KSh 250', 'KSh 150'], ['R50', '4.00', 'R200', 'R150']])),
         ('Implied probability', '<p>Divide 100 by the odds. Odds of 2.00 suggest a 50% chance and odds of 4.00 suggest 25%. Add up the percentages for every outcome in a market and you will usually get more than 100%. The extra is the bookmaker margin.</p>'),
         ('Shorter and longer prices', '<p>Low odds pay less because the bookmaker rates the outcome as likely. It can still lose. High odds pay more and lose more often.</p>')],
     'faqs': [('What does odds of 1.50 mean?', 'A winning bet returns 1.5 times the stake, so 1,000 returns 1,500.'),
              ('Is the stake included in decimal odds?', 'Yes for normal cash bets. Free bets usually exclude the stake from the return.'),
              ('Why do two bookmakers show different odds?', 'Each sets its own margin and view of the market, and prices move as money comes in.')],
     'bb': ('how-to-read-football-betting-odds-fractional-decimal-explained', 'how fractional and decimal prices compare')},
    {'slug': 'guides/free-bets-and-wagering-requirements', 'title': 'Free Bets and Wagering Explained | SifuFinds',
     'h1': 'Free Bets and Wagering Requirements',
     'desc': 'What free bets are worth, how wagering requirements work and which bonus terms to check before you deposit. 18+ only.',
     'intro': 'A free bet is usually worth less than its face value, and a deposit bonus usually has to be staked several times before you can withdraw it. Read the terms first.',
     'sections': [
         ('Stake not returned', '<p>With most free bets only the winnings are paid. A GH₵10 free bet at 3.00 pays GH₵20, not GH₵30.</p>'),
         ('Wagering requirements', '<p>A 5x requirement on a ₦2,000 bonus means ₦10,000 in qualifying bets. Some offers count the deposit too, which raises the total a great deal.</p>' +
          table(['Term', 'What to check'], [['Minimum odds', 'Bets below it do not count'], ['Expiry', 'Unused bonus is removed'], ['Eligible markets', 'Some bet types are excluded'], ['Maximum winnings', 'A cap on what a bonus can pay'], ['Withdrawal rules', 'Withdrawing early can cancel the bonus']])),
         ('Should you take it?', '<p>Only if you would have placed those bets anyway with money you can afford to lose. You can decline a bonus at most operators.</p>')],
     'faqs': [('Can I withdraw a free bet?', 'Normally not. You bet with it and can withdraw winnings subject to the terms.'),
              ('What happens if I miss the expiry date?', 'The bonus, and often any winnings from it, is removed.'),
              ('Does a bigger bonus mean a better offer?', 'No. A small bonus with light conditions can be worth more than a large one you are unlikely to clear.')],
     'bb': ('betting-offer-terms-wagering-requirements-min-odds-football-explained', 'a closer look at offer terms')},
    {'slug': 'guides/deposits-and-withdrawals', 'title': 'Betting Deposits and Withdrawals | SifuFinds',
     'h1': 'Deposits and Withdrawals',
     'desc': 'How to deposit and withdraw at betting sites in Africa, why withdrawals get delayed and how to avoid common problems. 18+.',
     'intro': 'Most withdrawal delays come from account checks. Use your own payment account, make the name match your ID and verify your account before you need the money.',
     'sections': [
         ('Common methods', table(['Region', 'Examples', 'Check'], [['East Africa', 'M-Pesa, Airtel Money', 'Registered number matches your account'], ['West Africa', 'MTN MoMo, OPay, PalmPay, bank transfer', 'Name matches your ID'], ['Southern Africa', 'EFT, instant EFT, cards', 'Proof of address may be needed'], ['North Africa', 'Cards and bank methods', 'Local rules on gambling payments']]) +
          '<p>These are examples. Support differs by operator, so check the cashier before depositing.</p>'),
         ('Why a withdrawal stalls', '<ul><li>Identity documents not yet approved</li><li>Name on the wallet differs from the account</li><li>Wagering requirement on a bonus not met</li><li>Operator asks you to withdraw by the method you deposited with</li></ul>'),
         ('If money is missing', '<p>Keep the transaction reference and contact the operator first. If it is not resolved, complain to the regulator that licensed the operator. An unlicensed operator gives you no such route.</p>')],
     'faqs': [('How long do withdrawals take?', 'It depends on the operator, method and checks. Treat advertised times as best cases.'),
              ('Can I withdraw to someone else’s wallet?', 'Usually not, and trying can get the account restricted.'),
              ('Are there fees?', 'Some operators or wallets charge them. Check both before you confirm.')],
     'bb': ('responsible-gambling-tools-deposit-limits-time-outs-self-exclusion', 'setting a deposit limit')},
    {'slug': 'guides/how-to-compare-bookmakers', 'title': 'How to Compare Bookmakers | SifuFinds',
     'h1': 'How to Compare Bookmakers',
     'desc': 'A checklist for comparing bookmakers: licence, payments, minimum deposit, odds, bonus terms and support. 18+ only.',
     'intro': 'Check the licence first, then whether you can pay in and out with your own method, then prices and bonus terms. The size of a welcome offer should come last.',
     'sections': [
         ('The checklist', table(['Order', 'Question'], [['1', 'Is it on your regulator’s current register?'], ['2', 'Does it take your payment method for deposits and withdrawals?'], ['3', 'Can you afford the minimum deposit and withdrawal?'], ['4', 'How do its odds compare on matches you follow?'], ['5', 'What are the bonus conditions?'], ['6', 'How do you reach support?'], ['7', 'Does it offer limits and self-exclusion?']])),
         ('Using the comparison tool', '<p>On a <a href="../../countries/">country page</a>, tick Compare on up to three bookmakers. Anything marked “Not yet verified” is something we have not confirmed, so check it yourself.</p>')],
     'faqs': [('How do I check a licence?', 'Look for the licence number on the operator site, then find the same name on the regulator’s register.'),
              ('Is an offshore licence enough?', 'It is not the same as a local licence, and your local regulator may not be able to help in a dispute.'),
              ('Should I use more than one bookmaker?', 'Some people do to compare prices. It also makes spending harder to track, so set limits on each.')],
     'bb': ('football-betting-price-comparison-why-odds-differ-between-bookmakers', 'why prices differ between bookmakers')},
    {'slug': 'guides/betting-terms', 'title': 'Betting Terms Glossary | SifuFinds',
     'h1': 'Betting Terms Glossary',
     'desc': 'Plain English meanings of common betting words: accumulator, stake, odds, cash out, handicap, void and more. 18+ only.',
     'intro': 'These are the words you will meet most often on a bet slip or in bonus terms.',
     'sections': [('Glossary', table(['Term', 'Meaning'], [['Accumulator', 'Several selections in one bet; all must win'], ['Stake', 'The money you bet'], ['Return', 'Stake multiplied by decimal odds'], ['Cash out', 'Settling early for an amount the bookmaker offers'], ['Handicap', 'A head start or deficit applied to one side'], ['Over/Under', 'Whether a total is above or below a line'], ['BTTS', 'Both teams to score'], ['Void', 'A bet cancelled with the stake refunded'], ['Margin', 'The bookmaker’s edge built into the odds'], ['Turnover', 'Total amount staked']]))],
     'faqs': [('What is a single?', 'A bet on one selection.'), ('What happens to an accumulator if one leg is void?', 'It is usually recalculated without that leg.'), ('Does draw no bet refund a draw?', 'Yes, the stake is normally returned.')],
     'bb': ('football-betting-glossary-common-terms-explained', 'a longer glossary')},
]


def hub():
    src = open(os.path.join(BASE, 'assets', 'shared.js'), encoding='utf-8').read()
    rows = []
    for name, lg in re.findall(r"^\s*[A-Z]{2}:\{name:'([^']+)'.*?leagues:\[([^\]]*)\]", src, re.M):
        items = re.findall(r"'([^']+)'", lg)
        slug = name.lower().replace(' ', '-')
        if items and os.path.isfile(os.path.join(BASE, f'best-betting-in-{slug}', 'index.html')):
            rows.append([f'<a href="../best-betting-in-{slug}/">{name}</a>', ', '.join(items[:4])])
    links = lambda pairs: '<div class="pay-grid">' + ''.join(f'<a class="pay-chip" href="../{h}">{t}</a>' for h, t in pairs) + '</div>'
    return {'slug': 'sports', 'title': 'African Sports Hub: Fixtures and Tables | SifuFinds',
            'h1': 'African Sports Hub',
            'desc': 'African football and international competitions: fixtures, league tables, match previews and the leagues followed in each country.',
            'intro': 'Start here for AFCON, CAF club competitions, African domestic leagues and the European competitions that African fans follow.',
            'sections': [('Fixtures, tables and previews', links([('leagues/', 'Fixtures and league tables'), ('tips/', 'Match previews and tips'), ('odds/', 'Odds'), ('betting/football-betting/', 'Football betting guide')])),
                         ('Competitions we follow', table(['Level', 'Competitions'], [['National teams', 'AFCON, WAFCON, World Cup qualifiers'], ['African clubs', 'CAF Champions League, CAF Confederation Cup'], ['Europe', 'Premier League, Champions League, La Liga']])),
                         ('Leagues by country', table(['Country', 'Popular competitions'], rows)),
                         ('Before you bet on a match', links([('guides/decimal-odds-explained/', 'Decimal odds'), ('tools/free-bet-calculator/', 'Returns calculator'), ('guides/responsible-gambling/', 'Responsible gambling')]))],
            'faqs': [], 'bb': None}


def render(p):
    depth = p['slug'].count('/') + 1
    up = '../' * depth
    url = f"{DOMAIN}/{p['slug']}/"
    graph = [{'@type': 'WebPage', 'name': p['h1'], 'url': url, 'description': p['desc']}]
    if p['faqs']:
        graph.append({'@type': 'FAQPage', 'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in p['faqs']]})
    body = ''.join(section(t, b) for t, b in p['sections'])
    if p['faqs']:
        body += section('FAQ', ''.join(f'<h3 style="font-size:14px;margin:12px 0 4px">{q}</h3><p>{a}</p>' for q, a in p['faqs']))
    if p['slug'].startswith('guides/'):
        more = ''.join(f'<a class="pay-chip" href="{up}{g["slug"]}/">{g["h1"]}</a>' for g in GUIDES if g['slug'] != p['slug'])
        body += section('Read next', f'<div class="pay-grid">{more}<a class="pay-chip" href="{up}countries/">Bookmakers in your country</a><a class="pay-chip" href="{up}tools/free-bet-calculator/">Free bet calculator</a></div>'
                        f'<p style="margin-top:10px">Further reading at Betting Brainiac: <a href="{BB}{p["bb"][0]}" rel="noopener" target="_blank">{p["bb"][1]}</a>. See also their list of <a href="https://bettingbrainiac.com/african-betting-sites/" rel="noopener" target="_blank">African betting sites</a>.</p>')
    if up == '../':
        body = body.replace('href="../../', 'href="../')
    ld = json.dumps({'@context': 'https://schema.org', '@graph': graph}, ensure_ascii=False)
    return f'''<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{p['title']}</title>
<meta name="description" content="{p['desc']}">
<meta name="robots" content="index, follow, max-snippet:-1, max-image-preview:large">
<link rel="canonical" href="{url}">
<meta property="og:title" content="{p['title']}">
<meta property="og:description" content="{p['desc']}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{DOMAIN}/assets/og-image.png">
<link rel="icon" type="image/x-icon" href="/favicon.ico?v=3">
<script type="application/ld+json">{ld}</script>
<link rel="stylesheet" href="{up}assets/shared.css?v=18">
<style>.pay-grid{{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}}.pay-chip{{background:#f5f5f5;border:1px solid #e0e0e0;border-radius:5px;padding:4px 10px;font-size:12px}}.cbox2 ul{{padding-left:18px;font-size:13px;color:#555;line-height:1.75}}.footer-bar{{background:#0a3d1e;color:#fff;text-align:center;padding:18px;font-size:12px;margin-top:16px}}</style>
</head>
<body>
<div class="tbar"><div class="tbar-l"><a href="{up}">🏠 Home</a><a href="{up}countries/">🌍 Africa</a><a href="{up}responsible/">Responsible Gambling</a></div></div>
<nav class="mnav"><div class="mnav-in">
<a class="logo" href="{up}"><img src="{up}assets/icon.png" width="38" height="38" alt="SifuFinds logo" style="display:block;object-fit:contain">SifuFinds</a>
<div class="ntabs"><a class="nt" href="{up}">⭐ Best Bonuses</a><a class="nt" href="{up}tips/">💡 Tips</a><a class="nt" href="{up}leagues/">⚽ Leagues</a><a class="nt" href="{up}countries/">🌍 Countries</a><a class="nt" href="{up}guides/">📘 Guides</a><a class="nt" href="{up}blog/">📰 Blog</a></div>
</div></nav>
<div class="hero"><div class="wrap"><h1>{p['h1']}</h1><p>{p['intro']}</p></div></div>
<div class="sec-bg"><div class="wrap">{body}
<div class="resp">⚠️ Gambling involves risk. Only bet what you can afford to lose. 18+ only. BeGambleAware.org</div>
</div></div>
<div class="footer-bar">SifuFinds · Updated {current_month_year()} · 18+ only</div>
<script src="{up}assets/shared.js?v=49"></script>
</body>
</html>
'''


if __name__ == '__main__':
    for page in GUIDES + [hub()]:
        out = os.path.join(BASE, page['slug'])
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, 'index.html'), 'w', encoding='utf-8') as f:
            f.write(render(page))
        print('wrote', page['slug'])
