<p align="center">
  <img src=".github/banner.jpg" alt="Model Profiles for Forge Neo banner"/>
</p>

# 🎚️ Model Profiles for Forge Neo

<div align="center">

[![Forge Neo](https://img.shields.io/badge/Forge-Neo-blue)](https://github.com/Haoming02/sd-webui-forge-classic/tree/neo)
[![Gradio](https://img.shields.io/badge/Gradio-4.40.0-orange)](https://gradio.app/)
[![Version](https://img.shields.io/badge/Version-0.2.0-brightgreen)](https://github.com/eduardoabreu81/sd-model-profiles-neo)
[![License](https://img.shields.io/badge/License-AGPL--3.0-green.svg)](LICENSE)

> **Extension for [Stable Diffusion WebUI Forge - Neo](https://github.com/Haoming02/sd-webui-forge-classic/tree/neo)**

</div>

Keep **several setups for the same model** - Qwen-Image 2.1 *Base* and *Turbo*, SDXL and Pony, a fast draft and a final pass - and switch between them in one click.

- **Forge Neo with the new presets** (JSON presets, several per model, Settings > System > Preset Editor): Forge's own **UI Presets** are the setups. Model Profiles adds what the Preset Editor does not do: **save the screen as a new preset** of any model (the ones extensions add included) and see it in the UI Preset list at once, **checkpoint follows preset**, **prompt tokens / LoRA per preset**, the **suggestions** model extensions ship, history, backups, export / import, and a one-time conversion of your old profiles
- **Earlier Forge Neo** (per-preset settings in Settings > presets): **profiles**, several per UI Preset. A profile holds what Forge's preset holds: **checkpoint, VAE / Text Encoder, Diffusion in Low Bits, sampler, schedule type, steps, CFG, Shift / Distilled CFG, Hires. steps and CFG**, for txt2img and img2img

The extension finds out which Forge it runs on by itself. Either way the image size stays yours: switching never changes it.

> [!Important]
> Model Profiles builds on Forge Neo's own **UI Presets** and selects model files through Forge's own functions. Nothing of Forge Neo is changed, and generation is never touched. On the new presets, the presets it saves are written to `presets/user.json` exactly as Forge's Preset Editor writes them, so the Preset Editor can change them too.

---

## 🆕 What's New

### v0.2.0 - Native Presets on the New Forge Neo

On a Forge Neo with the [presets update](https://github.com/Haoming02/sd-webui-forge-classic/pull/1680), presets of your own are native: several presets per model (a normal and a turbo one, for example), each with its own checkpoint, VAE / Text Encoder and Low Bits. Model Profiles now works on top of them; an older Forge Neo keeps the profiles exactly as before.
- **💾 Save as preset** - next to **UI Preset**: the sampler, schedule, steps, CFG, Shift and Hires. fix values on screen, with the checkpoint and files in use, become a new preset of the model on screen and are selected at once, with no Reload UI. Works for every model, the ones added by extensions too, which Forge's **Preset Editor** cannot create
- **⋯ menu** - update the selected preset from the screen, prompt tokens / LoRA per preset (added when you choose it, removed when you leave it), the presets suggested by your model extensions (**Add** turns one into a preset), history of the presets the extension changed, and export / import of your presets
- **Checkpoint follows preset** - choosing a checkpoint that one of your presets uses switches to that preset
- **Your old profiles** - on the first start, Model Profiles offers to turn them into presets; the old file is kept as it was
- **Backups** - a daily copy of your preset files and `config.json` before the extension writes them
- **Generation parameters** - `Preset: <name>` records which of your presets made the picture
- **Settings** - in **Settings > System > Model Profiles**, next to Forge's Preset Editor

Full version history: [Changelog](https://github.com/eduardoabreu81/sd-model-profiles-neo/wiki/Changelog) on the wiki.

---

## ✨ Features

### On Forge Neo with the new presets

- **💾 Save as preset**, right after the UI Preset dropdown - the sampler, schedule type, steps, CFG, Shift / Distilled CFG and Hires. steps, CFG and Shift of txt2img and img2img, with the checkpoint, VAE / Text Encoder and Low Bits in use, become a **new preset of the model on screen** (*Moss-Image Turbo* next to *Moss-Image*). It works for any model, the ones extensions add included, which the Preset Editor's "New" cannot do. The UI Preset list shows it right away and switches to it: no Reload UI
  - the image size, batch size and the Hires. sampler stay the preset's
  - the preset you started from keeps the models it had when you selected it (Forge saves every checkpoint you choose into the preset on screen)
- **⋯ > Update "preset" from the screen** - writes the screen into the preset on screen, where the Preset Editor would (`overrides.json` for Forge's own presets, `user.json` for the others); the previous version goes to History
- **Checkpoint follows preset** - each preset has a list of the checkpoints that open it: choosing one of them in Forge's list switches to that preset, with the checkpoint you chose (choose *moss_turbo* on *Moss-Image* and you are on *Moss-Image Turbo*); the preset you left keeps its own checkpoint. Any other checkpoint stays in the preset on screen, so you can try anything without being sent elsewhere
  - **💾 Save as preset** and **Update** add the checkpoint in use to the list; **⋯ > Checkpoints that open this preset** shows every checkpoint by folder, to add or remove them
  - **a whole folder** can open a preset (*MOSS Image*), the checkpoints you put in it later included; a checkpoint listed on its own wins over a folder, and a deeper folder over the one around it
  - a checkpoint or a folder opens one preset: checking one that opens another preset moves it
  - only your choices count, never what Forge saves by itself when you pick a checkpoint, so a checkpoint you tried once on Forge's own preset does not pull you back to it
- **Prompt tokens / LoRA per preset** - a preset can add words to the prompt and the negative prompt, such as the LoRA a *Turbo* needs; switching to another preset removes exactly what it added, and a tag you edited (another weight) is left alone
- **Suggestions** - the `model_profiles.json` files model extensions ship are listed in **⋯** for their model, each with **Add**: it becomes a preset named after the model's preset and the suggestion (*Moss-Image Turbo 8 steps*), with the models on screen and the suggestion's prompt tokens
- **History** - before the extension writes over a preset, the previous version is recorded; restore any of the last entries from **⋯ > History**
- **Backups** - a daily copy of `presets/user.json`, `presets/overrides.json` and Forge's `config.json` before the extension writes to them, plus the previous version of each preset file, in `model_profiles_backups/` (14 days)
- **Export / Import** - your presets of a model (the ones in `user.json`) with their models and prompt tokens, as a file; Import also takes a suggestion file or an export of the earlier version
- **Your old profiles** - on the first start, Model Profiles offers to turn the profiles of `model_profiles.json` into presets (*Moss-Image Turbo*), with their models and prompt tokens. Nothing is converted unless you say so, `model_profiles.json` is left as it is, and **⋯ > Convert old profiles** stays available until you do. Profiles for every preset are left out: presets belong to one model
- **Generation parameters** - `Preset: Moss-Image Turbo`, the UI Preset in use (not written when the generation used another checkpoint than the preset's)

### On earlier Forge Neo

- **One dropdown** on its own row under the model row, listing the profiles of the preset on screen: the ones of the checkpoint in use first, then the preset's, the ones for every preset, the preset's other checkpoints, and the suggestions
- **💾 Save** updates the profile you are using; otherwise it asks for a name and **where the profile applies**:
  - **This checkpoint** - keeps the checkpoint, VAE / Text Encoder and Low Bits, and is applied by itself when you choose that checkpoint in Forge's list (*krea2-4step*)
  - **This preset** - settings only, on top of any checkpoint of the preset (*MOSS normal*, *MOSS turbo*)
  - **Every preset** - steps, CFG, sampler and prompt tokens, listed in every preset (*Draft 4 steps*); Shift / Distilled CFG stay out, since they mean different things per preset
- **⋯** - save as a new profile, set or remove the **★ default**, change where a profile applies, rename, delete
- **★ Default per preset** - leaving a preset puts its starred profile back, so every visit starts from it while the others stay one click away. No star, no change: Forge behaves as before
- **Suggestions** - **Forge default** (the factory values of every preset, including the ones added by model extensions) and any `model_profiles.json` shipped by an extension
- **Prompt tokens / LoRA** - a profile can add words to the prompt and the negative prompt, such as the LoRA a *Turbo* needs; switching to another profile or preset removes exactly what it added, and a tag you edited (another weight) is left alone
- **History** - every time a preset's settings are overwritten, and every time a profile is saved over or deleted, the previous version is recorded; restore any of the last entries from **⋯ > History**
- **Backups** - a daily copy of Forge's `config.json` before the extension writes to it, and of the profiles file, in `model_profiles_backups/` (14 days); the profiles file also keeps its previous version as `model_profiles.json.bak`
- **Export / Import** - share your profiles of a preset as a file; the file uses the same format as the suggestion files below
- **"modified" mark** when the controls no longer match the profile
- **Generation parameters** - `Profile: Turbo 8 steps` (or `(modified)`); *Send to txt2img* and *PNG Info* bring the profile back to the dropdown
- **Safe with model extensions** - presets added at runtime (Qwen-Image 2.1, MiniMax-H3, LTX, MOSS-Image, ...) get their profiles too, and when an extension's panel changes the sampler or steps on a checkpoint switch, the profile's values are applied again
- **Nothing lost** - the first time a preset is written, its current Settings values are kept as the profile *My Forge preset* if you had changed them

## 📦 Installation

1. In Forge Neo, open **Extensions > Install from URL**
2. Paste `https://github.com/eduardoabreu81/sd-model-profiles-neo` and click **Install**
3. Restart Forge Neo

## 🛠️ How to Use

### On Forge Neo with the new presets

1. Pick a **UI Preset** as usual (*Moss-Image*)
2. Set the checkpoint, sampler, steps and the rest the way you want the variant
3. Click **💾** next to the UI Preset dropdown, name it (*Moss-Image Turbo*) and **Save**: the UI Preset list now has it and it is selected
4. Switch between *Moss-Image* and *Moss-Image Turbo* with Forge's UI Preset dropdown - or just choose the turbo checkpoint in Forge's list (it was saved with the preset, so it opens it)
5. Want every checkpoint of a folder to open one of your presets? Select the preset and use **⋯ > Checkpoints that open this preset**, check the folder (*MOSS Image*) and **Save**
6. If the Turbo needs a LoRA, select it and use **⋯ > Prompt tokens / LoRA** (`<lora:name:1>`)
7. Changed your mind about the steps? Set them and use **⋯ > Update "Moss-Image Turbo" from the screen**

The presets are Forge's own: rename or delete them in **Settings > System > Preset Editor** (its list has a 🔄 button to pick up new ones; the UI Preset dropdown needs a Reload UI after the Preset Editor's changes). The extension keeps the prompt tokens and the checkpoints that open each preset in `model_profiles_presets.json` and the history in `model_profiles_presets_history.json`, in Forge's data folder (next to `styles.csv`); prompt tokens and checkpoints follow a preset by name, so renaming it in the Preset Editor leaves them behind. When you update from an earlier version, each of your presets starts out opened by the checkpoint it has saved (unless two of them have the same one); Forge's own presets start with none.

### On earlier Forge Neo

1. Pick a **UI Preset** as usual
2. Set the checkpoint, sampler, steps and the rest the way this model wants them
3. Click **💾**, name the profile (*Turbo 8 steps*) and choose where it applies: this checkpoint, this preset or every preset
4. Set up the other variant and save it too (*Base 20 steps*)
5. Switch with the **Profile** dropdown - or, for checkpoint profiles, just choose the checkpoint; mark the one you use most with **⋯ > ★ Set as default**
6. If the Turbo needs a LoRA, select it and use **⋯ > Prompt tokens / LoRA** (`<lora:name:1>`)

The image size is never part of a profile saved from the screen: switching profiles leaves width and height as they are.

Profiles are kept in `model_profiles.json` in Forge's data folder (next to `styles.csv`), with the history in `model_profiles_history.json` and the backups in `model_profiles_backups/`, so updating the extension never touches them. Profiles of a preset whose extension is turned off stay there and come back with it.

### Settings

On Forge Neo with the new presets: **Settings > System > Model Profiles** (next to the Preset Editor)

| Option | Default |
| --- | --- |
| Choosing a checkpoint in the list switches to the UI Preset it opens (⋯ > Checkpoints that open this preset) | on |
| Write the UI Preset to the generation parameters ("Preset: ...") | on |

On earlier Forge Neo: **Settings > presets > Model Profiles**

| Option | Default |
| --- | --- |
| Leaving a UI Preset puts its ★ default profile back into it | on |
| Choosing a checkpoint in the list applies its checkpoint profile | on |
| Write the profile name to the generation parameters | on |

## 🧩 Suggestions from Extensions

Any extension can suggest settings for its model: put a `model_profiles.json` in the extension's folder. Without Model Profiles installed, the file is simply ignored.

```json
{
  "version": 1,
  "profiles": [
    {"preset": "qwen21", "name": "Base", "values": {"sampler": "Euler", "scheduler": "Simple", "steps": 20, "cfg": 2.5}},
    {"preset": "qwen21", "name": "Turbo", "values": {"scheduler": "Viggle Turbo", "steps": 8, "cfg": 1}},
    {"preset": "h3i", "name": "LCM 6 steps", "values": {"sampler": "LCM", "scheduler": "Simple", "steps": 6, "cfg": 1,
                                                        "img2img": {"steps": 8}}}
  ]
}
```

- `preset` is the model's preset key, its arch (`xl`, `flux`, `qwen21`, or one an extension adds), or `*` for every preset (earlier Forge Neo only)
- top-level settings apply to txt2img and img2img; `txt2img` / `img2img` objects override them
- settings: `sampler`, `scheduler`, `steps`, `cfg`, `shift` (or `distilled_cfg`), and for txt2img `hr_steps`, `hr_cfg`, `hr_shift`; `width` and `height` too, for a model that needs a size of its own (profiles saved from the screen leave the size out)
- model files: `checkpoint`, `modules` (list of file names), `dtype`
- prompt tokens: `prompt` and `negative_prompt` (text with commas, or a list), such as a LoRA tag
- anything left out keeps its current value, so a suggestion can change only the sampler and steps
- a sampler, schedule or file that is not installed is skipped with a warning; the rest is applied

On Forge Neo with the new presets, each suggestion is offered in **⋯** as **Add "*model preset* *name*"** (*Moss-Image Turbo 8 steps*): the new preset starts from the model's preset as it is now, takes the suggestion's settings (Hires. fix follows txt2img unless `hr_steps`, `hr_cfg` or `hr_shift` are given) and the models on screen, unless the suggestion names its own.

## 🙏 Credits

- [Forge Neo](https://github.com/Haoming02/sd-webui-forge-classic/tree/neo) by Haoming02, whose per-preset settings this builds on
- The idea came from [Haoming02/sd-webui-forge-classic#1636](https://github.com/Haoming02/sd-webui-forge-classic/issues/1636)
- sd-aspect-ratio-plus by anxety-solo (no longer on GitHub) for the "one click, no clutter" spirit

---

<div align="center">

Made with ❤️ for the Stable Diffusion community

**[Report Bug](https://github.com/eduardoabreu81/sd-model-profiles-neo/issues)** • **[Request Feature](https://github.com/eduardoabreu81/sd-model-profiles-neo/issues)** • **[☕ Ko-fi](https://ko-fi.com/eduardoabreu81)**

<sub>More Forge Neo extensions at <a href="https://eduardoabreu81.github.io/">eduardoabreu81.github.io</a></sub>

</div>
