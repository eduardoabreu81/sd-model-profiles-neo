// Model Profiles for Forge Neo, on a Forge Neo with the preset registry: the 💾 save panel, the ⋯ menu, export /
// import and the offer to convert the old profiles. The server keeps everything; this script reads the state it
// publishes in #model_presets_state and sends commands through #model_presets_cmd and a hidden button. On an older
// Forge Neo these elements do not exist and nothing here runs (javascript/model_profiles.js does the work there).

(() => {
    const ID = {
        save: "model_presets_save",
        more: "model_presets_more",
        state: "model_presets_state",
        cmd: "model_presets_cmd",
        run: "model_presets_run",
    };
    let menu = null;
    let offered = false;

    const app = () => (typeof gradioApp === "function" ? gradioApp() : document);
    const byId = (id) => app().querySelector(`#${id}`) || document.getElementById(id);
    const field = (id) => {
        const el = byId(id);
        return el && el.querySelector("textarea, input");
    };

    function readState() {
        const box = field(ID.state);
        try {
            return JSON.parse((box && box.value) || "{}");
        } catch {
            return {};
        }
    }

    // write a command for the server, then press the hidden button that reads it
    function send(op, data = {}) {
        const box = field(ID.cmd);
        const button = byId(ID.run);
        if (!box || !button) return;
        box.value = JSON.stringify({ op, data, nonce: Date.now() });
        box.dispatchEvent(new Event("input", { bubbles: true }));
        setTimeout(() => button.click(), 0); // let Gradio take the new value first
    }

    // after a command: hand an export over as a file
    window.modelPresetsAfterCommand = () => {
        const state = readState();
        if (!state.export) return;
        const blob = new Blob([JSON.stringify(state.export, null, 2) + "\n"], { type: "application/json" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = `model_presets-${state.arch || "presets"}.json`;
        document.body.appendChild(a);
        a.click();
        setTimeout(() => {
            URL.revokeObjectURL(a.href);
            a.remove();
        }, 1000);
    };

    function ask(message, value) {
        const answer = window.prompt(message, value ?? "");
        return answer === null ? null : answer.trim();
    }

    function closeMenu() {
        if (menu) menu.remove();
        menu = null;
    }

    function place(anchor, alignRight) {
        document.body.appendChild(menu);
        const r = anchor.getBoundingClientRect();
        const wanted = alignRight ? r.right - menu.offsetWidth : r.left;
        const left = Math.min(wanted, window.innerWidth - menu.offsetWidth - 8);
        menu.style.left = `${Math.max(8, left + window.scrollX)}px`;
        menu.style.top = `${r.bottom + 4 + window.scrollY}px`;
    }

    function element(tag, className, text) {
        const el = document.createElement(tag);
        if (className) el.className = className;
        if (text !== undefined) el.textContent = text;
        return el;
    }

    // a small panel under the anchor: a heading, a text, an optional name field and buttons
    function panel(anchor, { title, text, name, buttons }) {
        closeMenu();
        menu = element("form", "model-profiles-menu model-profiles-panel");
        menu.appendChild(element("div", "heading", title));
        let input = null;
        if (name !== undefined) {
            input = element("input");
            input.type = "text";
            input.value = name;
            input.placeholder = "Preset name";
            input.setAttribute("aria-label", "Preset name");
            menu.appendChild(input);
        }
        if (text) menu.appendChild(element("p", "note", text));
        const row = element("div", "actions");
        for (const b of buttons) {
            const button = element("button", b.primary ? "primary" : "", b.label);
            button.type = b.primary ? "submit" : "button";
            if (!b.primary) {
                button.addEventListener("click", () => {
                    closeMenu();
                    if (b.run) b.run();
                });
            }
            row.appendChild(button);
        }
        menu.appendChild(row);
        const primary = buttons.find((b) => b.primary);
        menu.addEventListener("submit", (e) => {
            e.preventDefault();
            const value = input ? input.value.trim() : null;
            if (input && !value) {
                input.focus();
                return;
            }
            closeMenu();
            if (primary && primary.run) primary.run(value);
        });
        place(anchor, false);
        if (input) {
            input.focus();
            input.select();
        } else {
            const first = menu.querySelector("button");
            if (first) first.focus();
        }
    }

    function savePanel(anchor) {
        const state = readState();
        if (!state.preset) return;
        panel(anchor, {
            title: `Save as a new ${state.arch_name || ""} preset`,
            name: `${state.preset} 2`,
            text:
                "Sampler, schedule, steps, CFG, Shift and Hires. fix of txt2img and img2img, with the checkpoint, " +
                "VAE / Text Encoder and Low Bits in use. The image size stays the preset's. " +
                `“${state.preset}” keeps the models it had when you selected it.`,
            buttons: [
                { label: "Save", primary: true, run: (name) => send("save_new", { name }) },
                { label: "Cancel" },
            ],
        });
    }

    function migrationPanel(anchor, count) {
        panel(anchor, {
            title: "Model Profiles",
            text:
                `Forge's UI Presets now keep several setups per model. Turn your ${count} profile(s) from ` +
                "model_profiles.json into presets? That file stays as it is.",
            buttons: [
                { label: "Convert", primary: true, run: () => send("migrate") },
                { label: "Not now" },
                { label: "No, thanks", run: () => send("decline") },
            ],
        });
    }

    function editTokens(state) {
        const tokens = state.tokens || {};
        const prompt = ask(
            `Words "${state.preset}" adds to the prompt, separated by commas (LoRA tags such as <lora:name:1>).\n` +
                "They are removed again when you switch to another preset. Leave empty for none.",
            (tokens.prompt || []).join(", "),
        );
        if (prompt === null) return;
        const negative = ask("Words it adds to the negative prompt (optional):", (tokens.negative || []).join(", "));
        if (negative === null) return;
        send("tokens", { prompt, negative });
    }

    function importFile() {
        const input = document.createElement("input");
        input.type = "file";
        input.accept = ".json,application/json";
        input.addEventListener("change", () => {
            const file = input.files && input.files[0];
            if (!file) return;
            file.text().then((text) => send("import", { text }));
        });
        input.click();
    }

    function openMenu(anchor, items) {
        closeMenu();
        menu = element("div", "model-profiles-menu");
        menu.setAttribute("role", "menu");
        for (const item of items) {
            if (item.separator) {
                menu.appendChild(element("div", "separator"));
                continue;
            }
            if (item.heading) {
                menu.appendChild(element("div", "heading", item.heading));
                continue;
            }
            const b = element("button");
            b.type = "button";
            b.setAttribute("role", "menuitem");
            b.appendChild(element("span", "", item.label));
            if (item.detail) b.appendChild(element("small", "", item.detail));
            if (item.disabled) b.disabled = true;
            b.addEventListener("click", (e) => {
                e.stopPropagation();
                if (!item.keepOpen) closeMenu();
                item.run();
            });
            menu.appendChild(b);
        }
        place(anchor, true);
        const first = menu.querySelector("button:not([disabled])");
        if (first) first.focus();
    }

    function historyMenu(anchor, state) {
        const entries = state.history || [];
        const items = [{ heading: `History of the ${state.arch_name} presets` }];
        if (!entries.length) items.push({ label: "Nothing recorded yet", disabled: true });
        for (const e of entries) {
            items.push({
                label: `${e.at} · “${e.name}”`,
                detail: `${e.reason}${e.summary ? " · " + e.summary : ""}`,
                run: () => send("restore", { entry: e.id }),
            });
        }
        openMenu(anchor, items);
    }

    function mainMenu(anchor) {
        const state = readState();
        if (!state.preset) return;
        const tokens = state.tokens || {};
        const count = (tokens.prompt || []).length + (tokens.negative || []).length;
        const items = [
            { label: "Save as new preset…", keepOpen: true, run: () => savePanel(anchor) },
            {
                label: `Update “${state.preset}” from the screen`,
                detail: state.builtin ? "Forge's own preset: kept in overrides.json" : "the previous version goes to History",
                run: () => send("update"),
            },
            { separator: true },
            { label: "Prompt tokens / LoRA…", detail: count ? `${count} set` : "none", run: () => editTokens(state) },
        ];
        const suggestions = state.suggestions || [];
        if (suggestions.length) {
            items.push({ separator: true }, { heading: `Suggested for ${state.arch_name}` });
            for (const s of suggestions) {
                items.push({
                    label: s.added ? `“${s.target}”` : `Add “${s.target}”`,
                    detail: s.added ? "already a preset" : `${s.source}${s.summary ? " · " + s.summary : ""}`,
                    disabled: s.added,
                    run: () => send("suggestion", { id: s.id }),
                });
            }
        }
        items.push(
            { separator: true },
            { label: "History…", detail: `${(state.history || []).length} entries`, keepOpen: true, run: () => historyMenu(anchor, state) },
            {
                label: `Export my ${state.arch_name} presets`,
                detail: state.exportable ? `${state.exportable} preset(s)` : "none of yours yet",
                disabled: !state.exportable,
                run: () => send("export"),
            },
            { label: "Import presets…", run: importFile },
        );
        if (state.migration) {
            items.push({
                label: "Convert old profiles into presets…",
                detail: `${state.migration} profile(s) in model_profiles.json`,
                keepOpen: true,
                run: () => migrationPanel(anchor, state.migration),
            });
        }
        openMenu(anchor, items);
    }

    document.addEventListener("click", (e) => {
        const target = e.target instanceof Element ? e.target : null;
        if (!target) return;
        const more = target.closest(`#${ID.more}`);
        const save = target.closest(`#${ID.save}`);
        if (menu && !menu.contains(target) && !more && !save) closeMenu();
        if (save) {
            if (menu) closeMenu();
            else savePanel(save);
        } else if (more) {
            if (menu) closeMenu();
            else mainMenu(more);
        }
    });
    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape") closeMenu();
    });

    // once per page load: offer to convert the profiles of the previous version, until the user answers
    const start = () => {
        let tries = 0;
        const wait = setInterval(() => {
            const state = readState();
            const more = byId(ID.more);
            if (++tries > 100 || offered) {
                clearInterval(wait);
                return;
            }
            if (!more || !state.preset) return;
            clearInterval(wait);
            offered = true;
            if (state.migration && !menu) migrationPanel(more, state.migration);
        }, 300);
    };
    if (typeof onUiLoaded === "function") onUiLoaded(start);
    else window.addEventListener("load", start);
})();
