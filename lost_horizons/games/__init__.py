"""Discover installed game adapters without requiring every module to exist."""

from importlib import import_module
from pkgutil import iter_modules
import warnings

from .features import Features

# Stable IDs and display names for the built-in game formats.
BUILTIN_PROFILES = {
    "vanilla": ("vanilla", "Pokémon Red / Blue"),
    "pokemon_yellow": ("yellow", "Pokémon Yellow"),
    "pokered_gbc": ("gbc", "PokéRed-GBC"),
    "spaceworld97": ("spaceworld97", "Pokémon Gold / Silver — Space World ’97"),
    "lost_horizons": ("attributes", "Lost Horizons (tile attributes + bank 1)"),
}


def discover_adapters():
    """Load installed modules; unavailable or broken adapters cannot block startup."""
    adapters = {}
    labels = {}
    available = {module.name for module in iter_modules(__path__)}
    for name in (*BUILTIN_PROFILES, *sorted(available - BUILTIN_PROFILES.keys())):
        if name not in available or name.startswith("_") or name == "features":
            continue
        try:
            adapter = import_module(f".{name}", __name__)
        except Exception as exc:
            warnings.warn(f"Skipping game module {name}: {exc}", RuntimeWarning)
            continue
        default_id, default_label = BUILTIN_PROFILES.get(name, (None, None))
        profile_id = getattr(adapter, "PROFILE_ID", default_id)
        label = getattr(adapter, "PROFILE_NAME", default_label)
        if not isinstance(profile_id, str) or not profile_id or not isinstance(label, str) or not label:
            warnings.warn(f"Skipping game module {name}: invalid profile ID or label", RuntimeWarning)
            continue
        if not callable(getattr(adapter, "matches", None)) or not isinstance(getattr(adapter, "FEATURES", None), Features):
            warnings.warn(f"Skipping game module {name}: requires matches() and FEATURES", RuntimeWarning)
            continue
        if profile_id in adapters:
            warnings.warn(f"Skipping duplicate game profile {profile_id} from {name}", RuntimeWarning)
            continue
        adapters[profile_id] = adapter
        labels[profile_id] = label
    return adapters, labels


ADAPTERS, PROFILE_LABELS = discover_adapters()

PROFILES = PROFILE_LABELS

from .. import profiles as _profiles

_profiles.PROFILES.clear()
_profiles.PROFILES.update(PROFILE_LABELS)
