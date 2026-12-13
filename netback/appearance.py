"""Shared Tk surfaces. Keep widget bindings and keyboard navigation native."""
import tkinter as tk

LIGHT = dict(base="#f4f6f8", paper="#ffffff", ink="#19282c", muted="#475c62",
             control="#e2e9ec", hover="#cddedf", tint="#c7ece5", accent="#006959",
             action="#006959", action_hover="#005348", on_action="#ffffff", thumb="#abbcc2")
DARK = dict(base="#000000", paper="#101010", ink="#f1f1f1", muted="#b7b7b7",
            control="#222222", hover="#343434", tint="#103831", accent="#65e6c6",
            action="#65e6c6", action_hover="#92f0d7", on_action="#061f19", thumb="#525252")


def rounded(master, color):
    image = tk.PhotoImage(master=master, width=17, height=17)
    for y, inset in enumerate((5,3,2,1,1,0,0,0,0,0,0,0,1,1,2,3,5)):
        image.put(color, to=(inset,y,17-inset,y+1))
    return image


def apply_theme(app):
    s, root = app.style, app.root
    p = DARK if app.dark else LIGHT
    base, paper, ink = p["base"], p["paper"], p["ink"]
    root.configure(bg=base)
    if not hasattr(app, "_tiles"):
        app._tiles = {}
    def tile(key):
        cache = app._tiles
        if p[key] not in cache:
            cache[p[key]] = rounded(root,p[key])
        return cache[p[key]]
    for name,normal,active,focus,fg in [
            ("TButton","control","hover","tint",ink),
            ("Accent.TButton","action","action_hover","action_hover",p["on_action"])]:
        element = ("Night" if app.dark else "Day") + name + ".surface"
        if element not in s.element_names():
            s.element_create(element,"image",tile(normal),("disabled",tile("control")),
                             ("pressed",tile(focus)),("active",tile(active)),
                             ("focus",tile(focus)),border=7,sticky="nswe")
        s.layout(name,[(element,dict(sticky="nswe",children=[
            ("Button.padding",dict(sticky="nswe",children=[("Button.label",dict(sticky="nswe"))]))]))])
        s.configure(name,padding=(12,7),foreground=fg,background=base,anchor="center",
                    font=("Sans",10,"bold" if normal=="action" else "normal"))
        s.map(name,foreground=[("disabled",p["muted"]),("!disabled",fg)],
              background=[("!disabled",base),("disabled",base)])
    flat=dict(borderwidth=0,relief="flat",lightcolor=base,darkcolor=base,bordercolor=base)
    for kind in ("TFrame","TLabel","TRadiobutton","TCheckbutton","TNotebook"):
        s.configure(kind,background=base,foreground=ink,**flat)
    for kind in ("TRadiobutton","TCheckbutton"):
        s.map(kind,background=[("active",base)],foreground=[("active",ink)])
    s.configure("Brand.TLabel",foreground=p["accent"],font=("Sans",18,"bold"))
    s.configure("Muted.TLabel",foreground=p["muted"])
    s.configure("Hero.TLabel",foreground=p["accent"],font=("Sans",14,"bold"))
    s.configure("TNotebook",tabmargins=(10,2,0,5))
    tab = ("Night" if app.dark else "Day") + "Tab.surface"
    if tab not in s.element_names():
        s.element_create(tab,"image",tile("base"),("selected",tile("tint")),
                         ("active",tile("control")),border=7,sticky="nswe")
    s.layout("TNotebook.Tab",[(tab,dict(sticky="nswe",children=[
        ("Notebook.padding",dict(sticky="nswe",children=[
            ("Notebook.label",dict(sticky="nswe"))]))]))])
    s.configure("TNotebook.Tab",padding=(13,7),font=("Sans",10,"bold"),expand=0,**flat)
    s.map("TNotebook.Tab",background=[("selected",p["tint"]),("active",p["control"]),("",base)],
          foreground=[("selected",p["accent"]),("focus",p["accent"]),("",p["muted"])],
          expand=[("selected",(0,0,0,0))])
    s.layout("Treeview",[("Treeview.treearea",dict(sticky="nswe"))])
    s.configure("Treeview",background=paper,fieldbackground=paper,foreground=ink,rowheight=26,**flat)
    s.layout("Treeview.Heading",[("Treeheading.cell",dict(sticky="nswe")),
        ("Treeheading.padding",dict(sticky="nswe",children=[("Treeheading.text",dict(sticky="we"))]))])
    s.configure("Treeview.Heading",background=p["control"],foreground=p["muted"],padding=(3,6),**flat)
    s.map("Treeview.Heading",background=[("",p["control"])])
    for kind in ("TCombobox","TEntry"):
        field=p["control"]
        s.configure(kind,background=field,foreground=ink,fieldbackground=field,arrowcolor=ink,
                    padding=5,insertcolor=ink,selectbackground=p["tint"],selectforeground=ink)
        for key,color in dict(bordercolor=field,lightcolor=field,darkcolor=field,
                              fieldbackground=field,background=field,arrowcolor=ink).items():
            s.map(kind,**{key:[("focus",p["accent"] if key=="bordercolor" else color),("",color)]})
        s.map(kind,foreground=[("disabled",p["muted"]),("",ink)])
    for key,value in dict(background=paper,foreground=ink,selectBackground=p["tint"],
                          selectForeground=ink,highlightThickness=0,borderWidth=0).items():
        root.option_add("*TCombobox*Listbox."+key,value)
    s.layout("Vertical.TScrollbar",[("Vertical.Scrollbar.trough",dict(sticky="nswe",children=[
        ("Vertical.Scrollbar.thumb",dict(sticky="nswe"))]))])
    s.configure("Vertical.TScrollbar",troughcolor=paper,background=p["thumb"],width=9,
                arrowsize=9,gripcount=0,bordercolor=paper,lightcolor=p["thumb"],darkcolor=p["thumb"])
    s.map("Vertical.TScrollbar",background=[("active",p["muted"]),("",p["thumb"])])
    for name in ("details","insights","feed","hist"):
        widget=getattr(app,name,None)
        if widget is not None:
            widget.configure(bg=paper,fg=ink,selectbackground=p["tint"],selectforeground=ink)
