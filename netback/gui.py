"""NetBack desktop interface. Network and disk operations run off the Tk thread."""
from collections import deque
from contextlib import closing, nullcontext
from dataclasses import asdict
from datetime import datetime
import json
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from .scan import MODEL, ONLINE_MODEL, scan_result
from .preferences import DHCP, current_settings, describe, dhcp_choice, proposed, save_preferences
from .activity import changes
from .collector import collect, load_policy, output, parse_resolvers, validate_policy
from .history import History
from .repair import repair
from .rules import Evidence, classify
from .setup import interfaces, probe_settings, save_selection, settings_path


def run_action(action, apply=False):
    if not settings_path().is_file():
        raise ValueError("Choose Setup and save your trusted wired connection first.")
    p = load_policy(settings_path())
    dev = p["repair_device"]
    if action == "diagnose":
        evidence = collect(dev, p)
        verdict, reason = classify(evidence)
        return verdict, "\n".join([reason, *evidence.notes, "", *(
            f"{k.replace('_',' ').capitalize()}: {v if v is not None else 'not measured'}"
            for k, v in asdict(evidence).items() if k != "notes")])
    log = History()
    with closing(log.db), (log.lock(dev) if apply else nullcontext()):
        r = repair(dev, p, apply, history=log, trial=action == "trial")
    reason = {"restore_dns": "Set active DNS to " + ", ".join(p["resolvers"]),
              "reactivate_dhcp": "Reactivate the DHCP connection once.",
              "trial_dns": "Try active DNS " + ", ".join(p["resolvers"])}.get(r["reason"], r["reason"])
    if "history_error" in r:
        reason += "\nHistory write failed: " + r["history_error"]
    return r["outcome"], reason


class Desktop:
    def __init__(self, root):
        self.root = root
        root.title("NetBack")
        root.geometry("910x690")
        root.minsize(710, 570)
        self.queue = Queue()
        self.previous = None
        self.monitor_error = None
        self.recent_changes = deque(maxlen=12)
        self.busy = False
        self.buttons = []
        self.profile_buttons = []
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure("TFrame", background="#f1f5f5")
        style.configure("TLabel", background="#f1f5f5", foreground="#1d3640")
        style.configure("TButton", padding=(8, 5))
        style.configure("Treeview", rowheight=24)
        style.configure("Treeview.Heading", background="#dce8ea", foreground="#203e47")
        style.configure("Title.TLabel", foreground="#0b6464", font=("Sans", 22, "bold"))
        frame = ttk.Frame(root, padding=16)
        frame.pack(fill="both", expand=True)
        header = ttk.Frame(frame)
        header.pack(fill="x", pady=(0, 12))
        ttk.Label(header, text="NetBack", style="Title.TLabel").pack(side="left")
        self.setup_btn = ttk.Button(header, text="Trust a connection…", command=self.configure)
        self.setup_btn.pack(side="right")
        self.buttons.append(self.setup_btn)
        prefs = ttk.Button(header, text="Repair settings…", command=self.preferences)
        prefs.pack(side="right")
        self.buttons.append(prefs)
        self.profile_buttons.append(prefs)
        replay = ttk.Button(header, text="Open capture…", command=self.replay)
        replay.pack(side="right", padx=6)
        self.buttons.append(replay)
        self.tabs = ttk.Notebook(frame)
        self.tabs.pack(fill="both", expand=True)
        home = ttk.Frame(self.tabs, padding=12)
        hist = ttk.Frame(self.tabs, padding=12)
        self.tabs.add(home, text="Network")
        self.tabs.add(hist, text="Repair history")
        cols = ("interface", "state", "ipv4", "route")
        self.devices = ttk.Treeview(home, columns=cols, show="headings", height=4)
        for key, title, width in zip(cols, ("Adapter", "State", "IPv4 address", "Default gateway"), (105,180,160,200)):
            self.devices.heading(key, text=title)
            self.devices.column(key, width=width, minwidth=60)
        self.devices.pack(fill="x")
        controls = ttk.Frame(home)
        controls.pack(fill="x", pady=10)
        scan_button = ttk.Button(controls, text="Scan network", command=self.start_scan)
        scan_button.pack(side="left")
        ttk.Label(controls, text="Smart Scan").pack(side="left", padx=(10,4))
        self.providers = {"Off": "off", "Local · Ollama": "local", "Online · OpenAI": "online"}
        self.provider = ttk.Combobox(controls, values=list(self.providers), state="readonly", width=18)
        self.provider.current(0)
        self.provider.pack(side="left")
        self.model_names = {"local": tk.StringVar(value=MODEL), "online": tk.StringVar(value=ONLINE_MODEL)}
        self.key = tk.StringVar()
        self.ai_options = ttk.Frame(home)
        self.model_entry = ttk.Entry(self.ai_options, width=22)
        ttk.Label(self.ai_options, text="Model").pack(side="left")
        self.model_entry.pack(side="left", padx=4)
        self.online_options = ttk.Frame(self.ai_options)
        ttk.Label(self.online_options, text="API key").pack(side="left")
        ttk.Entry(self.online_options, textvariable=self.key, show="*", width=24).pack(side="left", padx=4)
        self.ai_note = ttk.Label(home, wraplength=650)
        self.provider.bind("<<ComboboxSelected>>", lambda _: self.show_ai_options())
        self.buttons.append(scan_button)
        controls = ttk.Frame(home)
        controls.pack(fill="x", pady=(0, 8))
        self.repair_controls = controls
        for name, action, apply in [("Check trusted profile", "diagnose", False), ("Preview repair", "repair", False),
                                    ("Apply repair", "repair", True), ("Preview DNS trial", "trial", False),
                                    ("Apply DNS trial", "trial", True)]:
            b = ttk.Button(controls, text=name, command=lambda a=action,w=apply:self.action(a,w))
            b.pack(side="left", padx=(0,4))
            self.buttons.append(b)
            self.profile_buttons.append(b)
        self.update_profile_buttons()
        self.result = tk.StringVar(value="Scan your network to check IPv4 connectivity and DNS.")
        ttk.Label(home, textvariable=self.result, font=("Sans",12,"bold")).pack(anchor="w")
        self.details = ScrolledText(home, height=6, wrap="word", state="disabled")
        self.details.pack(fill="both", expand=True, pady=(4,10))
        ttk.Label(home, text="What’s happening", font=("Sans",12,"bold")).pack(anchor="w")
        self.feed = ScrolledText(home, height=7, wrap="word", state="disabled")
        self.feed.pack(fill="both", expand=True, pady=(4,0))
        self.hist = ScrolledText(hist, wrap="word", state="disabled", height=12)
        self.hist.pack(fill="both", expand=True)
        bar = ttk.Frame(hist)
        bar.pack(fill="x", pady=8)
        for name, callback in [("Refresh history", self.history), ("Clear history…", lambda:self.history(True))]:
            b = ttk.Button(bar, text=name, command=callback)
            b.pack(side="left", padx=4)
            self.buttons.append(b)
        self.tabs.bind("<<NotebookTabChanged>>", lambda _: self.history() if self.tabs.index("current")==1 and not self.busy else None)
        root.after(80, self.drain)
        self.poll()

    def worker(self, fn, callback):
        def job():
            try:
                answer = fn()
            except Exception as exc:
                self.queue.put((callback, None, str(exc)))
            else:
                self.queue.put((callback, answer, None))
        Thread(target=job, daemon=True).start()

    def drain(self):
        try:
            while True:
                callback, result, error = self.queue.get_nowait()
                callback(result, error)
        except Empty:
            pass
        finally:
            self.root.after(80, self.drain)

    def log(self, text):
        self.feed.configure(state="normal")
        self.feed.insert("end", datetime.now().strftime("%H:%M:%S  ") + text + "\n")
        if int(self.feed.index("end-1c").split(".")[0]) > 300:
            self.feed.delete("1.0","2.0")
        self.feed.see("end")
        self.feed.configure(state="disabled")

    def poll(self):
        self.worker(interfaces, self.inventory_done)

    def inventory_done(self, rows, error):
        if error:
            if error != self.monitor_error:
                self.log("Interface monitoring unavailable: " + error)
            self.monitor_error = error
        else:
            if self.monitor_error:
                self.log("Interface monitoring resumed.")
            self.monitor_error = None
            if self.previous is None:
                self.log(f"Monitoring {len(rows)} system interfaces.")
            else:
                old = {row["device"]:row for row in self.previous}
                new = {row["device"]:row for row in rows}
                if old.keys() - new.keys():
                    self.recent_changes.append("adapter disappeared")
                if new.keys() - old.keys():
                    self.recent_changes.append("adapter appeared")
                for dev in old.keys() & new.keys():
                    for field in ("carrier", "resolvers", "default_routes", "addresses", "profile"):
                        if old[dev][field] != new[dev][field]:
                            event = field + " changed"
                            if field == "carrier":
                                event = "link signal restored" if new[dev][field] else "link signal lost"
                            self.recent_changes.append(event)
                for msg in changes(self.previous, rows):
                    self.log(msg)
            if rows != self.previous:
                self.devices.delete(*self.devices.get_children())
                for row in rows:
                    routes = [r.get("gateway","on-link") for r in row["default_routes"]]
                    self.devices.insert("", "end", values=(row["device"], row["state"],
                                        ", ".join(row["addresses"]) or "—", ", ".join(routes) or "—"))
            self.previous = rows
        self.root.after(3000, self.poll)

    def task(self, label, fn, done):
        if self.busy:
            return
        self.busy = True
        for b in self.buttons:
            b.state(["disabled"])
        self.result.set(label)
        self.log(label)
        def finished(value, error):
            self.busy = False
            for b in self.buttons:
                b.state(["!disabled"])
            self.update_profile_buttons()
            if error:
                self.result.set("Action could not finish")
                self.replace(self.details, error)
                self.log(error)
                messagebox.showerror("NetBack", error, parent=self.root)
            else:
                done(value)
        self.worker(fn, finished)

    @staticmethod
    def replace(widget, text):
        widget.configure(state="normal")
        widget.delete("1.0","end")
        widget.insert("1.0",text)
        widget.configure(state="disabled")

    def update_profile_buttons(self):
        for button in self.profile_buttons:
            button.state(["!disabled"] if settings_path().is_file() else ["disabled"])

    def show_ai_options(self):
        mode = self.providers[self.provider.get()]
        self.ai_options.pack_forget()
        self.ai_note.pack_forget()
        self.online_options.pack_forget()
        if mode != "off":
            self.model_entry.configure(textvariable=self.model_names[mode])
            self.ai_options.pack(before=self.repair_controls, fill="x", pady=(0, 4))
            if mode == "online":
                self.online_options.pack(side="left", padx=6)
                self.ai_note.configure(text="Scanning sends counts, check results and recent event types to OpenAI. API charges may apply.")
                self.ai_note.pack(before=self.repair_controls, anchor="w", pady=(0, 6))

    def start_scan(self):
        smart = self.providers[self.provider.get()]
        model = self.model_names[smart].get().strip() if smart != "off" else None
        key = self.key.get() if smart == "online" else None
        recent = tuple(self.recent_changes)
        def show(result):
            title, text = result
            self.result.set(title)
            self.replace(self.details, text)
            self.log(title + ".")
        self.task("Checking IPv4 connectivity and DNS…", lambda: scan_result(smart, recent, model=model, api_key=key), show)

    def replay(self):
        path = filedialog.askopenfilename(title="Replay a saved observation", filetypes=[("JSON capture", "*.json")])
        if not path:
            return
        try:
            doc = json.loads(Path(path).read_text())
            evidence = Evidence(**doc.get("evidence", doc))
            verdict, reason = classify(evidence)
        except (AttributeError, ValueError, TypeError, OSError) as exc:
            messagebox.showerror("Could not read capture", str(exc), parent=self.root)
            return
        self.tabs.select(0)
        self.result.set("Saved observation · " + verdict.replace("_", " "))
        self.replace(self.details, reason + "\n\n" + json.dumps(asdict(evidence), indent=2))
        self.log(f"Replayed {Path(path).name}. Live actions use the saved connection.")
    
    def action(self, action, apply):
        if apply and not messagebox.askyesno("Apply network change?",
                "Apply one eligible change to the saved connection and verify the result?", parent=self.root):
            return
        label = {"diagnose":"Checking the saved connection…","repair":"Checking repair eligibility…",
                 "trial":"Checking DNS trial eligibility…"}[action]
        if apply:
            label = "Requested a verified repair…" if action=="repair" else "Requested a verified DNS trial…"
        def finished(result):
            verdict, reason = result
            title = verdict.replace("_"," ").capitalize()
            self.result.set(title)
            self.replace(self.details, reason)
            self.log(title + ". " + reason.splitlines()[0])
        self.task(label, lambda:run_action(action,apply), finished)

    def history(self, clear=False):
        if clear and not messagebox.askyesno("Clear repair history?", "Delete this user’s retained repair records?", parent=self.root):
            return
        def read():
            log = History()
            with closing(log.db):
                if clear:
                    log.clear()
                return log.rows(100)
        def show(rows):
            self.replace(self.hist, "\n".join(
                f"{datetime.fromtimestamp(r['time']):%Y-%m-%d %H:%M:%S}   {r['action']}   {r['outcome']}   {r['elapsed_ms']} ms\n    {r['profile']}"
                for r in rows) or "No repair attempts recorded.")
            self.result.set("Ready")
        self.task("Clearing history…" if clear else "Reading history…", read, show)

    def preferences(self):
        try:
            saved = current_settings()
        except (ValueError, OSError, KeyError) as exc:
            messagebox.showerror("Repair settings", str(exc), parent=self.root)
            return
        panel = tk.Toplevel(self.root)
        panel.title("Repair settings")
        panel.transient(self.root)
        panel.grab_set()
        form = ttk.Frame(panel, padding=16)
        form.pack(fill="both", expand=True)
        ttk.Label(form, text=describe(saved)).pack(anchor="w")
        mode = tk.StringVar(value=saved.get("repair_mode", "default"))
        dns = tk.StringVar(value=", ".join(saved["resolvers"]) if saved.get("allow_dns", True) else "off")
        trigger = tk.StringVar(value=DHCP[dhcp_choice(saved)])
        ttk.Label(form, text="Recovery DNS servers in order (or off)").pack(anchor="w", pady=(8,0))
        entry = ttk.Entry(form, width=48, textvariable=dns)
        entry.pack(fill="x")
        ttk.Label(form, text="Reactivate DHCP once when").pack(anchor="w")
        combo = ttk.Combobox(form, values=list(DHCP.values()), textvariable=trigger)
        combo.pack(fill="x")
        def toggle():
            custom = mode.get() == "custom"
            entry.configure(state="normal" if custom else "disabled")
            combo.configure(state="readonly" if custom else "disabled")
        for label, value in [("Default (enrollment choices)", "default"), ("Custom", "custom")]:
            ttk.Radiobutton(form, text=label, variable=mode, value=value, command=toggle).pack(anchor="w")
        toggle()
        def review():
            try:
                key = next(k for k,v in DHCP.items() if v == trigger.get())
                p = proposed(saved, mode.get(), dns.get(), key)
            except ValueError as exc:
                messagebox.showerror("Repair settings", str(exc), parent=panel)
                return
            if messagebox.askyesno("Save these repair settings?", describe(p), parent=panel):
                panel.destroy()
                self.task("Checking repair settings…", lambda: save_preferences(saved, p),
                          lambda _: self.result.set("Repair settings saved"))
        ttk.Button(form, text="Review and save", command=review).pack(anchor="e", pady=(8,0))

    def configure(self):
        candidates = {r["device"]:r for r in self.previous or [] if r["type"]=="ethernet" and r["profile"]}
        if not candidates or self.monitor_error:
            messagebox.showinfo("Connection setup", "Wait for a connected NetworkManager Ethernet interface to appear.", parent=self.root)
            return
        panel = tk.Toplevel(self.root)
        panel.title("Connection setup")
        panel.transient(self.root)
        panel.grab_set()
        form = ttk.Frame(panel,padding=18)
        form.pack(fill="both", expand=True)
        ttk.Label(form,text="Use a working connection whose DNS servers you trust.",wraplength=430).pack(anchor="w",pady=4)
        device = tk.StringVar(value=next(iter(candidates)))
        ttk.Label(form,text="Wired connection").pack(anchor="w")
        ttk.Combobox(form,textvariable=device,values=list(candidates),state="readonly").pack(fill="x",pady=(0,8))
        modes = ["Internet · 1.1.1.1:443 / a.root-servers.net", "Isolated lab · 192.168.77.1:8080 / canary.lab.test"]
        mode = tk.StringVar(value=modes[0])
        ttk.Label(form,text="Connectivity check").pack(anchor="w")
        ttk.Combobox(form,textvariable=mode,values=modes,state="readonly",width=52).pack(fill="x")
        dhcp = tk.BooleanVar(value=False)
        ttk.Checkbutton(form,text="Allow one DHCP reactivation for a missing address or route",variable=dhcp).pack(anchor="w",pady=8)
        def review():
            dev = device.get()
            row = candidates[dev]
            endpoint, port, hostname, expected = probe_settings(str(modes.index(mode.get())+1))
            allow = dhcp.get()
            panel.destroy()
            def approve(servers):
                if not servers:
                    self.result.set("No active DNS servers to save")
                    return
                if not messagebox.askyesno("Trust these settings?", f"{dev} · {row['connection']}\nDNS servers: {', '.join(servers)}\n\nSave this profile for future checks?",parent=self.root):
                    self.result.set("Setup cancelled")
                    return
                def save():
                    p = validate_policy(dict(profile=row["profile"], repair_device=dev,endpoint=endpoint,port=port,
                                      hostname=hostname,expected=expected,resolvers=servers,allow_dhcp=allow))
                    save_selection(dev,servers,p)
                def saved(_):
                    self.result.set(f"Ready to diagnose {dev}")
                    self.log("Saved trusted settings for " + dev + ".")
                self.task("Saving setup…",save,saved)
            self.task("Reading active DNS servers…", lambda:parse_resolvers(output("nmcli","-g","IP4.DNS","device","show",dev)),approve)
        ttk.Button(form,text="Review settings",command=review).pack(anchor="e")


def main():
    try:
        root = tk.Tk()
    except tk.TclError as exc:
        raise SystemExit("NetBack needs a graphical desktop session. Use netback diagnose in a text console.") from exc
    Desktop(root)
    root.mainloop()


if __name__ == "__main__":
    main()
