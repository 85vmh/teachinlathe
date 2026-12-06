# TeachInLathe

A touch-screen control panel for LinuxCNC lathes, written in PyQt6 and QML.
It covers manual turning (jogging, spindle, teach-in limits), running G-code
programs with a live backplot, a tool library, and a conversational editor
that builds G-code from operations filled in on forms.

## Install

On a Debian machine with LinuxCNC:

```bash
./install.sh                  # system-wide, so LinuxCNC finds it on PATH
./install.sh --ini FILE       # also point that LinuxCNC INI at this panel
./install.sh --deps-only      # only the apt packages, to run from a checkout
```

Or build a Debian package with `./build_deb.sh`.

LinuxCNC starts the panel from the INI file:

```ini
[DISPLAY]
DISPLAY = teachinlathe
PROGRAM_PREFIX = /path/to/programs

[TeachInLathe]
# The conversational programs, one JSON file each - the only copy of each program.
CONVERSATIONAL_PROGRAMS = ~/TeachInLathe/Conversational Programs
# The G-code (.ngc) generated from the conversational programs.
GENERATED_PROGRAMS = ~/TeachInLathe/Generated Programs
# The .ngc files copied from a USB stick: nothing runs from the stick itself.
USB_STICK_IMPORTED = ~/TeachInLathe/USB Stick Imported
# The folder SyncThing keeps in sync with the other machines: programs in
# NgcFiles, DXF drawings in DxfFiles (both made at start-up).
SYNCTHING = ~/Sync
# Where the diagnostics are exported to.
DIAGNOSTICS = ~/TeachInLathe/Diagnostics
# The log (teachinlathe.log, a new one each start) and the crash log.
LOGS = ~/TeachInLathe/Logs
# What the panel keeps between starts: settings, operation defaults,
# workholdings, the tool library's holders and cutting tools, numpad values.
INTERNAL_CONFIGS = ~/TeachInLathe/InternalConfigs
```

Every key of `[TeachInLathe]` is required, an absolute path (`~` allowed): the
panel does not start without them, and says on the console which are missing.
A folder that is not there is made at start-up. DXF drawings are imported from
a USB stick or from the SyncThing folder; none is kept.

## Run from a checkout

After `./install.sh --deps-only`, edit the paths at the top of
`scripts/teachinlathe.sh` (this checkout, the LinuxCNC tree, the INI file) and
run it. It starts LinuxCNC with the panel straight from `src/`, with nothing
installed.

## Tests

```bash
PYTHONPATH=/path/to/linuxcnc/lib/python:src QT_QPA_PLATFORM=offscreen python3 -m pytest tests
```

## Layout

The package in `src/teachinlathe/` is organised by feature (`manual`,
`programs`, `conversational`, `tooling`, `machine`), with `core` for the
LinuxCNC repositories, `app` for the window that wires them together and `ui`
for shared QML and images. See `CLAUDE.md` for details.

## License

Copyright (C) 2024-2026 Vasi Mihalca <vasimihalca@gmail.com>

This program is free software: you can redistribute it and/or modify it under
the terms of the GNU General Public License as published by the Free Software
Foundation, either version 3 of the License, or (at your option) any later
version. See `LICENSE`.
