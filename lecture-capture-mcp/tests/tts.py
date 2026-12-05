"""Windows SAPI text-to-speech, used as a reproducible 'lecture' for live tests."""
import os
import subprocess

_PS = ("Add-Type -AssemblyName System.Speech; "
       "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Rate = [int]$env:TTS_RATE; "
       "if ($env:TTS_WAV) { $s.SetOutputToWaveFile($env:TTS_WAV) } else { $s.SetOutputToDefaultAudioDevice() }; "
       "$s.Speak($env:TTS_TEXT); $s.Dispose()")


def speak(text, rate=0, wav=None):
    """Speak through the default output device (captured by WASAPI loopback), or write a WAV."""
    env = dict(os.environ, TTS_TEXT=text, TTS_RATE=str(rate), TTS_WAV=str(wav or ""))
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS], env=env, check=True)


LECTURE_A = ("Today we look at interfaces in SystemVerilog. An interface bundles the signals between "
             "the testbench and the design under test. A modport restricts the direction of each signal.")
LECTURE_B = ("Next, the mailbox. The generator puts transactions into a mailbox and the driver gets them "
             "out. A semaphore controls access to a shared resource.")
