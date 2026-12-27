"""Mostbet festive offer for Kenya, Ghana and Tanzania (blog boxes + country pages).

Fixtures disappear 90 minutes after kick-off and the whole block after the last
one (no stale matches). Delete this module once the campaign is over.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

GRACE = timedelta(minutes=90)
OFFERS = {
    'KE': ('🇰🇪', 'Kenya', '500% up to 165,000 KES', '350 free spins',
           'We found no listing for Mostbet with Kenya’s gambling regulator.'),
    'GH': ('🇬🇭', 'Ghana', '360% up to 24,000 GHS', '360 free spins',
           'Mostbet is not on the Gaming Commission of Ghana’s published licensed-operators list.'),
    'TZ': ('🇹🇿', 'Tanzania', '365% up to 2,700,000 TZS', '125 free spins',
           'Mostbet is not on the Gaming Board of Tanzania’s published licensed-operators list.'),
}
# (image, link, heading, match line, last kick-off UTC)
ROUNDS = [
    ('2', 'post2', 'One night, one slip: Wed 30 December',
     'Man Utd v Sunderland 19:30 · Fulham v Arsenal 19:30 · Aston Villa v Liverpool 20:15 · Ipswich v Chelsea 20:15 (GMT)',
     datetime(2026, 12, 30, 20, 15, tzinfo=timezone.utc)),
    ('3', 'post3', 'New Year weekend, 1–3 January',
     'Leeds v Everton, Fri 20:00 · Liverpool v Coventry, Sat 15:00 · Man City v Spurs, Sun 16:30 (GMT)',
     datetime(2027, 1, 3, 16, 30, tzinfo=timezone.utc)),
]
LINK = 'https://sifufinds.com/mostbet'
REL = 'target="_blank" rel="noopener noreferrer sponsored"'
BTN = ('display:inline-block;background:#f5b301;color:#111;font-weight:800;'
       'border-radius:8px;padding:10px 18px;text-decoration:none')


def offer_box(code: str) -> str:
    flag, country, offer, spins, note = OFFERS[code]
    return (
        '<aside style="border:2px solid #0A2A6B;border-radius:12px;padding:16px;margin:18px 0;'
        'background:#fff;text-align:center">'
        '<div style="font-size:11px;color:#777;text-transform:uppercase">Sponsored</div>'
        f'<div style="font-weight:800;font-size:18px;color:#0A2A6B">{flag} Mostbet {country}</div>'
        f'<div style="font-weight:800;font-size:16px;color:#111;margin:4px 0">{offer} + {spins}</div>'
        '<div style="font-size:13px;color:#333;margin-bottom:10px">Promo code <strong>SIFUKAI</strong></div>'
        f'<a href="{LINK}" {REL} style="{BTN}">Claim Now →</a>'
        f'<div style="font-size:11px;color:#666;margin-top:10px">{note} '
        '18+ New customers only. T&amp;Cs apply. Gamble responsibly.</div></aside>'
    )


def country_block(code: str, now: datetime | None = None) -> str:
    """Section for a country page; '' for other countries or once all games are over."""
    now = now or datetime.now(timezone.utc)
    live = [r for r in ROUNDS if r[4] + GRACE > now]
    if code not in OFFERS or not live:
        return ''
    cards = ''.join(
        f'<div data-until="{int((ko + GRACE).timestamp() * 1000)}" style="background:#fff;border:1px solid #ddd;'
        'border-radius:12px;overflow:hidden">'
        f'<a href="{LINK}/{post}" {REL}><img src="/assets/social/mostbet-festive/{img}.jpg" '
        f'alt="Mostbet football special: {title}. 18+" width="1080" height="1080" loading="lazy" '
        'style="display:block;width:100%;height:auto"></a>'
        f'<div style="padding:12px"><h3 style="font-size:15px;margin:0 0 6px;color:#111">{title}</h3>'
        f'<p style="font-size:13px;color:#333;margin:0 0 10px">{games}</p>'
        f'<a href="{LINK}/{post}" {REL} style="{BTN}">Bet on these matches</a></div></div>'
        for img, post, title, games, ko in live
    )
    end = int((ROUNDS[-1][4] + GRACE).timestamp() * 1000)
    return f'''<!-- festive-offer:start -->
  <section id="festive-offer" data-until="{end}" aria-labelledby="festive-h" style="margin-bottom:20px">
    <h2 id="festive-h" style="font-size:17px;font-weight:800;color:#111;margin-bottom:9px">Mostbet Festive Football Special</h2>
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px">{cards}</div>
    {offer_box(code)}
    <p style="font-size:13px"><a href="/blog/boxing-day-2026-premier-league-fixtures-mostbet-offer/">Festive fixtures and kick-off times</a></p>
  </section>
  <script>document.querySelectorAll('#festive-offer,#festive-offer [data-until]').forEach(function(e){{if(Date.now()>+e.dataset.until)e.remove()}})</script>
<!-- festive-offer:end -->
'''
