"""Demo lecture for AC-3 / AC-5 / AC-6: slides in a window + narrated speech, captured through the
same functions the MCP tools call. Produces a real session under sessions/ for the lecture-notes skill.

    .venv\\Scripts\\python.exe tests\\demo_lecture.py        (plays sound, ~2 minutes)
"""
import asyncio
import json
import os
import subprocess
import sys
import time
import tkinter as tk
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import mcp_server as M  # noqa: E402
from tests.tts import _PS  # noqa: E402

TITLE = "LCAP Demo Lecture - SystemVerilog L07"
RATE = 3   # SAPI rate 3 ~ 1.4x speed

SLIDES = [
    ("Lecture 7\nInterfaces and Mailboxes\n\n- why interfaces\n- modports\n- mailbox between generator and driver",
     "Welcome to lecture seven. Today we cover two things: interfaces, and the mailbox. "
     "Without an interface, every port of the design under test has to be listed again in the testbench, "
     "and that gets painful as the design grows."),
    ("interface bus_if (input logic clk);\n  logic       valid;\n  logic [7:0] data;\n\n"
     "  modport master (output valid, data, input clk);\n  modport slave  (input  valid, data, clk);\nendinterface",
     "Here is the interface. It takes the clock as an input port, and declares valid and an eight bit data bus. "
     "The modport master drives valid and data, and the modport slave only reads them. "
     "A common mistake is to forget the clock in the modport list. "
     "To use it, in the top module you instantiate bus underscore if, call it b, and pass clk. "
     "Then you connect the design with b dot slave, and the driver with b dot master."),
    ("class generator;\n  mailbox #(packet) gen2drv;\n\n  task run();\n    packet p = new();\n"
     "    assert (p.randomize());\n    gen2drv.put(p);\n  endtask\nendclass",
     "Now the mailbox. The generator creates a packet, randomizes it, and puts it into the mailbox. "
     "The driver on the other side calls get, which blocks until a packet is available. "
     "Always check the result of randomize, here with an assert. "
     "A parameterized mailbox, with the hash and the packet type, gives you type checking at compile time."),
]


def main():
    root = tk.Tk()
    root.title(TITLE)
    root.geometry("1000x600+80+80")
    root.attributes("-topmost", True)
    label = tk.Label(root, text="", font=("Consolas", 22), bg="white", fg="black", justify="left", anchor="nw",
                     padx=30, pady=30)
    label.pack(fill="both", expand=True)
    label.config(text=SLIDES[0][0])
    root.update()
    time.sleep(1)

    r = M.do_start_capture("L07 interfaces and mailbox DEMO", window=TITLE, interval=2.0, model="small.en")
    print("start_capture:", json.dumps(r, indent=2), flush=True)
    if not r.get("ok"):
        root.destroy()
        return 1
    log = Path(r["folder"]) / "capture.log"
    state = {"i": -1, "proc": None, "pause_until": 0.0}

    def model_ready():
        return log.exists() and "Whisper: model=" in log.read_text(encoding="utf-8", errors="replace")

    def tick():
        now = time.monotonic()
        if state["i"] == -1 and not model_ready():
            root.after(500, tick)
            return
        p = state["proc"]
        if p is not None and p.poll() is None:
            root.after(200, tick)
            return
        if p is not None and state["pause_until"] == 0.0:
            state["pause_until"] = now + 2.0
        if now < state["pause_until"]:
            root.after(200, tick)
            return
        state["i"] += 1
        state["pause_until"] = 0.0
        if state["i"] >= len(SLIDES):
            root.destroy()
            return
        slide, speech = SLIDES[state["i"]]
        label.config(text=slide)
        root.update()
        env = dict(os.environ, TTS_TEXT=speech, TTS_RATE=str(RATE), TTS_WAV="")
        state["proc"] = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS], env=env)
        root.after(200, tick)

    root.after(500, tick)
    root.mainloop()
    res = asyncio.run(M.do_stop_capture(wait_seconds=120))
    print("stop_capture:", json.dumps(res, indent=2), flush=True)
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
