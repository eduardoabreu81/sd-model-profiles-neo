"""A Forge Neo with the preset registry, built from stand-ins: Forge's real builtin.json (tests/data/forge_builtin.json,
from the PR's checkout), the preset rules of tests/forge_presets_standin.py, an extension arch registered the way the
model extensions do it (flux3: "FLUX.3 Image"), and the bits of modules.* the extension reads. Installed into
sys.modules for one test, so lib_model_profiles.registry runs against it unchanged."""

import importlib.util
import json
import os
import shutil
import sys
import types
from collections import OrderedDict
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
BUILTIN = os.path.join(HERE, "data", "forge_builtin.json")

FLUX3 = {"name": "FLUX.3 Image", "arch": "flux3",
         "t2i": {"sampler": "Euler", "scheduler": "Simple", "step": 16, "cfg": 1.0, "width": 0, "height": 0,
                 "batch_size": 1},
         "hr": {"sampler": "Use same sampler", "scheduler": "Use same scheduler", "step": 16, "cfg": 1.0, "width": 0,
                "height": 0},
         "i2i": {"sampler": "Euler", "scheduler": "Simple", "step": 16, "cfg": 1.0, "width": 0, "height": 0,
                 "batch_size": 1}}

CHECKPOINTS = ["moss/moss_base.safetensors", "moss/moss_turbo.safetensors", "flux3/flux3_klein.safetensors",
               "sdxl/pony.safetensors"]
MODULES = {"moss_te.safetensors": "/models/text_encoder/moss_te.safetensors",
           "moss_vae.safetensors": "/models/VAE/moss_vae.safetensors",
           "flux3_te.gguf": "/models/text_encoder/flux3_te.gguf"}


class Opts:
    """shared.opts: options in `data`, read as attributes."""

    def __init__(self, data, path):
        self.__dict__.update(data=data, path=path, saves=0, data_labels={k: None for k in data})

    def __getattr__(self, key):
        try:
            return self.__dict__["data"][key]
        except KeyError:
            raise AttributeError(key) from None

    def set(self, key, value):
        self.data[key] = value
        return True

    def save(self, filename):
        self.__dict__["saves"] += 1
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=4)


class Info:
    def __init__(self, name):
        self.name = name
        self.filename = f"/models/Stable-diffusion/{name}"
        self.title = f"{name} [0123abcd]"
        self.short_title = name.rsplit(".", 1)[0]


def _closest(name):
    if not name:
        return None
    base = name.split(" [")[0].replace("\\", "/")
    for c in CHECKPOINTS:
        if base in (c, c.rsplit(".", 1)[0], c.rsplit("/", 1)[-1]):
            return Info(c)
    return None


def _module(name, **attrs):
    mod = types.ModuleType(name)
    mod.__dict__.update(attrs)
    return mod


def build(tmp_path, monkeypatch, ext_dirs=(), user=None, overrides=None, models=None, disabled=()):
    """Install the stand-ins and run the UI build (register_arch, then load_presets(main=True)); returns handles."""
    forge_dir = tmp_path / "forge"
    presets_dir = forge_dir / "presets"
    data_dir = tmp_path / "data"
    presets_dir.mkdir(parents=True)
    data_dir.mkdir()
    shutil.copy(BUILTIN, presets_dir / "builtin.json")
    if user is not None:
        (presets_dir / "user.json").write_text(json.dumps(user), encoding="utf-8")
    if overrides is not None:
        (presets_dir / "overrides.json").write_text(json.dumps(overrides), encoding="utf-8")

    spec = importlib.util.spec_from_file_location("modules_forge.presets", os.path.join(HERE, "forge_presets_standin.py"))
    presets = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(presets)
    presets.PRESETS_DIR = str(presets_dir)

    config = data_dir / "config.json"
    opts = Opts({"forge_preset": "Moss-Image", "forge_preset_models": dict(models or {}),
                 "sd_model_checkpoint": "moss/moss_base.safetensors", "sd_checkpoint_dropdown_use_short": False,
                 "sd_modules_dropdown_use_short": True}, str(config))
    config.write_text(json.dumps(opts.data), encoding="utf-8")
    shared = _module("modules.shared", opts=opts, config_filename=str(config),
                     cmd_opts=SimpleNamespace(disable_preset=list(disabled), sort_preset=False))
    main_entry = _module("modules_forge.main_entry", DEFAULTS={}, ALL_PRESETS={}, module_list=OrderedDict(MODULES),
                         module_map=OrderedDict((k, k) for k in MODULES),
                         forge_unet_storage_dtype_options={"Automatic": None, "float8-e4m3fn": None},
                         refresh_models=lambda: None)
    samplers = [SimpleNamespace(name=n, aliases=[]) for n in ("Euler", "Euler a", "Heun", "LCM", "Res Multistep")]
    schedulers = ["Automatic", "Simple", "Beta", "Normal", "Linear Quadratic", "MOSS"]
    extensions = [SimpleNamespace(name=name, path=path) for name, path in ext_dirs]
    mods = {
        "modules": _module("modules", __path__=[]),
        "modules.shared": shared,
        "modules.paths_internal": _module("modules.paths_internal", presets_dir=str(presets_dir),
                                          data_path=str(data_dir)),
        "modules.sd_models": _module("modules.sd_models", get_closet_checkpoint_match=_closest,
                                     checkpoints_list={Info(c).title: Info(c) for c in CHECKPOINTS}),
        "modules.shared_items": _module("modules.shared_items", list_samplers=lambda: samplers,
                                        list_schedulers=lambda: schedulers),
        "modules.extensions": _module("modules.extensions", active=lambda: extensions),
        "modules_forge": _module("modules_forge", __path__=[]),
        "modules_forge.presets": presets,
        "modules_forge.main_entry": main_entry,
    }
    for name, mod in mods.items():
        monkeypatch.setitem(sys.modules, name, mod)
        if "." in name:
            parent, child = name.rsplit(".", 1)
            setattr(mods[parent], child, mod)

    # the UI build: extensions register their archs from on_ui_settings, then make_checkpoint_manager_ui
    presets.register_arch("flux3", dict(FLUX3))
    main_entry.DEFAULTS, main_entry.ALL_PRESETS = presets.load_presets(set(disabled), main=True)
    return SimpleNamespace(presets=presets, main_entry=main_entry, opts=opts, shared=shared,
                           presets_dir=presets_dir, data_dir=data_dir, config=config)


def read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)
