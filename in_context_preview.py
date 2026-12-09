import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk
from pathlib import Path

BASE_WIDTH = 160
BASE_HEIGHT = 144

player_sprite = "red"
player_direction = "Down"

player_screen_x = 144
player_screen_y = 152

ZOOM = 4

LOCATIONS = []
CURRENT_LOCATION = 0

TIME_NAMES = [
    "Dawn",
    "Morn",
    "Day",
    "Eve",
    "Nite"
]
TIME_OF_DAY = "Day"


def open_preview(
    root,
    map_catalog,
    warp_preview,
    detect_profile,
    read_sprite,
    walking_frames,
    gbc_overworld_choices,
    parent=None,
    stages=None,
    sample=None,
    sprite_palette=None,
    **kwargs
):
    load_locations(
        root,
        map_catalog
    )
    for w in tk._default_root.winfo_children():
        if isinstance(w, tk.Toplevel):
            if w.title() == "In-Context Preview":
                w.destroy()

    win = tk.Toplevel()
    
    time_value = tk.StringVar(value=TIME_OF_DAY)

    win.title("In-Context Preview")
    win.geometry("320x380")
    win.resizable(False, False)
    
    controls_frame = ttk.Frame(win)
    controls_frame.pack(fill="x", padx=4, pady=4)

    zoom_frame = ttk.Frame(controls_frame)
    zoom_frame.pack(fill="x")

    ttk.Label(
        zoom_frame,
        text="Zoom:"
    ).pack(side="left")

    zoom_spinbox = tk.Spinbox(
        zoom_frame,
        from_=1,
        to=8,
        width=3,
        justify="center"
    )

    zoom_spinbox.delete(0, "end")
    zoom_spinbox.insert(0, str(ZOOM))
    
    zoom_spinbox.pack(
        side="left",
        padx=4
    )

    zoom_spinbox.configure(
        command=lambda: apply_zoom(
            zoom_spinbox,
            canvas,
            root,
            map_catalog,
            warp_preview,
            detect_profile
        )
    )
    
    ttk.Label(
        zoom_frame,
        text="Location:"
    ).pack(side="left")
    
    ttk.Button(
        zoom_frame,
        text="<<",
        width=3,
        command=lambda: previous_location(
            canvas,
            root,
            map_catalog,
            warp_preview,
            detect_profile,
            location_combo,
            x_spinbox,
            y_spinbox
        )
    ).pack(
        side="left",
        padx=(12, 2)
    )

    ttk.Button(
        zoom_frame,
        text=">>",
        width=3,
        command=lambda: next_location(
            canvas,
            root,
            map_catalog,
            warp_preview,
            detect_profile,
            location_combo,
            x_spinbox,
            y_spinbox
        )
    ).pack(
        side="left",
        padx=2
    )

    location_combo = ttk.Combobox(
        zoom_frame,
        width=24,
        state="readonly",
        values=sorted(
            map_catalog(root).keys()
        )
    )

    location_combo.pack(
        side="left",
        padx=(8, 0)
    )
    
    ttk.Label(
        zoom_frame,
        text="X:"
    ).pack(
        side="left",
        padx=(8, 2)
    )

    x_spinbox = tk.Spinbox(
        zoom_frame,
        from_=0,
        to=100,
        width=3,
        justify="center",
        command=lambda: save_offset_changes(
            x_spinbox,
            y_spinbox,
            location_combo,
            canvas,
            root,
            map_catalog,
            warp_preview,
            detect_profile
        )
    )

    x_spinbox.pack(side="left")

    ttk.Label(
        zoom_frame,
        text="Y:"
    ).pack(
        side="left",
        padx=(8, 2)
    )

    y_spinbox = tk.Spinbox(
        zoom_frame,
        from_=0,
        to=100,
        width=3,
        justify="center",
        command=lambda: save_offset_changes(
            x_spinbox,
            y_spinbox,
            location_combo,
            canvas,
            root,
            map_catalog,
            warp_preview,
            detect_profile
        )
    )

    y_spinbox.pack(side="left")
    
    location_combo.set(
        LOCATIONS[CURRENT_LOCATION][0]
    )
    
    x_spinbox.delete(0, "end")
    x_spinbox.insert(
        0,
        str(LOCATIONS[CURRENT_LOCATION][1])
    )

    y_spinbox.delete(0, "end")
    y_spinbox.insert(
        0,
        str(LOCATIONS[CURRENT_LOCATION][2])
    )
    
    ttk.Button(
        zoom_frame,
        text="-",
        width=3,
        command=lambda: delete_location(
            canvas,
            root,
            map_catalog,
            warp_preview,
            detect_profile,
            location_combo,
            x_spinbox,
            y_spinbox
        )
    ).pack(
        side="left",
        padx=(8, 0)
    )
    
    ttk.Button(
        zoom_frame,
        text="+",
        width=3,
        command=lambda: add_location(
            canvas,
            root,
            map_catalog,
            warp_preview,
            detect_profile,
            location_combo,
            x_spinbox,
            y_spinbox
        )
    ).pack(
        side="left",
        padx=(8, 0)
    )
    
    location_combo.bind(
        "<<ComboboxSelected>>",
        lambda event: location_selected(
            location_combo,
            canvas,
            root,
            map_catalog,
            warp_preview,
            detect_profile,
            x_spinbox,
            y_spinbox
        )
    )
    
    x_spinbox.bind(
        "<Return>",
        lambda event: save_offset_changes(
            x_spinbox,
            y_spinbox,
            location_combo,
            canvas,
            root,
            map_catalog,
            warp_preview,
            detect_profile
        )
    )

    y_spinbox.bind(
        "<Return>",
        lambda event: save_offset_changes(
            x_spinbox,
            y_spinbox,
            location_combo,
            canvas,
            root,
            map_catalog,
            warp_preview,
            detect_profile
        )
    )

    time_frame = ttk.Frame(controls_frame)
    time_frame.pack(fill="x", pady=(6, 0))
    
    for stage in TIME_NAMES:
        ttk.Radiobutton(
            time_frame,
            text=stage,
            value=stage,
            variable=time_value
        ).pack(side="left")
        
    # Walking animation Tickbox
    animation_var = tk.BooleanVar(value=True)  # Enabled by default
    ttk.Checkbutton(
        time_frame,
        text="Animate Red",
        variable=animation_var,
        onvalue=True,
        offvalue=False
    ).pack(side="left", padx=(12, 0))
        

    canvas = tk.Canvas(
        win,
        width=BASE_WIDTH * ZOOM,
        height=BASE_HEIGHT * ZOOM,
        bg="black",
        highlightthickness=0
    )

    canvas.pack(fill="both", expand=True)
    
    zoom_spinbox.configure(
        command=lambda: apply_zoom(
            zoom_spinbox,
            canvas,
            root,
            map_catalog,
            warp_preview,
            detect_profile
        )
    )

    zoom_spinbox.bind(
        "<Return>",
        lambda event: apply_zoom(
            zoom_spinbox,
            canvas,
            root,
            map_catalog,
            warp_preview,
            detect_profile
        )
    )

    red_path = root / "gfx" / "sprites" / f"{player_sprite}.png"

    width, height, pixels = read_sprite(
        red_path.read_bytes()
    )

    frames = walking_frames(
        width,
        height,
        pixels,
        player_direction
    )

    palette = [
        (0, 0, 0, 0),
        *[
            (
                color[0],
                color[1],
                color[2],
                255
            )
            for color in gbc_overworld_choices(root)["SPR_PAL_ORANGE"][1:]
        ]
    ]
    
    animation_frame = [0]

    redraw(
        canvas,
        root,
        map_catalog,
        warp_preview,
        detect_profile
    )

    def animate():
        draw_red(
            canvas,
            frames[animation_frame[0]],
            palette
        )

        if animation_var.get():
            animation_frame[0] = (
                animation_frame[0] + 1
            ) % 4
        else:
            animation_frame[0] = 0

        win.after(250, animate)

        
    animate()
    
    
def render_map(
    root,
    map_catalog,
    warp_preview,
    detect_profile
):
    global ZOOM
    catalog = map_catalog(root)

    map_image = warp_preview(
        root,
        LOCATIONS[CURRENT_LOCATION][0],
        catalog.get(LOCATIONS[CURRENT_LOCATION][0]),
        detect_profile(root),
        TIME_OF_DAY
    )

    return map_image.resize(
        (
            map_image.width * ZOOM,
            map_image.height * ZOOM
        ),
        Image.Resampling.NEAREST
    )


def draw_red(
    canvas,
    frame,
    palette
):
    canvas.delete("red")

    red_image = Image.new(
        "RGBA",
        (16, 16),
        (0, 0, 0, 0)
    )

    red_image.putdata([
        palette[p]
        for p in frame
    ])

    red_photo = ImageTk.PhotoImage(
        red_image.resize(
            (
                16 * ZOOM,
                16 * ZOOM
            ),
            Image.Resampling.NEAREST
        )
    )

    canvas.red_photo = red_photo

    canvas.create_image(
        72 * ZOOM,
        76 * ZOOM,
        image=red_photo,
        anchor="s",
        tags="red"
    )
        
def apply_zoom(
    zoom_spinbox,
    canvas,
    root,
    map_catalog,
    warp_preview,
    detect_profile
):
    global ZOOM
    try:
        ZOOM = int(zoom_spinbox.get())
    except ValueError:
        return

    if ZOOM < 1:
        ZOOM = 1

    if ZOOM > 8:
        ZOOM = 8

    redraw(
        canvas,
        root,
        map_catalog,
        warp_preview,
        detect_profile,
    )

def redraw(
    canvas,
    root,
    map_catalog,
    warp_preview,
    detect_profile,
):
    global ZOOM
    viewport_width = BASE_WIDTH * ZOOM
    viewport_height = BASE_HEIGHT * ZOOM

    canvas.config(
        width=viewport_width,
        height=viewport_height
    )
    
    controls_height = 92
    
    canvas.winfo_toplevel().geometry(
        f"{viewport_width}x{viewport_height + controls_height}"
    )
    
    canvas.delete("all")

    map_image = render_map(
        root,
        map_catalog,
        warp_preview,
        detect_profile
    )

    offset_x_tiles = LOCATIONS[CURRENT_LOCATION][1]
    offset_y_tiles = LOCATIONS[CURRENT_LOCATION][2]

    tile_size = 16 * ZOOM

    offset_x = -(offset_x_tiles * tile_size)
    offset_y = -(offset_y_tiles * tile_size)

    photo = ImageTk.PhotoImage(map_image)

    canvas.map_photo = photo

    canvas.create_image(
        offset_x,
        offset_y,
        image=photo,
        anchor="nw",
        tags="map"
    )
    
def locations_file():
    return (
        Path(__file__).parent
        / "preview_locations.txt"
    )
    
def get_default_location(root, map_catalog):
    catalog = map_catalog(root)

    if "CeruleanCity" in catalog:
        return ("CeruleanCity", 15, 14)

    first_map = next(iter(catalog))

    return (first_map, 0, 0)
    
def load_locations(
    root,
    map_catalog
):
    global LOCATIONS

    LOCATIONS = []

    path = locations_file()
    
    if not path.exists():
        default_map, default_x, default_y = get_default_location(
            root,
            map_catalog
        )
        path.write_text(
            f"{default_map},{default_x},{default_y}\n",
            encoding="utf-8"
        )

    lines = [
        line.strip()
        for line in path.read_text(
            encoding="utf-8"
        ).splitlines()
        if line.strip()
    ]

    if not lines:
        default_map, default_x, default_y = get_default_location(
            root,
            map_catalog
        )
        lines = [
            f"{default_map},{default_x},{default_y}"
        ]

        path.write_text(
            "\n".join(lines) + "\n",
            encoding="utf-8"
        )

        path.write_text(
            "\n".join(lines) + "\n",
            encoding="utf-8"
        )

    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()

            if not line:
                continue

            map_name, x, y = line.split(",")

            LOCATIONS.append(
                (
                    map_name,
                    int(x),
                    int(y)
                )
            )
            
def previous_location(
    canvas,
    root,
    map_catalog,
    warp_preview,
    detect_profile,
    location_combo,
    x_spinbox,
    y_spinbox
):
    global CURRENT_LOCATION

    CURRENT_LOCATION -= 1

    if CURRENT_LOCATION < 0:
        CURRENT_LOCATION = len(LOCATIONS) - 1

    redraw(
        canvas,
        root,
        map_catalog,
        warp_preview,
        detect_profile
    )
    
    refresh_location_controls(
        location_combo,
        x_spinbox,
        y_spinbox
    )


def next_location(
    canvas,
    root,
    map_catalog,
    warp_preview,
    detect_profile,
    location_combo,
    x_spinbox,
    y_spinbox
):
    global CURRENT_LOCATION

    CURRENT_LOCATION += 1

    if CURRENT_LOCATION >= len(LOCATIONS):
        CURRENT_LOCATION = 0

    redraw(
        canvas,
        root,
        map_catalog,
        warp_preview,
        detect_profile
    )
    
    refresh_location_controls(
        location_combo,
        x_spinbox,
        y_spinbox
    )
    
def save_locations():
    path = locations_file()
    with open(
        path,
        "w",
        encoding="utf-8"
    ) as f:
        for map_name, x, y in LOCATIONS:
            f.write(
                f"{map_name},{x},{y}\n"
            )
            
def location_selected(
    location_combo,
    canvas,
    root,
    map_catalog,
    warp_preview,
    detect_profile,
    x_spinbox,
    y_spinbox
):
    global CURRENT_LOCATION

    selected_map = location_combo.get()

    _, x, y = LOCATIONS[CURRENT_LOCATION]

    LOCATIONS[CURRENT_LOCATION] = (
        selected_map,
        x,
        y
    )

    save_locations()
    load_locations(
        root,
        map_catalog
    )

    redraw(
        canvas,
        root,
        map_catalog,
        warp_preview,
        detect_profile
    )
    
    refresh_location_controls(
        location_combo,
        x_spinbox,
        y_spinbox
    )
    
def save_offset_changes(
    x_spinbox,
    y_spinbox,
    location_combo,
    canvas,
    root,
    map_catalog,
    warp_preview,
    detect_profile
):
    global CURRENT_LOCATION

    map_name = LOCATIONS[CURRENT_LOCATION][0]

    try:
        x = int(x_spinbox.get())
        y = int(y_spinbox.get())
    except ValueError:
        return

    LOCATIONS[CURRENT_LOCATION] = (
        map_name,
        x,
        y
    )

    save_locations()
    load_locations(
        root,
        map_catalog
    )

    redraw(
        canvas,
        root,
        map_catalog,
        warp_preview,
        detect_profile
    )
    
    refresh_location_controls(
        location_combo,
        x_spinbox,
        y_spinbox
    )
    
def add_location(
    canvas,
    root,
    map_catalog,
    warp_preview,
    detect_profile,
    location_combo,
    x_spinbox,
    y_spinbox
):
    global CURRENT_LOCATION

    catalog = map_catalog(root)

    first_map = sorted(
        catalog.keys()
    )[0]

    LOCATIONS.append(
        (
            first_map,
            0,
            0
        )
    )

    save_locations()
    load_locations(
        root,
        map_catalog
    )

    CURRENT_LOCATION = len(LOCATIONS) - 1
    
    refresh_location_controls(
        location_combo,
        x_spinbox,
        y_spinbox
    )

    redraw(
        canvas,
        root,
        map_catalog,
        warp_preview,
        detect_profile
    )
    
def refresh_location_controls(
    location_combo,
    x_spinbox,
    y_spinbox
):
    location_combo.set(
        LOCATIONS[CURRENT_LOCATION][0]
    )

    x_spinbox.delete(0, "end")
    x_spinbox.insert(
        0,
        str(LOCATIONS[CURRENT_LOCATION][1])
    )

    y_spinbox.delete(0, "end")
    y_spinbox.insert(
        0,
        str(LOCATIONS[CURRENT_LOCATION][2])
    )
    
def delete_location(
    canvas,
    root,
    map_catalog,
    warp_preview,
    detect_profile,
    location_combo,
    x_spinbox,
    y_spinbox
):
    global CURRENT_LOCATION

    if len(LOCATIONS) <= 1:
        return

    del LOCATIONS[CURRENT_LOCATION]

    save_locations()
    load_locations(
        root,
        map_catalog
    )

    if CURRENT_LOCATION >= len(LOCATIONS):
        CURRENT_LOCATION = len(LOCATIONS) - 1

    refresh_location_controls(
        location_combo,
        x_spinbox,
        y_spinbox
    )

    redraw(
        canvas,
        root,
        map_catalog,
        warp_preview,
        detect_profile
    )
