"""Python twin of licLabel() in assets/shared.js."""
import datetime
import json
import os
import re

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'licence_register.json'), encoding='utf-8') as _f:
    REGISTERS = json.load(_f)['registers']


def _norm(name):
    return re.sub(r'[^a-z0-9]', '', re.sub(r'\s+(ghana|nigeria|tanzania)$', '', (name or '').lower()))


def label(lic, name, country):
    reg = REGISTERS.get(country)
    today = datetime.date.today().isoformat()
    hit = reg and next((n for n in reg['names'] if _norm(n) == _norm(name)), None)
    if hit and today <= min(reg['valid_to'], reg.get('ends', {}).get(hit, reg['valid_to'])):
        return reg.get('label') or f"On Ghana Gaming Commission {reg['checked'][:4]} list"
    text = (lic or '').strip()
    if not text or re.search(r'verified|reported', text, re.I):
        return text
    return re.sub(r'\s+Licensed$', ' licence', text, flags=re.I) + ' (unverified)'
