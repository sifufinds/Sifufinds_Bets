#!/usr/bin/env python3
from soften_licence_claims import SAFE, soften

assert soften("All bookmakers listed above hold a licence from the BCLB.") == SAFE
assert soften("Odds vary. In short, all operators are licensed. Bet wisely.") == f"Odds vary. {SAFE} Bet wisely."
assert soften("<p>Bet9ja and 1xBet are all NLRC-licensed.</p>") == f"<p>{SAFE}</p>"
assert soften('"body": "Intro.\\n\\nAll listed operators are Curacao Licensed."') == f'"body": "Intro.\\n\\n{SAFE}"'
assert soften("- All brands here are licensed.") == f"- {SAFE}"
for keep in ("All operators must hold an NLRC licence.",
             "The BCLB requires all licensed operators to offer limits.",
             "SifuFinds compares odds across all licensed operators."):
    assert soften(keep) == keep, keep
assert soften("Tous les bookmakers listés sont licenciés.").startswith("Le statut")
assert soften("Todas las casas de apuestas están licenciadas por la NLRC.").startswith("La situación")
assert soften("Todos os operadores são licenciados.").startswith("A situação")
assert soften("Alle Buchmacher sind von der BCLB lizenziert.").startswith("Der Lizenzstatus")
assert soften("Wauzaji wote wana leseni ya NLRC.").startswith("Hali")
assert soften("Alle Buchmacher müssen lizenziert sein.") == "Alle Buchmacher müssen lizenziert sein."
print("ok")
