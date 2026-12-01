from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
import tkinter as tk
from tkinter import font

from PIL import Image, ImageDraw, ImageOps, ImageTk

from frames import Capture, capture_frame, format_timestamp, parse_timestamp, read_title
from palette import ACCENT, ACCENT_HOVER, ACTIVE, BG, BORDER, DIM, ERROR, MUTED, ON_ACCENT, PANEL, SURFACE, TEXT, VIEW
from video_picker import VideoPicker


MAX_VIDEOS = 5
SCALERS = {
    "Nearest": Image.Resampling.NEAREST,
    "Bilinear": Image.Resampling.BILINEAR,
    "Bicubic": Image.Resampling.BICUBIC,
    "Lanczos": Image.Resampling.LANCZOS,
}


def frame_icon(size: int) -> Image.Image:
    # Draw at twice the largest icon size for clean edges at each display size.
    art = Image.new("RGB", (128, 128), ACTIVE)
    draw = ImageDraw.Draw(art)
    draw.rectangle((34, 34, 75, 72), outline=ACCENT, width=4)
    draw.rectangle((53, 53, 94, 90), fill=ACTIVE, outline=ACCENT, width=4)
    return art.resize((size, size), Image.Resampling.LANCZOS)


@dataclass
class Video:
    path: Path
    title: str
    capture: Capture | None = None
    preview: ImageTk.PhotoImage | None = None


class FrameComparison:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.videos: list[Video | None] = [None] * MAX_VIDEOS
        self.selected = 0
        self.captured_at = None
        self.fullscreen = False
        self.busy = False
        self.preview_size = (0, 0)
        self.resize_job = None
        self.overlay_job = None
        self.executor = ThreadPoolExecutor(max_workers=3)
        self.timestamp = tk.StringVar(value="00:00:00.000")
        self.scaling = tk.StringVar(value="Bicubic")
        self.last_folder = Path.home()
        self.drag_target = None
        self.held_slot = None

        root.title("Frame Comparison")
        root.geometry("1120x720")
        root.minsize(780, 550)
        root.configure(bg=BG)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(1, weight=1)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.iconphoto(True, *(ImageTk.PhotoImage(frame_icon(size), master=root)
                               for size in (64, 48, 32, 16)))

        families = font.families(root)
        sans = "Inter" if "Inter" in families else font.nametofont("TkDefaultFont")["family"]
        mono = font.nametofont("TkFixedFont")["family"]
        self.body = font.Font(family=sans, size=-13)
        self.small = font.Font(family=sans, size=-12)
        self.medium = font.Font(family=sans, size=-13, weight="bold")
        self.heading = font.Font(family=sans, size=-20, weight="bold")
        self.mono = font.Font(family=mono, size=-13)

        self.build_header()
        self.build_sidebar()
        self.build_workspace()
        self.refresh()
        self.canvas.focus_set()

        root.bind("<Return>", self.toggle_fullscreen)
        root.bind("<KP_Enter>", self.toggle_fullscreen)
        root.bind("<Control-Return>", self.capture_frames)
        root.bind("<Escape>", self.exit_fullscreen)
        root.bind("<KeyPress>", self.select_key)

    def label(self, parent, text="", *, bg=BG, fg=TEXT, face=None, **options):
        return tk.Label(parent, text=text, bg=bg, fg=fg, font=face or self.body,
                        borderwidth=0, anchor="w", **options)

    def button(self, parent, title, command, *, bg=SURFACE, fg=TEXT, pad=12):
        active = ACCENT_HOVER if bg == ACCENT else BORDER
        return tk.Button(parent, text=title, command=command, bg=bg, fg=fg,
                         activebackground=active, activeforeground=fg, disabledforeground=DIM,
                         font=self.medium, cursor="hand2", relief="flat", borderwidth=0,
                         highlightthickness=0, padx=pad, pady=8, takefocus=False)

    def build_header(self):
        self.header = tk.Frame(self.root, bg=BG)
        self.header.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.header_icon = ImageTk.PhotoImage(frame_icon(34), master=self.root)
        mark = self.label(self.header, image=self.header_icon)
        mark.pack(side="left", padx=(24, 12), pady=18)
        self.label(self.header, "Frame Comparison", face=self.heading).pack(side="left")
        self.button(self.header, "Fullscreen   ↵", self.toggle_fullscreen).pack(
            side="right", padx=24)
        tk.Frame(self.header, bg=BORDER, height=1).place(relx=0, rely=1, relwidth=1, anchor="sw")

    def build_sidebar(self):
        self.sidebar = tk.Frame(self.root, bg=PANEL, width=264, highlightbackground=BORDER,
                                highlightthickness=1)
        self.sidebar.grid(row=1, column=0, sticky="ns", padx=(24, 0), pady=24)
        self.sidebar.grid_propagate(False)
        self.sidebar.columnconfigure(0, weight=1)
        self.sidebar.rowconfigure(7, weight=1)

        bar = tk.Frame(self.sidebar, bg=PANEL)
        bar.grid(row=0, column=0, sticky="ew", padx=15, pady=(16, 12))
        self.label(bar, "Videos", bg=PANEL, face=self.medium).pack(side="left")
        self.count = self.label(bar, bg=PANEL, fg=MUTED, face=self.mono)
        self.count.pack(side="right")

        self.rows = []
        for slot in range(MAX_VIDEOS):
            row = tk.Frame(self.sidebar, height=53, bg=SURFACE, cursor="hand2")
            row.grid(row=slot + 1, column=0, sticky="ew", padx=12, pady=(0, 7))
            row.grid_propagate(False)
            row.columnconfigure(1, weight=1)
            row.rowconfigure(0, weight=1)

            number = self.label(row, str(slot + 1), face=self.mono, justify="center", padx=8)
            number.grid(row=0, column=0, padx=(17, 5))
            grip = self.label(row, "⠿", fg=MUTED, cursor="fleur")
            grip.place(x=7, rely=0.5, anchor="w")
            copy = tk.Frame(row)
            copy.grid(row=0, column=1, sticky="ew")
            title = self.label(copy, face=self.medium)
            title.pack(fill="x")
            subtitle = self.label(copy, face=self.small)
            subtitle.pack(fill="x")
            remove = self.button(row, "×", lambda index=slot: self.remove_video(index), pad=7)
            remove.grid(row=0, column=2, padx=(2, 5))
            for widget in (row, grip, number, copy, title, subtitle):
                widget.bind("<ButtonPress-1>", lambda event, index=slot: self.hold_video(event, index))
                widget.bind("<B1-Motion>", lambda event, index=slot: self.drag_video(event, index))
                widget.bind("<ButtonRelease-1>", lambda event, index=slot: self.drop_video(event, index))
            self.rows.append((row, number, copy, title, subtitle, grip, remove))

        self.add_button = self.button(self.sidebar, "+  Add videos", self.add_videos)
        self.add_button.grid(row=6, column=0, sticky="ew", padx=12, pady=(3, 0))
        self.drag_hint = self.label(self.sidebar, bg=PANEL, fg=MUTED, face=self.small)
        self.drag_hint.grid(row=8, column=0, sticky="w", padx=15, pady=(10, 14))
        self.drag_preview = self.label(self.root, bg=ACCENT, fg=ON_ACCENT, face=self.medium,
                                       padx=10, pady=6, cursor="fleur")

    def build_workspace(self):
        self.workspace = tk.Frame(self.root, bg=BG)
        self.workspace.grid(row=1, column=1, sticky="nsew", padx=24, pady=24)
        self.workspace.columnconfigure(0, weight=1)
        self.workspace.rowconfigure(1, weight=1)

        self.controls = tk.Frame(self.workspace, bg=BG)
        self.controls.grid(row=0, column=0, sticky="ew", pady=(0, 12))
        input_bar = tk.Frame(self.controls, bg=BG)
        input_bar.pack(fill="x")
        self.label(input_bar, "Timestamp", face=self.medium).pack(side="left", padx=(0, 10))
        self.entry = tk.Entry(input_bar, textvariable=self.timestamp, width=14, font=self.mono,
                              bg=VIEW, fg=TEXT, insertbackground=ACCENT, selectbackground=ACTIVE,
                              selectforeground=TEXT, relief="flat", highlightthickness=1,
                              highlightcolor=ACCENT, highlightbackground=BORDER)
        self.entry.pack(side="left", ipady=8)
        self.capture_button = self.button(input_bar, "Fetch frames", self.capture_frames,
                                          bg=ACCENT, fg=ON_ACCENT)
        self.capture_button.pack(side="left", padx=8)
        scaling_menu = tk.Menubutton(input_bar, textvariable=self.scaling, indicatoron=True,
                                     bg=SURFACE, fg=TEXT, activebackground=BORDER,
                                     activeforeground=TEXT, font=self.body, relief="flat",
                                     padx=8, pady=8, cursor="hand2")
        menu = tk.Menu(scaling_menu, tearoff=False, bg=SURFACE, fg=TEXT, font=self.body,
                       activebackground=ACTIVE, activeforeground=ACCENT, selectcolor=ACCENT,
                       relief="flat", borderwidth=1)
        for name in SCALERS:
            menu.add_radiobutton(label=name, value=name, variable=self.scaling,
                                 command=self.change_scaling)
        scaling_menu.configure(menu=menu)
        scaling_menu.pack(side="right")
        self.label(input_bar, "Scaling", face=self.small, fg=MUTED).pack(side="right", padx=6)
        self.notice = self.label(self.controls, face=self.small, fg=ERROR)

        self.canvas = tk.Canvas(self.workspace, width=1, height=1, bg=VIEW, bd=0,
                                highlightbackground=BORDER, highlightcolor=BORDER, highlightthickness=1)
        self.canvas.grid(row=1, column=0, sticky="nsew")
        self.canvas.bind("<Configure>", self.queue_redraw)
        self.canvas.bind("<Button-1>", lambda _event: self.canvas.focus_set())

        self.caption = tk.Frame(self.workspace, bg=PANEL, highlightbackground=BORDER,
                                 highlightthickness=1, height=51)
        self.caption.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        self.caption.grid_propagate(False)
        self.caption.columnconfigure(0, weight=1)
        self.caption.rowconfigure(0, weight=1)
        self.caption_title = self.label(self.caption, bg=PANEL, face=self.medium)
        self.caption_title.grid(row=0, column=0, sticky="ew", padx=12)
        self.caption_time = self.label(self.caption, bg=PANEL, fg=MUTED, face=self.mono)
        self.caption_time.grid(row=0, column=1, padx=12)

    def refresh(self):
        count = sum(video is not None for video in self.videos)
        self.count.configure(text=f"{count} / {MAX_VIDEOS}")
        self.add_button.configure(state="disabled" if self.busy or count == MAX_VIDEOS else "normal",
                                  bg=SURFACE if count else ACCENT, fg=TEXT if count else ON_ACCENT,
                                  activebackground=BORDER if count else ACCENT_HOVER,
                                  activeforeground=TEXT if count else ON_ACCENT)
        can_capture = count and not self.busy
        self.capture_button.configure(state="normal" if can_capture else "disabled",
                                      bg=ACCENT if can_capture else SURFACE,
                                      text="Fetching…" if self.busy else "Fetch frames")
        hint = "1–5 Switch  ·  Hold and drag to reorder"
        if self.held_slot is not None:
            hint = ("Drag to another slot" if self.drag_target is None
                    else f"Release to move to slot {self.drag_target + 1}")
        self.drag_hint.configure(text=hint, fg=ACCENT if self.held_slot is not None else MUTED)
        for slot, (row, number, copy, title, subtitle, grip, remove) in enumerate(self.rows):
            video = self.videos[slot]
            active = video is not None and slot == self.selected
            held = slot == self.held_slot
            destination = slot == self.drag_target
            bg = ACTIVE if active else SURFACE if video else PANEL
            if held:
                bg = "#3c4a30"
            elif destination:
                bg = ACTIVE
            row.configure(bg=bg, cursor="hand2" if video else "arrow",
                          highlightthickness=1, highlightbackground=ACCENT if destination else bg)
            copy.configure(bg=bg)
            number.configure(bg=bg, fg=ACCENT if active else MUTED)
            grip.configure(text="⠿" if video else "", bg=bg,
                           fg=ACCENT if held else MUTED, cursor="fleur" if video else "arrow")
            if not video:
                title.configure(text="Empty slot", bg=bg, fg=DIM)
                subtitle.pack_forget()
                remove.grid_remove()
                continue

            title.configure(text=self.ellipsize(video.title, 150, self.medium), bg=bg, fg=TEXT)
            status = "Fetching frame…" if self.busy else video.path.name
            failed = video.capture is not None and bool(video.capture.error)
            subtitle.configure(text="Frame unavailable" if failed else
                               self.ellipsize(status, 150, self.small), bg=bg,
                               fg=ERROR if failed else MUTED)
            subtitle.pack(fill="x")
            remove.grid()
            remove.configure(bg=bg, state="disabled" if self.busy else "normal")
        self.draw_canvas()

    @staticmethod
    def ellipsize(value, width, face):
        if face.measure(value) <= width:
            return value
        while value and face.measure(value + "…") > width:
            value = value[:-1]
        return value + "…"

    def show_notice(self, text=""):
        if text:
            self.notice.configure(text=text)
            self.notice.pack(fill="x", pady=(6, 0))
        else:
            self.notice.pack_forget()

    def add_videos(self):
        picker = VideoPicker(self.root, self.last_folder)
        paths = picker.paths
        self.last_folder = picker.folder
        if not paths:
            return
        self.show_notice()
        existing = {video.path for video in self.videos if video}
        available = iter(index for index, video in enumerate(self.videos) if video is None)
        titles = []
        first = not existing
        for name in paths:
            path = Path(name).resolve()
            if path in existing:
                continue
            index = next(available, None)
            if index is None:
                self.show_notice(f"Up to {MAX_VIDEOS} videos can be open at once.")
                break
            video = Video(path, path.stem)
            self.videos[index] = video
            existing.add(path)
            titles.append((video, self.executor.submit(read_title, path)))
            if first:
                self.selected = index
                first = False
        if titles:
            self.wait_for_titles(titles)
        self.canvas.focus_set()
        self.refresh()

    def wait_for_titles(self, titles):
        if not all(future.done() for _, future in titles):
            self.root.after(40, self.wait_for_titles, titles)
            return
        for video, future in titles:
            if not future.exception():
                video.title = future.result()
        self.refresh()

    def remove_video(self, slot):
        self.videos[slot] = None
        if self.selected == slot:
            self.selected = next((index for index, video in enumerate(self.videos) if video), 0)
        if not any(self.videos):
            self.captured_at = None
        self.show_notice()
        self.canvas.focus_set()
        self.refresh()

    def capture_frames(self, _event=None):
        if self.busy or not any(self.videos):
            return "break"
        try:
            milliseconds = parse_timestamp(self.timestamp.get())
        except ValueError as error:
            self.show_notice(str(error))
            self.entry.focus_set()
            self.entry.selection_range(0, "end")
            return "break"

        self.show_notice()
        self.timestamp.set(format_timestamp(milliseconds))
        self.captured_at = milliseconds
        self.busy = True
        jobs = []
        for video in self.videos:
            if video:
                video.capture = None
                video.preview = None
                jobs.append((video, self.executor.submit(capture_frame, video.path, milliseconds)))
        self.canvas.focus_set()
        self.refresh()
        self.wait_for_frames(jobs)
        return "break"

    def wait_for_frames(self, jobs):
        if not all(future.done() for _, future in jobs):
            self.root.after(30, self.wait_for_frames, jobs)
            return
        for video, future in jobs:
            try:
                video.capture = future.result()
            except Exception as error:
                video.capture = Capture(video.title, error=f"Could not convert this frame. {error}")
            video.title = video.capture.title
        self.busy = False
        self.refresh()

    def select_key(self, event):
        if event.widget != self.entry and event.char in ("1", "2", "3", "4", "5"):
            self.select_video(int(event.char) - 1)
            return "break"

    def select_video(self, slot):
        if self.videos[slot] is None:
            return
        self.selected = slot
        self.canvas.focus_set()
        self.refresh()
        if self.fullscreen:
            self.show_overlay()

    def slot_at(self, event):
        for index, (row, *_) in enumerate(self.rows):
            x, y = row.winfo_rootx(), row.winfo_rooty()
            if (x <= event.x_root < x + row.winfo_width()
                    and y <= event.y_root < y + row.winfo_height()):
                return index
        return None

    def hold_video(self, _event, slot):
        if self.videos[slot] is None:
            return
        self.held_slot = slot
        self.refresh()

    def drag_video(self, event, slot):
        if self.held_slot != slot:
            return
        title = self.ellipsize(self.videos[slot].title, 200, self.medium)
        self.drag_preview.configure(text=f"⠿  {title}")
        x = event.x_root - self.root.winfo_rootx()
        y = event.y_root - self.root.winfo_rooty()
        self.drag_preview.place(x=max(0, min(x + 14, self.root.winfo_width() - self.drag_preview.winfo_reqwidth())),
                                y=max(0, min(y + 16, self.root.winfo_height() - self.drag_preview.winfo_reqheight())))
        self.drag_preview.lift()
        target = self.slot_at(event)
        if target == slot:
            target = None
        if target != self.drag_target:
            self.drag_target = target
            self.refresh()

    def drop_video(self, event, slot):
        if self.held_slot != slot:
            return
        target = self.slot_at(event)
        self.clear_drag()
        if target is not None:
            if target != slot:
                self.videos.insert(target, self.videos.pop(slot))
            self.select_video(target)
        else:
            self.refresh()

    def clear_drag(self):
        self.held_slot = None
        self.drag_target = None
        self.drag_preview.place_forget()

    def change_scaling(self):
        for video in self.videos:
            if video:
                video.preview = None
        self.canvas.focus_set()
        self.draw_canvas()

    def queue_redraw(self, _event):
        if self.resize_job is not None:
            self.root.after_cancel(self.resize_job)
        self.resize_job = self.root.after(25, self.finish_resize)

    def finish_resize(self):
        self.resize_job = None
        self.draw_canvas()

    def draw_canvas(self):
        canvas = self.canvas
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        inset = int(canvas.cget("highlightthickness"))
        size = max(1, width - 2 * inset), max(1, height - 2 * inset)
        if size != self.preview_size:
            self.preview_size = size
            for source in self.videos:
                if source:
                    source.preview = None

        video = self.videos[self.selected]
        capture = video.capture if video else None
        caption = f"{self.selected + 1}   {video.title}" if video else "No video selected"
        if video and video.title != video.path.stem:
            caption += f"  ·  {video.path.name}"
        time = format_timestamp(self.captured_at) if capture or self.busy else ""
        self.caption_title.configure(text=self.ellipsize(caption, width - 142, self.medium))
        self.caption_time.configure(text=time)
        if capture and capture.image is not None:
            if video.preview is None:
                fitted = ImageOps.contain(capture.image, size, SCALERS[self.scaling.get()])
                video.preview = ImageTk.PhotoImage(fitted, master=self.root)
            canvas.create_image(width // 2, height // 2, image=video.preview)
            if self.fullscreen and self.overlay_job is not None:
                self.draw_overlay(caption)
            return

        if self.busy:
            title, detail = "Fetching frames…", f"Decoding at {time}"
        elif capture and capture.error:
            title, detail = "Frame unavailable", capture.error
        elif video:
            title, detail = "Ready to compare", "Set a timestamp and select Fetch frames."
        else:
            title, detail = "Add videos to compare", "Choose up to five encodings of the same video."
        x, y = width // 2, height // 2
        canvas.create_rectangle(x - 24, y - 61, x + 24, y - 13, fill=PANEL, outline=BORDER)
        canvas.create_rectangle(x - 12, y - 48, x + 5, y - 33, outline=MUTED)
        canvas.create_rectangle(x - 5, y - 41, x + 12, y - 26, fill=PANEL, outline=ACCENT)
        canvas.create_text(x, y + 12, text=title, fill=TEXT, font=self.heading)
        canvas.create_text(x, y + 47, text=detail, fill=MUTED, font=self.body,
                           width=max(1, width - 40), justify="center")

    def show_overlay(self):
        if self.overlay_job is not None:
            self.root.after_cancel(self.overlay_job)
        self.overlay_job = self.root.after(1500, self.hide_overlay)
        self.draw_canvas()

    def draw_overlay(self, caption):
        title = self.ellipsize(caption, self.canvas.winfo_width() - 64, self.medium)
        width = self.medium.measure(title)
        self.canvas.create_rectangle(20, 20, 44 + width, 56, fill=VIEW, outline=BORDER,
                                     tags="overlay")
        self.canvas.create_text(32, 38, anchor="w", text=title, fill=TEXT,
                                font=self.medium, tags="overlay")

    def hide_overlay(self):
        self.overlay_job = None
        self.canvas.delete("overlay")

    def toggle_fullscreen(self, _event=None):
        if self.held_slot is not None:
            self.clear_drag()
            self.refresh()
        self.fullscreen = not self.fullscreen
        self.root.attributes("-fullscreen", self.fullscreen)
        if self.fullscreen:
            for widget in (self.header, self.sidebar, self.controls, self.caption):
                widget.grid_remove()
            self.workspace.grid_configure(column=0, columnspan=2, padx=0, pady=0)
            self.canvas.configure(bg="black", highlightthickness=0, cursor="none")
        else:
            if self.overlay_job is not None:
                self.root.after_cancel(self.overlay_job)
                self.hide_overlay()
            self.workspace.grid_configure(column=1, columnspan=1, padx=24, pady=24)
            for widget in (self.header, self.sidebar, self.controls, self.caption):
                widget.grid()
            self.canvas.configure(bg=VIEW, highlightthickness=1, cursor="")
        self.canvas.focus_set()
        return "break"

    def exit_fullscreen(self, _event=None):
        if self.held_slot is not None:
            self.clear_drag()
            self.refresh()
            return "break"
        if self.fullscreen:
            return self.toggle_fullscreen()
        self.canvas.focus_set()

    def close(self):
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


if __name__ == "__main__":
    window = tk.Tk()
    FrameComparison(window)
    window.mainloop()
