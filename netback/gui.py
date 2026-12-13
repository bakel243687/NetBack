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
from .appearance import apply_theme

from .scan import MODEL, ONLINE_MODEL, GEMINI_MODEL, scan_result
from .preferences import DHCP, current_settings, describe, dhcp_choice, proposed, save_preferences
from .activity import changes
from .collector import collect, load_policy, output, parse_resolvers, validate_policy
from .history import History
from .repair import repair
from .rules import Evidence, classify, describe_issue
from .setup import interfaces, probe_settings, save_selection, settings_path


def run_action(action, apply=False):
    if not settings_path().is_file():
        raise ValueError("Choose Setup and save your trusted wired connection first.")
    p = load_policy(settings_path())
    dev = p["repair_device"]
    if action == "diagnose":
        evidence = collect(dev, p)
        verdict, reason = classify(evidence)
        return verdict, "\n".join([reason, describe_issue(evidence), "", *(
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


def history_line(r):
    name={"restore_dns":"DNS restore","reactivate_dhcp":"DHCP renewal","trial_dns":"DNS trial"}.get(r["action"],r["action"])
    return (f"{datetime.fromtimestamp(r['time']):%d %b %H:%M}   ·   {name}   ·   {r['outcome'].replace('_',' ')}   ·   {r['elapsed_ms']/1000:.2f} s"
            f"\nScore {(r['score'] or 0):+d}     {r['fault']}     Profile {r['profile'][:8]}")


class Desktop:
    def __init__(self, root):
        self.root = root
        root.title("NetBack")
        root.geometry(f"{min(960,root.winfo_screenwidth()-28)}x{min(740,root.winfo_screenheight()-90)}")
        root.minsize(690,540)
        self.queue = Queue()
        self.previous = None
        self.monitor_error = None
        self.recent_changes = deque(maxlen=12)
        self.busy = False
        self.buttons = []
        self.profile_buttons = []
        style = ttk.Style(root)
        style.theme_use("clam")
        self.style = style
        self.dark = False
        self.target = tk.StringVar()
        self.last = tk.StringVar(value="Loading repair history…")
        self.result = tk.StringVar(value="Starting read-only checks…")
        self.theme()
        header = ttk.Frame(root, padding=(16,9))
        header.pack(fill="x")
        ttk.Label(header,text="NetBack",style="Brand.TLabel").pack(side="left")
        ttk.Label(header,textvariable=self.target,style="Muted.TLabel").pack(side="left",padx=20)
        self.toggle = ttk.Button(header,text="Dark mode",command=self.switch)
        self.toggle.pack(side="right")
        self.tabs = ttk.Notebook(root)
        self.tabs.pack(fill="both",expand=True)
        home,hist,activity,settings = [ttk.Frame(self.tabs,padding=(14,9)) for _ in range(4)]
        for tab,name in zip((home,hist,activity,settings),("Overview","History","Activity","Settings")):
            self.tabs.add(tab,text=name)
        self.home = home
        ttk.Label(home,textvariable=self.result,style="Hero.TLabel",wraplength=630).pack(fill="x")
        ttk.Label(home,textvariable=self.last,style="Muted.TLabel").pack(anchor="w",pady=(3,7))
        cols=("device","role","state","ipv4","gateway")
        table=ttk.Frame(home)
        table.pack(fill="x")
        self.devices=ttk.Treeview(table,columns=cols,show="headings",height=3,selectmode="none",takefocus=False)
        for key,title,width in zip(cols,("Adapter","Role","State","IPv4","Gateway / metric"),(88,142,114,130,162)):
            self.devices.heading(key,text=title,anchor="w")
            self.devices.column(key,width=width,minwidth=60)
        scroll=ttk.Scrollbar(table,command=self.devices.yview)
        self.devices.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y")
        self.devices.pack(fill="x")
        controls=ttk.Frame(home)
        controls.pack(fill="x",pady=7)
        scan_button=ttk.Button(controls,text="Scan network",style="Accent.TButton",command=self.start_scan)
        scan_button.pack(side="left")
        ttk.Label(controls,text="Explanation").pack(side="left",padx=(14,5))
        self.providers = {"Off": "off", "Local · Ollama": "local", "Online · OpenAI": "online", "Online · Gemini": "gemini"}
        self.provider = ttk.Combobox(controls, values=list(self.providers), state="readonly", width=18)
        self.provider.current(0)
        self.provider.pack(side="left")
        self.model_names = {"local": tk.StringVar(value=MODEL), "online": tk.StringVar(value=ONLINE_MODEL), "gemini": tk.StringVar(value=GEMINI_MODEL)}
        self.keys_by_provider = {name: tk.StringVar() for name in ("online", "gemini")}
        self.ai_options = ttk.Frame(home)
        self.model_entry = ttk.Entry(self.ai_options, width=22)
        ttk.Label(self.ai_options, text="Model").pack(side="left")
        self.model_entry.pack(side="left", padx=4)
        self.online_options = ttk.Frame(self.ai_options)
        ttk.Label(self.online_options, text="API key").pack(side="left")
        self.key_entry = ttk.Entry(self.online_options, show="*", width=24)
        self.key_entry.pack(side="left", padx=4)
        self.ai_note = ttk.Label(home, wraplength=650)
        self.provider.bind("<<ComboboxSelected>>", lambda _: self.show_ai_options())
        self.buttons.append(scan_button)
        self.repair_controls=ttk.Frame(home)
        self.repair_controls.pack(fill="x",pady=(0,6))
        def button(parent,text,fn,profile=True):
            b=ttk.Button(parent,text=text,command=fn)
            b.pack(side="left",padx=(0,6))
            self.buttons.append(b)
            if profile:
                self.profile_buttons.append(b)
            return b
        for text,action,apply in [("Check trusted profile","diagnose",False),("Preview repair","repair",False),("Apply repair…","repair",True)]:
            button(self.repair_controls,text,lambda a=action,w=apply:self.action(a,w))
        self.panes=ttk.Notebook(home)
        self.panes.pack(fill="both",expand=True)
        def area(parent):
            w=tk.Text(parent,highlightthickness=0,borderwidth=0,width=45,height=3,font=("Sans",10),wrap="word",state="disabled",relief="flat",padx=10,pady=7,spacing3=3)
            rail=ttk.Scrollbar(parent,command=w.yview)
            rail.pack(side="right",fill="y")
            w.configure(yscrollcommand=rail.set)
            w.pack(fill="both",expand=True)
            return w
        for title,attr in [("Measurements","details"),("AI insights","insights")]:
            panel=ttk.Frame(self.panes)
            self.panes.add(panel,text=title)
            setattr(self,attr,area(panel))
        self.replace(self.insights,"Choose a provider and scan to request an explanation.")
        self.feed=area(activity)
        self.learning=tk.StringVar(value="Repair outcomes")
        ttk.Label(hist,textvariable=self.learning,style="Hero.TLabel").pack(fill="x")
        ttk.Label(hist,text="Two verified failures in the same context can pause retries. Preview repair to check eligibility.",wraplength=620).pack(anchor="w",pady=8)
        self.hist=area(hist)
        for title,note,items in [
            ("Trusted connection","Only the saved target can be repaired. The adapter list is read-only.",[
            ("Trust a connection…",self.configure,False),("Repair settings…",self.preferences,True),("Save healthy route…",self.baseline,True)]),
            ("Advanced checks","A DNS trial changes active settings after confirmation. Saved captures are read-only.",[
            ("Preview DNS trial",lambda:self.action("trial",False),True),("Apply DNS trial…",lambda:self.action("trial",True),True),("Open capture…",self.replay,False)])]:
            ttk.Label(settings,text=title,style="Hero.TLabel").pack(fill="x",pady=(16,5))
            ttk.Label(settings,text=note,wraplength=615).pack(anchor="w")
            group=ttk.Frame(settings)
            group.pack(fill="x",pady=12)
            for item in items:
                button(group,*item)
        self.update_profile_buttons()
        self.theme()
        bar = ttk.Frame(hist)
        bar.pack(fill="x", pady=8)
        for name, callback in [("Refresh history", self.history), ("Clear history…", lambda:self.history(True))]:
            b = ttk.Button(bar, text=name, command=callback)
            b.pack(side="left", padx=4)
            self.buttons.append(b)
        self.tabs.bind("<<NotebookTabChanged>>",lambda _: self.history() if self.tabs.index("current")==1 and not self.busy else None)
        root.after(80,self.drain)
        self.poll()
        self.start_scan()

    def switch(self):
        self.dark=not self.dark
        self.toggle.configure(text="Light mode" if self.dark else "Dark mode")
        self.theme()

    def theme(self):
        apply_theme(self)

    def saved_target(self):
        try:
            policy=load_policy(settings_path())
            return policy["repair_device"],policy["profile"]
        except (OSError,ValueError,KeyError,TypeError):
            return None,None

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
                device,uuid=self.saved_target()
                metrics=[r.get("metric",0) for row in rows for r in row["default_routes"]]
                for row in rows:
                    routes=row["default_routes"]
                    roles=[]
                    if row["device"]==device:
                        roles.append("Trusted" if row["profile"]==uuid else "Profile changed")
                    if metrics and any(r.get("metric",0)==min(metrics) for r in routes):
                        roles.append("Preferred" if metrics.count(min(metrics))==1 else "Tied")
                    gateways=", ".join(f"{r.get('gateway','link')} / {r.get('metric',0)}" for r in routes)
                    self.devices.insert("","end",values=(row["device"]," · ".join(roles) or "—",
                        "Loopback" if row["device"]=="lo" else row["state"].split("(",1)[-1].split(")")[0],", ".join(row["addresses"]) or "—",gateways or "—"))
            self.previous = rows
        self.root.after(3000, self.poll)

    def task(self, label, fn, done):
        if self.busy:
            return
        self.busy = True
        for b in self.buttons:
            b.state(["disabled"])
        if "history" not in label:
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
        self.target.set("Repair target  ·  "+(self.saved_target()[0] or "Set up in Settings"))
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
            if mode in self.keys_by_provider:
                self.key_entry.configure(textvariable=self.keys_by_provider[mode])
                provider = "Google Gemini" if mode == "gemini" else "OpenAI"
                self.online_options.pack(side="left", padx=6)
                self.ai_note.configure(text=f"Scanning sends counts, check results and recent event types to {provider}. API charges may apply.")
                self.ai_note.pack(before=self.repair_controls, anchor="w", pady=(0, 6))

    def start_scan(self):
        smart = self.providers[self.provider.get()]
        model = self.model_names[smart].get().strip() if smart != "off" else None
        key = self.keys_by_provider[smart].get() if smart in self.keys_by_provider else None
        recent = tuple(self.recent_changes)
        def show(result):
            title, text = result
            self.result.set(title)
            measurements,separator,insight=text.partition("Smart Scan · ")
            self.replace(self.details,measurements.strip())
            self.replace(self.insights,insight if separator else "AI is off. Measurements are available locally.")
            self.panes.select(1 if separator else 0)
            if not separator:
                self.history()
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
        self.panes.select(0)
        self.replace(self.insights,"Saved capture. No AI explanation requested.")
        self.result.set("Saved observation · " + verdict.replace("_", " "))
        self.replace(self.details, reason + "\n\n" + json.dumps(asdict(evidence), indent=2))
        self.log(f"Replayed {Path(path).name}. Live actions use the saved connection.")
    
    def action(self, action, apply):
        self.tabs.select(0)
        self.panes.select(0)
        self.replace(self.insights,"Scan again for a current explanation.")
        if apply and not messagebox.askyesno("Apply network change?",
                f"Apply one eligible {action} to {self.saved_target()[0]} and verify the result?", parent=self.root):
            return
        label = {"diagnose":"Checking the saved connection…","repair":"Checking repair eligibility…",
                 "trial":"Checking DNS trial eligibility…"}[action]
        if apply:
            label = "Requested a verified repair…" if action=="repair" else "Requested a verified DNS trial…"
        def finished(result):
            verdict, reason = result
            title = verdict.replace("_"," ").capitalize()
            if verdict=="no_safe_action" and reason.startswith("healthy"):
                title="Healthy · No repair needed"
            if verdict=="suppressed":
                title="Retry paused · Two verified failures"
            self.result.set(title)
            self.replace(self.details, reason)
            self.log(title + ". " + reason.splitlines()[0])
            if apply:
                self.history()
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
            counts=[sum((r["score"] or 0)==score for r in rows) for score in (1,-1,0)]
            self.learning.set(f"Last {len(rows)} attempts   ·   {counts[0]} positive   ·   {counts[1]} negative   ·   {counts[2]} neutral")
            self.replace(self.hist,"\n\n".join(history_line(r) for r in rows) or "No repair attempts recorded.")
            self.last.set("Latest across profiles   ·   "+history_line(rows[0]).splitlines()[0] if rows else "No repair attempts recorded")
        self.task("Clearing history…" if clear else "Reading history…", read, show)

    def baseline(self):
        from .routing import remember
        if messagebox.askyesno("Save healthy route?", "Replace the reference route for this profile? Network settings stay unchanged.",parent=self.root):
            self.tabs.select(0)
            self.panes.select(0)
            def saved(text):
                self.result.set("Healthy route saved")
                self.replace(self.details,text)
            self.task("Checking route and DNS…",remember,saved)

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
                    self.previous=None
                    self.update_profile_buttons()
                    self.tabs.select(0)
                    self.start_scan()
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
