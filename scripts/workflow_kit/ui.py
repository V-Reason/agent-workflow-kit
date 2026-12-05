"""Minimal terminal styling, VT support, and plain-text ANSI stripping."""

from __future__ import annotations

import os
import re

_ANSI = {
    "black": 30,
    "red": 31,
    "green": 32,
    "yellow": 33,
    "blue": 34,
    "magenta": 35,
    "cyan": 36,
    "white": 37,
    "bright_black": 90,
    "bright_red": 91,
    "bright_green": 92,
    "bright_yellow": 93,
    "bright_blue": 94,
    "bright_magenta": 95,
    "bright_cyan": 96,
    "bright_white": 97,
    "default": 39,
}

COLOR_NAMES: frozenset[str] = frozenset(_ANSI)

SYMBOLS: dict[str, str] = {
    "ok": "✓",
    "err": "✗",
    "warn": "⚠",
    "meta": "·",
    "prompt": "›",
}

FALLBACK_THEME: dict[str, str] = {
    "prompt": "cyan",
    "success": "green",
    "error": "red",
    "warn": "yellow",
    "info": "cyan",
    "muted": "bright_black",
    "accent": "magenta",
}

RESET = "\x1b[0m"
_ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
_STD_OUTPUT_HANDLE = -11
_STD_ERROR_HANDLE = -12
_ANSI_CSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_vt_state: bool | None = None


def strip_ansi(text: str) -> str:
    """Remove ANSI SGR sequences for non-TTY output or fallback input."""
    return _ANSI_CSI_RE.sub("", text)


def _try_enable_vt() -> bool:
    if os.name != "nt":
        return False
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        kernel32.GetStdHandle.argtypes = [ctypes.c_uint32]
        kernel32.GetStdHandle.restype = ctypes.c_void_p
        kernel32.GetConsoleMode.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_uint32),
        ]
        kernel32.GetConsoleMode.restype = ctypes.c_int
        kernel32.SetConsoleMode.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel32.SetConsoleMode.restype = ctypes.c_int
    except (ImportError, AttributeError, OSError):
        return False

    enabled = False
    for handle_id in (_STD_OUTPUT_HANDLE, _STD_ERROR_HANDLE):
        handle = kernel32.GetStdHandle(ctypes.c_uint32(handle_id & 0xFFFFFFFF))
        if not handle:
            continue
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            continue
        if kernel32.SetConsoleMode(
            handle, mode.value | _ENABLE_VIRTUAL_TERMINAL_PROCESSING
        ):
            enabled = True
    return enabled


def enable_vt() -> bool:
    """Enable Windows VT ANSI processing once; fall back cleanly on failure."""
    global _vt_state
    if _vt_state is None:
        if os.environ.get("WT_SESSION") or os.environ.get("TERM_PROGRAM"):
            _vt_state = True
        else:
            try:
                _vt_state = _try_enable_vt()
            except OSError:
                _vt_state = False
    return _vt_state


def resolve_enabled(mode: str, stream: object) -> bool:
    """Determine whether color is active for stream."""
    if mode == "never":
        return False
    if mode == "always":
        return True
    if os.environ.get("NO_COLOR") is not None:
        return False
    try:
        is_tty = bool(getattr(stream, "isatty")())
    except (AttributeError, ValueError, OSError):
        return False
    if not is_tty:
        return False
    if os.name == "nt":
        return enable_vt()
    return True


class Palette:
    """Lightweight semantic coloring and prefix symbols."""

    def __init__(self, enabled: bool = False, theme: dict[str, str] | None = None) -> None:
        merged = dict(FALLBACK_THEME)
        if theme:
            for key, value in theme.items():
                if key in merged and value in COLOR_NAMES:
                    merged[key] = value
        self._theme = merged
        self.enabled = enabled

    def paint(self, text: str, color: str) -> str:
        if not self.enabled or color not in COLOR_NAMES:
            return text
        return f"\x1b[{_ANSI[color]}m{text}{RESET}"

    def _with_symbol(self, symbol: str, text: str, color_key: str) -> str:
        return self.paint(f"{SYMBOLS[symbol]} {text}", self._theme[color_key])

    def ok(self, text: str) -> str:
        return self._with_symbol("ok", text, "success")

    def err(self, text: str) -> str:
        return self._with_symbol("err", text, "error")

    def warn(self, text: str) -> str:
        return self._with_symbol("warn", text, "warn")

    def meta(self, text: str) -> str:
        return self._with_symbol("meta", text, "muted")

    def hint(self, text: str) -> str:
        return self._with_symbol("meta", text, "muted")

    def accent(self, text: str) -> str:
        return self.paint(text, self._theme["accent"])

    def info(self, text: str) -> str:
        return self.paint(text, self._theme["info"])

    def muted(self, text: str) -> str:
        return self.paint(text, self._theme["muted"])

    def success(self, text: str) -> str:
        return self.paint(text, self._theme["success"])

    def error(self, text: str) -> str:
        return self.paint(text, self._theme["error"])

    def warning(self, text: str) -> str:
        return self.paint(text, self._theme["warn"])

    def bold(self, text: str) -> str:
        if not self.enabled:
            return text
        return f"\x1b[1m{text}{RESET}"
