# Synthetic replay negatives

These are original synthetic OMI records with valid structural shapes and seat
references. They intentionally violate the finite replay transition contract:

- `wrong-turn.json`: drawing by the wrong current seat.
- `unheld-tile.json`: removing a known tile absent from a fully known hand.
- `conflicting-settlement.json`: explicit source scores disagree with deltas.
- `unsupported-robbed-kan.json`: a deliberately unsupported robbery transition.
  This fixture is rejected as `unsupported_transition`, without claiming that a
  source game containing a robbery is illegal.

No real player records or upstream engine code are included. These fixtures test
implemented invariants and do not provide a complete Mahjong legality oracle.
