"""Animated, read-only overworld preview."""
import tkinter as tk
from tkinter import ttk, messagebox
from PIL import Image, ImageTk


def sprite_frames(width, height, pixels, direction, walking_frames):
    if (width, height) == (16, 96):
        return walking_frames(width, height, pixels, direction)
    if width != 16 or height not in (16, 48):
        raise ValueError("Expected a 16×16, 16×48 or 16×96 overworld sheet.")
    index = {"Down": 0, "Up": 1, "Left": 2, "Right": 2}[direction] if height == 48 else 0
    frame = pixels[index * 256:(index + 1) * 256]
    if direction == "Right" and height == 48:
        frame = bytes(frame[y * 16 + 15 - x] for y in range(16) for x in range(16))
    return (frame,)


def compose_view(map_image, frame, palette, center, zoom):
    x, y = center
    view = map_image.convert("RGB").crop((x - 80, y - 72, x + 80, y + 72))
    sprite = Image.new("RGBA", (16, 16))
    sprite.putdata([(0, 0, 0, 0) if p == 0 else (*palette[p], 255) for p in frame])
    view.paste(sprite, (72, 64), sprite)
    return view.resize((160 * zoom, 144 * zoom), Image.Resampling.NEAREST)


def open_preview(root, map_catalog, warp_preview, detect_profile, read_sprite,
                 walking_frames, gbc_overworld_choices, *, parent=None,
                 stages=None, sample=None, sprite_palette=None):
    profile = detect_profile(root)
    catalog = map_catalog(root)
    if not catalog:
        messagebox.showerror("In-Context Preview", "No supported maps found.", parent=parent)
        return
    try:
        path, width, height, pixels = sample
        frames = sprite_frames(width, height, pixels, "Down", walking_frames)
    except (TypeError, ValueError):
        try:
            path = root / "gfx/sprites/red.png"
            width, height, pixels = read_sprite(path.read_bytes())
            frames = sprite_frames(width, height, pixels, "Down", walking_frames)
        except (OSError, ValueError) as exc:
            messagebox.showerror("In-Context Preview", str(exc), parent=parent)
            return
    parent = parent or tk._default_root
    for child in parent.winfo_children():
        if isinstance(child, tk.Toplevel) and child.title() == "In-Context Preview":
            child.destroy()
    win = tk.Toplevel(parent)
    win.title("In-Context Preview")
    maps = sorted(catalog)
    stages = stages or ["Day"]
    name = tk.StringVar(win, value="CeruleanCity" if "CeruleanCity" in catalog else maps[0])
    stage = tk.StringVar(win, value=stages[0])
    zoom = tk.IntVar(win, value=2)
    direction = tk.StringVar(win, value="Down")
    moving = tk.BooleanVar(win, value=True)
    status = tk.StringVar(win)
    controls = ttk.Frame(win, padding=6)
    controls.pack(fill="x")
    for row, (label, variable, choices) in enumerate((
        ("Map", name, maps), ("Lighting", stage, stages),
        ("Direction", direction, ["Down", "Up", "Left", "Right"]),
        ("Zoom", zoom, [1, 2, 3, 4, 5]))):
        ttk.Label(controls, text=label).grid(row=row, column=0, sticky="w")
        ttk.Combobox(controls, textvariable=variable, values=choices,
                     state="readonly").grid(row=row, column=1, sticky="ew")
    controls.columnconfigure(1, weight=1)
    ttk.Checkbutton(controls, text="Walking animation", variable=moving).grid(row=4, column=1, sticky="w")
    ttk.Label(controls, text=path.name + " | click map to reposition").grid(row=5, columnspan=2, sticky="w")
    canvas = tk.Canvas(win, width=320, height=288, highlightthickness=0, bg="black")
    canvas.pack()
    ttk.Label(win, textvariable=status, wraplength=320).pack(fill="x")
    map_image = None
    center = (80, 72)
    palette = [(255,255,255), (170,170,170), (85,85,85), (0,0,0)]
    frame_index = 0
    timer = None

    def draw():
        if map_image is None:
            return
        frame = frames[frame_index % len(frames)] if moving.get() else frames[0]
        canvas.photo = ImageTk.PhotoImage(compose_view(map_image, frame, palette, center, zoom.get()))
        canvas.configure(width=160 * zoom.get(), height=144 * zoom.get())
        canvas.delete("all")
        canvas.create_image(0, 0, image=canvas.photo, anchor="nw")

    def reload_map(*args):
        nonlocal map_image, center, palette, frames
        try:
            old = map_image
            map_image = warp_preview(root, name.get(), catalog[name.get()], profile, stage.get())
            if (args and args[0] == str(name)) or old is None:
                center = (map_image.width // 2, map_image.height // 2)
            frames = sprite_frames(width, height, pixels, direction.get(), walking_frames)
            if sprite_palette:
                palette, note = sprite_palette(path, name.get(), catalog[name.get()], stage.get())
                status.set(note)
            draw()
        except (OSError, ValueError, KeyError, IndexError) as exc:
            map_image = None
            canvas.delete("all")
            status.set(str(exc))

    def reposition(event):
        nonlocal center
        if map_image:
            center = (max(0, min(map_image.width - 1, center[0] + event.x // zoom.get() - 80)),
                      max(0, min(map_image.height - 1, center[1] + event.y // zoom.get() - 72)))
            draw()

    def animate():
        nonlocal frame_index, timer
        frame_index += 1
        draw()
        timer = win.after(250, animate)

    def cleanup(event):
        if event.widget == win and timer is not None:
            win.after_cancel(timer)

    for variable in (name, stage, direction):
        variable.trace_add("write", reload_map)
    zoom.trace_add("write", lambda *_: draw())
    moving.trace_add("write", lambda *_: draw())
    canvas.bind("<Button-1>", reposition)
    win.bind("<Destroy>", cleanup)
    reload_map()
    animate()
