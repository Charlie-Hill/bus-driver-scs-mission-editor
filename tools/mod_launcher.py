"""
Bus Driver Modding Toolkit -- main launcher.

The single entry point that ties every other tool together: one-time setup scripts
(extract the game archive, mine mission/coordinate/asset data) and the GUI tools built
on top of that data (mission editor, asset browser). Everything else in tools/ is
launched from here rather than needing to remember individual script names.

Setup scripts run in-process in a background thread with their output streamed live
into a log window (they're quick, one-shot, and exit on their own). GUI tools are
launched as independent subprocesses so the launcher stays open and responsive, and a
crash in one tool can't take down the launcher or any other open tool.

Run: python mod_launcher.py
"""
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from asset_catalog import AssetIndex
from asset_preview_widget import set_app_icon

TOOLS_DIR = Path(__file__).parent
MODDING = TOOLS_DIR.parent


class LogWindow(tk.Toplevel):
    """Modal-ish window showing live stdout from a background setup task."""

    def __init__(self, parent, title: str):
        super().__init__(parent)
        self.title(title)
        self.geometry("720x420")
        self.text = tk.Text(self, wrap="word", state="disabled", font=("Consolas", 9))
        self.text.pack(fill="both", expand=True, padx=8, pady=8)
        self.close_btn = ttk.Button(self, text="Running...", command=self.destroy,
                                     state="disabled")
        self.close_btn.pack(pady=(0, 8))
        self.protocol("WM_DELETE_WINDOW", lambda: None)  # block closing until done

    def append(self, text: str):
        self.text.configure(state="normal")
        self.text.insert("end", text)
        self.text.see("end")
        self.text.configure(state="disabled")

    def finish(self, ok: bool):
        self.close_btn.configure(text="Close" if ok else "Close (failed -- see log)",
                                  state="normal")
        self.protocol("WM_DELETE_WINDOW", self.destroy)


class App:
    # (button label, script filename, one-line description)
    SETUP_STEPS = [
        ("1. Extract base.scs", "extract_base.py",
         "Unpacks the game archive + takes a pristine backup. Run this first."),
        ("2. Analyze missions", "analyze_missions.py",
         "Mines the vanilla mission/career data the mission editor's dropdowns use."),
        ("3. Mine coordinates", "mine_coordinates.py",
         "Decodes real bus-stop positions + camera transforms from route data."),
        ("4. Extract map image", "extract_map_image.py",
         "Pulls the game's own overview map image for the mission editor's map picker."),
        ("5. Extract assets", "extract_assets.py",
         "Converts every game texture to PNG and catalogs every 3D model for the asset browser."),
    ]
    GUI_TOOLS = [
        ("Mission Editor", "mission_editor_gui.py",
         "Create and edit missions with a form-based GUI."),
        ("Asset Browser", "asset_browser_gui.py",
         "Search and preview every extracted image and 3D model."),
    ]

    def __init__(self, root):
        self.root = root
        root.title("Bus Driver Modding Toolkit")
        root.geometry("640x520")
        set_app_icon(root, AssetIndex())  # best-effort; silently a no-op pre-extract_assets.py
        self._build_ui()

    def _build_ui(self):
        pad = {"padx": 12, "pady": 6}

        header = ttk.Frame(self.root, padding=12)
        header.pack(fill="x")
        ttk.Label(header, text="Bus Driver Modding Toolkit",
                  font=("TkDefaultFont", 15, "bold")).pack(anchor="w")
        ttk.Label(header, text="Community tooling for Bus Driver (SCS Software, 2007). "
                               "Run setup once, then open a tool below.",
                  wraplength=580, justify="left").pack(anchor="w", pady=(2, 0))

        setup_frame = ttk.LabelFrame(self.root, text="Setup (run once, in order, after "
                                                       "cloning or re-extracting base.scs)")
        setup_frame.pack(fill="x", **pad)
        for label, script, desc in self.SETUP_STEPS:
            row = ttk.Frame(setup_frame)
            row.pack(fill="x", padx=8, pady=4)
            ttk.Button(row, text=label, width=22,
                       command=lambda s=script, t=label: self.run_setup_script(s, t)
                       ).pack(side="left")
            ttk.Label(row, text=desc, wraplength=380, justify="left").pack(
                side="left", padx=8)

        tools_frame = ttk.LabelFrame(self.root, text="Tools")
        tools_frame.pack(fill="x", **pad)
        for label, script, desc in self.GUI_TOOLS:
            row = ttk.Frame(tools_frame)
            row.pack(fill="x", padx=8, pady=6)
            ttk.Button(row, text=label, width=22,
                       command=lambda s=script: self.launch_gui_tool(s)
                       ).pack(side="left")
            ttk.Label(row, text=desc, wraplength=380, justify="left").pack(
                side="left", padx=8)

        ttk.Label(self.root, text=f"Working directory: {MODDING}",
                  foreground="#888").pack(side="bottom", pady=6)

    def run_setup_script(self, script: str, title: str):
        script_path = TOOLS_DIR / script
        if not script_path.exists():
            messagebox.showerror("Modding Toolkit", f"{script_path} not found.")
            return

        log = LogWindow(self.root, title)

        def worker():
            ok = True
            try:
                proc = subprocess.Popen(
                    [sys.executable, str(script_path)],
                    cwd=str(TOOLS_DIR), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, bufsize=1)
                for line in proc.stdout:
                    self.root.after(0, log.append, line)
                proc.wait()
                ok = proc.returncode == 0
            except Exception as e:
                self.root.after(0, log.append, f"\nERROR launching script: {e}\n")
                ok = False
            self.root.after(0, log.finish, ok)

        threading.Thread(target=worker, daemon=True).start()

    def launch_gui_tool(self, script: str):
        script_path = TOOLS_DIR / script
        if not script_path.exists():
            messagebox.showerror("Modding Toolkit", f"{script_path} not found.")
            return
        try:
            # Independent process: this tool can crash, close, or run for hours without
            # affecting the launcher or any other open tool.
            subprocess.Popen([sys.executable, str(script_path)], cwd=str(TOOLS_DIR))
        except Exception as e:
            messagebox.showerror("Modding Toolkit", f"Couldn't launch {script}: {e}")


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
