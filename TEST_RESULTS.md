# TFX verification

Code revision 759044e9585ee164af83bdcab69d4f23f1cac778 on macOS with Python 3.14 and pytest 9.2.0.

Run `python -m pytest` from the repository root with pytest and pyserial installed. All 128 tests passed, including four in tests/test_tfx_daly.py.

- Detect cells before the first voltage poll and preserve them on repeated detection.
- Validate the staged target, delayed rearm, repeated requests, pending request protection and the serial frame for 75.5%, 0% and 100%.
- Reject invalid inputs and ignore trigger zero.
- Keep calculated SoC separate from the hardware command.

D-Bus, GLib scheduling and the serial interface were simulated. Hardware acceptance, concurrent clients and live GUI operation have not been tested. This is a development build.
