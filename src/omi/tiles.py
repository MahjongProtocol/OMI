"""Symbol parsing and deterministic physical IDs for complete riichi hands."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from omi.types import OMIError

HONORS = "ESWNPFC"
VALID_TILES = frozenset(
    [f"{number}{suit}" for suit in "mps" for number in range(1, 10)]
    + [f"5{suit}r" for suit in "mps"]
    + list(HONORS)
    + ["?"]
)


@dataclass(frozen=True)
class Tile:
    kind: int | None
    red: bool = False
    unknown: bool = False


def parse_tile(symbol: str) -> Tile:
    if not isinstance(symbol, str) or symbol not in VALID_TILES:
        raise OMIError("invalid_tile", "Invalid OMI tile symbol")
    if symbol == "?":
        return Tile(None, unknown=True)
    if symbol in HONORS:
        return Tile(27 + HONORS.index(symbol))
    return Tile("mps".index(symbol[1]) * 9 + int(symbol[0]) - 1, len(symbol) == 3)


def tile_kind(symbol: str) -> int:
    result = parse_tile(symbol)
    if result.kind is None:
        raise OMIError("unknown_tile", "Unknown tile cannot be used as a complete scoring tile")
    return result.kind


def normalize_tile(symbol: str) -> str:
    parse_tile(symbol)
    return symbol[:2] if symbol.endswith("r") else symbol


def tiles_34(symbols: Iterable[str]) -> list[int]:
    result = [0] * 34
    for symbol in symbols:
        kind = tile_kind(symbol)
        result[kind] += 1
        if result[kind] > 4:
            raise OMIError("tile_count", f"More than four copies of {normalize_tile(symbol)}")
    return result


def tiles_136(symbols: Iterable[str], *, has_aka_dora: bool = True) -> list[int]:
    """Assign unique copies, reserving copy zero of fives for the red tile."""
    values = list(symbols)
    tiles_34(values)
    used: set[int] = set()
    result: list[int] = []
    for symbol in values:
        tile = parse_tile(symbol)
        kind = tile_kind(symbol)
        if tile.red:
            if not has_aka_dora:
                raise OMIError("unsupported_tile", "Red tile in a ruleset without red fives")
            candidates = [kind * 4]
        elif has_aka_dora and kind in (4, 13, 22):
            candidates = [kind * 4 + offset for offset in (1, 2, 3)]
        else:
            candidates = [kind * 4 + offset for offset in range(4)]
        available = next((candidate for candidate in candidates if candidate not in used), None)
        if available is None:
            raise OMIError("tile_count", f"Impossible physical tile multiplicity for {symbol}")
        result.append(available)
        used.add(available)
    return result
