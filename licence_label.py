"""Python twin of licLabel() in assets/shared.js."""
import datetime
import json
import os
import re

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'licence_register.json'), encoding='utf-8') as _f:
    REGISTERS = json.load(_f)['registers']


def _norm(name):
    return re.sub(r'[^a-z0-9]', '', re.sub(r'\s+ghana$', '', (name or '').lower()))


def label(lic, name, country):
    reg = REGISTERS.get(country)
    if reg and datetime.date.today().isoformat() <= reg['valid_to'] and _norm(name) in {_norm(n) for n in reg['names']}:
        return f"On Ghana Gaming Commission {reg['checked'][:4]} list"
    text = (lic or '').strip()
    if not text or re.search(r'verified|reported', text, re.I):
        return text
    return re.sub(r'\s+Licensed$', ' licence', text, flags=re.I) + ' (unverified)'
