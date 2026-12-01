from pathlib import Path
import tkinter as tk
from tkinter import ttk

from palette import ACCENT, ACCENT_HOVER, ACTIVE, BG, BORDER, ERROR, ON_ACCENT, SURFACE, TEXT, VIEW


VIDEO_TYPES = frozenset(
    ".mp4 .mkv .mov .webm .avi .m4v .mpg .mpeg .ts .m2ts .wmv .ogv .flv .3gp .mts".split()
)


def style_picker(window):
    style = ttk.Style(window)
    style.theme_use("clam")
    style.configure("Picker.TFrame", background=BG)
    style.configure("Picker.TLabel", background=BG, foreground=TEXT)
    style.configure("Status.Picker.TLabel", foreground=ERROR)
    style.configure("Picker.TEntry", fieldbackground=VIEW, foreground=TEXT, insertcolor=ACCENT,
                    selectbackground=ACTIVE, selectforeground=TEXT, bordercolor=BORDER,
                    lightcolor=VIEW, padding=6)
    style.map("Picker.TEntry", bordercolor=[("focus", ACCENT)])
    style.configure("Picker.TButton", background=SURFACE, foreground=TEXT, bordercolor=BORDER,
                    lightcolor=SURFACE, darkcolor=SURFACE, focuscolor=ACCENT, padding=(10, 6))
    style.map("Picker.TButton", background=[("pressed", ACTIVE), ("active", BORDER)])
    style.configure("Primary.Picker.TButton", background=ACCENT, foreground=ON_ACCENT,
                    bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT, focuscolor=ON_ACCENT)
    style.map("Primary.Picker.TButton", background=[("pressed", ACCENT_HOVER), ("active", ACCENT_HOVER)])
    style.configure("Picker.TCheckbutton", background=BG, foreground=TEXT, focuscolor=ACCENT,
                    indicatorbackground=VIEW, indicatorforeground=ON_ACCENT,
                    upperbordercolor=BORDER, lowerbordercolor=BORDER)
    style.map("Picker.TCheckbutton", indicatorbackground=[("selected", ACCENT)],
              background=[("active", SURFACE)])
    style.configure("Picker.Vertical.TScrollbar", background=SURFACE, troughcolor=VIEW,
                    bordercolor=BORDER, lightcolor=SURFACE, darkcolor=SURFACE, arrowcolor=TEXT)
    style.map("Picker.Vertical.TScrollbar", background=[("active", BORDER)])


class VideoPicker:
    def __init__(self, parent, folder):
        self.folder = folder
        self.paths = ()
        self.entries = []
        self.window = tk.Toplevel(parent)
        self.window.configure(bg=BG)
        style_picker(self.window)
        self.window.title("Choose videos to compare")
        self.window.transient(parent)
        self.window.minsize(460, 280)
        self.window.geometry(f"670x480+{parent.winfo_rootx() + 50}+{parent.winfo_rooty() + 55}")
        self.window.bind("<Escape>", lambda _event: self.window.destroy())

        bar = ttk.Frame(self.window, padding=12, style="Picker.TFrame")
        bar.pack(fill="x")
        ttk.Label(bar, text="Folder address", style="Picker.TLabel").pack(side="left", padx=(0, 8))
        self.address = ttk.Entry(bar, style="Picker.TEntry")
        self.address.pack(side="left", fill="x", expand=True)
        self.address.bind("<Return>", lambda _event: self.go())
        ttk.Button(bar, text="Go", command=self.go, style="Picker.TButton").pack(side="left", padx=(6, 0))
        ttk.Button(bar, text="Up", command=lambda: self.load(self.folder.parent),
                   style="Picker.TButton").pack(side="left", padx=(6, 0))

        file_area = ttk.Frame(self.window, padding=(12, 0), style="Picker.TFrame")
        file_area.pack(fill="both", expand=True)
        self.files = tk.Listbox(file_area, selectmode="extended", exportselection=False,
                                bg=VIEW, fg=TEXT, selectbackground=ACTIVE, selectforeground=ACCENT,
                                relief="flat", borderwidth=0, highlightthickness=1,
                                highlightbackground=BORDER, highlightcolor=ACCENT)
        scroll = ttk.Scrollbar(file_area, orient="vertical", command=self.files.yview,
                               style="Picker.Vertical.TScrollbar")
        self.files.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.files.pack(side="left", fill="both", expand=True)
        self.files.bind("<Double-Button-1>", self.open_item)
        self.files.bind("<Return>", lambda _event: self.accept())

        footer = ttk.Frame(self.window, padding=12, style="Picker.TFrame")
        footer.pack(fill="x")
        self.all_files = tk.BooleanVar(master=self.window)
        ttk.Checkbutton(footer, text="Show all files", variable=self.all_files,
                        command=lambda: self.load(self.folder), style="Picker.TCheckbutton").pack(side="left")
        ttk.Button(footer, text="Add selected", command=self.accept,
                   style="Primary.Picker.TButton").pack(side="right")
        ttk.Button(footer, text="Cancel", command=self.window.destroy,
                   style="Picker.TButton").pack(side="right", padx=6)
        self.status = ttk.Label(self.window, padding=(12, 0, 12, 8), style="Status.Picker.TLabel")
        self.status.pack(fill="x")

        self.load(folder)
        self.window.wait_visibility()
        self.window.grab_set()
        self.address.focus_set()
        self.address.selection_range(0, "end")
        parent.wait_window(self.window)

    def go(self):
        try:
            address = Path(self.address.get().strip()).expanduser()
            self.load(self.folder / address)
        except RuntimeError as error:
            self.status.configure(text=str(error))
        return "break"

    def load(self, folder):
        try:
            folder = folder.resolve()
            entries = [(path, path.is_dir()) for path in folder.iterdir()]
        except (OSError, RuntimeError, ValueError) as error:
            self.status.configure(text=f"Could not open folder. {getattr(error, 'strerror', None) or error}")
            return
        self.folder = folder
        self.address.delete(0, "end")
        self.address.insert(0, str(folder))
        self.files.delete(0, "end")
        self.entries = sorted(
            ((path, directory) for path, directory in entries
             if directory or self.all_files.get() or path.suffix.lower() in VIDEO_TYPES),
            key=lambda item: (not item[1], item[0].name.casefold()),
        )
        self.files.insert("end", *(f"{path.name}/" if directory else path.name
                                   for path, directory in self.entries))
        self.files.yview_moveto(0)
        self.status.configure(text="")

    def open_item(self, event):
        index = self.files.nearest(event.y)
        bounds = self.files.bbox(index)
        if bounds and bounds[1] <= event.y < bounds[1] + bounds[3]:
            self.accept()
        return "break"

    def accept(self):
        selected = [self.entries[index] for index in self.files.curselection()]
        if len(selected) == 1 and selected[0][1]:
            self.load(selected[0][0])
        else:
            self.paths = tuple(path for path, directory in selected if not directory)
            if self.paths:
                self.window.destroy()
            else:
                self.status.configure(text="Select one or more videos to add.")
        return "break"
