"""Adapters for the four supported Pokémon disassembly formats."""

from . import lost_horizons, pokered_gbc, pokemon_yellow, vanilla

ADAPTERS = {
    "vanilla": vanilla,
    "yellow": pokemon_yellow,
    "gbc": pokered_gbc,
    "attributes": lost_horizons,
}
