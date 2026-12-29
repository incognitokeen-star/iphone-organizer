"""iPhone Organizer, the read-only part. Reads the iPhone's Home Screen over USB, saves a copy on this PC and draws a map of it.

It cannot change the phone: the only requests it knows are the three in READS. Nothing is sent to the internet.
Not saved: the phone's name, serial number, phone number, photos, messages or contacts.
"""
import asyncio, base64, html, json, os, plistlib, sys, webbrowser
from datetime import datetime
from pathlib import Path

VERSION = "0.3"
HERE = Path(__file__).resolve().parent
READS = ("getIconState", "getIconPNGData", "Lookup")          # Home Screen layout, app icons, list of apps
CELLS = {"small": 4, "medium": 8, "large": 16, "extraLarge": 16}


class Stop(Exception):
    """A problem the owner can fix. The text is shown as it is."""


class ReadOnly:
    """Wraps a phone service so that only reading is possible."""
    ALLOWED = {"connect", "close", "get_icon_state", "get_icon_pngdata", "lookup"}

    def __init__(self, service):
        object.__setattr__(self, "_s", service)

    def __getattr__(self, name):
        if name not in ReadOnly.ALLOWED:
            raise PermissionError(f"iPhone Organizer {VERSION} is read only and refused '{name}'.")
        return getattr(object.__getattribute__(self, "_s"), name)

    def __setattr__(self, name, value):
        raise PermissionError("Read only.")


# ---------------------------------------------------------------- understanding the layout
def load(name):
    """Reads one of the owner's plan files."""
    try:
        return json.loads((HERE / name).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Stop(f"There is no {name} yet. Run CHECK MY PHONE, then MAKE A PLAN.") from None
    except ValueError as e:
        raise Stop(f"{name} has a typing mistake ({e}). Fix it and try again.") from None


def text(v):
    return v if isinstance(v, str) and v.strip() else None


def kind(i):
    if not isinstance(i, dict):
        return "app"
    if i.get("listType") == "folder" or i.get("iconType") == "folder":
        return "folder"
    if i.get("elementType") == "widget" or i.get("iconType") == "custom":
        return "widget"
    if "webClipURL" in i:
        return "web link"
    b, d = text(i.get("bundleIdentifier")), text(i.get("displayIdentifier"))
    return "web link" if b and d and b != d else "app"


def ident(i):
    if isinstance(i, str):
        return i
    return text(i.get("displayIdentifier")) or text(i.get("bundleIdentifier")) or ""


def tidy(item, apps):
    k = kind(item)
    if k == "folder":
        return {"kind": k, "name": text(item.get("displayName")) or "Folder", "pages": [[tidy(x, apps) for x in p] for p in item.get("iconLists") or []]}
    i = ident(item)
    name = (text(item.get("displayName")) if isinstance(item, dict) else None) or (apps.get(i) or {}).get("name") or i or "Unknown"
    out = {"kind": k, "name": name.replace("\u200e", ""), "id": i}
    if k == "widget":
        out["size"] = str(item.get("gridSize") or "small")
    return out


def walk(items):
    for i in items:
        if i["kind"] == "folder":
            for p in i["pages"]:
                yield from walk(p)
        else:
            yield i


def build(state, apps):
    if not isinstance(state, list) or not state or not all(isinstance(p, list) for p in state):
        raise Stop("The iPhone answered, but in a format this tool doesn't know. Please open an issue with this message and your iOS version.")
    dock, *pages = [[tidy(i, apps) for i in p] for p in state]
    placed = {i["id"] for i in walk(dock)} | {i["id"] for p in pages for i in walk(p)}
    hidden = {k for k, v in apps.items() if v.get("hidden")}
    library = sorted(({"kind": "app", "name": v["name"], "id": k} for k, v in apps.items() if k not in placed and k not in hidden), key=lambda x: x["name"].lower())
    return {"dock": dock, "pages": pages, "library_only": library}


def counts(m):
    every = list(walk(m["dock"])) + [i for p in m["pages"] for i in walk(p)]
    return {"pages": len(m["pages"]), "apps": sum(i["kind"] == "app" for i in every), "folders": sum(i["kind"] == "folder" for p in [m["dock"], *m["pages"]] for i in p),
            "widgets": sum(i["kind"] == "widget" for i in every), "library": len(m["library_only"])}


# ---------------------------------------------------------------- talking to the phone
async def limited(job, seconds, what):
    try:
        return await asyncio.wait_for(job, seconds)
    except (TimeoutError, asyncio.TimeoutError):
        raise Stop(f"{what} took too long. Unlock the iPhone, keep the screen on, and try again.") from None


async def connect():
    try:
        from pymobiledevice3 import exceptions as X
        from pymobiledevice3.lockdown import create_using_usbmux
    except ImportError as e:
        raise Stop(f"The USB helper is not installed properly ({e}). Close this and run the check again.") from None
    try:
        return await limited(create_using_usbmux(connection_type="USB", pair_timeout=60), 75, "Connecting")
    except Stop:
        raise
    except (X.ConnectionFailedToUsbmuxdError, ConnectionRefusedError, FileNotFoundError):
        raise Stop("Windows can't talk to iPhones yet. Install 'Apple Devices' (free, by Apple) from the Microsoft Store, open it once, then try again.") from None
    except (X.NoDeviceConnectedError, X.DeviceNotFoundError):
        raise Stop("No iPhone found. Plug it in with a cable that carries data, unlock it, and try again.") from None
    except X.UserDeniedPairingError:
        raise Stop("The iPhone said 'Don't Trust'. Unplug it, plug it back in, and tap Trust.") from None
    except (X.PairingDialogResponsePendingError, X.PasswordRequiredError):
        raise Stop("Unlock the iPhone, tap Trust, enter your passcode on the phone, then try again.") from None


def services(phone):
    from pymobiledevice3.services.installation_proxy import InstallationProxyService
    from pymobiledevice3.services.springboard import SpringBoardServicesService
    return (lambda: ReadOnly(SpringBoardServicesService(lockdown=phone))), (lambda: ReadOnly(InstallationProxyService(lockdown=phone)))


async def read(phone, make=services, say=print, pictures=True):
    board, installer = make(phone)
    say("  Reading your list of apps...")
    s = installer()

    async def get_apps():
        await s.connect()
        try:
            return await s.lookup({"ApplicationType": "Any", "ShowPlaceholders": True, "ReturnAttributes": ["CFBundleIdentifier", "CFBundleDisplayName", "CFBundleName", "ApplicationType", "SBAppTags", "IsDemotedApp"]})
        finally:
            await s.close()
    found = await limited(get_apps(), 45, "Reading the app list")
    apps = {}
    for k, v in (found or {}).items():
        if v.get("ApplicationType") in ("User", "System"):
            apps[k] = {"name": str(v.get("CFBundleDisplayName") or v.get("CFBundleName") or k), "type": v["ApplicationType"], "hidden": "hidden" in (v.get("SBAppTags") or []), "offloaded": bool(v.get("IsDemotedApp"))}
    say("  Reading your Home Screen...")
    b = board()

    async def get_state():
        await b.connect()
        try:
            return await b.get_icon_state(format_version="2")
        finally:
            await b.close()
    state = await limited(get_state(), 45, "Reading the Home Screen")
    m = build(state, apps)
    want = list(dict.fromkeys(i["id"] for p in [m["dock"], *m["pages"], m["library_only"]] for i in walk(p) if i["kind"] == "app" and i["id"])) if pictures else []
    if want:
        say(f"  Reading {len(want)} app icons...")
    icons, c = {}, board()
    try:
        await limited(c.connect(), 20, "Opening the icon list")
        for w in want:
            try:
                d = await asyncio.wait_for(c.get_icon_pngdata(w), 8)
                if isinstance(d, bytes) and d:
                    icons[w] = d
            except (TimeoutError, asyncio.TimeoutError):
                break                                          # icons are only decoration
            except Exception:
                continue
    except Stop:
        pass
    finally:
        try:
            await asyncio.wait_for(c.close(), 5)
        except Exception:
            pass
    return state, apps, m, icons


# ---------------------------------------------------------------- saving
CSS = """body{margin:0;background:#16181d;color:#f3efe4;font:15px/1.45 system-ui,Segoe UI,sans-serif;padding:28px}h1{margin:0 0 4px;font-size:26px}h2{font-size:17px;margin:34px 0 10px}p{margin:0 0 6px;color:#b9b6ab}
.row{display:flex;flex-wrap:wrap;gap:20px}.page{background:#23262e;border-radius:26px;padding:16px;width:300px}.page h3{margin:0 0 12px;font-size:14px;color:#ffd63d}.g{display:grid;grid-template-columns:repeat(4,1fr);gap:12px 8px}
.a{text-align:center;font-size:11px;overflow-wrap:anywhere}.a img,.a b{display:block;width:52px;height:52px;border-radius:12px;margin:0 auto 4px}.a b{background:#3c4150;line-height:52px;font-size:20px}
.f>div{background:#3a3f4c;border-radius:13px;width:52px;height:52px;margin:0 auto 4px;display:grid;grid-template-columns:repeat(3,1fr);gap:2px;padding:5px;box-sizing:border-box;overflow:hidden}.f img,.f b{width:12px;height:12px;border-radius:3px;margin:0;font-size:0}.f small{color:#ffd63d}
.w{background:#2f5a63;border-radius:14px;display:flex;align-items:center;justify-content:center;text-align:center;font-size:12px;padding:6px;min-height:110px}.small{grid-column:span 2}.medium,.large,.extraLarge{grid-column:span 4}.large,.extraLarge{min-height:240px}details{margin-top:4px}ul{columns:3;padding-left:18px}"""


def picture(m, icons, info):
    e = html.escape
    pic = lambda i: f'<img alt="" src="data:image/png;base64,{base64.b64encode(icons[i["id"]]).decode()}">' if i.get("id") in icons else f'<b>{e(i["name"][:1].upper())}</b>'

    def cell(i):
        if i["kind"] == "folder":
            inside = list(walk([i]))
            return f'<div class="a f" title="{e(", ".join(x["name"] for x in inside))}"><div>{"".join(pic(x) for x in inside[:9])}</div>{e(i["name"])}<br><small>{len(inside)} apps</small></div>'
        if i["kind"] == "widget":
            size = i["size"] if i["size"] in CELLS else "small"
            return f'<div class="w {size}">Widget<br>{e(i["name"])}</div>'
        return f'<div class="a">{pic(i)}{e(i["name"])}</div>'
    grid = lambda items: f'<div class="g">{"".join(map(cell, items))}</div>'
    n = counts(m)
    folders = [(k, i) for k, p in enumerate(m["pages"], 1) for i in p if i["kind"] == "folder"]
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>My iPhone Home Screen</title><style>{CSS}</style><h1>My iPhone Home Screen</h1>
<p>{e(info["model"])}, iOS {e(info["ios"])}. Read {e(info["when"])}. Nothing on the phone was changed.</p><p>{n["pages"]} pages, {n["apps"]} apps, {n["folders"]} folders, {n["widgets"]} widgets. {n["library"]} more only in the App Library.</p>
<h2>Dock</h2><div class="row"><div class="page">{grid(m["dock"])}</div></div><h2>Pages</h2><div class="row">{"".join(f'<div class="page"><h3>Page {k}</h3>{grid(p)}</div>' for k, p in enumerate(m["pages"], 1))}</div>
<h2>What is in each folder</h2>{"".join(f'<details open><summary>{e(i["name"])} (page {k})</summary><ul>{"".join(f"<li>{e(x["name"])}</li>" for x in walk([i]))}</ul></details>' for k, i in folders) or "<p>No folders.</p>"}
<h2>Only in the App Library</h2><ul>{"".join(f'<li>{e(i["name"])}</li>' for i in m["library_only"])}</ul></html>"""


def listing(m, info):
    o = [f"MY IPHONE HOME SCREEN  ({info['model']}, iOS {info['ios']}, {info['when']})", ""]

    def add(items, pad):
        for i in items:
            if i["kind"] == "folder":
                o.append(f"{pad}[Folder] {i['name']}")
                add(list(walk([i])), pad + "    ")
            else:
                o.append(pad + i["name"] + ("" if i["kind"] == "app" else f"  ({i['kind']}{', ' + i['size'] if 'size' in i else ''})"))
    o.append("DOCK"); add(m["dock"], "  ")
    for k, p in enumerate(m["pages"], 1):
        o += ["", f"PAGE {k}"]; add(p, "  ")
    o += ["", "ONLY IN THE APP LIBRARY"]; add(m["library_only"], "  ")
    return "\n".join(o) + "\n"


def save(root, state, apps, m, icons, info):
    d = Path(root) / datetime.now().strftime("%Y-%m-%d %H-%M-%S"); d.mkdir(parents=True, exist_ok=False)
    (d / "layout-backup.plist").write_bytes(plistlib.dumps(state, fmt=plistlib.FMT_BINARY, sort_keys=False))   # exact copy, for a later version to restore
    if plistlib.loads((d / "layout-backup.plist").read_bytes()) != state:
        raise Stop("The saved copy did not match the phone. Try again.")
    (d / "layout.json").write_text(json.dumps({"tool": f"iPhone Organizer {VERSION}", "phone": info, "counts": counts(m), **m, "installed": apps}, indent=1, ensure_ascii=False), encoding="utf-8")
    (d / "my-apps.txt").write_text(listing(m, info), encoding="utf-8")
    (d / "my-home-screen.html").write_text(picture(m, icons, info), encoding="utf-8")
    return d


async def run(root=HERE / "saved", say=print):
    say(f"\n  IPHONE ORGANIZER {VERSION}   (read only: it cannot change your phone)\n\n  Looking for your iPhone. If it asks, tap Trust and enter your passcode on the phone.")
    phone = await connect()
    try:
        v = getattr(phone, "all_values", None) or {}
        info = {"model": str(getattr(phone, "display_name", None) or v.get("ProductType") or "iPhone"), "ios": str(v.get("ProductVersion") or "?"), "when": datetime.now().strftime("%b %d, %Y %I:%M %p")}
        say(f"  Found: {info['model']}, iOS {info['ios']}")
        state, apps, m, icons = await read(phone, say=say)
    finally:
        try:
            await asyncio.wait_for(phone.close(), 5)
        except Exception:
            pass
    d = save(root, state, apps, m, icons, info); n = counts(m)
    say(f"\n  DONE. {n['pages']} pages, {n['apps']} apps, {n['folders']} folders, {n['widgets']} widgets.\n  Saved in: {d}\n  You can unplug the phone.")
    return d


if __name__ == "__main__":
    try:
        out = asyncio.run(run())
        webbrowser.open((out / "my-home-screen.html").as_uri())
    except Stop as e:
        print(f"\n  STOPPED: {e}\n  Nothing on your phone was changed."); sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(1)
    except Exception as e:
        print(f"\n  STOPPED by an unexpected problem: {type(e).__name__}: {e}\n  Nothing on your phone was changed. Please open an issue with this message."); sys.exit(1)
