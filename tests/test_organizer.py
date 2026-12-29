"""Runs every step against a simulated phone with made-up apps. No iPhone or extra packages needed."""
import asyncio, copy, json, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import delete_apps as D
import make_plan as K
import move_apps as M
import phone_organizer as P
from phone_organizer import ident, kind

MODEL = "Test Phone"
NAMES = {f"app.{n}": f"App {n}" for n in range(40)}
OFF = {f"app.{n}" for n in range(30, 40)}
APPS = {x: {"name": n, "type": "User", "hidden": False, "offloaded": x in OFF} for x, n in NAMES.items()}
APPS["library.only"] = {"name": "Library", "type": "User", "hidden": False, "offloaded": False}
icon = lambda x: {"displayIdentifier": x, "displayName": NAMES[x], **({} if x in OFF else {"bundleIdentifier": x})}
WIDGET = {"elementType": "widget", "iconType": "custom", "iconLists": [], "gridSize": "medium", "displayIdentifier": "W-1", "bundleIdentifier": "app.4.w", "containerBundleIdentifier": "app.4"}
COPY = {"displayIdentifier": "C-1", "iconType": "app", "iconLists": [], "bundleIdentifier": "app.31"}
IDS = list(NAMES)
START = [[icon(x) for x in IDS[:2]], [WIDGET, *map(icon, IDS[2:6]), {"listType": "folder", "displayName": "Old", "iconLists": [[icon(x) for x in IDS[6:10]], [COPY]]}], [icon(x) for x in IDS[10:34]], [icon(x) for x in IDS[34:]]]
PLAN = {"made_for": MODEL, "dock": IDS[:2], "page1": IDS[2:6] + ["library.only"], "folders": {"One": IDS[6:26], "Two": IDS[26:]}, "names": NAMES}
LIST = {"made_for": MODEL, "test_first": ["app.35"], "keep": {"app.30": "App 30"}, "delete": {x: NAMES[x] for x in OFF if x != "app.30"}}


class Link:
    display_name = MODEL
    async def close(self): pass


class Fake:
    """Copies what a real iPhone does: unlisted apps come back, and a copy of an ignored app is dropped."""
    def __init__(self, mode="good"):
        self.mode, self.state, self.a, self.sent, self.deleted = mode, copy.deepcopy(START), copy.deepcopy(APPS), 0, []
    async def apps(self): return copy.deepcopy(self.a)
    async def layout(self): return copy.deepcopy(self.state)
    async def send(self, data, binary=False):
        self.sent += 1
        if self.mode == "refuse":
            return
        off = set(data["ignored"])
        drop = lambda p: [({**i, "iconLists": [drop(q) for q in i["iconLists"]]} if kind(i) == "folder" else i) for i in p if not (M.is_copy(i) and i["bundleIdentifier"] in off)]
        s = copy.deepcopy([drop(data["buttonBar"]), *map(drop, data["iconLists"])])
        shown = {ident(i) for i in M.raw_items(s)}
        back = [{"displayIdentifier": x} for x in self.a if x not in shown and x not in off]
        if back:
            s.append(back)
        if self.mode == "mess" and self.sent == 1:
            s[1].pop()
        self.state = s
        if self.mode == "silent":
            raise TimeoutError
    async def delete(self, x):
        self.deleted.append(x)
        if self.mode == "stuck":
            raise RuntimeError("refused")
        self.a.pop(x)
        if self.mode == "extra":
            self.a.pop("app.1")


def play(phone, answers, what="move"):
    async def connect(): return Link()
    P.connect, M.Phone, D.Phone = connect, (lambda _: phone), (lambda _: phone)
    said, it = [], iter(answers)
    ask, say = (lambda q: next(it)), (lambda *a: said.append(" ".join(a)))
    try:
        r = asyncio.run(D.main(ask, say, 0) if what == "delete" else M.main(what == "undo", ask, say))
    except P.Stop as e:
        r = f"STOP {e}"
    return r, "\n".join(said)


def fresh():
    M.SAVED = Path(tempfile.mkdtemp()); D.PASSED = M.SAVED / "passed.txt"


def main():
    P.load = lambda name: copy.deepcopy(PLAN if name == "layout-plan.json" else LIST)
    M.write.__defaults__, M.prove.__defaults__ = (None, None, 2, 0), (2, 0)
    look = lambda s: M.shape(s[0], s[1:])
    everything = {ident(i) for i in M.raw_items(START)}

    for choice in "12":
        for mode, want in {"good": "exact", "silent": "exact", "refuse": "unchanged", "mess": "undone"}.items():
            fresh(); p = Fake(mode); r, said = play(p, [choice, "MOVE", ""])
            assert r == want, (mode, r, said)
            now = {ident(i) for i in M.raw_items(p.state)}
            if want == "exact":
                assert everything - now == {"C-1"} | (OFF if choice == "2" else set()) and "library.only" in now
                r, said = play(p, ["UNDO"], "undo")
                assert r == "exact" and look(p.state) == look(START), said
            else:
                assert look(p.state) == look(START)
    fresh(); p = Fake("mess"); r, said = play(p, ["2", "MOVE", "KEEP"]); assert r == "kept" and "not on the Home Screen" in said
    for answers in (["3"], ["1", ""], ["1", "yes"]):
        fresh(); p = Fake(); assert play(p, answers)[0].startswith("STOP") and not p.sent

    for no in ("", "delete", "yes"):
        fresh(); p = Fake(); assert play(p, [no], "delete")[0].startswith("STOP") and not p.deleted
    fresh(); p = Fake(); play(p, ["DELETE"], "delete"); assert p.deleted == ["app.35"]
    p.a["app.36"]["offloaded"] = False                            # downloaded again since the list was made
    r, _ = play(p, ["DELETE"], "delete"); assert len(r[0]) == 7 and not {"app.30", "app.36"} & set(p.deleted) and set(p.deleted) <= OFF
    fresh(); D.PASSED.write_text("x"); p = Fake("stuck"); play(p, ["DELETE"], "delete"); assert len(p.deleted) == 3
    p = Fake("extra"); assert "Another app" in play(p, ["DELETE"], "delete")[0] and len(p.deleted) == 1

    m = P.build(START, APPS)
    plan, delete = K.starter({"phone": {"model": MODEL}, "installed": APPS, **m})
    assert set(plan["folders"]) == {"Old", "Sort me"} and set(delete["keep"]) == OFF and not delete["delete"]
    M.plan_layout(START, APPS, plan)
    print("All tests passed.")


if __name__ == "__main__":
    main()
