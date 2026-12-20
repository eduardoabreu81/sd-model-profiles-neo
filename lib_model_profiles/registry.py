"""Everything that touches a Forge Neo with the preset registry (Haoming02/sd-webui-forge-classic#1680).

There, presets are JSON files in Forge's `presets/` folder: `builtin.json` (Forge's own), `overrides.json` (the user's
edits of the built-in ones, by arch) and `user.json` (a list: the user's own presets and edited extension presets).
`modules_forge.presets.load_presets` reads them, together with the archs extensions add through `register_arch`, and
`main_entry` keeps the result in its module globals DEFAULTS (by arch) and ALL_PRESETS (by name). Each preset keeps
its model files in `opts.forge_preset_models[name]`, written by Forge's own checkpoint / modules / dtype changes.

This module reads and writes those files in the shape Forge's Preset Editor writes, and refreshes Forge's preset list
in place after a write. Model files and samplers go through the same helpers as the older Forge (forge.py).
"""

from __future__ import annotations

import copy
import dataclasses
import json
import logging
import os

from .forge import (  # noqa: F401 (the same helpers on both Forge versions)
    backup_config,
    checkpoint_names,
    checkpoint_title,
    dtype_options,
    extension_dirs,
    resolve_checkpoint,
    same_checkpoint,
    save_options,
    usable,
)
from .history import write_json

logger = logging.getLogger("model_profiles")

USER_FILE, OVERRIDES_FILE, BUILTIN_FILE = "user.json", "overrides.json", "builtin.json"


def has_registry() -> bool:
    """Whether this Forge Neo keeps its presets in the registry (JSON presets, register_arch) rather than in per-arch
    Settings options."""
    try:
        from modules_forge import presets
    except ImportError:
        return False
    return hasattr(presets, "register_arch")


def compat() -> str | None:
    """None when this Forge has what the extension relies on, otherwise the reason it does not."""
    try:
        from modules import shared  # noqa: F401
        from modules_forge import main_entry, presets
    except ImportError as exc:
        return f"not a Forge Neo install ({exc})"
    for name in ("load_presets", "PresetArch", "register_arch"):
        if not hasattr(presets, name):
            return f"modules_forge.presets has no {name}"
    for name in ("ALL_PRESETS", "DEFAULTS", "module_list", "module_map", "forge_unet_storage_dtype_options"):
        if not hasattr(main_entry, name):
            return f"modules_forge.main_entry has no {name}"
    return None


# region presets


def as_dict(preset) -> dict:
    return dataclasses.asdict(preset) if dataclasses.is_dataclass(preset) else copy.deepcopy(dict(preset))


def _disabled() -> set[str]:
    from modules import shared
    return set(getattr(shared.cmd_opts, "disable_preset", None) or [])


def load() -> tuple[dict, dict]:
    """(defaults by arch, presets by name) as plain dicts, read from the files now (Forge's own load_presets, as its
    Preset Editor does), with the archs extensions registered for this UI build."""
    from modules_forge import presets
    defaults, everything = presets.load_presets(_disabled(), log=False)
    return ({arch: as_dict(p) for arch, p in defaults.items()},
            {name: as_dict(p) for name, p in everything.items()})


def shown() -> dict:
    """The presets Forge's UI Preset dropdown knows, by name (main_entry.ALL_PRESETS, read at call time: Forge rebinds
    it at every UI build)."""
    from modules_forge import main_entry
    return {name: as_dict(p) for name, p in main_entry.ALL_PRESETS.items()}


def shown_defaults() -> dict:
    """main_entry.DEFAULTS: each arch's default preset, by arch."""
    from modules_forge import main_entry
    return {arch: as_dict(p) for arch, p in main_entry.DEFAULTS.items()}


def builtin_archs() -> list[str]:
    from modules_forge import presets
    return list(presets.PresetArch.builtin_choices())


def presets_dir() -> str:
    from modules.paths_internal import presets_dir as folder
    return folder


def file_path(name: str) -> str:
    return os.path.join(presets_dir(), name)


def read_file(name: str):
    """The parsed file, None when it does not exist. A file that cannot be read raises: never write over it."""
    path = file_path(name)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_file(name: str, data):
    """Written as Forge's Preset Editor writes it (json.dump, compact), but through a temporary file."""
    write_json(file_path(name), data, compact=True)


def _replace(target: dict, new: dict):
    target.update(new)
    for key in [k for k in target if k not in new]:
        del target[key]


def choices(presets: dict) -> list[str]:
    from modules import shared
    names = list(presets)
    return sorted(names) if getattr(shared.cmd_opts, "sort_preset", False) else names


def refresh() -> list[str] | None:
    """Read the preset files again into Forge's DEFAULTS / ALL_PRESETS, so the UI Preset dropdown can list a new preset
    without a Reload UI. The dicts are updated in place (whoever holds them sees the new presets) and the registry is
    left alone: load_presets without main=True neither sets _PRESET_SET nor touches the registered archs. Returns the
    dropdown's choices, or None when it is not safe now (a UI build is under way, or an arch would go missing)."""
    from modules_forge import main_entry, presets
    if not getattr(presets, "_PRESET_SET", True):
        return None  # Reload UI in progress: the extensions' archs may not be registered again yet
    try:
        defaults, everything = presets.load_presets(_disabled(), log=False)
    except Exception as exc:
        logger.warning("Model Profiles: could not read the presets again: %s", exc)
        return None
    old_archs = {p.arch for p in main_entry.ALL_PRESETS.values()}
    if not everything or old_archs - {p.arch for p in everything.values()}:
        return None
    _replace(main_entry.DEFAULTS, defaults)
    _replace(main_entry.ALL_PRESETS, everything)
    return choices(everything)


# endregion

# region model files of each preset


def preset_models() -> dict:
    """opts.forge_preset_models: {preset name: {"checkpoint", "modules", "dtype"}} (a copy)."""
    from modules import shared
    return copy.deepcopy(shared.opts.data.get("forge_preset_models") or {})


def set_preset_models(name: str, models: dict | None):
    """Store a preset's model files the way main_entry._save_models_to_preset does; None or {} forgets them."""
    from modules import shared
    stored = shared.opts.data.get("forge_preset_models") or {}
    if models:
        stored[name] = dict(models)
    else:
        stored.pop(name, None)
    shared.opts.data["forge_preset_models"] = stored


def module_paths(values: list[str]) -> list[str]:
    """Full paths of the VAE / Text Encoder files, as main_entry.modules_change stores them: by file name, the ones
    that exist, sorted."""
    from .forge import _module_list
    available = _module_list()
    return sorted(available[os.path.basename(v)] for v in values if os.path.basename(v) in available)


# endregion


def data_file(name: str) -> str:
    from modules import paths_internal
    return os.path.join(paths_internal.data_path, name)
