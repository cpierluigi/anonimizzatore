"""Preme F11 al posto di chi usa il programma: vedi schermo.js per il motivo.

Solo se davanti c'e' davvero la finestra del browser con la nostra pagina: in ogni altro caso non premo niente.
"""
import os

BROWSER = ("Chrome_WidgetWin_1", "MozillaWindowClass")      # Chrome, Edge, Brave, Opera... e Firefox
F11 = 0x7A


def premi(titolo):
    if os.name != "nt" or os.environ.get("ANONIMIZZATORE_NO_F11") == "1" or not titolo:
        return False
    import ctypes
    from ctypes import wintypes
    u = ctypes.WinDLL("user32")
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetClassNameW.argtypes = u.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    finestra = u.GetForegroundWindow()
    if not finestra:
        return False
    classe, nome = ctypes.create_unicode_buffer(100), ctypes.create_unicode_buffer(500)
    u.GetClassNameW(finestra, classe, 100)
    u.GetWindowTextW(finestra, nome, 500)
    if classe.value not in BROWSER or not nome.value.startswith(titolo):
        return False
    if any(u.GetAsyncKeyState(t) & 0x8000 for t in (0x10, 0x11, 0x12, 0x5B, 0x5C)):      # Maiusc, Ctrl, Alt, Windows
        return False
    u.keybd_event(F11, 0x57, 0, 0)
    u.keybd_event(F11, 0x57, 2, 0)
    return True
