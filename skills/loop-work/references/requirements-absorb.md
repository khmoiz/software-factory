# Absorbing a requirement comment into a packet

A comment whose first line starts OWNER / CTO REQUIRED / REQUIRED is a requirement. `loop release` and the G2 complete gate refuse the card until a newer packet absorbs it. A packet absorbs it only with `"absorbs": [<comment id>]` or the id as a word in its `note`; adding a matching decision is not enough. Post the next revision with `absorbs`, then check that `loop next <card>` shows `execute`. Do not start CTO comments with OWNER unless you mean to add a requirement.
