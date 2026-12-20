"""On a Forge Neo with the preset registry: 💾 and ⋯ right after Forge's UI Preset dropdown (created from the
after_component callback, so they sit in Forge's own model row), and the events that tie them to Forge's controls.
The page script (javascript/model_presets.js) runs the menu and the save panel and sends commands through hidden
components. There is no dropdown of the extension's own: Forge's UI Preset dropdown lists the presets."""

from __future__ import annotations

import html
import json
import logging
import threading
from types import SimpleNamespace

import gradio as gr

from . import fields
from .fields import ProfileError

logger = logging.getLogger("model_profiles")

COMPONENTS: dict = {}
# the image size is never taken from the screen, so its controls are not needed
SETTING_SLOTS = [(key, elem) for key, elem in fields.ELEM_IDS.items() if key[1] not in ("width", "height")]
MODEL_SLOTS = list(fields.MODEL_ELEM_IDS.items())
PROMPT_SLOTS = [(("txt2img", "prompt"), "txt2img_prompt"), (("txt2img", "negative"), "txt2img_neg_prompt"),
                (("img2img", "prompt"), "img2img_prompt"), (("img2img", "negative"), "img2img_neg_prompt")]
NEEDED = ["forge_ui_preset", *(e for _, e in MODEL_SLOTS), *(e for _, e in SETTING_SLOTS),
          *(e for _, e in PROMPT_SLOTS)]
QUIET = dict(queue=False, show_progress=False)
AFTER_COMMAND_JS = "() => { if (window.modelPresetsAfterCommand) modelPresetsAfterCommand(); }"

state = SimpleNamespace(service=None, controls=None, bound=False)


def _opt(name: str, default=True):
    from modules import shared
    return getattr(shared.opts, name, default)


def _in_blocks() -> bool:
    return gr.context.Context.root_block is not None and gr.context.Context.block is not None


def _keep_out_of_config(component):
    component.do_not_save_to_config = True
    return component


def capture(component, **kwargs):
    elem_id = getattr(component, "elem_id", None)
    if not elem_id or state.service is None:
        return
    COMPONENTS[elem_id] = component
    try:
        if elem_id == "forge_ui_preset" and state.controls is None and _in_blocks():
            state.controls = _build()
        if not state.bound:
            _bind()
    except Exception:
        logger.exception("Model Profiles: could not set up its buttons; Forge works as before")
        state.bound = True  # do not retry on every component


def _build():
    from modules.ui_components import ToolButton

    def hidden_text(elem_id):
        return _keep_out_of_config(gr.Textbox(value="", show_label=False, container=False, elem_id=elem_id,
                                              elem_classes=["model-profiles-hidden"]))

    c = SimpleNamespace()
    c.save = _keep_out_of_config(ToolButton(value="\U0001f4be", elem_id="model_presets_save",
                                            tooltip="Save the screen as a preset"))
    c.more = _keep_out_of_config(ToolButton(value="⋯", elem_id="model_presets_more", tooltip="Preset options"))
    # the page script talks to the server through these; hidden by CSS (visible=False would not reach the page)
    c.state = hidden_text("model_presets_state")
    c.cmd = hidden_text("model_presets_cmd")
    c.run = _keep_out_of_config(gr.Button("model_presets_run", elem_id="model_presets_run",
                                          elem_classes=["model-profiles-hidden"]))
    c.previous = gr.State("")
    return c


# region values in and out


def _prompts_in(values) -> dict:
    out: dict = {}
    for ((tab, part), _), text in zip(PROMPT_SLOTS, values):
        out.setdefault(tab, {})[part] = text or ""
    return out


def _prompt_updates(before: dict, after: dict | None) -> list:
    updates = []
    for (tab, part), _ in PROMPT_SLOTS:
        new = (after or {}).get(tab, {}).get(part)
        updates.append(gr.update(value=new) if after is not None and new != before[tab][part] else gr.update())
    return updates


def _settings_updates(settings: dict | None) -> list:
    settings = settings or {}
    return [gr.update(value=settings[tab][field]) if field in (settings.get(tab) or {}) else gr.update()
            for (tab, field), _ in SETTING_SLOTS]


def _screen(values) -> dict:
    model = {field: values[n] for n, (field, _) in enumerate(MODEL_SLOTS)}
    settings: dict = {}
    for n, ((tab, field), _) in enumerate(SETTING_SLOTS):
        settings.setdefault(tab, {})[field] = values[len(MODEL_SLOTS) + n]
    return {"model": model, "settings": settings}


def _preset_update(result: dict):
    """Forge's UI Preset dropdown after a command: the refreshed list and, for a new preset, the switch to it (Forge's
    own change event then applies it)."""
    if result.get("choices") is None:
        return gr.update()
    if result.get("select"):
        return gr.update(choices=result["choices"], value=result["select"])
    return gr.update(choices=result["choices"])


# endregion

# region handlers


def on_load(preset):
    preset = preset or ""
    svc = state.service
    if preset:
        svc.enter(preset)
    return svc.page_state(preset), preset


def on_preset(preset, previous, *prompt_values):
    svc = state.service
    preset = preset or ""
    prompts = _prompts_in(prompt_values)
    after = None
    try:
        # Forge saves its options for the new preset at the same moment; save ours a little later
        changed, after = svc.switch(previous, preset, prompts, save=False)
        if changed:
            threading.Timer(1.5, svc.native.save_options).start()
    except Exception:
        logger.exception("Model Profiles: could not switch from %s to %s", previous, preset)
    return [svc.page_state(preset), preset] + _prompt_updates(prompts, after)


def on_checkpoint(checkpoint, preset):
    """Choosing a checkpoint in Forge's list switches to the preset it opens (⋯ > Checkpoints that open this preset)."""
    svc = state.service
    target = None
    if _opt("model_profiles_link_checkpoint"):
        try:
            target = svc.follow_checkpoint(preset or "", checkpoint)
        except Exception:
            logger.exception("Model Profiles: could not look for the preset of %s", checkpoint)
    if not target:
        return gr.update()
    logger.info("Model Profiles: %s opens the preset \"%s\"; switching to it", checkpoint, target)
    return gr.update(value=target)


def on_command(raw, preset, *values):
    """[UI Preset, state, *settings, *prompts]"""
    svc = state.service
    preset = preset or ""
    n_model, n_settings = len(MODEL_SLOTS), len(SETTING_SLOTS)
    screen = _screen(values[:n_model + n_settings])
    prompts = _prompts_in(values[n_model + n_settings:])
    result, export, panel = {}, None, None
    try:
        cmd = json.loads(raw or "{}")
        op, data = cmd.get("op"), cmd.get("data") or {}
        if op == "save_new":
            result = svc.save_new(preset, data.get("name"), screen)
        elif op == "update":
            result = svc.update(preset, screen)
        elif op == "tokens":
            result = svc.set_tokens(preset, data, prompts)
        elif op == "opens_panel":
            panel = svc.opens_panel(preset)
        elif op == "opens":
            result = svc.set_opens(preset, data)
        elif op == "suggestion":
            result = svc.add_suggestion(preset, str(data.get("id")), screen)
        elif op == "export":
            export = svc.export(preset)
            result = {"message": f"Exported {len(export['presets'])} preset(s)."}
        elif op == "import":
            result = svc.import_presets(data.get("text"))
        elif op == "migrate":
            result = svc.migrate()
        elif op == "decline":
            result = svc.decline_migration()
        elif op == "restore":
            result = svc.restore(preset, str(data.get("entry")))
        else:
            raise ProfileError(f"Unknown command {op!r}.")
    except (ProfileError, json.JSONDecodeError) as exc:
        gr.Warning(html.escape(str(exc)))
    # toasts show HTML: a <lora:...> tag would vanish
    for w in result.get("warnings") or []:
        gr.Warning(html.escape(w))
    if result.get("message"):
        gr.Info(html.escape(result["message"]))
    return ([_preset_update(result), svc.page_state(preset, export=export, panel=panel)]
            + _settings_updates(result.get("settings")) + _prompt_updates(prompts, result.get("prompts")))


# endregion


def _bind():
    c = state.controls
    if c is None or not _in_blocks() or any(e not in COMPONENTS for e in NEEDED):
        return
    preset = COMPONENTS["forge_ui_preset"]
    checkpoint = COMPONENTS[fields.MODEL_ELEM_IDS["checkpoint"]]
    model = [COMPONENTS[e] for _, e in MODEL_SLOTS]
    settings = [COMPONENTS[e] for _, e in SETTING_SLOTS]
    prompts = [COMPONENTS[e] for _, e in PROMPT_SLOTS]

    # queued, so the messages show as toasts; it only writes files, Forge's own events do the switching
    c.run.click(on_command, inputs=[c.cmd, preset, *model, *settings, *prompts],
                outputs=[preset, c.state, *settings, *prompts], show_progress=False).then(fn=None, js=AFTER_COMMAND_JS, **QUIET)
    preset.change(on_preset, inputs=[preset, c.previous, *prompts], outputs=[c.state, c.previous, *prompts], **QUIET)
    # .input: only the user's own choice, never a checkpoint set by a preset switch
    checkpoint.input(on_checkpoint, inputs=[checkpoint, preset], outputs=[preset], **QUIET)
    gr.context.Context.root_block.load(on_load, inputs=[preset], outputs=[c.state, c.previous], **QUIET)
    state.bound = True
    logger.info("Model Profiles: connected to the UI Preset, model, sampler and prompt controls (preset registry)")
