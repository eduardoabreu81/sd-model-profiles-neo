"""What the buttons do on a Forge Neo with the preset registry, without Gradio. `native` is lib_model_profiles.registry
or a stand-in with the same functions, so every rule here runs without a Forge install.

There, Forge's own presets do what profiles did: several presets per arch ("MOSS-Image" and "MOSS-Image Turbo"), each
with its model files. The extension adds what Forge's Preset Editor does not do:
- Save as preset: the values on screen and the models in use become a new native preset of the arch on screen (any
  arch, the ones extensions add included), written to presets/user.json as the Preset Editor writes it, and Forge's
  UI Preset list is refreshed at once, without a Reload UI. "Update" writes the screen into the preset on screen.
- Checkpoints that open a preset: each preset has a list of checkpoints and whole folders (Save as preset and Update
  add the checkpoint in use); choosing one of them in Forge's list switches to that preset. What Forge saves by itself
  when a checkpoint is chosen does not count.
- Prompt tokens / LoRA per preset: added when the preset is selected, removed exactly when leaving it.
- Suggestions: the model_profiles.json files extensions ship can be added as presets.
- History and backups of the preset files and of config.json before the extension writes them, export / import, and
  a one-time offer to turn the profiles of model_profiles.json into presets (that file is left as it is).
"""

from __future__ import annotations

import copy
import json
import logging
import os
import shutil
import threading

from . import fields
from .catalog import parse_suggestions, scan
from .fields import TABS, TOKEN_PARTS, ProfileError
from .history import PresetHistory, daily_copy, write_json
from .store import GLOBAL_KEY, read_only

logger = logging.getLogger("model_profiles")

STATE_FILE = "model_profiles_presets.json"
HISTORY_FILE = "model_profiles_presets_history.json"
OLD_FILE = "model_profiles.json"
USER, OVERRIDES = "user", "overrides"
NAME_LIMIT = 80
HISTORY_SHOWN = 15
DISTILLED_ARCHS = ("flux",)  # the third slider is Distilled CFG here, Shift everywhere else (main_entry._parse_cfg2)
FILE_PREFIX = {USER: "presets-user", OVERRIDES: "presets-overrides"}
OPENS_PARTS = ("files", "folders")  # the checkpoints that open a preset: single files, and whole folders

# canonical field -> Sampling field (the third slider is filled in per arch)
_TAB_MAP = {"sampler": "sampler", "scheduler": "scheduler", "steps": "step", "cfg": "cfg", "width": "width",
            "height": "height"}
_HIRES_MAP = {"hr_steps": ("step", "steps"), "hr_cfg": ("cfg", "cfg"), "hr_dcfg": (None, "dcfg")}
# what "Save as preset" takes from the screen: the image size stays the preset's (as profiles did)
_SCREEN_FIELDS = {"sampler", "scheduler", "steps", "hr_steps", "cfg", "hr_cfg", "dcfg", "hr_dcfg"}


# region preset dicts


def third_slider(arch: str) -> tuple[str, str]:
    """(Sampling field, Preset flag) of the third slider: Distilled CFG for Flux.1, Shift for every other arch."""
    return ("dcfg", "distill") if arch in DISTILLED_ARCHS else ("shift", "shift")


def editor_dict(base: dict, name: str) -> dict:
    """`base` (a preset as a dict) in the shape the Preset Editor's Save writes to user.json / overrides.json."""
    arch = base["arch"]
    key, flag = third_slider(arch)

    def part(src: dict, batch: bool) -> dict:
        third = src.get(key)
        out = {"sampler": str(src["sampler"]), "scheduler": str(src["scheduler"]), "step": int(src["step"]),
               "cfg": float(src["cfg"]), key: float(third if third is not None else 1.0),
               "width": int(src["width"]), "height": int(src["height"])}
        if batch:
            out["batch_size"] = src.get("batch_size", 1)
        return out

    preset = {"name": name, "arch": arch, flag: bool(base.get(flag)), "t2i": part(base["t2i"], True),
              "hr": part(base["hr"], False), "i2i": part(base["i2i"], True)}
    if base.get("fps"):
        preset["fps"] = base["fps"]
    return preset


def with_values(preset: dict, values: dict, follow_hires: bool) -> dict:
    """`preset` (editor shape) with canonical values written in. With `follow_hires`, Hires. fix takes txt2img's steps,
    CFG and Shift unless the values set its own (Forge's built-in presets keep them equal)."""
    out = copy.deepcopy(preset)
    key = third_slider(out["arch"])[0]
    names = {**_TAB_MAP, "dcfg": key}
    t2i = values.get("txt2img") or {}
    for field, value in t2i.items():
        if field in names:
            out["t2i"][names[field]] = value
    for field, (target, same) in _HIRES_MAP.items():
        target = target or key
        if field in t2i:
            out["hr"][target] = t2i[field]
        elif follow_hires and same in t2i:
            out["hr"][target] = t2i[same]
    for field, value in (values.get("img2img") or {}).items():
        if field in names:
            out["i2i"][names[field]] = value
    return out


def summary(preset: dict) -> str:
    t2i = preset.get("t2i") or {}
    key, flag = third_slider(preset.get("arch", ""))
    parts = [t2i.get("sampler"), t2i.get("scheduler")]
    if t2i.get("step"):
        parts.append(f"{t2i['step']} steps")
    if t2i.get("cfg"):
        parts.append(f"CFG {t2i['cfg']:g}")
    if preset.get(flag) and t2i.get(key):
        parts.append(f"{'Distilled CFG' if key == 'dcfg' else 'Shift'} {t2i[key]:g}")
    return " · ".join(str(p) for p in parts if p)


def screen_settings(preset: dict) -> dict:
    """What Forge's on_preset_change puts into the controls the extension reads, as canonical settings (a 0 keeps
    the value on screen, as in Forge)."""
    key = third_slider(preset["arch"])[0]
    t2i, hr, i2i = preset["t2i"], preset["hr"], preset["i2i"]
    pairs = {"txt2img": {"sampler": t2i["sampler"], "scheduler": t2i["scheduler"], "steps": t2i["step"],
                         "cfg": t2i["cfg"], "dcfg": t2i.get(key), "hr_steps": hr["step"], "hr_cfg": hr["cfg"],
                         "hr_dcfg": hr.get(key)},
             "img2img": {"sampler": i2i["sampler"], "scheduler": i2i["scheduler"], "steps": i2i["step"],
                         "cfg": i2i["cfg"], "dcfg": i2i.get(key)}}
    return {tab: {f: v for f, v in values.items() if v is not None and (isinstance(v, str) or v > 0)}
            for tab, values in pairs.items()}


def clean_name(name) -> str:
    if not isinstance(name, str) or not " ".join(name.split()):
        raise ProfileError("A preset needs a name.")
    return " ".join(name.split())[:NAME_LIMIT]


def suggestion_name(arch_name: str, name: str) -> str:
    """The preset made from a suggestion or an old profile: the arch's preset name, then the suggestion's name
    ("Moss-Image Turbo 8 steps")."""
    return clean_name(f"{arch_name} {name}")


def _unique(name: str, taken: set[str]) -> str:
    if name.casefold() not in taken:
        return name
    n = 2
    while f"{name} {n}".casefold() in taken:
        n += 1
    return f"{name} {n}"


# endregion


def clean_key(key) -> str:
    """A checkpoint or folder as the extension stores it: relative to the models folder, with forward slashes."""
    return str(key).replace("\\", "/").strip("/")


def folder_of(key: str) -> str:
    return key.rsplit("/", 1)[0] if "/" in key else ""


def in_folder(key: str, folder: str) -> bool:
    """Whether the checkpoint `key` is in `folder` or one of its subfolders."""
    where = folder_of(key)
    return bool(folder) and (where == folder or where.startswith(folder + "/"))


def clean_opens(value) -> dict:
    """{"files": [...], "folders": [...]} with clean, unique keys; parts left empty are dropped."""
    value = value if isinstance(value, dict) else {}
    out = {}
    for part in OPENS_PARTS:
        items = value.get(part)
        keys = [clean_key(k) for k in items if isinstance(k, str) and clean_key(k)] if isinstance(items, list) else []
        if keys:
            out[part] = list(dict.fromkeys(keys))
    return out


class PresetState:
    """The extension's own file on this Forge (`model_profiles_presets.json`): the prompt tokens of each preset and the
    checkpoints that open it, by name, and the answer to the offer to convert the old profiles. Forge's preset files
    cannot hold them: a key Forge does not know makes it skip the preset."""

    def __init__(self, path: str):
        self.path = path
        self.lock = threading.RLock()
        # "checkpoints" stays None until the first start of this version fills it in (PresetService._opens_table)
        self.data = {"version": 2, "tokens": {}, "checkpoints": None, "migration": None}
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as f:
                    raw = json.load(f)
                tokens = raw.get("tokens") if isinstance(raw, dict) else None
                for name, value in (tokens or {}).items():
                    try:
                        parsed = fields.normalize({"tokens": value}).get("tokens")
                    except ProfileError:
                        continue
                    if parsed:
                        self.data["tokens"][str(name)] = parsed
                if isinstance(raw.get("checkpoints"), dict):
                    self.data["checkpoints"] = {str(n): o for n, v in raw["checkpoints"].items() if (o := clean_opens(v))}
                if raw.get("migration") in ("done", "declined"):
                    self.data["migration"] = raw["migration"]
            except (OSError, json.JSONDecodeError, AttributeError) as exc:
                logger.warning("Model Profiles: could not read %s (%s); starting a new one", path, exc)

    def save(self):
        with self.lock:
            write_json(self.path, self.data)

    def tokens(self, name: str | None) -> dict:
        return copy.deepcopy(self.data["tokens"].get(name or "", {}))

    def set_tokens(self, name: str, tokens: dict | None):
        with self.lock:
            tokens = {k: list(v) for k, v in (tokens or {}).items() if v}
            if tokens:
                self.data["tokens"][name] = tokens
            else:
                self.data["tokens"].pop(name, None)
            self.save()

    def opens_table(self) -> dict | None:
        """{preset name: {"files", "folders"}} (a copy), or None before it was ever filled in."""
        table = self.data["checkpoints"]
        return None if table is None else copy.deepcopy(table)

    def set_opens_table(self, table: dict):
        with self.lock:
            self.data["checkpoints"] = {name: o for name, value in table.items() if (o := clean_opens(value))}
            self.save()

    @property
    def migration(self) -> str | None:
        return self.data["migration"]

    def set_migration(self, value: str):
        with self.lock:
            self.data["migration"] = value
            self.save()


class PresetService:
    def __init__(self, native, state: PresetState | None = None, history: PresetHistory | None = None,
                 backup_dir: str | None = None, old_file: str | None = None):
        self.native = native
        folder = None
        if state is None or history is None or old_file is None or backup_dir is None:
            folder = os.path.dirname(native.data_file(OLD_FILE))
        self.state = state if state is not None else PresetState(os.path.join(folder, STATE_FILE))
        self.history = history if history is not None else PresetHistory(os.path.join(folder, HISTORY_FILE))
        self.backup_dir = backup_dir or os.path.join(folder, "model_profiles_backups")
        self.old_file = old_file or os.path.join(folder, OLD_FILE)
        self.entered: dict[str, dict] = {}  # the models each preset had when it was selected
        self.pending: tuple[str, str | None] | None = None  # (preset, checkpoint to give back when it is left)
        self._suggestions = None
        self._old = None

    # region reading
    def suggestions(self) -> list[dict]:
        if self._suggestions is None:
            self._suggestions = [s for s in scan(self.native.extension_dirs()) if s["arch"] != GLOBAL_KEY]
        return self._suggestions

    def arch_of(self, name: str) -> str:
        preset = self.native.shown().get(name)
        if preset is None:
            preset = self.native.load()[1].get(name)
        if preset is None:
            raise ProfileError(f"\"{name}\" is not among Forge's presets; Reload UI.")
        return preset["arch"]

    def _base(self, name: str) -> tuple[dict, dict, dict]:
        """(defaults by arch, presets by name, the preset `name`) read from the files now."""
        defaults, everything = self.native.load()
        preset = everything.get(name)
        if preset is None:
            raise ProfileError(f"\"{name}\" is not among Forge's presets; Reload UI.")
        return defaults, everything, preset

    def _read_user(self) -> list:
        try:
            data = self.native.read_file(self.native.USER_FILE)
        except (OSError, ValueError) as exc:
            raise ProfileError(f"presets/user.json cannot be read ({exc}); fix it or move it away first.") from None
        if data is None:
            return []
        if isinstance(data, dict):
            data = [data]  # Forge reads a single preset too
        if not isinstance(data, list) or not all(isinstance(p, dict) for p in data):
            raise ProfileError("presets/user.json is not a list of presets; fix it or move it away first.")
        return data

    def _read_overrides(self) -> dict:
        try:
            data = self.native.read_file(self.native.OVERRIDES_FILE)
        except (OSError, ValueError) as exc:
            raise ProfileError(f"presets/overrides.json cannot be read ({exc}); fix it or move it away first.") from None
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise ProfileError("presets/overrides.json is not an object; fix it or move it away first.")
        return data

    def _taken(self, everything: dict, user: list | None = None) -> set[str]:
        """Every preset name in use, the ones of archs that are off now included (Forge would skip a duplicate)."""
        names = set(everything)
        for p in user if user is not None else self._read_user():
            names.add(str(p.get("name", "")).strip())
        try:
            for p in (self.native.read_file(self.native.BUILTIN_FILE) or []):
                names.add(str(p.get("name", "")).strip())
            for p in (self.native.read_file(self.native.OVERRIDES_FILE) or {}).values():
                names.add(str(p.get("name", "")).strip())
        except (OSError, ValueError, AttributeError):
            pass
        return {n.casefold() for n in names if n}

    # endregion

    # region writing
    def _write(self, which: str, data, reason: str):
        """Back up the preset file (once a day, and its previous version), then write it."""
        name = self.native.USER_FILE if which == USER else self.native.OVERRIDES_FILE
        path = self.native.file_path(name)
        if os.path.isfile(path) and self.backup_dir:
            daily_copy(path, self.backup_dir, FILE_PREFIX[which])
            try:
                os.makedirs(self.backup_dir, exist_ok=True)
                shutil.copy2(path, os.path.join(self.backup_dir, f"{FILE_PREFIX[which]}.previous.json"))
            except OSError as exc:
                logger.warning("Model Profiles: could not keep the previous %s: %s", name, exc)
        logger.info("Model Profiles: writing presets/%s (%s)", name, reason)
        self.native.write_file(name, data)

    def _set_models(self, name: str, models: dict | None):
        self.native.backup_config(self.backup_dir)
        self.native.set_preset_models(name, models)

    def _screen_models(self, screen: dict) -> dict:
        """The model files on screen, stored as Forge stores them (main_entry.checkpoint_change etc.)."""
        model = (screen or {}).get("model") or {}
        out = {}
        if model.get("checkpoint"):
            out["checkpoint"] = model["checkpoint"]
        if model.get("modules") is not None:
            out["modules"] = self.native.module_paths(list(model["modules"]))
        if model.get("dtype"):
            out["dtype"] = model["dtype"]
        return out

    def _resolve_models(self, model: dict | None, base: dict) -> tuple[dict, list[str]]:
        """`base` (stored models) with the model files of a suggestion, an import or an old profile, where they
        exist here."""
        out, warnings = dict(base or {}), []
        model = model or {}
        if model.get("checkpoint"):
            info = self.native.resolve_checkpoint(model["checkpoint"])
            if info is None:
                warnings.append(f"Checkpoint not found: {model['checkpoint']}; kept the current one.")
            else:
                out["checkpoint"] = self.native.checkpoint_title(info)
        if model.get("modules"):
            paths = self.native.module_paths(model["modules"])
            if len(paths) != len(model["modules"]):
                warnings.append(f"VAE / Text Encoder not found: {', '.join(model['modules'])}; kept the current ones.")
            else:
                out["modules"] = paths
        if model.get("dtype"):
            if model["dtype"] in self.native.dtype_options():
                out["dtype"] = model["dtype"]
            else:
                warnings.append(f"Diffusion in Low Bits \"{model['dtype']}\" does not exist here; kept the current one.")
        return out, warnings

    def _screen_values(self, base: dict, screen: dict) -> dict:
        """Canonical values of what the controls show: sampler, schedule, steps, CFG, the third slider (only when the
        preset shows it) and Hires. fix steps / CFG / Shift; never the image size."""
        flag = third_slider(base["arch"])[1]
        out = {}
        for tab in TABS:
            tab_values = {}
            for field, value in ((screen or {}).get("settings", {}).get(tab) or {}).items():
                if value is None or field not in _SCREEN_FIELDS:
                    continue
                if field in ("dcfg", "hr_dcfg") and not base.get(flag):
                    continue  # the slider is hidden for this preset: what it holds is not the preset's
                tab_values[field] = value
            if tab_values:
                out[tab] = tab_values
        if not out:
            raise ProfileError("Nothing to save: the sampler, steps and CFG controls were not found.")
        return fields.normalize(out, source="the screen")

    def _restore_entered(self, name: str, keys=("checkpoint", "modules", "dtype")) -> bool:
        """Give `name` back the models it had when it was selected (Forge saves every checkpoint choice into the
        preset on screen)."""
        if name not in self.entered:
            return False
        before = self.entered[name]
        stored = self.native.preset_models().get(name) or {}
        new = dict(stored)
        for k in keys:
            if k in before:
                new[k] = before[k]
            else:
                new.pop(k, None)
        if new == stored:
            return False
        self._set_models(name, new)
        return True

    def _finish(self, select: str | None, message: str, warnings: list[str] | None = None) -> dict:
        """Refresh Forge's preset list after a write; `select` is the preset to switch to."""
        listed = self.native.refresh()
        if listed is None:
            return {"select": None, "choices": None, "warnings": warnings or [],
                    "message": f"{message} Reload UI to see the change in the UI Preset list."}
        return {"select": select if select in listed else None, "choices": listed, "message": message,
                "warnings": warnings or []}

    # endregion

    # region commands
    def save_new(self, current: str, name, screen: dict) -> dict:
        """The screen as a new preset of the arch on screen, with the models in use and the prompt tokens of the
        preset on screen. The preset on screen keeps the models it had when it was selected."""
        defaults, everything, base = self._base(current)
        name = clean_name(name)
        user = self._read_user()
        if name.casefold() in self._taken(everything, user):
            raise ProfileError(f"A preset named \"{name}\" already exists.")
        preset = with_values(editor_dict(base, name), self._screen_values(base, screen), follow_hires=False)
        user.append(preset)
        self._write(USER, user, f"new preset {name}")
        models = self._screen_models(screen)
        self._set_models(name, models)
        self._restore_entered(current)
        self.entered[name] = dict(models)
        self.state.set_tokens(name, self.state.tokens(current))
        note = self._pin(name, models.get("checkpoint"))
        self.native.save_options()
        arch_name = (defaults.get(base["arch"]) or {}).get("name", base["arch"])
        return self._finish(name, f"Saved \"{name}\" as a new {arch_name} preset.{note}")

    def _is_builtin_default(self, defaults: dict, preset: dict) -> bool:
        arch = preset["arch"]
        return arch in self.native.builtin_archs() and (defaults.get(arch) or {}).get("name") == preset["name"]

    def update(self, current: str, screen: dict) -> dict:
        """Write the screen into the preset on screen, where Forge's Preset Editor would: overrides.json for a
        built-in preset, user.json for any other. The previous version goes to the history."""
        defaults, _, base = self._base(current)
        arch = base["arch"]
        preset = with_values(editor_dict(base, current), self._screen_values(base, screen), follow_hires=False)
        models_before = self.native.preset_models().get(current)
        reason = f"before updating “{current}” from the screen"
        if self._is_builtin_default(defaults, base):
            overrides = self._read_overrides()
            previous = overrides.get(arch) or base
            self.history.record(arch, current, previous, OVERRIDES, models_before, reason)
            overrides[arch] = preset
            self._write(OVERRIDES, overrides, f"update {current}")
        else:
            user = self._read_user()
            at = next((i for i, p in enumerate(user) if str(p.get("name", "")).strip() == current), None)
            previous = user[at] if at is not None else base
            self.history.record(arch, current, previous, USER, models_before, reason)
            if at is None:
                user.append(preset)  # an extension's preset: Forge takes the user.json version over it
            else:
                user[at] = preset
            self._write(USER, user, f"update {current}")
        models = self._screen_models(screen)
        self._set_models(current, models)
        self.entered[current] = dict(models)
        note = self._pin(current, models.get("checkpoint"))
        self.native.save_options()
        return self._finish(current, f"Updated \"{current}\" with the values on screen.{note}")

    @staticmethod
    def swap_prompts(prompts: dict | None, old: dict, new: dict) -> dict | None:
        if prompts is None:
            return None
        return {tab: {part: fields.swap_tokens((prompts.get(tab) or {}).get(part, ""), old.get(part, []),
                                               new.get(part, []))
                      for part in TOKEN_PARTS}
                for tab in TABS}

    def set_tokens(self, current: str, data: dict, prompts: dict | None) -> dict:
        """The words the preset adds to the prompts; the prompts on screen change at once."""
        self.arch_of(current)
        data = data if isinstance(data, dict) else {}
        tokens = {part: fields.split_tokens(data.get(part) or "") for part in TOKEN_PARTS}
        tokens = {k: v for k, v in tokens.items() if v}
        old = self.state.tokens(current)
        self.state.set_tokens(current, tokens)
        listed = ", ".join(tokens.get("prompt", []) + tokens.get("negative", [])) or "none"
        return {"select": None, "choices": None, "warnings": [], "prompts": self.swap_prompts(prompts, old, tokens),
                "message": f"Prompt tokens of \"{current}\": {listed}."}

    def add_suggestion(self, current: str, suggestion_id: str, screen: dict) -> dict:
        """A suggestion of an extension as a new preset: the arch's preset as it is now, with the suggestion's values,
        the models on screen (or the suggestion's) and its prompt tokens."""
        defaults, everything, here = self._base(current)
        arch = here["arch"]
        suggestion = next((s for s in self.suggestions() if s["id"] == suggestion_id and s["arch"] == arch), None)
        if suggestion is None:
            raise ProfileError("That suggestion is not available for this preset.")
        arch_name = (defaults.get(arch) or {}).get("name", arch)
        name = suggestion_name(arch_name, suggestion["name"])
        user = self._read_user()
        if name.casefold() in self._taken(everything, user):
            raise ProfileError(f"\"{name}\" is already a preset.")
        values, warnings = self.native.usable(suggestion["values"])
        base = everything.get(arch_name) or defaults[arch]
        preset = with_values(editor_dict(base, name), values, follow_hires=True)
        models, model_warnings = self._resolve_models(values.get("model"), self._screen_models(screen))
        user.append(preset)
        self._write(USER, user, f"suggestion {name}")
        self._set_models(name, models)
        self._restore_entered(current)
        self.state.set_tokens(name, values.get("tokens"))
        note = self._pin(name, models.get("checkpoint"))
        self.native.save_options()
        return self._finish(name, f"Added \"{name}\" ({suggestion['source']}).{note}", warnings + model_warnings)

    def export(self, current: str) -> dict:
        """The user's presets of the arch on screen (the ones in user.json) with their models and prompt tokens."""
        arch = self.arch_of(current)
        models = self.native.preset_models()
        table = self._opens_table()
        out = []
        for preset in self._read_user():
            if preset.get("arch") != arch:
                continue
            entry = {"preset": preset}
            m = dict(models.get(preset.get("name")) or {})
            if m.get("modules"):
                m["modules"] = [os.path.basename(p) for p in m["modules"]]
            if m:
                entry["models"] = m
            tokens = self.state.tokens(preset.get("name"))
            if tokens:
                entry["tokens"] = tokens
            if table.get(preset.get("name")):
                entry["opens"] = table[preset.get("name")]
            out.append(entry)
        if not out:
            raise ProfileError("There are no presets of yours for this model to export.")
        return {"version": 1, "presets": out}

    def import_presets(self, text) -> dict:
        """Presets from an exported file, or the entries of a suggestion / old profiles file as new presets."""
        if not isinstance(text, str) or not text.strip():
            raise ProfileError("The file is empty.")
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ProfileError(f"Not a presets file: {exc}") from None
        defaults, everything = self.native.load()
        user = self._read_user()
        taken = self._taken(everything, user)
        stored = self.native.preset_models()
        added, models, tokens, opens, warnings, skipped = [], {}, {}, {}, [], 0
        if isinstance(raw, dict) and isinstance(raw.get("presets"), list):
            for entry in raw["presets"]:
                source = entry.get("preset") if isinstance(entry, dict) else None
                try:
                    if source.get("arch") not in defaults:
                        skipped += 1
                        continue
                    name = _unique(clean_name(source.get("name")), taken)
                    preset = editor_dict(source, name)
                except (AttributeError, KeyError, TypeError, ValueError, ProfileError):
                    skipped += 1
                    continue
                m, w = self._resolve_models(entry.get("models"), stored.get(defaults[preset["arch"]]["name"]))
                try:
                    parsed = fields.normalize({"tokens": entry.get("tokens") or {}}).get("tokens")
                except ProfileError:
                    parsed = None
                taken.add(name.casefold())
                added.append(preset)
                models[name], tokens[name] = m, parsed
                opens[name] = clean_opens(entry.get("opens"))
                warnings += w
        elif isinstance(raw, dict) and isinstance(raw.get("profiles"), list):
            for entry in parse_suggestions(raw, "import"):
                if entry["arch"] not in defaults:
                    skipped += 1
                    continue
                preset, m, t, w = self._from_values(defaults, everything, stored, entry["arch"], entry["name"],
                                                    entry["values"], taken)
                added.append(preset)
                models[preset["name"]], tokens[preset["name"]] = m, t
                warnings += w
        else:
            raise ProfileError("Not a presets file: it has no \"presets\" or \"profiles\" list.")
        if not added:
            raise ProfileError("No presets in the file for the models installed here.")
        self._save_many(user, added, models, tokens, "import", opens)
        message = f"Imported {len(added)} preset(s): {', '.join(p['name'] for p in added)}."
        if skipped:
            message += f" {skipped} left out (unknown model or not a preset)."
        return self._finish(None, message, list(dict.fromkeys(warnings)))

    def _from_values(self, defaults, everything, stored, arch, name, values, taken):
        """A new preset of `arch` from canonical values (a suggestion or an old profile)."""
        arch_name = defaults[arch]["name"]
        name = _unique(suggestion_name(arch_name, name), taken)
        taken.add(name.casefold())
        values, warnings = self.native.usable(values)
        preset = with_values(editor_dict(everything.get(arch_name) or defaults[arch], name), values, follow_hires=True)
        models, model_warnings = self._resolve_models(values.get("model"), stored.get(arch_name))
        return preset, models, values.get("tokens"), warnings + model_warnings

    def _save_many(self, user: list, added: list, models: dict, tokens: dict, reason: str, opens: dict | None = None):
        """Write presets made from a file. Each opens with the checkpoints its entry lists (or else its own), the ones
        no other preset has."""
        self._write(USER, user + added, reason)
        table = self._opens_table()
        for preset in added:
            name = preset["name"]
            if models.get(name):
                self._set_models(name, models[name])
            if tokens.get(name):
                self.state.set_tokens(name, tokens[name])
            own = (opens or {}).get(name)
            if not own and (models.get(name) or {}).get("checkpoint"):
                own = {"files": [self._ckpt_key(models[name]["checkpoint"])]}
            if own:
                self._add_free(table, name, own)
        self.state.set_opens_table(table)
        self.native.save_options()

    # endregion

    # region migration
    def old_profiles(self) -> dict:
        if self._old is None:
            self._old = read_only(self.old_file) or {"profiles": {}}
        return self._old["profiles"]

    def migration_count(self) -> int:
        """How many old profiles could become presets now (the ones for every preset cannot)."""
        if self.state.migration is not None:
            return 0
        archs = {p["arch"] for p in self.native.shown().values()}
        return sum(len(items) for arch, items in self.old_profiles().items() if arch != GLOBAL_KEY and arch in archs)

    def migrate(self) -> dict:
        """Each profile of model_profiles.json becomes a preset of its arch ("Moss-Image Turbo 8 steps"), with its
        model files and prompt tokens. model_profiles.json stays as it is."""
        if self.state.migration == "done":
            raise ProfileError("The old profiles were converted already.")
        defaults, everything = self.native.load()
        user = self._read_user()
        taken = self._taken(everything, user)
        stored = self.native.preset_models()
        added, models, tokens, warnings = [], {}, {}, []
        everywhere = missing = 0
        for arch, items in self.old_profiles().items():
            if arch == GLOBAL_KEY:
                everywhere += len(items)
                continue
            if arch not in defaults:
                missing += len(items)
                continue
            for profile in items:
                preset, m, t, w = self._from_values(defaults, everything, stored, arch, profile["name"],
                                                    profile["values"], taken)
                added.append(preset)
                models[preset["name"]], tokens[preset["name"]] = m, t
                warnings += w
        if not added:
            raise ProfileError("There are no old profiles for the models installed here.")
        self._save_many(user, added, models, tokens, "conversion of the old profiles")
        self.state.set_migration("done")
        message = f"Converted {len(added)} profile(s) into presets: {', '.join(p['name'] for p in added)}."
        left = []
        if everywhere:
            left.append(f"{everywhere} for every preset")
        if missing:
            left.append(f"{missing} of models not installed now")
        if left:
            message += f" Left out: {' and '.join(left)}."
        return self._finish(None, message + " model_profiles.json is unchanged.", list(dict.fromkeys(warnings)))

    def decline_migration(self) -> dict:
        self.state.set_migration("declined")
        return {"select": None, "choices": None, "warnings": [],
                "message": "The old profiles stay in model_profiles.json; nothing was converted."}

    # endregion

    # region history
    def restore(self, current: str, entry_id: str) -> dict:
        """Put a previous version of a preset back where it came from (the version it replaces goes to the history).
        For the preset on screen, "settings" carries its values for the controls: the UI Preset does not change, so
        Forge does not apply it by itself."""
        arch = self.arch_of(current)
        entry = self.history.get(arch, entry_id)
        if entry is None:
            raise ProfileError("That history entry is gone.")
        when = entry["at"].replace("T", " ")[:16]
        name = entry["preset"].get("name", entry["name"])
        reason = f"before restoring the version of {when}"
        models_before = self.native.preset_models().get(name)
        if entry["file"] == OVERRIDES:
            overrides = self._read_overrides()
            if arch in overrides:
                self.history.record(arch, name, overrides[arch], OVERRIDES, models_before, reason)
            overrides[arch] = entry["preset"]
            self._write(OVERRIDES, overrides, f"restore {name}")
        else:
            user = self._read_user()
            at = next((i for i, p in enumerate(user) if str(p.get("name", "")).strip() == name), None)
            if at is None:
                user.append(entry["preset"])
            else:
                self.history.record(arch, name, user[at], USER, models_before, reason)
                user[at] = entry["preset"]
            self._write(USER, user, f"restore {name}")
        if entry.get("models"):
            self._set_models(name, entry["models"])
            self.entered[name] = dict(entry["models"])
            self.native.save_options()
        result = self._finish(name, f"Restored \"{name}\" as of {when}.")
        if name == current:
            result["settings"] = screen_settings(entry["preset"])
        return result

    # endregion

    # region checkpoints that open a preset
    def _ckpt_key(self, checkpoint: str) -> str:
        """A checkpoint as the lists store it: its path relative to the models folder (any dropdown spelling, with or
        without the hash, gives the same key)."""
        info = self.native.resolve_checkpoint(checkpoint)
        return clean_key(info.name if info is not None else str(checkpoint).split(" [")[0])

    def _opens_table(self) -> dict:
        """{preset name: {"files", "folders"}}. On the first start of this version the list is made from what Forge
        has saved: each preset of user.json opens with its checkpoint, unless another one of them has the same. Forge's
        own presets start with none (Forge saves every checkpoint chosen on screen into them)."""
        table = self.state.opens_table()
        if table is not None:
            return table
        try:
            user = self._read_user()
        except ProfileError:
            return {}  # try again once user.json can be read
        models = self.native.preset_models()
        claims: dict[str, list[str]] = {}
        for preset in user:
            name = str(preset.get("name", "")).strip()
            checkpoint = (models.get(name) or {}).get("checkpoint")
            if name and checkpoint:
                claims.setdefault(self._ckpt_key(checkpoint), []).append(name)
        table = {names[0]: {"files": [key]} for key, names in claims.items() if len(set(names)) == 1}
        self.state.set_opens_table(table)
        return table

    @staticmethod
    def _owner(key: str, table: dict, names) -> str | None:
        """The preset of `names` that `key` opens: the one with the file in its list, else the one with the deepest
        folder that holds it; None when there is none, or two with the same claim."""
        files = [n for n, o in table.items() if n in names and key in o.get("files", [])]
        if files:
            return files[0] if len(files) == 1 else None
        best, depth = [], -1
        for name, o in table.items():
            if name not in names:
                continue
            for folder in o.get("folders", []):
                if not in_folder(key, folder):
                    continue
                d = folder.count("/")
                if d > depth:
                    best, depth = [name], d
                elif d == depth and name not in best:
                    best.append(name)
        return best[0] if len(best) == 1 else None

    def opens(self, checkpoint: str) -> str | None:
        """The UI Preset that `checkpoint` opens, among the presets Forge lists now."""
        if not checkpoint:
            return None
        return self._owner(self._ckpt_key(checkpoint), self._opens_table(), set(self.native.shown()))

    @staticmethod
    def _take(table: dict, name: str, part: str, keys: list[str]) -> list[tuple[str, str]]:
        """Put `keys` into `name`'s list, out of every other preset's: a checkpoint or a folder opens one preset.
        Returns the (key, preset it left) pairs."""
        moved = []
        for other, o in table.items():
            if other == name:
                continue
            for key in keys:
                if key in o.get(part, []):
                    o[part].remove(key)
                    moved.append((key, other))
        mine = table.setdefault(name, {}).setdefault(part, [])
        mine.extend(k for k in keys if k not in mine)
        return moved

    @staticmethod
    def _moved_note(moved: list[tuple[str, str]], name: str) -> str:
        return "".join(f" {key.rsplit('/', 1)[-1]} opened “{other}” before; now it opens “{name}”."
                       for key, other in moved)

    def _pin(self, name: str, checkpoint: str | None) -> str:
        """`checkpoint` opens `name` from now on (Save as preset, Update, a suggestion). Returns a note for the
        message when it leaves another preset."""
        if not checkpoint:
            return ""
        table = self._opens_table()
        moved = self._take(table, name, "files", [self._ckpt_key(checkpoint)])
        self.state.set_opens_table(table)
        return self._moved_note(moved, name)

    @staticmethod
    def _add_free(table: dict, name: str, opens: dict):
        """Add `opens` to `name`'s lists, leaving out what another preset has already (an import takes nothing)."""
        for part in OPENS_PARTS:
            taken = {k for other, o in table.items() if other != name for k in o.get(part, [])}
            keys = [k for k in opens.get(part, []) if k not in taken]
            if keys:
                mine = table.setdefault(name, {}).setdefault(part, [])
                mine.extend(k for k in keys if k not in mine)

    @staticmethod
    def describe_opens(opens: dict) -> str:
        files, folders = len(opens.get("files", [])), opens.get("folders", [])
        parts = []
        if files:
            parts.append(f"{files} checkpoint{'s' if files != 1 else ''}")
        if folders:
            parts.append(f"the folder{'s' if len(folders) != 1 else ''} {', '.join(folders)}")
        return " and ".join(parts) or "no checkpoint"

    def opens_panel(self, current: str) -> dict:
        """What the "Checkpoints that open this preset" panel lists: every checkpoint, by folder, with the preset each
        one and each folder opens now."""
        self.arch_of(current)
        table = self._opens_table()
        names = set(self.native.shown())
        file_pins = {k: n for n, o in table.items() if n in names for k in o.get("files", [])}
        folder_pins = {f: n for n, o in table.items() if n in names for f in o.get("folders", [])}
        groups: dict[str, list] = {}
        for key in sorted({clean_key(k) for k in self.native.checkpoint_names()}, key=str.casefold):
            groups.setdefault(folder_of(key), []).append({
                "key": key, "label": key.rsplit("/", 1)[-1], "pinned_by": file_pins.get(key),
                "opens": self._owner(key, table, names)})
        mine = table.get(current, {})
        return {"preset": current, "files": mine.get("files", []), "folders": mine.get("folders", []),
                "groups": [{"folder": f, "pinned_by": folder_pins.get(f), "checkpoints": items}
                           for f, items in sorted(groups.items(), key=lambda kv: kv[0].casefold())]}

    def set_opens(self, current: str, data: dict) -> dict:
        """The panel's Save: the checkpoints and folders that open `current`. The ones another preset had move here;
        the ones of `current` that the panel could not list (a file not found now) stay."""
        self.arch_of(current)
        wanted = clean_opens(data)
        table = self._opens_table()
        before = table.pop(current, {})
        listed = {clean_key(k) for k in self.native.checkpoint_names()}
        shown_folders = {folder_of(k) for k in listed}
        files = wanted.get("files", []) + [k for k in before.get("files", []) if k not in listed]
        folders = wanted.get("folders", []) + [f for f in before.get("folders", []) if f not in shown_folders]
        moved = self._take(table, current, "files", list(dict.fromkeys(files)))
        moved += self._take(table, current, "folders", list(dict.fromkeys(folders)))
        self.state.set_opens_table(table)
        opens = clean_opens(table.get(current))
        return {"select": None, "choices": None, "warnings": [],
                "message": f"“{current}” now opens with {self.describe_opens(opens)}." + self._moved_note(moved, current)}

    # endregion

    # region preset switches
    def enter(self, name: str):
        self.entered[name] = dict(self.native.preset_models().get(name) or {})

    def follow_checkpoint(self, current: str, checkpoint: str) -> str | None:
        """The preset to switch to when `checkpoint` is chosen in Forge's list on `current`: the one other preset it
        opens (⋯ > Checkpoints that open this preset), or None. The preset switched to gets the checkpoint chosen
        (Forge's switch selects the one the preset has saved), and `current` gets its own back when it is left (Forge
        has just saved the choice into it)."""
        if not checkpoint or not current:
            return None
        target = self.opens(checkpoint)
        if not target or target == current:
            return None
        self.pending = (current, self.entered[current].get("checkpoint")) if current in self.entered else None
        stored = self.native.preset_models().get(target) or {}
        if stored.get("checkpoint") != checkpoint:
            self._set_models(target, {**stored, "checkpoint": checkpoint})
        return target

    def switch(self, previous: str | None, name: str, prompts: dict | None = None,
               save: bool = True) -> tuple[bool, dict | None]:
        """The UI Preset changed from `previous` to `name`: the previous preset's tokens leave the prompts and the new
        one's come in. Returns (whether Forge's options changed, the new prompts or None)."""
        changed = False
        if self.pending and self.pending[0] == previous and previous != name:
            left, checkpoint = self.pending
            self.pending = None
            stored = self.native.preset_models().get(left) or {}
            new = dict(stored)
            if checkpoint:
                new["checkpoint"] = checkpoint
            else:
                new.pop("checkpoint", None)
            if new != stored:
                self._set_models(left, new)
                changed = True
                if save:
                    self.native.save_options()
        self.enter(name)
        if not previous or previous == name:
            return changed, None  # the page loading, not a switch: the prompts are left as they are
        return changed, self.swap_prompts(prompts, self.state.tokens(previous), self.state.tokens(name))

    # endregion

    def infotext_name(self, name: str, checkpoint: str | None) -> str | None:
        """The "Preset" value for a generation: the UI Preset, unless the generation uses another checkpoint than
        the one the preset has saved."""
        if not name:
            return None
        saved = (self.native.preset_models().get(name) or {}).get("checkpoint")
        if saved and checkpoint and not self.native.same_checkpoint(saved, checkpoint):
            return None
        return name

    def page_state(self, current: str, export: dict | None = None, panel: dict | None = None) -> str:
        """JSON for the page script: the menu's entries for the preset on screen."""
        shown = self.native.shown()
        preset = shown.get(current)
        arch = preset["arch"] if preset else ""
        defaults = self.native.shown_defaults()
        arch_name = (defaults.get(arch) or {}).get("name", arch)
        names = {n.casefold() for n in shown}
        suggestions = []
        for s in self.suggestions():
            if s["arch"] != arch:
                continue
            target = suggestion_name(arch_name, s["name"])
            suggestions.append({"id": s["id"], "name": s["name"], "source": s["source"], "target": target,
                                "added": target.casefold() in names, "summary": fields.summary(s["values"])})
        try:
            exportable = sum(1 for p in self._read_user() if p.get("arch") == arch)
        except ProfileError:
            exportable = 0
        history = [{"id": e["id"], "at": e["at"].replace("T", " ")[:16], "name": e["name"], "reason": e["reason"],
                    "summary": summary(e["preset"])} for e in self.history.entries(arch)[:HISTORY_SHOWN]]
        builtin = bool(preset) and arch in self.native.builtin_archs() and arch_name == current
        opens = self._opens_table().get(current, {}) if preset else {}
        return json.dumps({"preset": current, "arch": arch, "arch_name": arch_name, "builtin": builtin,
                           "tokens": self.state.tokens(current), "opens": self.describe_opens(opens),
                           "suggestions": suggestions, "history": history, "exportable": exportable,
                           "migration": self.migration_count(), "export": export, "panel": panel})
