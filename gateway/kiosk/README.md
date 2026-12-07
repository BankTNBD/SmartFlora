# kiosk — the touchscreen on the Pi

Shows the gateway's own page ([`../ui.py`](../ui.py), served at `http://localhost:8080`) full screen on a screen
connected to the Pi, from boot. For **Raspberry Pi OS Lite** (no desktop): [cage](https://github.com/cage-kiosk/cage), a
Wayland compositor that runs one program and nothing else, starts Chromium in kiosk mode. The page works without
internet, since it reads the gateway's own readings, and Chromium is a separate service: if it crashes, the gateway
keeps controlling the pump and fan.

| File | What |
|---|---|
| [`setup-kiosk.sh`](setup-kiosk.sh) | Installs cage, Chromium and Thai fonts, and the service |
| [`smartflora-kiosk`](smartflora-kiosk) | Waits for the page, then starts cage with Chromium (goes to `/usr/local/bin`) |
| [`smartflora-kiosk.service`](smartflora-kiosk.service) | Runs it on tty1 at boot, and again if it stops |

## Set up

1. Turn the page on in `/etc/smartflora/gateway.toml` (needs `[hardware]`) and set the PIN that opens the settings:

   ```toml
   [ui]
   ```

   ```bash
   cd ~/gateway && .venv/bin/python ui.py set-pin /etc/smartflora/gateway.toml
   ```

   ```bash
   sudo systemctl restart smartflora-gateway
   ```

   Open `http://localhost:8080` from the Pi (`curl localhost:8080/api/state`) to see that it answers.

2. Install the kiosk (several hundred MB of packages; allow a few minutes) and start it:

   ```bash
   cd ~/gateway/kiosk && ./setup-kiosk.sh
   ```

   ```bash
   sudo systemctl start smartflora-kiosk
   ```

   It starts again at every boot. Check `free -h` while it runs: Chromium wants about 300 to 500 MB, so a Pi with 1 GB
   is tight and 2 GB or more is comfortable.

## Adjust

`/etc/smartflora/kiosk.env`, then `sudo systemctl restart smartflora-kiosk`:

| Setting | What |
|---|---|
| `KIOSK_ROTATE` | Quarter turns clockwise (0 to 3) for a screen mounted sideways. cage cannot rotate, so the page turns itself (`?rotate=N`); the touch follows the picture. Use 1 or 3, whichever is the right way up |
| `KIOSK_URL` | The page to show |

The page is made for 800×480 and 1024×600 (CSS pixels). The **A** button in the top bar makes the text bigger (×1.25 up to ×2,
kept in the browser's storage), for a panel that is small for its resolution. On a screen that reports a larger mode (a 7" panel announcing
1920×1080) the text is tiny. Do not use Chromium's `--force-device-scale-factor` here: under cage it draws the page in a
quarter of the screen. Pick a smaller mode instead: add `video=HDMI-A-1:1280x720@60` (a mode the screen lists in
`/sys/class/drm/card1-HDMI-A-1/modes`) to the single line in `/boot/firmware/cmdline.txt`, then reboot. Controls are large and nothing needs a keyboard: the PIN is typed on the
page's own pad, and settings are changed with + and − buttons.

## When something is wrong

| Symptom | Look at |
|---|---|
| Black screen after boot | `journalctl -u smartflora-kiosk -b`. A line about the DRM device or `wlroots` means cage could not use the display: it needs the KMS driver (`dtoverlay=vc4-kms-v3d` in `/boot/firmware/config.txt`, the default on current Raspberry Pi OS) |
| Empty boxes instead of Thai text | The fonts are missing: `sudo apt install fonts-noto-core fonts-thai-tlwg`, then restart the kiosk |
| The page says it cannot reach the gateway | `systemctl status smartflora-gateway` and `curl localhost:8080/api/state`. If Chromium shows its own error page instead, restart the kiosk: it only waits five minutes for the gateway at start |
| Touch does nothing or lands in the wrong place | `journalctl -u smartflora-kiosk -b \| grep -i input`. Check the touch USB cable (HDMI screens take their touch through USB) |
| You need the login prompt back | `sudo systemctl disable --now smartflora-kiosk`, or log in over SSH |
