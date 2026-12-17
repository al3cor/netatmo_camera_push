# Netatmo Cameras (push)

Home Assistant integration for the **Netatmo cameras** of the *Home + Security* app (Netatmo / BTicino / Legrand):
detections with their snapshot, live video, recordings, timelapse, and the camera and home settings of the app.

It listens to the app's own push channel, so it needs **no webhook and no external URL**; the detections arrive in
real time and the cloud is read only every 30 minutes (about 4 API calls an hour).

It is separate from the BTicino intercom integration on purpose: install only what you use. Both work with the same
Netatmo account.

## Related projects

They work together, with the same Netatmo account; install only what you use.

- [BTicino Intercom (Classe 300 EOS, fork al3cor)](https://github.com/al3cor/bticino_intercom): the integration for the intercom, with doorbell and calls, door locks, voicemail and welcome message.
- [BTicino Intercom Card (Classe 300 EOS, fork al3cor)](https://github.com/al3cor/bticino_ha_extras): the dashboard card, with live video and two-way audio, answering calls and the call history.
- [Netatmo Cameras (push)](https://github.com/al3cor/netatmo_camera_push) *(this project)*: the integration for the Netatmo cameras of the same home (such as the Smart Outdoor Camera), with detections, live video, recordings and timelapse.

> [!NOTE]
> Not an official Netatmo product. Tested on a **Smart Outdoor Camera (Presence, NOC)**; the indoor cameras
> (Welcome, Smart Indoor Camera) are recognised but not tested yet. Languages: the 15 of the BTicino intercom
> integration (English, Italian, German, French, Spanish, Portuguese, Dutch, Polish, Romanian, Russian, Arabic, Hindi,
> Japanese, Simplified and Traditional Chinese).

## What you get (one device per camera)

| Section | Entities |
|---|---|
| Controls | **Monitoring** (switch), **Floodlight** (auto / on / off), **Make timelapse** (button) |
| Sensors | **Live** (camera: HLS from the camera on the local network, through Netatmo when away), **Last detection** (image) |
| Events | **Detection** (`human`, `vehicle`, `animal`, `movement`, `person`), **Recording** (`recording_ended`, `timelapse_ready`, `timelapse_failed`) |
| Configuration | **Fetch settings**, **Notifications all day**, **Notifications, from / until**, **People / Vehicle / Animal / Other movement detection** (Ignore / Record only / Record and notify, as in the app) |
| Diagnostics | **Power supply**, **Connectivity**, **Wi-Fi signal**, **SD card status**, firmware in the device info |

- **Media**: *Media → Netatmo Cameras → camera* lists the recordings on the SD card (played from the camera) and a
  **Timelapse** folder.
- **Timelapse**: the button asks the camera for the timelapse of the last 24 hours (the app's "Last 24h"), saves it
  in *My media → Netatmo → camera* (the last 10 are kept), and a notification says when it is ready. The camera's file
  has damaged frames that stop browsers after 2 seconds, so it is encoded again (about 20 s).
- The detection rules and the notification hours are settings of the **home** for all its cameras of a type, as in
  the app; a change is written and then read back to confirm it. A change made in the app sends no push: use
  **Fetch settings**, or wait for the next read.

## Installation (HACS)

1. HACS → three-dot menu → **Custom repositories** → `https://github.com/al3cor/netatmo_camera_push`, type
   **Integration**.
2. Download **Netatmo Cameras (push)**, restart Home Assistant.
3. Settings → Devices & services → Add integration → **Netatmo Cameras (push)**, with the e-mail and password of the
   Home + Security app; choose the home if there are several.

The password is used only there: the integration keeps the tokens and refreshes them, because Netatmo e-mails the
account owner at each password login.

### Requirements
`pybticino` with the Classe 300 EOS work of [fedem95](https://github.com/fedem95/pybticino) (branch `eos-fcm-main`),
pinned to 1.10.2rc3 (commit [8f86abd](https://github.com/fedem95/pybticino/commit/8f86abd491634a88b7fefdc80e7a32140fcd6d23)):
the same library as the [BTicino intercom integration](https://github.com/al3cor/bticino_intercom) of this account.
It is not on PyPI, so install it once before adding the integration, from the Home Assistant container:
`python3 -m uv pip install "pybticino[fcm] @ git+https://github.com/fedem95/pybticino.git@8f86abd491634a88b7fefdc80e7a32140fcd6d23"`.
A pinned version is not reinstalled at every start, so Home Assistant does not need GitHub to boot (0.2.2).

## Problems and ideas
[Open an issue](https://github.com/al3cor/netatmo_camera_push/issues/new/choose) with the camera model, the versions
and a debug log (the form asks for them). Tested on a Presence (NOC): reports from other cameras are welcome.

## Credits
- [pybticino](https://github.com/k-the-hidden-hero/pybticino) by k-the-hidden-hero (MIT), with the work of
  [fedem95](https://github.com/fedem95/pybticino): login, API and push channel.
- The camera's commands (local address, live stream, recordings, timelapse) and the home settings are the ones the
  Home + Security app uses.
- The Netatmo icon and logo in `brand/` are the ones Home Assistant publishes for its Netatmo integration
  (brands.home-assistant.io); Netatmo is a trademark of its owner.

## License
MIT, see [LICENSE](LICENSE).
