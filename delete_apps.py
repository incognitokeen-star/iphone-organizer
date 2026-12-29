"""iPhone Organizer 0.3: deletes offloaded apps the owner approved in delete-list.json.

An app is deleted only if it is on the approved list AND the iPhone says, right before deleting, that it is
offloaded. It must delete one test app correctly before it will do the rest. Deleting can't be undone.
"""
import asyncio, json, sys
from datetime import datetime

import phone_organizer as P
import move_apps as M
from phone_organizer import Stop

VERSION = "0.3"
PASSED = M.SAVED / "delete-test-passed.txt"


class Phone(M.Phone):
    async def delete(self, app):
        from pymobiledevice3.services.installation_proxy import InstallationProxyService
        s = InstallationProxyService(lockdown=self.link)
        try:
            await asyncio.wait_for(s.connect(), 15)
            await asyncio.wait_for(s.uninstall(app), 60)
        finally:
            try:
                await asyncio.wait_for(s.close(), 5)
            except Exception:
                pass


def allowed(x, apps, plan):
    a = apps.get(x)
    return bool(a) and x in plan["delete"] and x not in plan["keep"] and a["type"] == "User" and a["offloaded"] is True and not a["hidden"]


async def remove(phone, targets, plan, log, say, wait=1.0):
    """Deletes one at a time and re-reads the app list around each. Returns (deleted, failed)."""
    done, failed, streak = [], [], 0
    for n, x in enumerate(targets, 1):
        before = await phone.apps()
        if x not in before:
            continue
        if not allowed(x, before, plan):
            say(f"  Skipped {plan['delete'].get(x, x)}: it's not offloaded any more"); continue
        name, why = plan["delete"][x], ""
        log(f"deleting {name} ({x})")
        try:
            await phone.delete(x)
        except Exception as e:
            why = f"{type(e).__name__}: {e}"                       # the read below decides
        after = before
        for t in range(4):
            await asyncio.sleep(wait if t else wait / 4)
            after = await phone.apps()
            if x not in after:
                break
        other = set(before) - set(after) - {x}
        if other:
            log(f"unexpected: also gone {sorted(other)}")
            raise Stop(f"Another app disappeared at the same time ({', '.join(before[o]['name'] for o in other)}), so I stopped right away.")
        if x in after:
            failed.append(x); streak += 1; log(f"  still there {why}"); say(f"  {n}/{len(targets)}  could not delete {name}")
            if streak == 3:
                say("  Three in a row didn't work, so I stopped."); break
        else:
            done.append(x); streak = 0; log("  gone"); say(f"  {n}/{len(targets)}  deleted {name}")
    return done, failed


async def main(ask=input, say=print, wait=1.0):
    say(f"\n  IPHONE ORGANIZER {VERSION}   delete offloaded apps\n")
    plan = P.load("delete-list.json")
    say("  Connecting. Keep the phone unlocked until this finishes.")
    link = await P.connect()
    try:
        if str(getattr(link, "display_name", None) or "") != plan["made_for"]:
            raise Stop("This list was made for a different phone. Nothing was deleted.")
        phone = Phone(link)
        apps = await phone.apps()
        targets = sorted((x for x in plan["delete"] if allowed(x, apps, plan)), key=lambda x: plan["delete"][x].lower())
        if not targets:
            raise Stop("There are no approved offloaded apps left to delete.")
        test = not PASSED.exists()
        if test:
            targets = [next((x for x in plan["test_first"] if x in targets), targets[0])]
            say(f"\n  TEST FIRST: this deletes ONE app, {plan['delete'][targets[0]]}.\n  If it works, run this again to do the rest.")
        else:
            say(f"\n  THESE {len(targets)} APPS WILL BE DELETED\n")
            names = [plan["delete"][x][:36] for x in targets]
            for k in range(0, len(names), 2):
                say("    " + "".join(f"{q:<38}" for q in names[k:k + 2]).rstrip())
            say("\n  KEPT: " + ", ".join(plan["keep"].values()))
        say("\n  This can't be undone. Their saved data on the phone goes too.\n  It doesn't cancel subscriptions.\n")
        if ask("  Type DELETE to go ahead, or just press Enter to stop: ").strip() != "DELETE":
            raise Stop("You stopped it. Nothing was deleted.")
        state = await phone.layout()
        d = M.backup(state, apps, "before-delete")
        with open(d / "deleted-apps.txt", "a", encoding="utf-8") as f:
            def log(t):
                f.write(f"{datetime.now():%H:%M:%S} {t}\n"); f.flush()
            say("")
            done, failed = await remove(phone, targets, plan, log, say, wait)
        if test and done:
            PASSED.write_text(targets[0], encoding="utf-8")
            say("\n  TEST WORKED. Look at your phone. If it looks right, run this again for the rest.")
        else:
            say(f"\n  {'DONE' if not failed else 'FINISHED WITH PROBLEMS'}. Deleted {len(done)}, could not delete {len(failed)}.")
            if failed:
                say("  Please open an issue with this message.")
        return done, failed
    finally:
        try:
            await asyncio.wait_for(link.close(), 5)
        except Exception:
            pass


if __name__ == "__main__":
    try:
        sys.exit(1 if asyncio.run(main())[1] else 0)
    except Stop as e:
        print(f"\n  STOPPED: {e}"); sys.exit(1)
    except KeyboardInterrupt:
        print("\n  Stopped."); sys.exit(1)
    except Exception as e:
        print(f"\n  STOPPED by an unexpected problem: {type(e).__name__}: {e}\n  The saved folder has a list of what was deleted. Please open an issue with this message."); sys.exit(1)
