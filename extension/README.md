# AyTube Cookie Exporter (Browser Extension)

A small browser extension that exports YouTube cookies in Netscape `cookies.txt` format with one click.

Supported browsers:
- Android: Kiwi Browser, Mises Browser, Firefox Android
- Desktop: Chrome, Brave, Edge, Firefox, Chromium

---

## Android (Kiwi Browser)

1. Install Kiwi Browser from Google Play Store.
2. Copy the `extension` folder (or `extension.zip`) to your phone.
3. Open the 3-dots menu -> **Extensions** and turn on **Developer mode**.
4. Tap **`+ (from .zip / .crx / user.js)`** and pick `extension.zip`.
5. Open [m.youtube.com](https://m.youtube.com) and sign in.
6. Open the 3-dots menu -> **AyTube Cookie Exporter** -> **Download cookies.txt**.

---

## Firefox (Desktop & Android)

1. Open `about:debugging#/runtime/this-firefox` in Firefox desktop.
2. Click **Load Temporary Add-on...** and pick `extension/manifest.json`.
3. Open [youtube.com](https://www.youtube.com) and click the extension icon to save `cookies.txt`.

---

## Desktop (Chrome / Brave / Edge)

1. Go to `chrome://extensions/`, `brave://extensions/`, or `edge://extensions/`.
2. Enable **Developer mode** and click **Load unpacked**.
3. Select the `extension` directory.
4. Open [youtube.com](https://www.youtube.com), click the extension icon, and download `cookies.txt`.

---

## Privacy

- Runs locally inside the browser.
- Makes zero external requests and never sends cookies anywhere.
