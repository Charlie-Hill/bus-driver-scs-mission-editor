"""
Bus Driver Asset Browser -- search and preview every image and 3D model extracted out
of the game archive by extract_assets.py.

Run extract_assets.py first (once, or after re-extracting base.scs) to build
assets_library/catalog.json; this GUI just reads that index plus the converted files
it points to.

Search/filter is live as you type, matching against the asset's name and its original
path inside base.scs (e.g. "schoolbus" finds every schoolbus-related texture and model).
Results are capped (see MAX_RESULTS) since the catalog can have ~2,000 entries --
narrowing your search is the intended way to browse, not scrolling one huge list.

Images get a real preview (resized to fit, aspect-preserved). 3D models (.pmd/.pmg/
.pdd/.pma) have no public format decoder yet -- see FUTURE_FEATURES_PLAN.md item 7 --
so they show metadata only (name, size, format, original in-archive path) plus a note
explaining why there's no preview.

Run: python asset_browser_gui.py
"""
import sys
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from asset_catalog import LIBRARY, CATALOG_PATH, load_catalog, human_size, AssetIndex
from asset_preview_widget import HAVE_PIL, set_app_icon

if HAVE_PIL:
    from PIL import Image, ImageTk

MAX_RESULTS = 300
PREVIEW_SIZE = 420


class AssetBrowser:
    def __init__(self, root):
        self.root = root
        root.title("Bus Driver Asset Browser")
        root.geometry("1100x650")

        self.catalog = load_catalog()
        if not self.catalog:
            messagebox.showerror(
                "Asset Browser", f"{CATALOG_PATH} not found or empty -- run "
                f"extract_assets.py first.")
            root.after(10, root.destroy)
            return

        self.asset_index = AssetIndex(self.catalog)
        set_app_icon(root, self.asset_index)
        self.n_images = sum(1 for a in self.catalog if a["type"] == "image")
        self.n_models = sum(1 for a in self.catalog if a["type"] == "model")
        self._preview_photo = None  # keep a reference so Tk doesn't garbage-collect it

        self._build_ui()
        self._refresh_results()

    # -- UI ------------------------------------------------------------------
    def _build_ui(self):
        top = ttk.Frame(self.root, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text=f"{len(self.catalog)} assets ({self.n_images} images, "
                             f"{self.n_models} models). Search:").pack(side="left")
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._refresh_results())
        entry = ttk.Entry(top, textvariable=self.search_var, width=40)
        entry.pack(side="left", padx=6)
        entry.focus_set()

        self.type_var = tk.StringVar(value="all")
        for label, value in (("All", "all"), ("Images", "image"), ("Models", "model")):
            ttk.Radiobutton(top, text=label, value=value, variable=self.type_var,
                             command=self._refresh_results).pack(side="left", padx=4)

        self.count_var = tk.StringVar()
        ttk.Label(top, textvariable=self.count_var).pack(side="right")

        body = ttk.Frame(self.root)
        body.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        # results list (left)
        list_frame = ttk.Frame(body)
        list_frame.pack(side="left", fill="both", expand=True)
        columns = ("type", "name", "path", "size")
        self.tree = ttk.Treeview(list_frame, columns=columns, show="headings",
                                  selectmode="browse")
        for col, label, width in (("type", "Type", 55), ("name", "Name", 200),
                                   ("path", "Path in archive", 340), ("size", "Size", 70)):
            self.tree.heading(col, text=label)
            self.tree.column(col, width=width, stretch=(col == "path"))
        self.tree.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        scroll.pack(side="right", fill="y")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # preview pane (right)
        preview = ttk.Frame(body, width=PREVIEW_SIZE + 40)
        preview.pack(side="left", fill="y", padx=(8, 0))
        preview.pack_propagate(False)
        self.preview_canvas = tk.Canvas(preview, width=PREVIEW_SIZE, height=PREVIEW_SIZE,
                                         bg="#1b1f24", highlightthickness=1,
                                         highlightbackground="#444")
        self.preview_canvas.pack(pady=(0, 8))
        self.meta_text = tk.Text(preview, height=14, width=44, wrap="word",
                                  state="disabled", relief="flat",
                                  background=self.root.cget("background"))
        self.meta_text.pack(fill="both", expand=True)

    # -- filtering -------------------------------------------------------------
    def _matches(self, asset: dict, query: str, type_filter: str) -> bool:
        if type_filter != "all" and asset["type"] != type_filter:
            return False
        if not query:
            return True
        q = query.lower()
        return q in asset["name"].lower() or q in asset["source_path"].lower()

    def _refresh_results(self):
        query = self.search_var.get().strip()
        type_filter = self.type_var.get()
        matches = [a for a in self.catalog if self._matches(a, query, type_filter)]

        self.tree.delete(*self.tree.get_children())
        shown = matches[:MAX_RESULTS]
        for a in shown:
            self.tree.insert("", "end", iid=a["source_path"], values=(
                a["type"], a["name"], a["source_path"], human_size(a["size_bytes"])))

        if len(matches) > MAX_RESULTS:
            self.count_var.set(f"Showing {MAX_RESULTS} of {len(matches)} matches -- "
                                f"refine your search")
        else:
            self.count_var.set(f"{len(matches)} match(es)")

        self._by_path = {a["source_path"]: a for a in matches}
        self._clear_preview()

    # -- preview -----------------------------------------------------------------
    def _on_select(self, _event=None):
        sel = self.tree.selection()
        if not sel:
            return
        asset = self._by_path.get(sel[0])
        if not asset:
            return
        self._show_preview(asset)

    def _clear_preview(self):
        self.preview_canvas.delete("all")
        self._preview_photo = None
        self.meta_text.configure(state="normal")
        self.meta_text.delete("1.0", "end")
        self.meta_text.configure(state="disabled")

    def _show_preview(self, asset: dict):
        self._clear_preview()
        lines = [
            f"Name: {asset['name']}",
            f"Type: {asset['type']}",
            f"Original path: {asset['source_path']}",
            f"Size: {human_size(asset['size_bytes'])}",
        ]

        if asset["type"] == "image":
            lines.append(f"Dimensions: {asset['width']}x{asset['height']} ({asset['mode']})")
            if HAVE_PIL:
                try:
                    img_path = LIBRARY / asset["library_path"]
                    im = Image.open(img_path)
                    im.thumbnail((PREVIEW_SIZE, PREVIEW_SIZE), Image.LANCZOS)
                    self._preview_photo = ImageTk.PhotoImage(im)
                    x = PREVIEW_SIZE // 2
                    y = PREVIEW_SIZE // 2
                    self.preview_canvas.create_image(x, y, image=self._preview_photo)
                except Exception as e:
                    lines.append(f"\n(couldn't load preview: {e})")
            else:
                lines.append("\n(Pillow not installed -- no preview)")
        else:
            lines.append(f"Format: .{asset.get('format', '?')}")
            lines.append(
                "\nNo 3D preview available -- there's no public parser for this "
                "game's proprietary model format yet (same era/family as the "
                "still-undecoded .mbd map format). The raw file has been extracted "
                "to:\n\n" + str(LIBRARY / asset["library_path"]) +
                "\n\nSee FUTURE_FEATURES_PLAN.md item 7 for the plan to eventually "
                "decode and render these."
            )

        self.meta_text.configure(state="normal")
        self.meta_text.insert("1.0", "\n".join(lines))
        self.meta_text.configure(state="disabled")


def main():
    root = tk.Tk()
    AssetBrowser(root)
    root.mainloop()


if __name__ == "__main__":
    main()
