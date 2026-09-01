"""Smoke test for mod_launcher.py. Doesn't actually launch any subprocess (that would
pop real GUI windows during an automated test run) -- just verifies the UI builds and
every script it references actually exists, plus that the error path for a missing
script doesn't raise."""
import sys
import tkinter as tk
from tkinter import messagebox
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import mod_launcher as ml

root = tk.Tk()
root.withdraw()
app = ml.App(root)
print(f"Launcher built OK with {len(app.SETUP_STEPS)} setup steps, {len(app.GUI_TOOLS)} GUI tools")

missing = []
for label, script, desc in app.SETUP_STEPS + app.GUI_TOOLS:
    if not (ml.TOOLS_DIR / script).exists():
        missing.append(script)
assert not missing, f"mod_launcher.py references scripts that don't exist: {missing}"
print("All referenced scripts exist on disk.")

# error path: a nonexistent script should show a message box, not raise -- stub out
# messagebox.showerror so this doesn't actually pop a dialog during the test.
called = {}
messagebox.showerror = lambda title, msg: called.setdefault("shown", (title, msg))
app.launch_gui_tool("does_not_exist.py")
assert "shown" in called, "expected an error messagebox for a missing script"
print("Missing-script error path handled gracefully (no exception).")

root.destroy()
print("\nPASSED")
