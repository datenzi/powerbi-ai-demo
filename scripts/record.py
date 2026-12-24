"""Open a report in the real Power BI Desktop, redesign it, check it, and record the screen.

Each step writes a screenshot, a list of on-screen controls and a timestamp to the output folder.
Any failed step ends the run with a non-zero exit code. Nothing is simulated.
"""
import ctypes
import json
import shutil
import subprocess
import sys
import time
import traceback
from ctypes import wintypes
from pathlib import Path

import psutil
from PIL import ImageGrab
from pywinauto import Desktop
from pywinauto.keyboard import send_keys

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"
PROJECT = Path(r"C:\demo\Store_Sales")
PBIX = Path(r"C:\demo\Store_Sales.pbix")
EXE = Path(r"C:\Program Files\Microsoft Power BI Desktop\bin\PBIDesktop.exe")
BRIDGE = ["cmd", "/c", "npx", "--no-install", "powerbi-desktop"]
PAGE = "ReportSection5a077c50c8d149e8746d"
QUERY = "EVALUATE ROW(\"v\", [Sales growth])"
NUISANCES = ("No thanks", "Not now", "Skip", "Maybe later", "Got it", "Cancel", "Close")
started = time.time()
results = {"steps": [], "marks": []}


def log(text):
    print(f"[{time.time() - started:6.1f}s] {text}", flush=True)


def set_resolution(width, height):
    class DevMode(ctypes.Structure):
        _fields_ = [("dmDeviceName", wintypes.WCHAR * 32), ("dmSpecVersion", wintypes.WORD),
                    ("dmDriverVersion", wintypes.WORD), ("dmSize", wintypes.WORD),
                    ("dmDriverExtra", wintypes.WORD), ("dmFields", wintypes.DWORD),
                    ("dmPositionX", wintypes.LONG), ("dmPositionY", wintypes.LONG),
                    ("dmDisplayOrientation", wintypes.DWORD), ("dmDisplayFixedOutput", wintypes.DWORD),
                    ("dmColor", wintypes.SHORT), ("dmDuplex", wintypes.SHORT),
                    ("dmYResolution", wintypes.SHORT), ("dmTTOption", wintypes.SHORT),
                    ("dmCollate", wintypes.SHORT), ("dmFormName", wintypes.WCHAR * 32),
                    ("dmLogPixels", wintypes.WORD), ("dmBitsPerPel", wintypes.DWORD),
                    ("dmPelsWidth", wintypes.DWORD), ("dmPelsHeight", wintypes.DWORD),
                    ("dmDisplayFlags", wintypes.DWORD), ("dmDisplayFrequency", wintypes.DWORD),
                    ("dmICMMethod", wintypes.DWORD), ("dmICMIntent", wintypes.DWORD),
                    ("dmMediaType", wintypes.DWORD), ("dmDitherType", wintypes.DWORD),
                    ("dmReserved1", wintypes.DWORD), ("dmReserved2", wintypes.DWORD),
                    ("dmPanningWidth", wintypes.DWORD), ("dmPanningHeight", wintypes.DWORD)]
    mode = DevMode()
    mode.dmSize = ctypes.sizeof(DevMode)
    user32 = ctypes.windll.user32
    user32.EnumDisplaySettingsW(None, -1, ctypes.byref(mode))
    mode.dmPelsWidth, mode.dmPelsHeight, mode.dmFields = width, height, 0x80000 | 0x100000
    code = user32.ChangeDisplaySettingsW(ctypes.byref(mode), 0)
    size = (user32.GetSystemMetrics(0), user32.GetSystemMetrics(1))
    if size != (width, height):
        raise RuntimeError(f"Screen is {size}, wanted {(width, height)} (code {code})")


def snapshot(name):
    """Save what is on screen, as a picture and as a list of controls."""
    n = len(list(OUT.glob("*.png"))) + 1
    ImageGrab.grab().save(OUT / f"{n:02d}-{name}.png")
    lines = []
    for window in Desktop(backend="uia").windows():
        try:
            lines.append(f"## {window.window_text()!r} [{window.element_info.class_name}]")
            for item in window.descendants()[:1500]:
                info = item.element_info
                if info.name:
                    lines.append(f"{info.control_type} | {info.name[:120]!r} | {info.automation_id}")
        except Exception as error:
            lines.append(f"(unreadable: {error})")
    (OUT / f"{n:02d}-{name}.txt").write_text("\n".join(lines), encoding="utf-8")


def bridge(*args, timeout=180):
    run = subprocess.run([*BRIDGE, *args], cwd=ROOT, capture_output=True, text=True, timeout=timeout)
    log(f"bridge {args[0]}: exit {run.returncode} {(run.stdout + run.stderr).strip()[:1500]}")
    return run


def desktop_windows():
    """Only windows owned by Power BI Desktop or a program it started. Nothing else is ever touched."""
    owned = set()
    for process in psutil.process_iter(["name"]):
        if (process.info["name"] or "").lower() == "pbidesktop.exe":
            try:
                owned |= {process.pid, *(child.pid for child in process.children(recursive=True))}
            except psutil.Error:
                continue
    return [w for w in Desktop(backend="uia").windows() if w.element_info.process_id in owned]


def main_window():
    """The largest Power BI Desktop window."""
    windows = desktop_windows()
    return max(windows, key=lambda w: w.rectangle().width() * w.rectangle().height(), default=None)


def find(names, types=("Button", "MenuItem", "TabItem", "ListItem", "Hyperlink", "Text"), timeout=25):
    """Return the first visible control with one of these exact names."""
    wanted = [n.lower() for n in names]
    end = time.time() + timeout
    while time.time() < end:
        for window in desktop_windows():
            try:
                items = window.descendants()
            except Exception:
                continue
            for item in items:
                try:
                    info = item.element_info
                    if info.control_type in types and (info.name or "").strip().lower() in wanted and item.is_visible():
                        return item
                except Exception:
                    continue
        time.sleep(1)
    raise RuntimeError(f"Could not find any of {names} on screen")


def describe_screen(limit=25):
    """Print the windows and named controls on screen, so a failure can be understood from the log."""
    for window in desktop_windows():
        try:
            log(f"  window {window.window_text()!r} [{window.element_info.class_name}] {window.rectangle()}")
            shown = 0
            for item in window.descendants():
                info = item.element_info
                if info.name and info.control_type != "Image":
                    log(f"    {info.control_type}: {info.name[:90]!r} id={info.automation_id!r}")
                    shown += 1
                    if shown >= limit:
                        break
        except Exception as error:
            log(f"    (unreadable: {error})")


def report_ready(path):
    """Ask Power BI Desktop itself whether this report is open and ready."""
    run = subprocess.run([*BRIDGE, "status"], cwd=ROOT, capture_output=True, text=True, timeout=120)
    text = run.stdout + run.stderr
    ready = run.returncode == 0 and path.stem.lower() in text.lower() and "not_connected" not in text \
        and "not ready" not in text.lower()
    return ready, text.strip()


def open_report(path, settle=20):
    subprocess.Popen([str(EXE), str(path)])
    begin, described, last = time.time(), 0, ""
    while time.time() < begin + 420:
        time.sleep(8)
        dismiss_popups()
        ready, text = report_ready(path)
        if text != last:
            log(f"bridge status: {text[:900]}")
            last = text
        if ready:
            break
        if time.time() - begin > 60 * (described + 1) and described < 1:
            described += 1
            describe_screen()
    else:
        raise RuntimeError(f"Power BI Desktop did not finish opening {path.name} within 7 minutes")
    window = main_window()
    if window:
        window.set_focus()
        window.maximize()
    time.sleep(settle)


def dismiss_popups():
    """Decline sign-in and welcome boxes. Only buttons inside a box are pressed, never the main window's own."""
    for _ in range(3):
        main = main_window()
        if not main:
            return
        boxes = [w for w in desktop_windows() if w.handle != main.handle]
        boxes += [i for i in main.descendants(control_type="Window")]
        pressed = False
        for box in boxes:
            try:
                buttons = {b.element_info.name: b for b in box.descendants(control_type="Button") if b.is_visible()}
            except Exception:
                continue
            title = (box.window_text() or "").lower()
            optional = any(word in title for word in ("email", "sign in", "welcome", "get started", "what's new"))
            # Cancel and Close are pressed only on sign-in and welcome boxes, never on progress or save boxes.
            name = next((n for n in NUISANCES if n in buttons and (optional or n not in ("Cancel", "Close"))), None)
            if name:
                log(f"closing pop-up {box.window_text()!r} with {name!r}")
                buttons[name].click_input()
                pressed = True
                time.sleep(4)
                break
        if not pressed:
            return


def close_desktop():
    subprocess.run(["taskkill", "/IM", "PBIDesktop.exe", "/T"], capture_output=True)
    time.sleep(8)
    subprocess.run(["taskkill", "/IM", "PBIDesktop.exe", "/T", "/F"], capture_output=True)
    time.sleep(4)


def step_open():
    open_report(PBIX)


def save_dialogs():
    owned = {w.element_info.process_id for w in desktop_windows()}
    return [d for d in Desktop(backend="win32").windows(class_name="#32770") if d.process_id() in owned]


def control_names():
    names = set()
    for window in desktop_windows():
        for item in window.descendants():
            info = item.element_info
            if info.name:
                names.add((info.control_type, info.name[:90], info.automation_id))
    return names


def log_new(before, what):
    for control in sorted(control_names() - before)[:70]:
        log(f"  after {what}: {control}")


def click_containing(words, timeout=12):
    """Click the first Power BI control whose name contains one of these phrases."""
    end = time.time() + timeout
    while time.time() < end:
        for window in desktop_windows():
            for item in window.descendants():
                try:
                    name = (item.element_info.name or "").lower()
                    if item.element_info.control_type in ("Button", "MenuItem", "ListItem", "Hyperlink", "TabItem") \
                            and any(w in name for w in words) and item.is_visible():
                        log(f"  clicking {item.element_info.name!r}")
                        item.click_input()
                        return
                except Exception:
                    continue
        time.sleep(1)
    raise RuntimeError(f"Could not find a control containing any of {words}")


def wait_for_dialog(seconds):
    end = time.time() + seconds
    while time.time() < end:
        if save_dialogs():
            return True
        time.sleep(1)
    every = [(d.window_text(), d.process_id()) for d in Desktop(backend="win32").windows(class_name="#32770")]
    if every:
        log(f"  other dialogs on screen: {every}")
    return False


def open_save_as():
    """F12 opens a short save box; its last button leads to the full Save as page, then the Windows dialog."""
    before = control_names()
    main_window().set_focus()
    send_keys("{F12}")
    time.sleep(5)
    snapshot("save-box")
    if not save_dialogs():
        click_containing(["find more locations"])
        time.sleep(6)
        log_new(before, "Find more locations")
        snapshot("save-as-page")
    for way in ("invoke", "click", "keyboard"):
        if wait_for_dialog(2):
            break
        button = find(["Browse this device"], types=("Button",), timeout=10)
        log(f"  Browse this device by {way}: {button.rectangle()}")
        try:
            if way == "click":
                button.click_input()
            elif way == "invoke":
                button.invoke()
            else:
                button.set_focus()
                send_keys("{ENTER}")
        except Exception as error:
            log(f"  {way} failed: {error}")
        if wait_for_dialog(20):
            break
        snapshot(f"browse-by-{way}")
    log_new(before, "Browse")
    dialogs = save_dialogs()
    if not dialogs:
        raise RuntimeError("The Windows save dialog did not appear")
    return dialogs


def step_save_project():
    PROJECT.mkdir(parents=True, exist_ok=True)
    dialogs = open_save_as()
    dialog = Desktop(backend="win32").window(handle=dialogs[0].handle)
    for box in dialog.descendants(class_name="ComboBox"):
        options = box.item_texts()
        log(f"  save dialog options: {options}")
        match = [i for i, text in enumerate(options) if ".pbip" in text.lower()]
        if match:
            box.select(match[0])
            break
    else:
        raise RuntimeError("The save dialog offers no PBIP option")
    time.sleep(1)
    dialog.descendants(class_name="Edit")[0].set_edit_text(str(PROJECT / "Store_Sales.pbip"))
    time.sleep(1)
    snapshot("save-dialog")
    dialog.set_focus()
    send_keys("{ENTER}")
    end = time.time() + 120
    while time.time() < end and not list(PROJECT.glob("*.SemanticModel/definition/tables/Sales.tmdl")):
        time.sleep(2)
    if not list(PROJECT.glob("*.Report/definition/pages/*/page.json")):
        raise RuntimeError("Power BI Desktop did not save a PBIP project with a PBIR report")
    time.sleep(5)


def capture_pages(folder):
    """Ask Power BI Desktop for a picture of the redesigned page, declining the sign-in box if it returns.

    The other two pages hold Azure Maps visuals and are not part of this demo, so they are left alone.
    """
    (OUT / folder).mkdir(parents=True, exist_ok=True)
    for _ in range(4):
        dismiss_popups()
        if bridge("screenshot", PAGE, "--output", str(OUT / folder / "district-monthly-sales.png"),
                  "--wait-seconds", "20").returncode == 0:
            return
        time.sleep(3)
    raise RuntimeError(f"Could not capture the page ({folder})")


def step_before_pages():
    capture_pages("before")


def step_edit():
    close_desktop()
    edit = ROOT / "scripts" / "edit_report.py"
    commands = [
        "@echo off", "title Editing the report as code", f'cd /d "{PROJECT}"',
        "git init -q . 2>nul", "git config user.name demo", "git config user.email demo@example.com",
        "git config core.safecrlf false", "git add -A 2>nul", "git commit -qm original", "cls",
        "echo Redesigning the report by editing its files...", "echo.",
        f'"{sys.executable}" "{edit}" "{PROJECT}"', "echo.", "echo What changed in the model:", "echo.",
        'git --no-pager diff --color -U0 -- "*.tmdl"', "timeout /t 40 /nobreak >nul"]
    script = PROJECT.parent / "edit.cmd"
    script.write_text("\r\n".join(commands), encoding="ascii", newline="")
    startup = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=3)
    window = subprocess.Popen(["cmd", "/c", str(script)], creationflags=subprocess.CREATE_NEW_CONSOLE,
                              startupinfo=startup)
    time.sleep(16)
    snapshot("edit")
    subprocess.run(["taskkill", "/PID", str(window.pid), "/T", "/F"], capture_output=True)
    if "Sales growth" not in next(PROJECT.glob("*.SemanticModel/definition/tables/Sales.tmdl")).read_text(encoding="utf-8-sig"):
        raise RuntimeError("The new measure was not written")


def step_reopen():
    open_report(PROJECT / "Store_Sales.pbip")


def step_after_pages():
    capture_pages("after")


def tip_button(title):
    """The Close button that belongs to one of Power BI's own tips, or None if the tip is gone."""
    heading = None
    for item in main_window().descendants():
        info = item.element_info
        if info.control_type == "Text" and info.name == title and item.is_visible():
            heading = item.rectangle()
        elif heading and info.control_type == "Button" and info.name == "Close":
            spot = item.rectangle()
            return item if abs(spot.left - heading.left) < 450 and abs(spot.top - heading.top) < 80 else None
    return None


def close_tips():
    for title in ("Optimize your report for mobile", "Collaborate and share"):
        for way in ("click", "invoke", "click"):
            button = tip_button(title)
            if not button:
                break
            log(f"  closing tip {title!r} by {way}")
            button.click_input() if way == "click" else button.invoke()
            time.sleep(3)


def step_show_page():
    main_window().set_focus()
    close_tips()
    for _ in range(4):
        dismiss_popups()
        click_containing(["district monthly sales"], timeout=20)
        time.sleep(5)
        if any(i.element_info.name == "FD - 01" for i in main_window().descendants()):
            break
    else:
        raise RuntimeError("The District Monthly Sales page did not open")
    ctypes.windll.user32.SetCursorPos(1500, 990)
    close_tips()
    ctypes.windll.user32.SetCursorPos(1500, 990)
    time.sleep(14)


def step_query():
    script = ROOT / "scripts" / "query.ps1"
    run = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script),
                          "-Query", QUERY], capture_output=True, text=True, timeout=120)
    results["measure_value"] = run.stdout.strip()
    log(f"measure returned {run.stdout.strip()!r} {run.stderr.strip()[:500]}")
    if run.returncode or "on last year" not in run.stdout:
        raise RuntimeError("The new measure did not return a value")


STEPS = [("open original", step_open), ("show original page", step_show_page), ("save as project", step_save_project), ("original page", step_before_pages),
         ("edit as code", step_edit), ("reopen project", step_reopen), ("redesigned page", step_after_pages),
         ("show redesigned page", step_show_page), ("query new measure", step_query)]
NEEDS_PROJECT = {"original page", "edit as code", "reopen project", "redesigned page", "show redesigned page", "query new measure"}


def main():
    OUT.mkdir(exist_ok=True)
    PBIX.parent.mkdir(exist_ok=True)
    shutil.copy(ROOT / "sample" / "Store_Sales.pbix", PBIX)
    set_resolution(1920, 1080)
    recorder = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "warning", "-f", "gdigrab", "-framerate", "20", "-i", "desktop",
         "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", "-pix_fmt", "yuv420p", str(OUT / "raw.mkv")],
        stdin=subprocess.PIPE)
    film_start = time.time()
    failed = set()
    try:
        for name, action in STEPS:
            if "open original" in failed:
                results["steps"].append({"step": name, "ok": False, "error": "skipped: report did not open"})
                failed.add(name)
                continue
            if name in NEEDS_PROJECT and "save as project" in failed:
                results["steps"].append({"step": name, "ok": False, "error": "skipped: no saved project"})
                failed.add(name)
                continue
            log(f"== {name}")
            results["marks"].append({"step": name, "at": round(time.time() - film_start, 2)})
            try:
                dismiss_popups()
                action()
                results["steps"].append({"step": name, "ok": True})
            except Exception as error:
                traceback.print_exc()
                failed.add(name)
                results["steps"].append({"step": name, "ok": False, "error": str(error)})
                describe_screen()
            snapshot(name.replace(" ", "-") + ("-FAILED" if name in failed else ""))
    finally:
        results["marks"].append({"step": "end", "at": round(time.time() - film_start, 2)})
        try:
            recorder.communicate(b"q", timeout=60)
        except subprocess.TimeoutExpired:
            recorder.kill()
        (OUT / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    for step in results["steps"]:
        log(("PASS " if step["ok"] else "FAIL ") + step["step"] + ("" if step["ok"] else f": {step['error']}"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
