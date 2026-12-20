"""The extension on a Forge Neo with the preset registry, against the stand-ins of tests/registry_forge.py."""

import json

import pytest
import registry_forge
from registry_forge import read

from lib_model_profiles import registry
from lib_model_profiles.fields import ProfileError
from lib_model_profiles.history import PresetHistory
from lib_model_profiles.preset_service import PresetService, PresetState, editor_dict

EDITOR_KEYS = ["sampler", "scheduler", "step", "cfg", "shift", "width", "height"]


def screen(steps=8, cfg=1.0, shift=3.0, sampler="Euler", scheduler="MOSS", hr_steps=4, i2i_steps=10,
           checkpoint="moss/moss_turbo.safetensors", modules=("moss_te.safetensors", "moss_vae.safetensors")):
    """What the controls show."""
    return {"model": {"checkpoint": checkpoint, "modules": list(modules), "dtype": "Automatic"},
            "settings": {"txt2img": {"sampler": sampler, "scheduler": scheduler, "steps": float(steps), "cfg": cfg,
                                     "dcfg": shift, "hr_steps": hr_steps, "hr_cfg": cfg, "hr_dcfg": shift},
                         "img2img": {"sampler": sampler, "scheduler": scheduler, "steps": i2i_steps, "cfg": cfg,
                                     "dcfg": shift}}}


def prompts(t2i="a cat", t2i_neg="blurry", i2i="a dog", i2i_neg=""):
    return {"txt2img": {"prompt": t2i, "negative": t2i_neg}, "img2img": {"prompt": i2i, "negative": i2i_neg}}


def service(forge, tmp_path):
    return PresetService(registry, PresetState(str(tmp_path / "state.json")),
                         PresetHistory(str(tmp_path / "history.json")), backup_dir=str(tmp_path / "backups"),
                         old_file=str(tmp_path / "model_profiles.json"))


@pytest.fixture
def forge(tmp_path, monkeypatch):
    return registry_forge.build(tmp_path, monkeypatch)


@pytest.fixture
def svc(forge, tmp_path):
    s = service(forge, tmp_path)
    s.enter("Moss-Image")
    return s


# region detection


def test_detects_the_registry(forge):
    assert registry.has_registry() and registry.compat() is None


def test_an_older_forge_has_no_registry(monkeypatch):
    import sys
    import types
    old = types.ModuleType("modules_forge.presets")
    old.PresetArch, old.register = object, lambda templates: None
    pkg = types.ModuleType("modules_forge")
    pkg.__path__, pkg.presets = [], old
    monkeypatch.setitem(sys.modules, "modules_forge", pkg)
    monkeypatch.setitem(sys.modules, "modules_forge.presets", old)
    assert registry.has_registry() is False


# endregion

# region save as preset


def test_save_new_writes_the_editors_shape_and_refreshes_forge(svc, forge):
    all_presets = forge.main_entry.ALL_PRESETS
    result = svc.save_new("Moss-Image", "  MOSS-Image   Turbo ", screen())
    assert result["select"] == "MOSS-Image Turbo" and "MOSS-Image Turbo" in result["choices"]

    user = read(forge.presets_dir / "user.json")
    assert [p["name"] for p in user] == ["MOSS-Image Turbo"]
    preset = user[0]
    # exactly what the Preset Editor's Save writes: name, arch, the slider flag, t2i / hr / i2i
    assert list(preset) == ["name", "arch", "shift", "t2i", "hr", "i2i"]
    assert list(preset["t2i"]) == [*EDITOR_KEYS, "batch_size"] and list(preset["hr"]) == EDITOR_KEYS
    assert preset["t2i"] == {"sampler": "Euler", "scheduler": "MOSS", "step": 8, "cfg": 1.0, "shift": 3.0,
                             "width": 0, "height": 0, "batch_size": 1}
    assert preset["hr"] == {"sampler": "Use same sampler", "scheduler": "Use same scheduler", "step": 4, "cfg": 1.0,
                            "shift": 3.0, "width": 0, "height": 0}
    assert preset["i2i"]["step"] == 10 and preset["shift"] is True
    assert isinstance(preset["t2i"]["step"], int)
    # compact, as the editor's json.dump
    assert "\n" not in (forge.presets_dir / "user.json").read_text(encoding="utf-8")

    # Forge's own lists, refreshed in place: the same dicts now know the preset, the registry is intact
    assert forge.main_entry.ALL_PRESETS is all_presets
    assert all_presets["MOSS-Image Turbo"].t2i.step == 8
    assert "FLUX.3 Image" in all_presets and forge.presets._PRESET_SET is True
    assert "flux3" in forge.presets._registered_presets

    models = forge.opts.data["forge_preset_models"]["MOSS-Image Turbo"]
    assert models == {"checkpoint": "moss/moss_turbo.safetensors", "dtype": "Automatic",
                      "modules": ["/models/VAE/moss_vae.safetensors", "/models/text_encoder/moss_te.safetensors"]}


def test_names_are_unique(svc, forge):
    svc.save_new("Moss-Image", "Turbo", screen())
    for taken in ("turbo", "Moss-Image", "SDXL"):
        with pytest.raises(ProfileError):
            svc.save_new("Moss-Image", taken, screen())
    with pytest.raises(ProfileError):
        svc.save_new("Moss-Image", "   ", screen())


def test_a_name_of_a_preset_whose_arch_is_off_is_taken_too(tmp_path, monkeypatch):
    user = [editor_dict(registry_forge.FLUX3 | {"arch": "zit", "name": "Hidden"}, "Hidden")]
    forge = registry_forge.build(tmp_path, monkeypatch, user=user, disabled=("zit",))
    svc = service(forge, tmp_path)
    assert "Hidden" not in forge.main_entry.ALL_PRESETS
    with pytest.raises(ProfileError):
        svc.save_new("Moss-Image", "Hidden", screen())


def test_an_extension_arch_gets_presets_too(svc, forge):
    s = screen(sampler="Euler", scheduler="Simple", steps=50, cfg=4.0, checkpoint="flux3/flux3_klein.safetensors",
               modules=("flux3_te.gguf",))
    result = svc.save_new("FLUX.3 Image", "FLUX.3 Base", s)
    assert result["select"] == "FLUX.3 Base"
    preset = read(forge.presets_dir / "user.json")[0]
    assert preset["arch"] == "flux3" and preset["t2i"]["step"] == 50 and preset["t2i"]["cfg"] == 4.0
    # the flux3 preset shows no Shift slider: what the hidden slider holds is not saved
    assert preset["shift"] is False and preset["t2i"]["shift"] == 1.0
    assert forge.main_entry.ALL_PRESETS["FLUX.3 Base"].arch == "flux3"


def test_flux_keeps_distilled_cfg(svc, forge):
    svc.save_new("Flux.1-Dev", "Flux fast", screen(shift=2.5))
    preset = read(forge.presets_dir / "user.json")[0]
    assert preset["distill"] is True and "shift" not in preset
    assert preset["t2i"]["dcfg"] == 2.5 and list(preset["hr"]) == ["sampler", "scheduler", "step", "cfg", "dcfg",
                                                                    "width", "height"]


def test_the_image_size_and_batch_stay_the_presets(svc, forge):
    s = screen()
    s["settings"]["txt2img"].update(width=1328, height=1328)
    svc.save_new("Wan 2.2 Distill", "Wan 8", s)
    preset = read(forge.presets_dir / "user.json")[0]
    assert preset["t2i"]["width"] == 0 and preset["t2i"]["batch_size"] == 81 and preset["fps"] == 16


def test_the_preset_on_screen_keeps_its_models(svc, forge):
    """Choosing the turbo checkpoint on Moss-Image saves it into Moss-Image (Forge does that); saving the screen as a
    new preset gives Moss-Image its own checkpoint back."""
    forge.opts.data["forge_preset_models"]["Moss-Image"] = {"checkpoint": "moss/moss_base.safetensors"}
    svc.enter("Moss-Image")
    forge.opts.data["forge_preset_models"]["Moss-Image"] = {"checkpoint": "moss/moss_turbo.safetensors",
                                                            "dtype": "Automatic"}
    svc.save_new("Moss-Image", "MOSS-Image Turbo", screen())
    stored = forge.opts.data["forge_preset_models"]
    assert stored["Moss-Image"] == {"checkpoint": "moss/moss_base.safetensors"}
    assert stored["MOSS-Image Turbo"]["checkpoint"] == "moss/moss_turbo.safetensors"
    assert forge.opts.saves >= 1


def test_without_a_safe_refresh_it_asks_for_reload_ui(svc, forge):
    forge.presets._PRESET_SET = False  # a Reload UI under way: the archs are being registered again
    result = svc.save_new("Moss-Image", "Turbo", screen())
    assert result["select"] is None and result["choices"] is None and "Reload UI" in result["message"]
    assert "Turbo" not in forge.main_entry.ALL_PRESETS
    assert [p["name"] for p in read(forge.presets_dir / "user.json")] == ["Turbo"]


def test_refresh_is_refused_when_an_arch_would_go_missing(forge):
    forge.presets._registered_presets.clear()  # as if the extension's arch was not registered again
    assert registry.refresh() is None
    assert "FLUX.3 Image" in forge.main_entry.ALL_PRESETS


def test_a_broken_user_file_is_never_overwritten(svc, forge):
    path = forge.presets_dir / "user.json"
    path.write_text("[{broken", encoding="utf-8")
    with pytest.raises(ProfileError):
        svc.save_new("Moss-Image", "Turbo", screen())
    assert path.read_text(encoding="utf-8") == "[{broken"


def test_backups_before_writing(svc, forge, tmp_path):
    svc.save_new("Moss-Image", "One", screen())
    svc.save_new("Moss-Image", "Two", screen())
    backups = tmp_path / "backups"
    assert [p["name"] for p in read(backups / "presets-user.previous.json")] == ["One"]
    assert len(list(backups.glob("presets-user-*.json"))) == 1  # one a day
    assert len(list(backups.glob("config-*.json"))) == 1


# endregion

# region update and history


def test_update_a_builtin_preset_goes_to_overrides_and_can_be_restored(svc, forge):
    result = svc.update("Moss-Image", screen(steps=12))
    assert result["select"] == "Moss-Image"
    overrides = read(forge.presets_dir / "overrides.json")
    assert list(overrides) == ["moss"] and overrides["moss"]["t2i"]["step"] == 12
    assert forge.main_entry.ALL_PRESETS["Moss-Image"].t2i.step == 12
    assert not (forge.presets_dir / "user.json").exists()

    entry = svc.history.entries("moss")[0]
    assert entry["file"] == "overrides" and entry["preset"]["t2i"]["step"] == 30
    svc.restore("Moss-Image", entry["id"])
    assert forge.main_entry.ALL_PRESETS["Moss-Image"].t2i.step == 30
    # the version it replaced is in the history too
    assert svc.history.entries("moss")[0]["preset"]["t2i"]["step"] == 12


def test_update_an_extension_preset_writes_user_json(svc, forge):
    svc.update("FLUX.3 Image", screen(steps=20, checkpoint="flux3/flux3_klein.safetensors", modules=()))
    user = read(forge.presets_dir / "user.json")
    assert [p["name"] for p in user] == ["FLUX.3 Image"]
    # Forge takes the user.json version over the extension's, and the arch's default stays the extension's
    assert forge.main_entry.ALL_PRESETS["FLUX.3 Image"].t2i.step == 20
    svc.update("FLUX.3 Image", screen(steps=24, checkpoint="flux3/flux3_klein.safetensors", modules=()))
    assert len(read(forge.presets_dir / "user.json")) == 1


def test_update_a_users_preset_in_place(svc, forge):
    svc.save_new("Moss-Image", "Turbo", screen(steps=8))
    svc.save_new("Moss-Image", "Other", screen(steps=20))
    svc.update("Turbo", screen(steps=6))
    user = read(forge.presets_dir / "user.json")
    assert [(p["name"], p["t2i"]["step"]) for p in user] == [("Turbo", 6), ("Other", 20)]
    assert svc.history.entries("moss")[0]["preset"]["t2i"]["step"] == 8


# endregion

# region prompt tokens


def test_tokens_follow_the_preset(svc, forge):
    svc.save_new("Moss-Image", "Turbo", screen())
    r = svc.set_tokens("Turbo", {"prompt": "<lora:moss_8step:1>", "negative": "lowres"}, prompts())
    assert r["prompts"]["txt2img"] == {"prompt": "a cat, <lora:moss_8step:1>", "negative": "blurry, lowres"}
    on_screen = r["prompts"]
    _, after = svc.switch("Turbo", "Moss-Image", on_screen)
    assert after == prompts()
    _, back = svc.switch("Moss-Image", "Turbo", after)
    assert back == on_screen
    # the page loading is not a switch
    assert svc.switch("", "Turbo", prompts()) == (False, None)


def test_a_new_preset_keeps_the_tokens_of_the_one_on_screen(svc):
    svc.save_new("Moss-Image", "Turbo", screen())
    svc.set_tokens("Turbo", {"prompt": "<lora:a:1>"}, None)
    svc.enter("Turbo")
    svc.save_new("Turbo", "Turbo 6", screen(steps=6))
    assert svc.state.tokens("Turbo 6") == {"prompt": ["<lora:a:1>"]}
    _, after = svc.switch("Turbo", "Turbo 6", prompts(t2i="a cat, <lora:a:1>"))
    assert after["txt2img"]["prompt"] == "a cat, <lora:a:1>"


def test_tokens_survive_a_restart(svc, tmp_path):
    svc.set_tokens("Moss-Image", {"prompt": "<lora:a:1>, fast"}, None)
    assert PresetState(str(tmp_path / "state.json")).tokens("Moss-Image") == {"prompt": ["<lora:a:1>", "fast"]}


# endregion

# region checkpoint follows preset


def test_choosing_a_checkpoint_switches_to_the_preset_it_opens(svc, forge):
    forge.opts.data["forge_preset_models"] = {"Moss-Image": {"checkpoint": "moss/moss_base.safetensors"}}
    svc.enter("Moss-Image")
    result = svc.save_new("Moss-Image", "MOSS-Image Turbo", screen())  # the checkpoint in use opens it from now on
    assert result["message"] == "Saved \"MOSS-Image Turbo\" as a new Moss-Image preset."
    svc.enter("Moss-Image")

    # Forge saves the choice into the preset on screen before the extension looks
    forge.opts.data["forge_preset_models"]["Moss-Image"]["checkpoint"] = "moss/moss_turbo.safetensors"
    target = svc.follow_checkpoint("Moss-Image", "moss/moss_turbo.safetensors [0123abcd]")
    assert target == "MOSS-Image Turbo"
    changed, _ = svc.switch("Moss-Image", target, prompts())
    assert changed is True
    assert forge.opts.data["forge_preset_models"]["Moss-Image"]["checkpoint"] == "moss/moss_base.safetensors"

    # Forge's own preset has the base checkpoint saved, but it is in no list: choosing it stays on Turbo
    forge.opts.data["forge_preset_models"]["MOSS-Image Turbo"]["checkpoint"] = "moss/moss_base.safetensors"
    assert svc.follow_checkpoint("MOSS-Image Turbo", "moss/moss_base.safetensors") is None


def test_forges_own_saves_never_switch(svc, forge):
    """The bug this replaced: a checkpoint tried once on Forge's preset made that preset take over the checkpoint."""
    svc.save_new("Moss-Image", "No Lora", screen(checkpoint="moss/moss_base.safetensors"))
    forge.opts.data["forge_preset_models"]["Moss-Image"] = {"checkpoint": "moss/moss_turbo.safetensors"}
    assert svc.follow_checkpoint("No Lora", "moss/moss_turbo.safetensors") is None
    assert svc.follow_checkpoint("Moss-Image", "moss/moss_base.safetensors") == "No Lora"


def test_a_whole_folder_opens_a_preset_and_a_file_wins_over_it(svc, forge):
    svc.save_new("Moss-Image", "No Lora", screen(checkpoint="moss/moss_base.safetensors"))
    svc.save_new("Moss-Image", "Turbo", screen(checkpoint="moss/moss_turbo.safetensors"))
    svc.set_opens("No Lora", {"folders": ["moss"]})
    assert svc.opens("moss/moss_base.safetensors") == "No Lora"
    assert svc.opens("moss/moss_turbo.safetensors") == "Turbo"  # its own line beats the folder
    assert svc.opens("sdxl/pony.safetensors") is None

    # the preset switched to gets the checkpoint chosen: Forge selects the one the preset has saved
    forge.opts.data["forge_preset_models"]["No Lora"]["checkpoint"] = "moss/moss_turbo.safetensors"
    assert svc.follow_checkpoint("Turbo", "moss/moss_base.safetensors") == "No Lora"
    assert forge.opts.data["forge_preset_models"]["No Lora"]["checkpoint"] == "moss/moss_base.safetensors"
    assert svc.follow_checkpoint("Moss-Image", "moss/moss_turbo.safetensors") == "Turbo"


def test_a_checkpoint_opens_one_preset(svc, forge):
    svc.save_new("Moss-Image", "Turbo A", screen())
    result = svc.save_new("Moss-Image", "Turbo B", screen())
    assert "moss_turbo.safetensors opened “Turbo A” before; now it opens “Turbo B”." in result["message"]
    assert svc.opens("moss/moss_turbo.safetensors") == "Turbo B"
    result = svc.set_opens("Turbo A", {"files": ["moss/moss_turbo.safetensors"], "folders": ["moss"]})
    assert result["message"].startswith("“Turbo A” now opens with 1 checkpoint and the folder moss.")
    assert svc.opens("moss/moss_turbo.safetensors") == "Turbo A"
    assert svc.opens("moss/moss_base.safetensors") == "Turbo A"
    assert svc.follow_checkpoint("Turbo A", "moss/moss_base.safetensors") is None  # it is the one on screen


def test_update_adds_the_checkpoint_in_use(svc, forge):
    svc.save_new("Moss-Image", "Turbo", screen(checkpoint="moss/moss_turbo.safetensors"))
    svc.update("Turbo", screen(checkpoint="moss/moss_base.safetensors"))
    assert svc.opens("moss/moss_base.safetensors") == "Turbo"
    assert svc.opens("moss/moss_turbo.safetensors") == "Turbo"
    svc.update("Moss-Image", screen(checkpoint="moss/moss_base.safetensors"))  # Forge's own preset, updated on purpose
    assert svc.opens("moss/moss_base.safetensors") == "Moss-Image"


def test_the_panel_saves_what_it_could_not_list(svc, forge):
    svc.state.set_opens_table({"Moss-Image": {"files": ["moss/old_gone.safetensors", "moss/moss_base.safetensors"],
                                              "folders": ["offline drive"]}})
    panel = svc.opens_panel("Moss-Image")
    moss = next(g for g in panel["groups"] if g["folder"] == "moss")
    assert [c["label"] for c in moss["checkpoints"]] == ["moss_base.safetensors", "moss_turbo.safetensors"]
    assert moss["checkpoints"][0]["pinned_by"] == "Moss-Image" and moss["checkpoints"][1]["opens"] is None
    svc.set_opens("Moss-Image", {"files": []})
    assert svc.state.opens_table() == {"Moss-Image": {"files": ["moss/old_gone.safetensors"],
                                                      "folders": ["offline drive"]}}


def test_deeper_folders_and_gone_presets(svc, forge):
    svc.save_new("Moss-Image", "Mine", screen())
    svc.state.set_opens_table({"Mine": {"folders": ["moss"]}, "Gone": {"files": ["moss/moss_base.safetensors"]},
                               "Moss-Image": {"folders": ["moss/sub"]}})
    assert svc.opens("moss/moss_base.safetensors") == "Mine"  # "Gone" is not a preset any more
    assert svc.opens("moss\\sub\\x.safetensors") == "Moss-Image"  # the deepest folder wins


def test_the_list_starts_from_the_users_presets(tmp_path, monkeypatch):
    user = [editor_dict(registry_forge.FLUX3, name) for name in ("Mine", "Twin A", "Twin B", "Bare")]
    models = {"Mine": {"checkpoint": "flux3/flux3_klein.safetensors [0123abcd]"},
              "Twin A": {"checkpoint": "sdxl/pony.safetensors"}, "Twin B": {"checkpoint": "sdxl/pony.safetensors"},
              "Moss-Image": {"checkpoint": "moss/moss_turbo.safetensors"}}
    forge = registry_forge.build(tmp_path, monkeypatch, user=user, models=models)
    svc = service(forge, tmp_path)
    assert svc.opens("flux3/flux3_klein.safetensors") == "Mine"
    assert svc.opens("sdxl/pony.safetensors") is None  # two of them have it
    assert svc.opens("moss/moss_turbo.safetensors") is None  # Forge's own preset starts with none
    assert read(tmp_path / "state.json")["checkpoints"] == {"Mine": {"files": ["flux3/flux3_klein.safetensors"]}}
    # once made, the list is the user's: a later save of Forge's is not picked up again
    forge.opts.data["forge_preset_models"]["Bare"] = {"checkpoint": "moss/moss_base.safetensors"}
    assert service(forge, tmp_path).opens("moss/moss_base.safetensors") is None


# endregion

# region suggestions


def _suggestions(tmp_path):
    folder = tmp_path / "moss-image-forge-neo"
    folder.mkdir()
    (folder / "model_profiles.json").write_text(json.dumps({"version": 1, "profiles": [
        {"preset": "moss", "name": "Turbo 8 steps",
         "values": {"sampler": "Euler", "scheduler": "MOSS", "steps": 8, "cfg": 1, "prompt": "<lora:moss_8step:1>"}},
        {"preset": "flux3", "name": "Base", "values": {"steps": 50, "cfg": 4, "sampler": "Nope"}},
        {"preset": "*", "name": "Draft", "values": {"steps": 4}},
    ]}), encoding="utf-8")
    return [("moss-image-forge-neo", str(folder))]


def test_a_suggestion_becomes_a_preset(tmp_path, monkeypatch):
    forge = registry_forge.build(tmp_path, monkeypatch, ext_dirs=_suggestions(tmp_path))
    svc = service(forge, tmp_path)
    svc.enter("Moss-Image")
    state = json.loads(svc.page_state("Moss-Image"))
    assert [(s["name"], s["target"], s["added"]) for s in state["suggestions"]] == [
        ("Turbo 8 steps", "Moss-Image Turbo 8 steps", False)]

    result = svc.add_suggestion("Moss-Image", state["suggestions"][0]["id"], screen(checkpoint="moss/moss_base.safetensors"))
    assert result["select"] == "Moss-Image Turbo 8 steps"
    preset = read(forge.presets_dir / "user.json")[0]
    assert (preset["t2i"]["step"], preset["t2i"]["scheduler"], preset["t2i"]["cfg"]) == (8, "MOSS", 1.0)
    assert preset["hr"]["step"] == 8 and preset["i2i"]["step"] == 8  # Hires. fix follows txt2img
    assert preset["t2i"]["shift"] == 5.0  # what the suggestion leaves out stays the arch's
    assert svc.state.tokens("Moss-Image Turbo 8 steps") == {"prompt": ["<lora:moss_8step:1>"]}
    # the models on screen, so the new preset loads with a Text Encoder
    assert forge.opts.data["forge_preset_models"]["Moss-Image Turbo 8 steps"]["modules"]

    assert json.loads(svc.page_state("Moss-Image"))["suggestions"][0]["added"] is True
    with pytest.raises(ProfileError):
        svc.add_suggestion("Moss-Image", state["suggestions"][0]["id"], screen())


def test_a_suggestion_with_a_missing_sampler_warns(tmp_path, monkeypatch):
    forge = registry_forge.build(tmp_path, monkeypatch, ext_dirs=_suggestions(tmp_path))
    svc = service(forge, tmp_path)
    sid = json.loads(svc.page_state("FLUX.3 Image"))["suggestions"][0]["id"]
    result = svc.add_suggestion("FLUX.3 Image", sid, screen(checkpoint="flux3/flux3_klein.safetensors"))
    assert any("Nope" in w for w in result["warnings"])
    preset = read(forge.presets_dir / "user.json")[0]
    assert preset["name"] == "FLUX.3 Image Base" and preset["t2i"]["sampler"] == "Euler"


# endregion

# region export / import


def test_export_then_import(svc, forge, tmp_path, monkeypatch):
    svc.save_new("Moss-Image", "Turbo", screen())
    svc.set_tokens("Turbo", {"prompt": "<lora:a:1>"}, None)
    svc.set_opens("Turbo", {"folders": ["moss"]})
    exported = svc.export("Moss-Image")
    entry = exported["presets"][0]
    assert entry["preset"]["name"] == "Turbo" and entry["tokens"] == {"prompt": ["<lora:a:1>"]}
    assert entry["opens"] == {"folders": ["moss"]}
    assert entry["models"]["modules"] == ["moss_vae.safetensors", "moss_te.safetensors"]
    with pytest.raises(ProfileError):
        svc.export("SDXL")

    other = registry_forge.build(tmp_path / "other", monkeypatch)
    svc2 = service(other, tmp_path / "other")
    result = svc2.import_presets(json.dumps(exported))
    assert "Turbo" in result["choices"]
    assert other.main_entry.ALL_PRESETS["Turbo"].t2i.step == 8
    assert other.opts.data["forge_preset_models"]["Turbo"]["modules"] == [
        "/models/VAE/moss_vae.safetensors", "/models/text_encoder/moss_te.safetensors"]
    assert svc2.state.tokens("Turbo") == {"prompt": ["<lora:a:1>"]}
    assert svc2.opens("moss/moss_base.safetensors") == "Turbo"
    # importing again does not overwrite: the name gets a number, and it takes no checkpoint from "Turbo"
    svc2.import_presets(json.dumps(exported))
    assert "Turbo 2" in other.main_entry.ALL_PRESETS
    assert svc2.opens("moss/moss_base.safetensors") == "Turbo" and "Turbo 2" not in svc2.state.opens_table()


def test_import_a_suggestion_file_and_reject_junk(svc, forge):
    text = json.dumps({"profiles": [{"preset": "moss", "name": "Fast", "values": {"steps": 6}},
                                    {"preset": "nothere", "name": "X", "values": {"steps": 6}}]})
    result = svc.import_presets(text)
    assert "Moss-Image Fast" in result["message"] and "1 left out" in result["message"]
    for junk in ("", "not json", json.dumps({"x": 1}), json.dumps({"presets": [{"preset": {"arch": "nothere"}}]})):
        with pytest.raises(ProfileError):
            svc.import_presets(junk)


# endregion

# region migration


OLD = {"version": 1, "profiles": {
    "moss": [{"id": "u:1", "name": "Turbo", "scope": "checkpoint",
              "values": {"model": {"checkpoint": "moss/moss_turbo.safetensors"}, "txt2img": {"steps": 8, "cfg": 1.0},
                         "tokens": {"prompt": ["<lora:moss_8step:1>"]}}},
             {"id": "u:2", "name": "My Forge preset", "scope": "preset", "values": {"txt2img": {"steps": 50}}}],
    "*": [{"id": "u:3", "name": "Draft", "scope": "global", "values": {"txt2img": {"steps": 4}}}],
    "h3i": [{"id": "u:4", "name": "LCM", "scope": "preset", "values": {"txt2img": {"steps": 6}}}]},
    "defaults": {"moss": "u:1"}, "active": {"moss": "u:1"}, "snapshots": ["moss"]}


def test_old_profiles_become_presets_once_and_the_file_stays(svc, forge, tmp_path):
    old = tmp_path / "model_profiles.json"
    old.write_text(json.dumps(OLD), encoding="utf-8")
    before = old.read_bytes()
    assert json.loads(svc.page_state("Moss-Image"))["migration"] == 2  # h3i is not installed, "*" cannot be

    result = svc.migrate()
    assert "Moss-Image Turbo" in result["choices"] and "Moss-Image My Forge preset" in result["choices"]
    assert "1 for every preset" in result["message"] and "1 of models not installed" in result["message"]
    assert forge.main_entry.ALL_PRESETS["Moss-Image Turbo"].hr.step == 8
    assert forge.opts.data["forge_preset_models"]["Moss-Image Turbo"]["checkpoint"] == "moss/moss_turbo.safetensors"
    assert svc.state.tokens("Moss-Image Turbo") == {"prompt": ["<lora:moss_8step:1>"]}
    assert old.read_bytes() == before
    assert json.loads(svc.page_state("Moss-Image"))["migration"] == 0
    with pytest.raises(ProfileError):
        svc.migrate()


def test_declining_the_conversion(svc, tmp_path):
    (tmp_path / "model_profiles.json").write_text(json.dumps(OLD), encoding="utf-8")
    svc.decline_migration()
    assert json.loads(svc.page_state("Moss-Image"))["migration"] == 0
    assert PresetState(str(tmp_path / "state.json")).migration == "declined"


# endregion


def test_infotext_and_page_state(svc, forge):
    forge.opts.data["forge_preset_models"] = {"Moss-Image": {"checkpoint": "moss/moss_base.safetensors"}}
    assert svc.infotext_name("Moss-Image", "moss/moss_base.safetensors [0123abcd]") == "Moss-Image"
    assert svc.infotext_name("Moss-Image", "sdxl/pony.safetensors") is None
    assert svc.infotext_name("SDXL", "sdxl/pony.safetensors") == "SDXL"
    state = json.loads(svc.page_state("Moss-Image"))
    assert (state["arch"], state["arch_name"], state["builtin"], state["exportable"]) == ("moss", "Moss-Image", True, 0)
    assert json.loads(svc.page_state("FLUX.3 Image"))["builtin"] is False
