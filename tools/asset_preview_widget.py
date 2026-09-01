"""
One reusable "show a thumbnail for this asset, or a blank placeholder" widget, so every
place in the GUI that wants an image preview (vehicle picker, icon pickers, mission
thumbnail, asset browser's big preview) shares one implementation of the fiddly parts:
resizing with Pillow, converting to a Tk-displayable image, and — critically — holding
a reference to that PhotoImage so Tk doesn't garbage-collect it out from under the
widget (a very easy bug to reintroduce per-callsite otherwise).
"""
import tkinter as tk
from tkinter import ttk
from pathlib import Path

try:
    from PIL import Image, ImageTk
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False

import asset_catalog


class AssetPreviewLabel(ttk.Label):
    """A ttk.Label that shows a thumbnail for a catalog asset dict (as produced by
    asset_catalog.AssetIndex), or a placeholder if the asset is None / missing /
    unloadable. Usage: create once, call set_asset(asset_dict_or_None) whenever the
    thing it should preview changes."""

    def __init__(self, parent, size: tuple[int, int] = (48, 48), **kw):
        kw.setdefault("anchor", "center")
        kw.setdefault("relief", "groove")
        super().__init__(parent, width=max(6, size[0] // 8), **kw)
        self.size = size
        self._photo = None  # keep a reference so Tk doesn't garbage-collect it
        self.set_asset(None)

    def set_asset(self, asset: dict | None):
        if asset is None or not HAVE_PIL:
            self._photo = None
            self.configure(image="", text=("" if HAVE_PIL else "no PIL"))
            return
        try:
            path = asset_catalog.LIBRARY / asset["library_path"]
            im = Image.open(path)
            im.thumbnail(self.size, Image.LANCZOS)
            self._photo = ImageTk.PhotoImage(im)
            self.configure(image=self._photo, text="")
        except Exception:
            self._photo = None
            self.configure(image="", text="?")


def set_app_icon(root: tk.Misc, asset_index: "asset_catalog.AssetIndex"):
    """Sets the window icon to the engine's own logo, if extract_assets.py has been run
    and Pillow is available. Best-effort and silent on failure -- a missing/odd icon is
    never worth surfacing an error dialog over."""
    if not HAVE_PIL:
        return
    asset = asset_index.app_icon()
    if not asset:
        return
    try:
        im = Image.open(asset_catalog.LIBRARY / asset["library_path"])
        photo = ImageTk.PhotoImage(im)
        root.iconphoto(True, photo)
        root._app_icon_photo_ref = photo  # keep alive
    except Exception:
        pass
