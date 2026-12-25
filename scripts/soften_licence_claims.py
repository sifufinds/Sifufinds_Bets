#!/usr/bin/env python3
"""Replace blanket "all these bookmakers are licensed" sentences in the deploy copy.

Writers (human and automated) keep producing them and nothing has verified them.
Runs in CI before the upload archive is built; repo sources are not edited.
Never fails the deploy.

  python3 scripts/soften_licence_claims.py            # report only
  python3 scripts/soften_licence_claims.py --apply --root <deploy copy>
"""
import argparse
import glob
import os
import re

SAFE = "Licence status differs between bookmakers, so check the register of the regulator before depositing."
_IN = r"""(?:[^.!?"<\n\\]|</?(?:strong|em)>)"""
# a whole sentence: from a sentence boundary to its full stop
_START = r"""(?:^|(?<=[.!?] )|(?<=[>"\n])|(?<=\\n))(?P<lead>(?:[-*] |\d+\. )?)"""
_WHO = r"(?:bookmakers|operators|betting sites|betting companies|brands|platforms)"
CLAIM = re.compile(
    _START + r"(?P<body>" + _IN + r"*?(?:"
    r"(?:\b|(?<=\\n))[Aa]ll (?:of )?(?:the |these )?(?:\w+ )?" + _WHO + r"\b" + _IN + r"*?\b[Ll]icen[cs](?:e|ed|es)\b"
    r"|\b(?:are all|all hold|all carry|all have|all possess)\b" + _IN + r"*?\b[Ll]icen[cs](?:e|ed|es)\b"
    r")" + _IN + r"*\.)", re.M)
# advice and caveats are fine; only flat assertions are replaced
ADVICE = re.compile(r"\b(not|no|must|should|need|needs|requires?|check|whether|if|unverified)\b", re.I)


# translated articles: (all, who, licensed, advice to leave alone, replacement)
TRANSLATED = [
    (r"tous|toutes", r"bookmakers|opérateurs|sites|plateformes", r"licenciés?|agréés?|licences?",
     r"doivent|doit|exig\w*|vérifi\w*|pas|non",
     "Le statut de licence varie d'un bookmaker à l'autre : consultez le registre du régulateur avant de déposer."),
    (r"todas las|todos los", r"casas|operadores|sitios|plataformas", r"licenciad[oa]s|licencias?",
     r"debe|deben|exig\w*|verifi\w*|no",
     "La situación de las licencias varía según la casa de apuestas, así que consulte el registro del regulador antes de depositar."),
    (r"todas as|todos os", r"casas|operadores|sites|plataformas", r"licenciad[oa]s|licenças?",
     r"deve|devem|exig\w*|verifi\w*|não",
     "A situação das licenças varia entre casas de apostas, por isso consulte o registo do regulador antes de depositar."),
    (r"alle", r"Buchmacher|Anbieter|Betreiber|Wettanbieter", r"lizenziert\w*|Lizenz\w*",
     r"muss|müssen|prüf\w*|nicht|sicherzu\w*|verlang\w*",
     "Der Lizenzstatus ist je nach Buchmacher verschieden, prüfen Sie daher vor einer Einzahlung das Register der Aufsichtsbehörde."),
    (r"wote|zote", r"wauzaji|wamiliki|kampuni|majukwaa|tovuti", r"leseni",
     r"lazima|hakikisha|angalia|hawana|hazina",
     "Hali ya leseni inatofautiana kati ya kampuni za kubashiri, kwa hivyo angalia rejista ya mdhibiti kabla ya kuweka pesa."),
]
SENTENCE = re.compile(_START + r"(?P<body>" + _IN + r"+\.)", re.M)


def _balanced(s):
    return s.count("<strong>") == s.count("</strong>") and s.count("**") % 2 == 0


def soften(text):
    def swap(m):
        s = m.group("body")
        if ADVICE.search(s) or not _balanced(s):
            return m.group(0)
        return m.group("lead") + SAFE
    text = CLAIM.sub(swap, text)

    def swap_translated(m):
        s = m.group("body")
        for every, who, licensed, advice, safe in TRANSLATED:
            if (re.search(rf"\b(?:{every})\b", s, re.I) and re.search(rf"\b(?:{who})\b", s, re.I)
                    and re.search(rf"\b(?:{licensed})\b", s, re.I)
                    and not re.search(rf"\b(?:{advice})\b", s, re.I) and _balanced(s)):
                return m.group("lead") + safe
        return m.group(0)
    return SENTENCE.sub(swap_translated, text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--root", default=".")
    args = ap.parse_args()
    files = []
    for pattern in ("**/*.html", "blog/*.json", "blog/posts*.js", "*.txt"):
        files += glob.glob(os.path.join(args.root, pattern), recursive=True)
    changed = 0
    for path in files:
        with open(path, encoding="utf-8", errors="surrogateescape") as f:
            old = f.read()
        new = soften(old)
        if new != old:
            changed += 1
            if args.apply:
                with open(path, "w", encoding="utf-8", errors="surrogateescape") as f:
                    f.write(new)
    print(f"licence claims: {changed} files {'softened' if args.apply else 'would change'}")


if __name__ == "__main__":
    main()
