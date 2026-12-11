"""A stand-in for modules_forge.presets of a Forge Neo with the preset registry (Haoming02/sd-webui-forge-classic#1680,
modules_forge/presets.py): the same PresetArch, register_arch, Sampling, Preset and load_presets rules, with the
presets folder in PRESETS_DIR instead of modules.paths_internal. tests/registry_forge.py loads a fresh copy per test."""

import json
import os
from dataclasses import asdict, dataclass
from enum import Enum
from typing import Optional

PRESETS_DIR = ""
_PRESET_SET = False
_registered_presets: dict = {}


class PresetArch(Enum):
    sd = 1
    xl = 2
    flux = 3
    klein = 4
    qwen = 5
    lumina = 6
    zit = 7
    wan = 8
    anima = 9
    pid = 11
    krea = 12
    qwen21 = 13
    moss = 14

    @staticmethod
    def choices() -> list:
        return [member.name for member in PresetArch] + list(_registered_presets.keys())

    @staticmethod
    def builtin_choices() -> list:
        return [member.name for member in PresetArch]


def register_arch(arch: str, preset):
    if _PRESET_SET:
        raise RuntimeError("Cannot register architecture after forge_main_entry")
    assert (arch := arch.strip())
    if arch in PresetArch.builtin_choices() or arch in _registered_presets:
        raise ValueError(f'Architecture "{arch}" is already registered...')
    if isinstance(preset, dict):
        assert preset["arch"] == arch
    else:
        assert isinstance(preset, Preset) and preset.arch == arch
        preset = asdict(preset)
    _registered_presets[arch] = preset


@dataclass
class Sampling:
    sampler: str
    scheduler: str
    step: int
    cfg: float
    width: int
    height: int
    batch_size: Optional[int] = 1
    dcfg: Optional[float] = 1.0
    shift: Optional[float] = 1.0


@dataclass
class Preset:
    name: str
    arch: str
    t2i: Sampling
    hr: Sampling
    i2i: Sampling
    distill: Optional[bool] = False
    shift: Optional[bool] = False
    fps: Optional[int] = 0

    def __post_init__(self):
        for field in ("t2i", "hr", "i2i"):
            if isinstance(value := getattr(self, field), dict):
                setattr(self, field, Sampling(**value))


def load_presets(disabled, *, log=True, main=False):
    def load_json(filename, default):
        if not os.path.isfile((path := os.path.join(PRESETS_DIR, filename))):
            return default()
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return default()

    builtin_presets = load_json("builtin.json", list)
    if not all((isinstance(builtin_presets, list), all(isinstance(p, dict) for p in builtin_presets),
                all(p["arch"] in PresetArch.builtin_choices() for p in builtin_presets))):
        raise ValueError("Invalid Built-In Presets...")

    overrides = load_json("overrides.json", dict)
    if not all((isinstance(overrides, dict), all(isinstance(k, str) and isinstance(v, dict) for k, v in overrides.items()),
                all(arch in PresetArch.builtin_choices() for arch in overrides.keys()))):
        raise ValueError("Invalid Override Presets...")

    all_presets, defaults, loaded = {}, {}, set()

    def add_preset(preset, *, is_override=False):
        if not isinstance(preset, dict):
            return
        if not (name := str(preset.get("name", "")).strip()):
            return
        if (arch := str(preset.get("arch", "")).strip()) not in PresetArch.choices():
            return
        if name in loaded and not is_override:
            return
        if arch in disabled:
            return
        try:
            preset = Preset(**{**preset, "name": name, "arch": arch})
        except Exception:
            return
        all_presets[name] = preset
        loaded.add(name)

    for preset in builtin_presets:
        override = overrides.get(preset["arch"], None)
        add_preset(override if override is not None else preset)
    for preset in _registered_presets.values():
        add_preset(preset)

    defaults.update({p.arch: p for p in all_presets.values()})
    extension_names = {p["name"].strip() for p in _registered_presets.values()}

    user_presets = load_json("user.json", list)
    if isinstance(user_presets, dict):
        user_presets = [user_presets]
    if not (isinstance(user_presets, list) and all(isinstance(p, dict) for p in user_presets)):
        user_presets = []
    for preset in user_presets:
        name = str(preset.get("name", "")).strip()
        add_preset(preset, is_override=name in extension_names)

    if main:
        global _PRESET_SET
        _PRESET_SET = True
    return defaults, all_presets


def reset_registration():
    global _PRESET_SET
    _PRESET_SET = False
    _registered_presets.clear()
