"""Test helper: a topmost window with a known title whose content/title/position/state change on a schedule.

usage: tkwin.py TITLE [--color-after S] [--rename-after S] [--move-after S] [--minimize-after S]
                      [--bg COLOR] [--geometry WxH+X+Y] [--life S]
"""
import argparse
import tkinter as tk

ap = argparse.ArgumentParser()
ap.add_argument("title")
ap.add_argument("--color-after", type=float, default=0)
ap.add_argument("--rename-after", type=float, default=0)
ap.add_argument("--move-after", type=float, default=0)
ap.add_argument("--minimize-after", type=float, default=0)
ap.add_argument("--text", default="")
ap.add_argument("--bg", default="white")
ap.add_argument("--geometry", default="640x400+100+100")
ap.add_argument("--life", type=float, default=30)
a = ap.parse_args()

root = tk.Tk()
root.title(a.title)
root.geometry(a.geometry)
root.attributes("-topmost", True)
label = tk.Label(root, text=a.text or "slide one", font=("Consolas", 18), bg=a.bg, fg="black",
                 justify="left", anchor="nw")
label.pack(fill="both", expand=True)


def at(sec, fn):
    if sec > 0:
        root.after(int(sec * 1000), fn)


at(a.color_after, lambda: label.config(bg="black", fg="yellow", text="slide two\nmodule top;\nendmodule"))
at(a.rename_after, lambda: root.title(a.title + " - renamed tab"))
at(a.move_after, lambda: root.geometry("800x500+200+150"))
at(a.minimize_after, root.iconify)
root.after(int(a.life * 1000), root.destroy)
root.mainloop()
