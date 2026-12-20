// Model Profiles for Forge Neo, on a Forge Neo with the preset registry: the 💾 save panel, the ⋯ menu, the
// checkpoints that open a preset, export / import and the offer to convert the old profiles. The server keeps everything; this script reads the state it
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

    // after a command: open the checkpoints panel, or hand an export over as a file
    window.modelPresetsAfterCommand = () => {
        const state = readState();
        if (state.panel) {
            const more = byId(ID.more);
            if (more) opensPanel(more, state.panel);
            return;
        }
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
                "VAE / Text Encoder and Low Bits in use; choosing that checkpoint later opens the new preset. " +
                "The image size stays the preset's. " +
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

    // the checkpoints and whole folders that open the preset on screen, grouped by folder
    function opensPanel(anchor, data) {
        closeMenu();
        const current = data.preset;
        const files = new Set(data.files || []);
        const folders = new Set(data.folders || []);
        const groups = data.groups || [];
        const total = groups.reduce((n, g) => n + g.checkpoints.length, 0);
        const inFolder = (folder, dir) => !!folder && (dir === folder || dir.startsWith(folder + "/"));
        const folderOf = (key) => (key.includes("/") ? key.slice(0, key.lastIndexOf("/")) : "");
        const coveredBy = (key) => [...folders].some((f) => inFolder(f, folderOf(key)));

        menu = element("form", "model-profiles-menu model-profiles-panel model-profiles-opens");
        menu.appendChild(element("div", "heading", `Checkpoints that open “${current}”`));
        menu.appendChild(
            element(
                "p",
                "note",
                "Choosing one of these in Forge's checkpoint list switches to this preset. A whole folder takes in " +
                    "the checkpoints you add to it later. A checkpoint opens one preset: checking one that opens " +
                    "another preset moves it here.",
            ),
        );
        const filter = element("input");
        filter.type = "search";
        filter.placeholder = "Filter checkpoints";
        filter.setAttribute("aria-label", "Filter checkpoints");
        menu.appendChild(filter);
        const list = element("div", "mp-opens-list");
        menu.appendChild(list);

        const rows = []; // {key, box, note, item, row}
        const folderRows = []; // {folder, box, body, toggle, group, rows}

        function checkbox(checked) {
            const box = element("input");
            box.type = "checkbox";
            box.checked = checked;
            return box;
        }

        function refresh() {
            for (const r of rows) {
                const mine = r.item.pinned_by === current || !r.item.pinned_by;
                const covered = mine && coveredBy(r.key);
                r.box.disabled = covered;
                r.box.checked = covered || files.has(r.key);
                let text = "";
                if (r.item.pinned_by && r.item.pinned_by !== current) {
                    text = files.has(r.key) ? `moves here from “${r.item.pinned_by}”` : `opens “${r.item.pinned_by}”`;
                } else if (covered) {
                    text = "in a folder of this preset";
                } else if (!files.has(r.key) && r.item.opens && r.item.opens !== current) {
                    text = `opens “${r.item.opens}”`;
                }
                r.note.textContent = text;
            }
            for (const f of folderRows) {
                const other = f.group.pinned_by && f.group.pinned_by !== current ? f.group.pinned_by : null;
                f.note.textContent = other ? (folders.has(f.folder) ? `moves here from “${other}”` : `opens “${other}”`) : "";
            }
        }

        function setOpen(f, open) {
            f.body.hidden = !open;
            f.toggle.textContent = open ? "▾" : "▸";
            f.toggle.setAttribute("aria-expanded", String(open));
        }

        for (const group of groups) {
            const wrap = element("div", "mp-opens-group");
            const head = element("div", "mp-opens-folder");
            const toggle = element("button", "mp-opens-toggle");
            toggle.type = "button";
            head.appendChild(toggle);
            const label = element("label");
            let box = null;
            if (group.folder) {
                box = checkbox(folders.has(group.folder));
                label.appendChild(box);
            }
            label.appendChild(element("span", "", `${group.folder || "(models folder)"} · ${group.checkpoints.length}`));
            head.appendChild(label);
            const folderNote = element("small");
            head.appendChild(folderNote);
            wrap.appendChild(head);
            const body = element("div", "mp-opens-files");
            const groupRows = [];
            for (const item of group.checkpoints) {
                const row = element("label", "mp-opens-file");
                const fileBox = checkbox(false);
                row.appendChild(fileBox);
                row.appendChild(element("span", "", item.label));
                const note = element("small");
                row.appendChild(note);
                body.appendChild(row);
                const r = { key: item.key, box: fileBox, note, item, row };
                fileBox.addEventListener("change", () => {
                    if (fileBox.checked) files.add(item.key);
                    else files.delete(item.key);
                    refresh();
                });
                rows.push(r);
                groupRows.push(r);
            }
            wrap.appendChild(body);
            list.appendChild(wrap);
            const f = { folder: group.folder, box, body, toggle, group, rows: groupRows, note: folderNote, wrap };
            folderRows.push(f);
            if (box) {
                box.addEventListener("change", () => {
                    if (box.checked) folders.add(group.folder);
                    else folders.delete(group.folder);
                    refresh();
                });
            }
            toggle.addEventListener("click", () => setOpen(f, body.hidden));
            const mine = group.checkpoints.some((c) => files.has(c.key)) || coveredBy(`${group.folder}/x`);
            setOpen(f, total <= 30 || mine || folders.has(group.folder));
        }
        if (!groups.length) list.appendChild(element("p", "note", "Forge lists no checkpoints."));

        filter.addEventListener("input", () => {
            const words = filter.value.trim().toLowerCase();
            for (const f of folderRows) {
                let shown = 0;
                for (const r of f.rows) {
                    const hit = !words || r.key.toLowerCase().includes(words);
                    r.row.hidden = !hit;
                    if (hit) shown++;
                }
                f.wrap.hidden = !shown;
                if (words && shown) setOpen(f, true);
            }
        });
        filter.addEventListener("keydown", (e) => {
            if (e.key === "Enter") e.preventDefault(); // Enter filters, it does not save
        });

        const actions = element("div", "actions");
        const save = element("button", "primary", "Save");
        save.type = "submit";
        const cancel = element("button", "", "Cancel");
        cancel.type = "button";
        cancel.addEventListener("click", closeMenu);
        actions.append(save, cancel);
        menu.appendChild(actions);
        menu.addEventListener("submit", (e) => {
            e.preventDefault();
            closeMenu();
            send("opens", { files: [...files], folders: [...folders] });
        });
        refresh();
        place(anchor, true);
        filter.focus();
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
            { label: "Checkpoints that open this preset…", detail: state.opens || "no checkpoint", run: () => send("opens_panel") },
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
