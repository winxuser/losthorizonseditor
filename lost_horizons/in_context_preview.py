"""Read-only overworld preview with saved map locations."""

from pathlib import Path
from tempfile import NamedTemporaryFile
import tkinter as tk
from tkinter import messagebox, ttk

from PIL import Image, ImageTk

BASE_WIDTH = 160
BASE_HEIGHT = 144
LOCATION_TILE_SIZE = 16
DEFAULT_ZOOM = 4
MAX_ZOOM = 8


def locations_file():
    # Keep using the file beside the launcher from the original preview.
    return Path(__file__).resolve().parents[1] / "preview_locations.txt"


def load_locations(path):
    locations = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                map_name, x, y = (part.strip() for part in line.split(","))
                x, y = int(x), int(y)
            except ValueError:
                continue
            if map_name and x >= 0 and y >= 0:
                locations.append((map_name, x, y))
    return locations


def save_locations(path, catalog, locations):
    # Keep saved locations for maps that only exist in other disassemblies.
    other_locations = [item for item in load_locations(path) if item[0] not in catalog]
    combined = [*locations, *other_locations]
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.writelines(f"{name},{x},{y}\n" for name, x, y in combined)
            file.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def get_default_location(catalog):
    if "CeruleanCity" in catalog:
        return "CeruleanCity", 15, 14
    return min(catalog), 0, 0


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


def compose_view(map_image, frame, palette, origin, zoom):
    x, y = origin
    view = map_image.convert("RGB").crop((x, y, x + BASE_WIDTH, y + BASE_HEIGHT))
    sprite = Image.new("RGBA", (16, 16))
    sprite.putdata([(0, 0, 0, 0) if p == 0 else (*palette[p], 255) for p in frame])
    # Red's feet are at (72, 76) in the original in-context viewport.
    view.paste(sprite, (64, 60), sprite)
    return view.resize((BASE_WIDTH * zoom, BASE_HEIGHT * zoom), Image.Resampling.NEAREST)


def open_preview(root, map_catalog, warp_preview, detect_profile, read_sprite,
                 walking_frames, gbc_overworld_choices, *, parent=None,
                 stages=None, sample=None, sprite_palette=None, weather_choices=None,
                 weather_steps=0, weather_note=None):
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

    try:
        locations = [entry for entry in load_locations(locations_file()) if entry[0] in catalog]
    except (OSError, UnicodeError) as exc:
        messagebox.showwarning("Preview locations", str(exc), parent=parent)
        locations = []
    if not locations:
        locations = [get_default_location(catalog)]

    parent = parent or tk._default_root
    for child in parent.winfo_children():
        if isinstance(child, tk.Toplevel) and child.title() == "In-Context Preview":
            child.destroy()
    win = tk.Toplevel(parent)
    win.title("In-Context Preview")
    active_location = 0
    map_name, offset_x, offset_y = locations[0]
    name = tk.StringVar(win, value=map_name)
    stage = tk.StringVar(win, value=(stages or ["Day"])[0])
    weather = tk.StringVar(win, value="Clear")
    weather_from = tk.StringVar(win, value="Clear")
    weather_step = tk.IntVar(win, value=weather_steps)
    zoom = tk.IntVar(win, value=DEFAULT_ZOOM)
    direction = tk.StringVar(win, value="Down")
    moving = tk.BooleanVar(win, value=True)
    x_value = tk.StringVar(win, value=str(offset_x))
    y_value = tk.StringVar(win, value=str(offset_y))
    status = tk.StringVar(win)
    location_status = tk.StringVar(win, value=f"1 / {len(locations)}")

    controls = ttk.Frame(win, padding=6)
    controls.pack(fill="x")
    controls.columnconfigure(1, weight=1)
    map_box = ttk.Combobox(controls, textvariable=name, values=sorted(catalog), state="readonly")
    ttk.Label(controls, text="Map").grid(row=0, column=0, sticky="w")
    map_box.grid(row=0, column=1, sticky="ew")
    for row, (label, variable, choices) in enumerate((
        ("Lighting", stage, stages or ["Day"]),
        ("Direction", direction, ["Down", "Up", "Left", "Right"]),
        ("Zoom", zoom, list(range(1, MAX_ZOOM + 1))),
    ), 1):
        ttk.Label(controls, text=label).grid(row=row, column=0, sticky="w")
        ttk.Combobox(controls, textvariable=variable, values=choices,
                     state="readonly").grid(row=row, column=1, sticky="ew")

    if weather_choices:
        ttk.Label(controls, text="Weather tint").grid(row=8, column=0, sticky="w")
        ttk.Combobox(controls, textvariable=weather, values=weather_choices,
                     state="readonly").grid(row=8, column=1, sticky="ew")
    if weather_choices and weather_steps:
        ttk.Label(controls, text="Weather from").grid(row=9, column=0, sticky="w")
        ttk.Combobox(controls, textvariable=weather_from, values=weather_choices,
                     state="readonly").grid(row=9, column=1, sticky="ew")
        ttk.Label(controls, text="Transition step").grid(row=10, column=0, sticky="w")
        ttk.Combobox(controls, textvariable=weather_step, values=list(range(weather_steps + 1)),
                     state="readonly").grid(row=10, column=1, sticky="ew")
    location_row = ttk.Frame(controls)
    location_row.grid(row=4, columnspan=2, sticky="w", pady=(5, 0))
    ttk.Label(location_row, text="Location").pack(side="left")
    ttk.Label(location_row, textvariable=location_status).pack(side="left", padx=4)
    offset_row = ttk.Frame(controls)
    offset_row.grid(row=5, columnspan=2, sticky="w", pady=(5, 0))
    ttk.Checkbutton(controls, text="Walking animation", variable=moving).grid(row=6, column=1, sticky="w")
    ttk.Label(controls, text=path.name + " | click map to reposition").grid(row=7, columnspan=2, sticky="w")
    canvas = tk.Canvas(win, highlightthickness=0, bg="black")
    canvas.pack()
    ttk.Label(win, textvariable=status, wraplength=360).pack(fill="x")

    map_image = None
    palette = [(255, 255, 255), (170, 170, 170), (85, 85, 85), (0, 0, 0)]
    frame_index = 0
    timer = None

    def draw(*args):
        if map_image is None:
            return
        _, x, y = locations[active_location]
        origin = x * LOCATION_TILE_SIZE, y * LOCATION_TILE_SIZE
        frame = frames[frame_index % len(frames)] if moving.get() else frames[0]
        canvas.photo = ImageTk.PhotoImage(compose_view(map_image, frame, palette, origin, zoom.get()))
        canvas.configure(width=BASE_WIDTH * zoom.get(), height=BASE_HEIGHT * zoom.get())
        canvas.delete("all")
        canvas.create_image(0, 0, image=canvas.photo, anchor="nw")

    def reload_map(*args):
        nonlocal map_image, palette
        selected = name.get()
        try:
            entry = catalog[selected]
            kwargs = {"weather": weather.get()} if weather_choices else {}
            if weather_choices and weather_steps:
                kwargs.update(weather_from=weather_from.get(), weather_step=weather_step.get())
            map_image = warp_preview(root, selected, entry, profile, stage.get(), **kwargs)
            notes = []
            if sprite_palette:
                palette, note = sprite_palette(path, selected, entry, stage.get())
                notes.append(note)
            elif profile == "gbc" and gbc_overworld_choices is not None:
                palette = gbc_overworld_choices(root).get("SPR_PAL_ORANGE", palette)
            if weather_note and weather_choices:
                notes.append(weather_note(selected, entry, **kwargs))
            status.set(" | ".join(note for note in notes if note))
            draw()
        except (OSError, ValueError, KeyError, IndexError) as exc:
            map_image = None
            canvas.delete("all")
            status.set(str(exc))

    def change_direction(*args):
        nonlocal frames, frame_index
        frames = sprite_frames(width, height, pixels, direction.get(), walking_frames)
        frame_index = 0
        draw()

    def persist_locations():
        try:
            save_locations(locations_file(), catalog, locations)
        except (OSError, UnicodeError) as exc:
            messagebox.showwarning("Could not save preview locations", str(exc), parent=win)

    def select_location(index):
        nonlocal active_location
        active_location = index
        selected, x, y = locations[index]
        name.set(selected)
        x_value.set(str(x))
        y_value.set(str(y))
        location_status.set(f"{index + 1} / {len(locations)}")
        delete_button.configure(state="normal" if len(locations) > 1 else "disabled")
        reload_map()

    def change_map(event=None):
        _, x, y = locations[active_location]
        locations[active_location] = name.get(), x, y
        persist_locations()
        reload_map()

    def add_location():
        locations.append((name.get(), 0, 0))
        persist_locations()
        select_location(len(locations) - 1)

    def delete_location():
        if len(locations) <= 1:
            return
        del locations[active_location]
        persist_locations()
        select_location(min(active_location, len(locations) - 1))

    def set_offset(x, y):
        locations[active_location] = name.get(), x, y
        x_value.set(str(x))
        y_value.set(str(y))
        persist_locations()
        draw()

    def change_offset(event=None):
        try:
            x, y = int(x_value.get()), int(y_value.get())
        except ValueError:
            _, x, y = locations[active_location]
        set_offset(max(0, x), max(0, y))

    def reposition(event):
        if map_image is None:
            return
        _, x, y = locations[active_location]
        x += (event.x // zoom.get() - BASE_WIDTH // 2) // LOCATION_TILE_SIZE
        y += (event.y // zoom.get() - BASE_HEIGHT // 2) // LOCATION_TILE_SIZE
        set_offset(max(0, x), max(0, y))

    ttk.Button(location_row, text="<<", width=3,
               command=lambda: select_location((active_location - 1) % len(locations))).pack(side="left")
    ttk.Button(location_row, text=">>", width=3,
               command=lambda: select_location((active_location + 1) % len(locations))).pack(side="left")
    delete_button = ttk.Button(location_row, text="−", width=3, command=delete_location)
    delete_button.pack(side="left", padx=(6, 0))
    ttk.Button(location_row, text="+", width=3, command=add_location).pack(side="left")
    for label, variable in (("X", x_value), ("Y", y_value)):
        ttk.Label(offset_row, text=label).pack(side="left", padx=(0, 3))
        field = ttk.Spinbox(offset_row, from_=0, to=100, width=4,
                            textvariable=variable, command=change_offset)
        field.pack(side="left", padx=(0, 8))
        field.bind("<Return>", change_offset)

    def animate():
        nonlocal frame_index, timer
        if moving.get() and len(frames) > 1:
            frame_index += 1
            draw()
        timer = win.after(250, animate)

    def cleanup(event):
        if event.widget == win and timer is not None:
            win.after_cancel(timer)

    map_box.bind("<<ComboboxSelected>>", change_map)
    stage.trace_add("write", reload_map)
    weather.trace_add("write", reload_map)
    if weather_choices and weather_steps:
        weather_from.trace_add("write", reload_map)
        weather_step.trace_add("write", reload_map)
    direction.trace_add("write", change_direction)
    zoom.trace_add("write", draw)
    moving.trace_add("write", draw)
    canvas.bind("<Button-1>", reposition)
    win.bind("<Destroy>", cleanup)
    select_location(0)
    timer = win.after(250, animate)
