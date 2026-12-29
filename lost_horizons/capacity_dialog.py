"""Read-only capacity dashboard, available from all editor windows."""
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog

from .capacity import capacity_details, export_capacity, project_capacity


class CapacityWindow:
    def __init__(self, w, root):
        self.w, self.root = w, Path(root)
        self.report = None
        self.rows = []
        self.error = ""
        self.by_id = {}
        self.category = tk.StringVar(value="All")
        self.build = tk.StringVar(value="No build report selected")
        self.detail = tk.StringVar(value="Select a row to inspect the source and capacity basis.")
        self.status = tk.StringVar()
        w.title("Lost Horizons | Engine Capacity")
        w.geometry("1100x660")
        w.minsize(720, 480)
        tools = ttk.Frame(w, padding=8)
        tools.pack(fill="x")
        ttk.Button(tools, text="Close", command=w.destroy).pack(side="left")
        ttk.Button(tools, text="Refresh source", command=self.refresh).pack(side="left", padx=4)
        ttk.Button(tools, text="Open RGBDS .map…", command=self.choose_build).pack(side="left", padx=4)
        ttk.Button(tools, text="Clear build", command=self.clear_build).pack(side="left", padx=4)
        ttk.Button(tools, text="Export CSV…", command=self.export).pack(side="left", padx=4)
        self.filter = ttk.Combobox(tools, textvariable=self.category, state="readonly", width=20)
        self.filter.pack(side="right")
        self.filter.bind("<<ComboboxSelected>>", lambda _:self.populate())
        ttk.Label(w, text=str(root), padding=(8,2)).pack(fill="x")
        ttk.Label(w, textvariable=self.build, padding=(8,2)).pack(fill="x")
        ttk.Label(w, text="Saved source only. A numeric or table ceiling is not proof that adding another entry is safe.",
                  padding=8, wraplength=1000).pack(fill="x")
        body = ttk.Frame(w,padding=(8,0))
        body.pack(fill="both",expand=True)
        columns=("category","name","used","allocated","limit","room","load","gap","candidate","reserved","state")
        self.tree=ttk.Treeview(body,columns=columns,show="headings",selectmode="browse")
        for key,text,width in zip(columns,
            ("Area","Resource","Used","Allocated","Ceiling","Room","Load %","Largest gap","Candidates","Reserved","Status"),
            (105,240,75,85,75,75,75,90,85,80,145)):
            self.tree.heading(key,text=text)
            self.tree.column(key,width=width,stretch=key in ("name","state"),anchor="w" if key in ("category","name","state") else "center")
        y=ttk.Scrollbar(body,orient="vertical",command=self.tree.yview)
        x=ttk.Scrollbar(body,orient="horizontal",command=self.tree.xview)
        self.tree.configure(yscrollcommand=y.set,xscrollcommand=x.set)
        y.pack(side="right",fill="y")
        x.pack(side="bottom",fill="x")
        self.tree.pack(fill="both",expand=True)
        self.tree.bind("<<TreeviewSelect>>",self.select)
        ttk.Label(w,textvariable=self.detail,wraplength=1000,padding=10,justify="left").pack(fill="x")
        ttk.Label(w,textvariable=self.status,padding=8).pack(fill="x")
        self.refresh()

    def choose_build(self):
        file=filedialog.askopenfilename(parent=self.w,initialdir=self.root,
                                        filetypes=[("RGBDS link map","*.map"),("All files","*")])
        if file:
            self.report=Path(file)
            self.refresh()

    def clear_build(self):
        self.report=None
        self.refresh()

    def refresh(self):
        if self.report:
            self.build.set("Last link report: " + str(self.report) + " — may be stale; rebuild to update")
        else:
            self.build.set("No build report selected — memory usage is unverified.")
        self.error=""
        try:
            self.rows=project_capacity(self.root,self.report)
        except (OSError,ValueError,KeyError) as exc:
            self.rows=[]
            self.error=str(exc)
        filters=["All",*dict.fromkeys(row.category for row in self.rows)]
        self.filter.configure(values=filters)
        if self.category.get() not in filters:
            self.category.set("All")
        self.populate()

    def populate(self):
        self.tree.delete(*self.tree.get_children())
        self.by_id={}
        rows=[row for row in self.rows if self.category.get()=="All" or row.category==self.category.get()]
        def display(value):
            return "—" if value is None else str(value)
        for i,row in enumerate(rows):
            key=str(i)
            self.by_id[key]=row
            self.tree.insert("","end",iid=key,values=(row.category,row.name,display(row.used),
                display(row.allocated),display(row.limit),display(row.headroom),
                display(round(row.utilization,1) if row.utilization is not None else None),display(row.largest_free),len(row.candidates) if row.candidates else "—",
                len(row.reserved) if row.reserved else "—",row.state))
        self.detail.set("Select a row to inspect the source and capacity basis.")
        if rows:
            self.tree.selection_set("0")
            self.select()
        self.status.set(self.error or f"{len(rows)} resources | {sum(row.limit is None for row in rows)} unverified ceilings | "
                        f"{sum(row.state=='Over limit' for row in rows)} over ceiling")

    def select(self,event=None):
        selected=self.tree.selection()
        if not selected:
            return
        row=self.by_id[selected[0]]
        self.detail.set(capacity_details(row))

    def export(self):
        if not self.by_id:
            return
        file = filedialog.asksaveasfilename(parent=self.w,initialfile="engine-capacity.csv",
                                           defaultextension=".csv",filetypes=[("CSV","*.csv")])
        if file:
            try:
                export_capacity(file,self.by_id.values())
            except OSError as exc:
                self.status.set(str(exc))
            else:
                self.status.set(f"Exported {len(self.by_id)} records")


def open_capacity(parent, root):
    win=tk.Toplevel(parent)
    win.transient(parent)
    previous=parent.grab_current()
    editor=CapacityWindow(win,root)
    if previous is not None:
        from .theme import modal_grab
        modal_grab(win)
        parent.wait_window(win)
        if previous.winfo_exists():
            modal_grab(previous)
    return editor
