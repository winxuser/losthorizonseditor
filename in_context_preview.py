import tkinter as tk
from tkinter import ttk
from PIL import Image, ImageTk

player_sprite = "red"
player_direction = "Down"

player_screen_x = 144
player_screen_y = 152

ZOOM = 2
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
    gbc_overworld_choices
):
    for w in tk._default_root.winfo_children():
        if isinstance(w, tk.Toplevel):
            if w.title() == "In-Context Preview":
                w.destroy()

    win = tk.Toplevel()
    
    zoom_value = tk.IntVar(value=ZOOM)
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

    ttk.Button(
        zoom_frame,
        text="-",
        width=2
    ).pack(side="left")

    zoom_entry = ttk.Entry(
        zoom_frame,
        width=3,
        justify="center"
    )
    
    zoom_entry.insert(
    0,
    str(ZOOM)
    )

    zoom_entry.pack(side="left")

    ttk.Button(
        zoom_frame,
        text="+",
        width=2
    ).pack(side="left")



    time_frame = ttk.Frame(controls_frame)
    time_frame.pack(fill="x", pady=(6, 0))
    
    for stage in TIME_NAMES:
        ttk.Radiobutton(
            time_frame,
            text=stage,
            value=stage,
            variable=time_value
        ).pack(side="left")
        
        

    canvas = tk.Canvas(
        win,
        width=320,
        height=288,
        bg="black",
        highlightthickness=0
    )

    canvas.pack(fill="both", expand=True)

    def redraw():
        canvas.delete("map")

        map_image = render_map(
            root,
            map_catalog,
            warp_preview,
            detect_profile
        )

        offset_x_tiles = 15
        offset_y_tiles = 14

        offset_x = -(offset_x_tiles * 32)
        offset_y = -(offset_y_tiles * 32)

        photo = ImageTk.PhotoImage(map_image)

        canvas.map_photo = photo

        canvas.create_image(
            offset_x,
            offset_y,
            image=photo,
            anchor="nw",
            tags="map"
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

    redraw()

    def animate():
        draw_red(
            canvas,
            frames[animation_frame[0]],
            palette
        )

        animation_frame[0] = (
            animation_frame[0] + 1
        ) % 4

        win.after(250, animate)

    animate()
    
    def zoom_down():
        if zoom_value.get() > 1:
            zoom_value.set(
                zoom_value.get() - 1
            )

            zoom_label.config(
                text=f"{zoom_value.get()}x"
            )
            
    def zoom_up():
        if zoom_value.get() < 5:
            zoom_value.set(
                zoom_value.get() + 1
            )

            zoom_label.config(
                text=f"{zoom_value.get()}x"
            )
    
def render_map(
    root,
    map_catalog,
    warp_preview,
    detect_profile
):
    catalog = map_catalog(root)

    map_image = warp_preview(
        root,
        "CeruleanCity",
        catalog.get("CeruleanCity"),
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
        player_screen_x,
        player_screen_y,
        image=red_photo,
        anchor="s",
        tags="red"
    )
