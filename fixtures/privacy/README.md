# Synthetic noninterference pair

`own-view-a.json` and `own-view-b.json` are original, fabricated test records.
They contain no real player logs, identities, platform payloads, or copied engine
code. At the fifth after-event snapshot, seat 0 must receive identical actor
input under `riichi4.conservative-player-view.v1`, despite changed opponent hand
order, concealed draw, archive identity, source metadata, analyses, and future
events. Seat 1's own view must differ. Both records are finite replay prefixes,
not claims of complete hands or full game legality.
