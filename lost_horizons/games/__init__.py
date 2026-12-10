"""Discover installed game adapters without requiring every module to exist."""

from importlib import import_module
from pkgutil import iter_modules
import warnings

# Stable IDs and display names for the built-in game formats.
BUILTIN_PROFILES = {
    "vanilla": ("vanilla", "Pokémon Red / Blue"),
    "pokemon_yellow": ("yellow", "Pokémon Yellow"),
    "pokered_gbc": ("gbc", "PokéRed-GBC"),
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
        except (ImportError, OSError) as exc:
            warnings.warn(f"Skipping game module {name}: {exc}", RuntimeWarning)
            continue
        default_id, default_label = BUILTIN_PROFILES.get(name, (None, None))
        profile_id = getattr(adapter, "PROFILE_ID", default_id)
        label = getattr(adapter, "PROFILE_NAME", default_label)
        if not profile_id or not label or not callable(getattr(adapter, "matches", None)):
            warnings.warn(f"Skipping game module {name}: missing profile metadata or matches()", RuntimeWarning)
            continue
        if profile_id in adapters:
            warnings.warn(f"Skipping duplicate game profile {profile_id} from {name}", RuntimeWarning)
            continue
        adapters[profile_id] = adapter
        labels[profile_id] = label
    return adapters, labels


ADAPTERS, PROFILE_LABELS = discover_adapters()

# Keep the standard games visible even if their modules are removed.
# Custom modules appear only when installed and successfully loaded.
PROFILES = {
    profile_id: PROFILE_LABELS.get(profile_id, label)
    for _, (profile_id, label) in BUILTIN_PROFILES.items()
}
PROFILES.update(PROFILE_LABELS)


# Update the shared menu registry after discovery, without importing adapters
# eagerly from profiles.py (which would create a circular import).
from .. import profiles as _profiles
_profiles.PROFILES.update(PROFILES)
