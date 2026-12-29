"""iPhone Organizer 0.2: puts the apps in the order of layout-plan.json, or undoes that.

It never deletes an app. Before writing it saves the layout, shows what will happen and waits for the word MOVE.
After writing it reads the phone again. If the phone doesn't match, it puts the old layout back by itself.
"""
import asyncio, json, plistlib, sys
from datetime import datetime
from pathlib import Path

import phone_organizer as P
from phone_organizer import Stop, ident, kind

VERSION = "0.3"
HERE = P.HERE
SAVED = HERE / "saved"
PAGE, DOCK, PER_FOLDER_PAGE, MAX_PAGES = 24, 4, 9, 15
TRIES, WAIT = 7, 3.0


# ---------------------------------------------------------------- layout maths (no phone needed)
def cells(i):
    return P.CELLS.get(str(i.get("gridSize") or "small"), 99) if kind(i) == "widget" else 1


def is_copy(i):
    """A second icon for an app that has its own normal icon. Removing it never touches the app."""
    b, d = P.text(i.get("bundleIdentifier")) if isinstance(i, dict) else None, ident(i)
    return bool(b) and b != d and i.get("iconType") == "app" and "webClipURL" not in i


def raw_items(state):
    """Every icon and widget on the Home Screen as the phone sent it, folders opened up."""
    for part in state:
        for i in part:
            if kind(i) == "folder":
                for p in i.get("iconLists") or []:
                    yield from p
            else:
                yield i


def shape(dock, pages):
    """What sits where, without dates and other details that change by themselves."""
    def one(i):
        return ("folder", str(i.get("displayName") or ""), tuple(tuple(ident(x) for x in p) for p in i.get("iconLists") or [])) if kind(i) == "folder" else (kind(i), ident(i))
    return tuple(map(one, dock)), tuple(tuple(map(one, p)) for p in pages)


def loose(s):
    """The same, ignoring the order inside each page and folder."""
    def one(x):
        return ("folder", x[1], tuple(sorted(i for p in x[2] for i in p))) if x[0] == "folder" else x
    dock, pages = s
    return tuple(sorted(map(one, dock), key=repr)), tuple(tuple(sorted(map(one, p), key=repr)) for p in pages)


def plan_layout(state, apps, plan, hide_offloaded=False):
    """The new dock and pages, made from the phone's own items, plus notes for the owner."""
    have = {}
    for i in raw_items(state):
        if ident(i) in have:
            raise Stop("The phone lists one icon twice, so I can't be sure where it goes.")
        have[ident(i)] = i
    off = lambda x: kind(have.get(x, x)) == "app" and bool((apps.get(x) or {}).get("offloaded"))
    copies = {x for x, i in have.items() if is_copy(i) and i["bundleIdentifier"] in apps}
    used, gone, hidden = set(copies), [], []

    def pick(x):
        if x in copies:
            return None
        if x in used:
            raise Stop(f"The plan has {plan['names'].get(x, x)} twice.")
        if x in have:
            if hide_offloaded and off(x):
                used.add(x); hidden.append(x); return None
            used.add(x); return have[x]
        if x in apps and not apps[x].get("hidden"):
            used.add(x)                                           # comes out of the App Library
            return {"displayIdentifier": x} if apps[x].get("offloaded") else {"bundleIdentifier": x, "displayIdentifier": x}
        gone.append(x); return None
    many = lambda xs: [i for i in map(pick, xs) if i is not None]
    dock = many(plan["dock"])
    widgets = [i for i in raw_items(state) if kind(i) == "widget"]
    used |= {ident(i) for i in widgets}
    first = widgets + many(plan["page1"])
    folders = []
    for name, ids in plan["folders"].items():
        inside = many(ids)
        if inside:
            folders.append({"listType": "folder", "displayName": name, "iconLists": [inside[k:k + PER_FOLDER_PAGE] for k in range(0, len(inside), PER_FOLDER_PAGE)]})
    extra = []
    for x, i in have.items():                                     # anything installed after the plan was made
        if x not in used:
            if hide_offloaded and off(x):
                hidden.append(x)
            else:
                extra.append(i)
            used.add(x)
    flow, pages = [first, folders, extra], []
    for group in flow:
        page, room = [], PAGE
        for i in group:
            if cells(i) > room:
                pages.append(page); page, room = [], PAGE
            page.append(i); room -= cells(i)
        if page:
            pages.append(page)
    check(state, dock, pages, hidden, apps, copies)
    return dock, pages, {"gone": gone, "hidden": hidden, "extra": [ident(i) for i in extra], "copies": sorted(copies)}


def check(state, dock, pages, hidden, apps, copies=()):
    """Refuses any layout that would lose something or not fit."""
    new = [ident(i) for i in raw_items([dock, *pages])]
    old = {ident(i) for i in raw_items(state)}
    lost = old - set(new) - set(hidden) - set(copies)
    if lost or len(new) != len(set(new)):
        raise Stop("The new layout would lose or repeat an icon, so nothing was sent.")
    if any(not (apps.get(x) or {}).get("offloaded") for x in hidden):
        raise Stop("The plan would hide an app that is really on the phone, so nothing was sent.")
    if len(dock) > DOCK or not pages or len(pages) > MAX_PAGES or any(not p or sum(map(cells, p)) > PAGE for p in pages):
        raise Stop("The new layout doesn't fit on the Home Screen, so nothing was sent.")
    if any(kind(i) in ("folder", "widget") for p in pages for f in p if kind(f) == "folder" for q in f["iconLists"] for i in q):
        raise Stop("The plan puts a widget or folder inside a folder, which iPhones don't allow.")


def payload(dock, pages, apps):
    """'ignored' names every installed app that is NOT on the Home Screen. Without it the iPhone puts them all back."""
    fix = lambda i: {**{k: v for k, v in i.items() if k != "iconType"}, "listType": "folder"} if kind(i) == "folder" else i
    dock, pages = [fix(i) for i in dock], [[fix(i) for i in p] for p in pages]
    shown = {ident(i) for i in raw_items([dock, *pages]) if kind(i) == "app"}
    return {"buttonBar": dock, "iconLists": pages, "ignored": sorted(set(apps) - shown)}


def matches(now, want, before):
    """'exact', 'close' (iOS shuffled the order a little) or None."""
    known = {ident(i) for s in (want, before) for i in raw_items(s)}
    keep = lambda p: [i for i in p if not (kind(i) == "web link" and ident(i) not in known)]     # links iOS never told us about
    a, b = shape(keep(now[0]), [q for q in map(keep, now[1:]) if q]), shape(want[0], want[1:])
    return "exact" if a == b else "close" if loose(a) == loose(b) else None


def places(state):
    """Where every icon sits: {id: 'dock', 'page 1' or 'folder Travel'}."""
    out = {}
    for n, part in enumerate(state):
        for i in part:
            if kind(i) == "folder":
                for p in i.get("iconLists") or []:
                    for x in p:
                        out[ident(x)] = f"folder {i.get('displayName') or ''}"
            else:
                out[ident(i)] = f"page {n}" if n else "dock"
    return out


def differences(now, want, apps):
    """Plain sentences saying how the phone differs from the plan, and the same as data."""
    a, b = places(now), places(want)
    titles = {ident(i): i.get("displayName") for s in (want, now) for i in raw_items(s) if isinstance(i, dict) and i.get("displayName")}
    name = lambda x: str(titles.get(x) or (apps.get(x) or {}).get("name") or x).replace("\u200e", "")
    missing, extra, moved = [x for x in b if x not in a], [x for x in a if x not in b], [x for x in b if x in a and a[x] != b[x]]
    few = lambda xs: ", ".join(xs[:8]) + (f" and {len(xs) - 8} more" if len(xs) > 8 else "")
    lines = [f"The phone shows {len(now) - 1} pages. The plan has {len(want) - 1}."] if len(now) != len(want) else []
    if missing:
        lines.append(f"{len(missing)} not on the Home Screen (still in the App Library): {few([name(x) for x in missing])}")
    if extra:
        lines.append(f"{len(extra)} extra on the Home Screen: {few([name(x) + ' on ' + a[x] for x in extra])}")
    if moved:
        lines.append(f"{len(moved)} in a different place: {few([name(x) + ' on ' + a[x] + ' instead of ' + b[x] for x in moved])}")
    return lines or ["Only small details differ. Every icon is in the right place."], {"missing": missing, "extra": extra, "moved": {x: [b[x], a[x]] for x in moved}, "names": {x: name(x) for x in missing + extra + moved}}


# ---------------------------------------------------------------- the phone
class Phone:
    def __init__(self, link):
        self.link = link

    def _board(self):
        from pymobiledevice3.services.springboard import SpringBoardServicesService
        return SpringBoardServicesService(lockdown=self.link)

    async def apps(self):
        apps = (await P.read(self.link, say=lambda *_: None, pictures=False))[1]
        if not apps:
            raise Stop("The iPhone didn't send its app list. Unlock it and try again.")
        return apps

    async def layout(self):
        b = self._board()

        async def go():
            await b.connect()
            try:
                return await b.get_icon_state(format_version="2")
            finally:
                await b.close()
        s = await P.limited(go(), 30, "Reading the Home Screen")
        if not isinstance(s, list) or len(s) < 2 or not all(isinstance(p, list) for p in s):
            raise Stop("The iPhone answered in a format I don't know, so I stopped.")
        return s

    async def send(self, data, binary=False):
        """Sends the layout. iPhones often don't answer, so only reading the phone again proves anything."""
        if set(data) != {"buttonBar", "iconLists", "ignored"} or not data["ignored"] or not data["iconLists"]:
            raise Stop("Refused to send an unsafe layout.")
        b = self._board()
        try:
            await asyncio.wait_for(b.connect(), 15)
            message = {"command": "setIconState", "iconState": data}
            if binary:
                await asyncio.wait_for(b.service.send_plist(message, fmt=plistlib.FMT_BINARY), 20)
            else:
                await asyncio.wait_for(b.service.send_plist(message), 20)
            try:
                await asyncio.wait_for(b.service.recv_plist(), 4)
            except Exception:
                pass
        finally:
            try:
                await asyncio.wait_for(b.close(), 5)
            except Exception:
                pass


async def prove(phone, want, before, tries=TRIES, wait=WAIT):
    """Reads until the phone shows 'want'. Returns (result, last read)."""
    now = None
    for n in range(tries):
        if n:
            await asyncio.sleep(wait)
        try:
            now = await phone.layout()
        except Exception:
            continue
        r = matches(now, want, before)
        if r:
            return r, now
    return None, now


async def write(phone, dock, pages, apps, before, say, ask=None, folder=None, tries=TRIES, wait=WAIT):
    """Writes, checks, and puts the old layout back if the check fails."""
    data, want = payload(dock, pages, apps), [dock, *pages]
    for binary in (False, True):
        try:
            await phone.send(data, binary)
        except Stop:
            raise
        except Exception:
            pass                                                  # the read below decides
        say("  Checking the phone...")
        r, now = await prove(phone, want, before, tries, wait)
        unchanged = now is not None and matches(now, before, before) == "exact"
        if r:
            return r
        if not unchanged:
            break
        if not binary:
            say("  The phone kept the old layout. Trying the other way of sending...")
    if unchanged:
        return "unchanged"
    if now is not None and folder:
        lines, data = differences(now, want, apps)
        try:
            (folder / "what-the-phone-showed.plist").write_bytes(plistlib.dumps(now, fmt=plistlib.FMT_BINARY, sort_keys=False))
            (folder / "differences.json").write_text(json.dumps({"lines": lines, **data}, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass
        say("\n  The phone took the new layout, but it's not exactly the plan:")
        for l in lines:
            say(f"    - {l}")
        say("\n  Look at your phone now. No app was deleted.")
        if ask and ask("  Type KEEP to keep it, or press Enter to put the old layout back: ").strip().upper() == "KEEP":
            return "kept"
    say("  Putting your old layout back...")
    try:
        await phone.send(payload(before[0], before[1:], apps))
    except Exception:
        pass
    r, _ = await prove(phone, before, before, tries, wait)
    return "undone" if r else "failed"


def backup(state, apps, label):
    d = SAVED / f"{datetime.now():%Y-%m-%d %H-%M-%S-%f} {label}"; d.mkdir(parents=True)
    f = d / "layout-backup.plist"; f.write_bytes(plistlib.dumps(state, fmt=plistlib.FMT_BINARY, sort_keys=False))
    if plistlib.loads(f.read_bytes()) != state:
        raise Stop("The backup didn't save correctly, so nothing was sent.")
    (d / "my-apps.txt").write_text(P.listing(P.build(state, apps), {"model": "iPhone", "ios": "", "when": f"{datetime.now():%b %d, %Y %I:%M %p}"}), encoding="utf-8")
    return d


RESULT = {
    "exact": "DONE. Your phone matches the plan exactly.",
    "close": "DONE. Everything is in the right folder. The iPhone changed the order a little by itself.",
    "kept": "DONE. You kept the new layout. Run UNDO any time to go back.",
    "unchanged": "The iPhone kept your old layout, so nothing changed.",
    "undone": "The new layout didn't come out right, so your old layout was put back.",
    "failed": "IMPORTANT: the phone doesn't match the plan and the old layout couldn't be confirmed.\n  Your apps are safe. Keep the phone plugged in, run UNDO.",
}


async def main(undo, ask=input, say=print):
    say(f"\n  IPHONE ORGANIZER {VERSION}   {'UNDO' if undo else 'move my apps'}\n")
    if undo:
        old = sorted(SAVED.glob("* before-move/layout-backup.plist"))
        if not old:
            raise Stop("There is no saved layout from before a move.")
    else:
        plan = P.load("layout-plan.json")
    say("  Connecting. Keep the phone unlocked until this finishes.")
    link = await P.connect()
    try:
        phone, model = Phone(link), str(getattr(link, "display_name", None) or "")
        if not undo and model != plan["made_for"]:
            raise Stop(f"This plan was made for an {plan['made_for']}, but this phone is '{model}'. Nothing was sent.")
        apps = await phone.apps()
        state = await phone.layout()
        if undo:
            before = plistlib.loads(old[-1].read_bytes())
            here = {ident(i) for i in raw_items(state)} | set(apps)
            ok = lambda i: ident(i) in here or (kind(i) != "app" and ("webClipURL" in i or i.get("containerBundleIdentifier") in apps or i.get("bundleIdentifier") in apps))
            keep = lambda p: [({**i, "iconLists": [q for q in ([x for x in l if ok(x)] for l in i.get("iconLists") or []) if q]} if kind(i) == "folder" else i) for i in p if (any(ok(x) for l in i.get("iconLists") or [] for x in l) if kind(i) == "folder" else ok(i))]
            dock, pages = keep(before[0]), [q for q in map(keep, before[1:]) if q]
            say(f"  This puts back your layout from {old[-1].parent.name[:16]}: {len(pages)} pages.\n  Apps you added to the Home Screen since then go to the App Library.\n")
        else:
            total = sum(1 for i in raw_items(state) if kind(i) == "app" and (apps.get(ident(i)) or {}).get("offloaded"))
            say(f"\n  {total} of your apps are offloaded (only the icon is on the phone).\n    1 = keep them in their folders\n    2 = take them off the Home Screen. They stay in your App Library\n")
            hide = ask("  Type 1 or 2, then Enter: ").strip()
            if hide not in ("1", "2"):
                raise Stop("You didn't pick 1 or 2.")
            dock, pages, note = plan_layout(state, apps, plan, hide == "2")
            n = P.counts(P.build([dock, *pages], apps))
            say(f"\n  WHAT WILL HAPPEN\n    {len(state) - 1} pages become {len(pages)}\n    {n['folders']} folders, sorted by type\n    {len(note['hidden'])} apps move to the App Library\n    0 apps deleted")
            if note["copies"]:
                say(f"    {len(note['copies'])} duplicate icons go away (second icons for apps you still have)")
            if note["extra"]:
                say(f"    {len(note['extra'])} new icons weren't in the plan, so they go on the last page")
            if note["gone"]:
                say(f"    {len(note['gone'])} apps in the plan are no longer on the phone and are skipped")
            say("    A widget may go back to its normal settings\n")
        word = "UNDO" if undo else "MOVE"
        if ask(f"  Type {word} to go ahead, or just press Enter to stop: ").strip().upper() != word:
            raise Stop("You stopped it.")
        again = await phone.layout()
        if shape(again[0], again[1:]) != shape(state[0], state[1:]):
            raise Stop("The Home Screen changed while you were reading. Run this again.")
        apps = await phone.apps()                                 # installed right now, for the 'ignored' list
        d = backup(again, apps, "before-undo" if undo else "before-move")
        say(f"\n  Backup saved: {d.name}\n  Sending the new layout. Don't unplug or touch the phone...")
        r = await write(phone, dock, pages, apps, again, say, ask, d)
        (d / "result.txt").write_text(r, encoding="utf-8")
        say(f"\n  {RESULT[r]}")
        return r
    finally:
        try:
            await asyncio.wait_for(link.close(), 5)
        except Exception:
            pass


if __name__ == "__main__":
    try:
        sys.exit(0 if asyncio.run(main("undo" in sys.argv[1:])) in ("exact", "close", "kept") else 1)
    except Stop as e:
        print(f"\n  STOPPED: {e}\n  Nothing was changed."); sys.exit(1)
    except KeyboardInterrupt:
        print("\n  Stopped."); sys.exit(1)
    except Exception as e:
        print(f"\n  STOPPED by an unexpected problem: {type(e).__name__}: {e}\n  Look at your Home Screen. If it looks wrong, run UNDO. Please open an issue with this message."); sys.exit(1)
