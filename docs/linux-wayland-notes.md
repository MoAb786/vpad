# Linux Notes

## X11 (recommended for MVP)
- `pynput` global hotkeys work reliably.
- `xdotool type` injects text into any focused X11 window.
- Install: `sudo apt install xdotool`

## Wayland
- pynput global hotkeys are restricted by security design. Use a compositor-specific shortcut or plugin:
  - KDE Plasma: Custom Shortcuts or KWin scripting
  - GNOME: GNOME Shell extension / native shortcut settings
- `xdotool` does not work on Wayland. Vpad falls back to clipboard injection automatically.
- Future: `ydotool` (requires root daemon / uinput) or `wtype` (wlroots) can simulate input on Wayland.

## Detection
The agent reads `$XDG_SESSION_TYPE` at startup and prints an informative warning if Wayland is detected.
