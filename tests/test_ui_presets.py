"""The Gradio side on a Forge Neo with the preset registry: the buttons are built and bound inside a real gr.Blocks,
and the handlers turn the service's answers into updates of Forge's UI Preset dropdown and prompts."""

import json
import sys
import types

import gradio as gr
import pytest
import registry_forge
from test_registry import prompts, screen, service

from lib_model_profiles import ui_presets


@pytest.fixture
def wired(tmp_path, monkeypatch):
    forge = registry_forge.build(tmp_path, monkeypatch)
    svc = service(forge, tmp_path)

    def ToolButton(value="", tooltip=None, **kwargs):  # noqa: N802 (Forge's patches let it take a tooltip)
        return gr.Button(value=value, **kwargs)

    components = types.ModuleType("modules.ui_components")
    components.ToolButton = ToolButton
    monkeypatch.setitem(sys.modules, "modules.ui_components", components)
    monkeypatch.setattr(ui_presets, "state", types.SimpleNamespace(service=svc, controls=None, bound=False))
    monkeypatch.setattr(ui_presets, "COMPONENTS", {})
    return forge, svc


def test_buttons_are_built_and_bound_in_forges_row(wired):
    with gr.Blocks() as demo:
        with gr.Row():
            prompt_boxes = [gr.Textbox(elem_id=e) for _, e in ui_presets.PROMPT_SLOTS]
            settings = [gr.Slider(elem_id=e) for _, e in ui_presets.SETTING_SLOTS]
        with gr.Row():
            preset = gr.Dropdown(choices=["Moss-Image"], value="Moss-Image", elem_id="forge_ui_preset")
            for c in (*prompt_boxes, *settings, preset):
                ui_presets.capture(c)
            assert ui_presets.state.controls is not None and not ui_presets.state.bound
            for _, e in ui_presets.MODEL_SLOTS:
                ui_presets.capture(gr.Dropdown(elem_id=e))
    assert ui_presets.state.bound
    ids = [getattr(b, "elem_id", None) for b in demo.blocks.values()]
    assert ids.index("forge_ui_preset") < ids.index("model_presets_save") < ids.index("model_presets_more")
    assert len(demo.fns) == 5  # command (+ its page-script step), preset change, checkpoint choice, page load


def _values(s, p):
    model = [s["model"][f] for f, _ in ui_presets.MODEL_SLOTS]
    settings = [s["settings"][tab].get(f) for (tab, f), _ in ui_presets.SETTING_SLOTS]
    texts = [p[tab][part] for (tab, part), _ in ui_presets.PROMPT_SLOTS]
    return [*model, *settings, *texts]


def test_save_command_switches_forges_dropdown(wired):
    _, svc = wired
    svc.enter("Moss-Image")
    cmd = json.dumps({"op": "save_new", "data": {"name": "Turbo"}})
    out = ui_presets.on_command(cmd, "Moss-Image", *_values(screen(), prompts()))
    assert out[0]["value"] == "Turbo" and "Turbo" in out[0]["choices"]
    assert json.loads(out[1])["preset"] == "Moss-Image"
    assert all(u == gr.update() for u in out[2:])  # controls and prompts untouched

    cmd = json.dumps({"op": "tokens", "data": {"prompt": "<lora:x:1>"}})
    out = ui_presets.on_command(cmd, "Turbo", *_values(screen(), prompts()))
    first_prompt = 2 + len(ui_presets.SETTING_SLOTS)
    assert out[0] == gr.update() and out[first_prompt]["value"] == "a cat, <lora:x:1>"

    # restoring the preset on screen puts its values into the controls (the UI Preset does not change)
    svc.update("Turbo", screen(steps=6))
    entry = svc.history.entries("moss")[0]["id"]
    out = ui_presets.on_command(json.dumps({"op": "restore", "data": {"entry": entry}}), "Turbo",
                                *_values(screen(steps=6), prompts()))
    shown = dict(zip([e for _, e in ui_presets.SETTING_SLOTS], out[2:first_prompt]))
    assert shown["txt2img_steps"]["value"] == 8 and shown["img2img_steps"]["value"] == 10

    # an error is a warning, nothing changes
    out = ui_presets.on_command(json.dumps({"op": "save_new", "data": {"name": "Turbo"}}), "Moss-Image",
                                *_values(screen(), prompts()))
    assert out[0] == gr.update()


def test_preset_change_moves_tokens_and_checkpoint_choice_switches(wired):
    forge, svc = wired
    svc.enter("Moss-Image")
    svc.save_new("Moss-Image", "Turbo", screen())
    svc.set_tokens("Turbo", {"prompt": "<lora:x:1>"}, None)
    texts = [p for (tab, part), _ in ui_presets.PROMPT_SLOTS for p in [prompts()[tab][part]]]
    out = ui_presets.on_preset("Turbo", "Moss-Image", *texts)
    assert out[1] == "Turbo" and out[2]["value"] == "a cat, <lora:x:1>"
    assert ui_presets.on_load("Turbo")[1] == "Turbo"

    # what Forge saved by itself does not count; a checkpoint in the list of a preset does
    forge.opts.data["forge_preset_models"]["Moss-Image"] = {"checkpoint": "moss/moss_base.safetensors"}
    assert ui_presets.on_checkpoint("moss/moss_base.safetensors", "Turbo") == gr.update()
    svc.set_opens("Moss-Image", {"files": ["moss/moss_base.safetensors"]})
    assert ui_presets.on_checkpoint("moss/moss_base.safetensors", "Turbo")["value"] == "Moss-Image"
    forge.opts.data["model_profiles_link_checkpoint"] = False
    assert ui_presets.on_checkpoint("moss/moss_base.safetensors", "Turbo") == gr.update()


def test_the_checkpoints_panel_comes_through_the_page_state(wired):
    _, svc = wired
    svc.enter("Moss-Image")
    out = ui_presets.on_command(json.dumps({"op": "opens_panel"}), "Moss-Image", *_values(screen(), prompts()))
    panel = json.loads(out[1])["panel"]
    assert panel["preset"] == "Moss-Image" and [g["folder"] for g in panel["groups"]] == ["flux3", "moss", "sdxl"]

    cmd = json.dumps({"op": "opens", "data": {"folders": ["moss"]}})
    out = ui_presets.on_command(cmd, "Moss-Image", *_values(screen(), prompts()))
    state = json.loads(out[1])
    assert state["panel"] is None and state["opens"] == "the folder moss"
