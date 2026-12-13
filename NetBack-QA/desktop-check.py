"""Offline desktop layout check with synthetic data. Run on Ubuntu with a display."""
import tkinter as tk
from unittest.mock import patch
from netback.gui import Desktop

root = tk.Tk()
root.report_callback_exception = lambda kind, value, tb: errors.append(str(value))
errors = []
try:
    with patch.object(Desktop, "worker"), patch.object(Desktop, "saved_target",return_value=("enp0s3","demo")):
        app=Desktop(root)
        root.geometry("780x660")
        app.inventory_done([dict(device="enp0s3",profile="demo",state="100 (connected)",
            addresses=["192.0.2.2"],default_routes=[dict(gateway="192.0.2.1",metric=102)])],None)
        assert "Trusted" in app.devices.item(app.devices.get_children()[0],"values")[1]
        for mode in range(4):
            app.provider.current(mode)
            app.show_ai_options()
            app.switch()
            root.update()
            assert app.details.winfo_height()>32, "Measurements clipped"
        for tab in range(4):
            app.tabs.select(tab)
            root.update()
        assert not errors, errors
        print("PASS: synthetic desktop layout only. No network or repair actions.")
finally:
    root.destroy()
