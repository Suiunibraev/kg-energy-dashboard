# The farmer app (iPhone test build)

My Land packaged as an iPhone app with Capacitor 9. The app carries its own page files, so it opens with no
connection. It contains My Land and field analysis only: no energy pages, site header or 3D scene.
Decision and alternatives: `DECISIONS.md` D-APP-01. Open defects: `KNOWN_ISSUES.md` section "Farmer app".

**Status (2026-12-22):** packaged web files IMPLEMENTED and TESTED in Chromium and Playwright WebKit. The Xcode
project is generated but **has never been compiled**, and nothing has run on an iPhone.

## Parts

| Path | What it is |
| --- | --- |
| `frontend/farmer-app/` | A second, small Next.js project. It imports the website's own My Land screens (`features/my-land`), so there is one copy of the map, area and analysis code |
| `frontend/farmer-app/pack.mjs` | Runs after the export: adds the region borders, and renames the map's `.mjs` files to `.js`, because Capacitor may not tell the iPhone that `.mjs` is a script |
| `frontend/farmer-app/app/share.tsx` | Sends exports to the phone's share window. The Capacitor packages must have the same version in `frontend/` and `mobile/`; a unit test checks it |
| `mobile/` | Capacitor settings and the Xcode project (`mobile/ios/App/App.xcodeproj`). Its packages are separate from the website's |
| `backend/app/core/config.py` | Lets the app's origin, `capacitor://localhost`, call the API |

## Put it on an iPhone

Needs a Mac with Xcode 27 and Node 24 or newer ([Capacitor's requirements](https://capacitorjs.com/docs/getting-started/environment-setup)), an Apple account in Xcode, and a cable. From the repository root:

```bash
(cd frontend && npm ci)
cd mobile
npm ci
npm run sync     # builds the page files and copies them into the Xcode project
npm run open     # opens Xcode
```

In Xcode: choose the **App** target, **Signing & Capabilities**, select your team, choose the connected iPhone at
the top, and press Run. The limits of a free Apple account for this were not checked.

The app calls the production backend. **Analysis works only after the backend with the new origin is deployed**;
drawing, saving and viewing fields do not need it. To use another backend, set `NEXT_PUBLIC_API_URL` before
`npm run sync`. It must be `https://`, or an address on the same computer.

`kg.dala.farmer.test` is a test identifier. Choose the final one before the first upload to App Store Connect.

## What to check on the phone

Use a fictional field. Write down the iPhone model and iOS version.

| # | Do this | It passes when |
| --- | --- | --- |
| 1 | Open the app, turn on airplane mode, close the app fully, open it again | My Land appears |
| 2 | In airplane mode, draw a field with a finger and save it | The outline and area appear, and region borders show when zoomed out |
| 3 | Close the app fully and open it again | The field is still there |
| 4 | Turn airplane mode off, then move and zoom the satellite map | It moves smoothly |
| 5 | Tap "my location" outdoors | iOS asks permission, then the marker is where you stand |
| 6 | Open and close the keyboard in the field form | No button is hidden for good |
| 7 | Look at the top and bottom edges of the map, the field form, the analysis screen and its consent question, upright and sideways | Nothing sits under the status bar or the home bar, the clock is readable, and every close button works |
| 8 | After the backend is deployed, analyze the field | Results appear |
| 9 | Back up the phone and restore it, or restore to another phone, if one is available | Write down whether the field comes back (KNOWN_ISSUES APP-08) |
| 10 | Tap **Export all**, choose Save to Files; then again, and close the window without choosing | The file opens and holds the field; the second time nothing says "Exported" |
| 11 | In airplane mode, open a field's analysis, add a watering with a depth, close the app fully, open it again | The watering is still there |

If 2 or 4 fails because the map is too slow, reconsider React Native before building more (D-APP-01).

## Not in this build

Walking a field edge with GPS, "I watered" in hours, reminders, simpler farmer screens, Android, an app icon.
