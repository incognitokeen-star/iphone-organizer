# iPhone Organizer

Sort your iPhone's Home Screen into folders from a Windows PC, over USB. No jailbreak, and nothing to install on the phone.

> **Use at your own risk.** Apple doesn't document how the Home Screen layout is written, and an iOS update could break this. It has moved apps on one real phone so far: an iPhone 18 Pro Max on iOS 27.2.1. Deleting has only been tested on a simulated phone. Back up your iPhone first.

## What it does

| File | What it does |
|---|---|
| `CHECK MY PHONE.bat` | Reads your layout and saves a copy with a picture of every page. Changes nothing. |
| `MAKE A PLAN.bat` | Writes a starter plan from that copy, for you to edit. |
| `MOVE MY APPS.bat` | Puts your apps where the plan says. |
| `UNDO.bat` | Puts back the layout from before the last move. |
| `DELETE OFFLOADED APPS.bat` | Optional. Deletes only offloaded apps that you listed. **This can't be undone.** |

## You need
- A Windows PC with Python 3.10 to 3.13
- **Apple Devices**, the free app by Apple Inc.
- A USB cable that carries data

### Install Apple Devices first
Windows can't talk to an iPhone over USB without Apple's software, so do this before anything else:
1. Get **Apple Devices** from the Microsoft Store. Check that the publisher is **Apple Inc.** Apple links to it from its [download page](https://support.apple.com/118290).
2. Open it once, plug in your iPhone, and tap **Trust** on the phone.
3. Close it before you move your apps.

If you see "Windows can't talk to iPhones yet", this app is missing or hasn't been opened yet.

## How to use it
1. Back up your iPhone.
2. Download this repo (**Code > Download ZIP**) and unzip it.
3. Plug in the phone, unlock it, and run `CHECK MY PHONE.bat`. The first run downloads the USB helper into this folder.
4. Run `MAKE A PLAN.bat`, then edit `layout-plan.json`. Your folders are kept, and loose apps are in "Sort me".
5. Run `MOVE MY APPS.bat`, read what will happen, and type `MOVE`.

### The plan
See [`example-plan.json`](example-plan.json).
- `dock`: up to 4 apps.
- `page1`: apps on the first page, after your widgets.
- `folders`: a folder name, then the app ids in it.
- `names`: only there so you can tell which id is which.

An app that's on your Home Screen but not in the plan goes on the last page, so nothing gets lost.

### Deleting offloaded apps
`delete-list.json` starts with every offloaded app under `keep`. Move a line to `delete` only if you're sure. The first run deletes one app as a test. Deleting an app also deletes the data it kept on the phone, and it doesn't cancel subscriptions.

## How it stays safe
- It saves your layout before every change.
- It reads the phone again after a move. If the result is different, it lists what changed, and you choose to keep it or go back.
- Moving never deletes an app. Hidden apps stay in the App Library.
- The delete step checks that each app is still offloaded right before deleting it. It stops if any other app disappears.

## Good to know
- Hidden Home Screen pages become visible, and gaps between icons close up.
- A widget may go back to its normal settings.
- If an app has a second icon, the second one is removed. The app stays.

## Your privacy
Everything stays on your PC. The `saved` folder and your two plan files list every app you have, so `.gitignore` keeps them out of Git. Don't attach them to an issue.

## Tests
`python tests/test_organizer.py` runs against a simulated phone. It needs no iPhone and no extra packages.

## Credits and licence
- USB access: [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) (GPL-3.0).
- [IconShuffle](https://github.com/yakupemreyerli/ios-homescreen) by Yakup Emre Yerli (MIT) showed how iPhones store and accept layouts. No code was copied from it.
- Built with help from Claude.

Licensed under [GPL-3.0](LICENSE). Not connected with Apple. iPhone is a trademark of Apple Inc.
