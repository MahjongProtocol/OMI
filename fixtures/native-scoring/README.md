# Native scoring interoperability fixtures

Synthetic data, CC0-1.0. These cases are not actual player logs or certification
of a tournament ruleset. Both complete requests are closed East-seat/East-round
riichi ron on `7s`, with exposed and actual ura indicators `8p` that award no
bonus, zero counters, and complete explicit conditions.

The hand is `222m444p123567s11z`. Its two concealed simple triplets each add 4 fu.
The closed-ron base is 20 plus 10. The two request profiles differ in the
declared value of the double-wind East pair:

- `fu2-request.json`: 20 + 10 + 4 + 4 + 2 = 40; one han gives base points 320,
  and dealer ron rounds six times 320 upward to 2,000.
- `fu4-request.json`: 20 + 10 + 4 + 4 + 4 = 42, rounded to 50; one han gives base
  points 400 and dealer ron pays 2,400.

The matching expected files include canonical award identities and the actual
captured winning interpretation, component subjects and rounding. They retain
native evidence independently; before-policy native fu is not claimed to be
the stock engine's complete result for a different interpretation or ruleset.

The expected values have explicit arithmetic grounds. Other native engine
details in these snapshots are reference-provider evidence, not an independent
second scorer. Labels and translations belong in separate catalog lookups and
do not determine either identity or value.
