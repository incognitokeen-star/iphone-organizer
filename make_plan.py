"""Writes a starter layout-plan.json and delete-list.json from your newest saved check, for you to edit.

Works on saved files only. It never talks to the phone and never overwrites a plan you already have.
"""
import json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def starter(data):
    """The layout as it is now: your folders stay, and everything loose goes in 'Sort me'."""
    names, folders, loose = {}, {}, []
    def keep(i):
        names[i["id"]] = i["name"]; return i["id"]
    dock = [keep(i) for i in data["dock"] if i["kind"] not in ("folder", "widget")]
    for n, page in enumerate(data["pages"]):
        for i in page:
            if i["kind"] == "folder":
                folders.setdefault(i["name"], []).extend(keep(x) for p in i["pages"] for x in p)
            elif i["kind"] != "widget":
                loose.append(keep(i))
    if loose:
        folders["Sort me"] = folders.get("Sort me", []) + loose
    plan = {"made_for": data["phone"]["model"], "dock": dock, "page1": [], "folders": folders, "names": names}
    off = {x: names[x] for x in names if (data["installed"].get(x) or {}).get("offloaded")}
    return plan, {"made_for": plan["made_for"], "test_first": [], "keep": off, "delete": {}}


def main():
    saved = sorted((HERE / "saved").glob("*/layout.json"))
    if not saved:
        print("\n  Run CHECK MY PHONE first.\n"); return 1
    plan, delete = starter(json.loads(saved[-1].read_text(encoding="utf-8")))
    for name, data in (("layout-plan.json", plan), ("delete-list.json", delete)):
        f = HERE / name
        if f.exists():
            print(f"  Left {name} alone, because you already have one.")
        else:
            f.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"  Wrote {name}. Open it in a text editor and change it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
