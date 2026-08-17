#!/usr/bin/env python3
"""
Watermarker — overlay a PNG watermark on images.
- Proportional placement: scale and offsets are percentages of the image size,
  so the result is identical regardless of resolution.
- Save named profiles (JSON) and re-apply them to any image with one click.

GUI:  python watermarker.py
CLI:  python watermarker.py apply <profile> <image...>
      python watermarker.py save <profile> --wm p.png --scale 8 --corner BR --ox 2 --oy 2 --opacity 70
"""
import sys, os, json, argparse, tkinter as tk
from tkinter import filedialog, messagebox, ttk
from PIL import Image, ImageTk, ImageDraw, ImageOps

CONFIG_DIR = os.path.expanduser("~/.config/watermarker")
PROFILES = os.path.join(CONFIG_DIR, "profiles.json")
SUFFIX = "_wm"

# ---------------------------------------------------------------- core logic

def load_profiles():
    if os.path.exists(PROFILES):
        try:
            with open(PROFILES) as f:
                return json.load(f)
        except Exception:
            return {}
    return {}

def save_profiles(profiles):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(PROFILES, "w") as f:
        json.dump(profiles, f, indent=2)

def apply_watermark(img, wm_img, scale_pct, corner, ox_pct, oy_pct, opacity):
    """Return a composited copy of img (PIL Image) with wm_img overlaid."""
    base = img.convert("RGBA")
    wm = wm_img.convert("RGBA")
    iw, ih = base.size

    # watermark width = scale_pct % of image width (proportional, resolution-independent)
    ww = max(1, int(iw * scale_pct / 100.0))
    wh = max(1, int(wm.height * (ww / wm.width)))
    wm = wm.resize((ww, wh), Image.LANCZOS)

    # offsets: % of width / % of height, measured from the chosen corner inward
    ox = int(iw * ox_pct / 100.0)
    oy = int(ih * oy_pct / 100.0)

    if corner == "TL":
        x, y = ox, oy
    elif corner == "TR":
        x, y = iw - ww - ox, oy
    elif corner == "BL":
        x, y = ox, ih - wh - oy
    else:  # BR
        x, y = iw - ww - ox, ih - wh - oy

    # apply opacity to the watermark's alpha
    a = wm.getchannel("A").point(lambda v: int(v * opacity / 100.0))
    wm.putalpha(a)

    out = base.copy()
    out.alpha_composite(wm, (x, y))
    # drop alpha if source had none
    if img.mode != "RGBA":
        out = out.convert(img.mode if img.mode in ("RGB", "L") else "RGB")
    return out

def apply_to_file(img_path, wm_img, settings, out_dir=None):
    img = Image.open(img_path)
    out = apply_watermark(img, wm_img, settings["scale"], settings["corner"],
                          settings["ox"], settings["oy"], settings["opacity"])
    stem, ext = os.path.splitext(img_path)
    out_path = os.path.join(out_dir or os.path.dirname(img_path), os.path.basename(stem) + SUFFIX + ext)
    out.save(out_path)
    return out_path

# ---------------------------------------------------------------- CLI

def cli():
    p = argparse.ArgumentParser(prog="watermarker")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("save", help="save a named profile")
    s.add_argument("name")
    s.add_argument("--wm", required=True, help="watermark PNG path")
    s.add_argument("--scale", type=float, default=8.0, help="%% of image width")
    s.add_argument("--corner", choices=["TL","TR","BL","BR"], default="BR")
    s.add_argument("--ox", type=float, default=2.0, help="offset %% of width")
    s.add_argument("--oy", type=float, default=2.0, help="offset %% of height")
    s.add_argument("--opacity", type=float, default=70.0, help="0-100")

    a = sub.add_parser("apply", help="apply a profile to image(s)")
    a.add_argument("name")
    a.add_argument("images", nargs="+")

    args = p.parse_args()
    profiles = load_profiles()

    if args.cmd == "save":
        profiles[args.name] = {
            "watermark": os.path.abspath(args.wm),
            "scale": args.scale, "corner": args.corner,
            "ox": args.ox, "oy": args.oy, "opacity": args.opacity,
        }
        save_profiles(profiles)
        print(f"profile '{args.name}' saved")
    else:
        if args.name not in profiles:
            sys.exit(f"unknown profile '{args.name}'. Known: {', '.join(profiles) or '(none)'}")
        s = profiles[args.name]
        wm = Image.open(s["watermark"])
        for img in args.images:
            print(apply_to_file(img, wm, s))

# ---------------------------------------------------------------- GUI

class WatermarkerApp:
    def __init__(self, root):
        self.root = root
        root.title("Watermarker")
        root.geometry("900x640")
        self.wm_path = None
        self.wm_img = None
        self.image_path = None
        self.base_img = None
        self.preview_photo = None
        self.profiles = load_profiles()

        # ---- top controls
        top = ttk.Frame(root, padding=8); top.pack(fill=tk.X)
        ttk.Button(top, text="Open watermark PNG", command=self.open_wm).pack(side=tk.LEFT)
        ttk.Button(top, text="Open image", command=self.open_image).pack(side=tk.LEFT, padx=6)
        ttk.Button(top, text="Apply to image(s)...", command=self.apply_dialog).pack(side=tk.LEFT, padx=6)
        ttk.Separator(top, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y, padx=8)
        ttk.Label(top, text="Profile:").pack(side=tk.LEFT)
        self.profile_box = ttk.Combobox(top, width=18, state="normal")
        self.profile_box.pack(side=tk.LEFT, padx=4)
        ttk.Button(top, text="Save", command=self.save_profile).pack(side=tk.LEFT)
        ttk.Button(top, text="Load", command=self.load_profile).pack(side=tk.LEFT, padx=4)

        # ---- settings panel
        panel = ttk.LabelFrame(root, text="Settings", padding=8)
        panel.pack(side=tk.LEFT, fill=tk.Y, padx=8, pady=8)

        self.var_scale = tk.DoubleVar(value=8.0)
        self.var_opacity = tk.DoubleVar(value=70.0)
        self.var_ox = tk.DoubleVar(value=2.0)
        self.var_oy = tk.DoubleVar(value=2.0)
        self.var_corner = tk.StringVar(value="BR")

        self._slider(panel, "Watermark scale (% of width)", self.var_scale, 1, 50, 0.5)
        self._slider(panel, "Opacity (%)", self.var_opacity, 5, 100, 1)
        self._slider(panel, "Offset X (% of width)", self.var_ox, 0, 30, 0.25)
        self._slider(panel, "Offset Y (% of height)", self.var_oy, 0, 30, 0.25)

        ttk.Label(panel, text="Corner:").pack(anchor=tk.W, pady=(10, 2))
        cgrid = ttk.Frame(panel); cgrid.pack(anchor=tk.W)
        for i, c in enumerate(["TL", "TR", "BL", "BR"]):
            ttk.Radiobutton(cgrid, text=c, value=c, variable=self.var_corner,
                            command=self.refresh).grid(row=i // 2, column=i % 2, sticky=tk.W, padx=4, pady=2)

        ttk.Label(panel, text="Watermark: none").pack(anchor=tk.W, pady=(10, 0))
        ttk.Label(panel, text="Image: none").pack(anchor=tk.W)

        # ---- preview
        self.canvas = tk.Canvas(root, bg="#222", width=640, height=560)
        self.canvas.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=8, pady=8)

        for v in (self.var_scale, self.var_opacity, self.var_ox, self.var_oy):
            v.trace_add("write", lambda *_: self.refresh())

    def _slider(self, parent, label, var, lo, hi, step):
        ttk.Label(parent, text=label).pack(anchor=tk.W, pady=(6, 0))
        row = ttk.Frame(parent); row.pack(fill=tk.X)
        ttk.Scale(row, from_=lo, to=hi, variable=var, command=lambda _: self.refresh()).pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Label(row, textvariable=var, width=5).pack(side=tk.RIGHT)

    # ---- actions
    def open_wm(self):
        p = filedialog.askopenfilename(filetypes=[("PNG", "*.png"), ("Images", "*.png *.jpg *.jpeg *.gif *.bmp")])
        if p:
            self.wm_path = p
            self.wm_img = Image.open(p)
            self.refresh()

    def open_image(self):
        p = filedialog.askopenfilename(filetypes=[("Images", "*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp")])
        if p:
            self.image_path = p
            self.base_img = Image.open(p)
            self.refresh()

    def current_settings(self):
        return {
            "watermark": self.wm_path or "",
            "scale": round(self.var_scale.get(), 2),
            "corner": self.var_corner.get(),
            "ox": round(self.var_ox.get(), 2),
            "oy": round(self.var_oy.get(), 2),
            "opacity": round(self.var_opacity.get(), 1),
        }

    def apply_settings(self, s):
        self.var_scale.set(s["scale"]); self.var_opacity.set(s["opacity"])
        self.var_ox.set(s["ox"]); self.var_oy.set(s["oy"]); self.var_corner.set(s["corner"])
        if s.get("watermark") and os.path.exists(s["watermark"]):
            self.wm_path = s["watermark"]
            self.wm_img = Image.open(s["watermark"])
        self.refresh()

    def save_profile(self):
        if not self.wm_path:
            messagebox.showwarning("Watermarker", "Open a watermark PNG first.")
            return
        name = self.profile_box.get().strip()
        if not name:
            messagebox.showwarning("Watermarker", "Type a profile name.")
            return
        self.profiles[name] = self.current_settings()
        save_profiles(self.profiles)
        self.profile_box["values"] = list(self.profiles)
        self.profile_box.set(name)
        self.root.status.set(f"Profile '{name}' saved.")

    def load_profile(self):
        name = self.profile_box.get().strip()
        if name in self.profiles:
            self.apply_settings(self.profiles[name])
            self.root.status.set(f"Profile '{name}' loaded.")
        else:
            messagebox.showwarning("Watermarker", f"Unknown profile '{name}'.")

    def apply_dialog(self):
        if not self.wm_img:
            messagebox.showwarning("Watermarker", "Open a watermark PNG first.")
            return
        paths = filedialog.askopenfilenames(title="Choose image(s) to watermark",
                                            filetypes=[("Images", "*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp")])
        if not paths:
            return
        done = []
        for p in paths:
            try:
                done.append(apply_to_file(p, self.wm_img, self.current_settings()))
            except Exception as e:
                messagebox.showerror("Watermarker", f"{os.path.basename(p)}: {e}")
        self.root.status.set(f"Watermarked {len(done)} file(s): {', '.join(os.path.basename(d) for d in done)}")

    # ---- preview
    def refresh(self):
        if not (self.base_img and self.wm_img):
            self._show_hint()
            return
        comp = apply_watermark(self.base_img, self.wm_img,
                               self.var_scale.get(), self.var_corner.get(),
                               self.var_ox.get(), self.var_oy.get(), self.var_opacity.get())
        comp.thumbnail((640, 560), Image.LANCZOS)
        self.preview_photo = ImageTk.PhotoImage(comp)
        self.canvas.delete("all")
        self.canvas.create_image(320, 280, image=self.preview_photo)

    def _show_hint(self):
        self.canvas.delete("all")
        self.canvas.create_text(320, 280, fill="#888",
                                text="Open a watermark PNG and an image to preview",
                                font=("Sans", 12))

def main():
    if len(sys.argv) > 1 and sys.argv[1] == "apply" or (len(sys.argv) > 1 and sys.argv[1] == "save"):
        cli()
        return
    root = tk.Tk()
    app = WatermarkerApp(root)
    root.status = tk.StringVar()
    ttk.Label(root, textvariable=root.status, relief=tk.SUNKEN, anchor=tk.W).pack(side=tk.BOTTOM, fill=tk.X)
    app.profile_box["values"] = list(app.profiles)
    app.refresh()
    root.mainloop()

if __name__ == "__main__":
    main()
