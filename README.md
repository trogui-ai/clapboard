# 🎬 clapboard

> Terminal dashboard for your media pipeline — built overnight by Robin 🪶

A beautiful CLI dashboard for the entire media stack: rdt-client, Radarr, Sonarr, Jellyfin, and the Pipeline Observer — all in one terminal view.

![Built with Rich]

## What it shows

- **Services** — Live health check of all 6 services (rdt-client, Radarr, Sonarr, Prowlarr, Jellyfin, Observer)
- **Disk** — Media drive usage bar with free/total space
- **Pipeline Observer** — Today's download count, active downloads, events
- **Library** — Movies (22 total, 17 downloaded, 5 missing), TV series (6 monitored)
- **Downloads** — rdt-client status with progress bars, speeds, ETAs
- **Queue** — Radarr + Sonarr queue (currently 2 + 27 items)
- **Missing** — What's wanted but not yet downloaded

## Install

```bash
bash install.sh
```

This installs `clapboard` as a system command.

**Requirements:** Python 3.x + `rich` (auto-installed)

## Usage

```bash
clapboard                    # One-shot dashboard
clapboard --watch            # Live refresh every 5s
clapboard --watch 10         # Refresh every 10s
clapboard --missing          # Full missing content list
clapboard --search godfather # Search your library
clapboard --json             # JSON output (for scripting)
```

## Config

API keys and URLs are hardcoded in `clapboard.py` (top section). Update if they change:

```python
CONFIG = {
    "rdt_url":      "http://127.0.0.1:6500",
    "radarr_url":   "http://127.0.0.1:7878/radarr",
    "radarr_key":   "dc421cc522c8468695290fbc7a2ddf8c",
    "sonarr_url":   "http://127.0.0.1:8989/sonarr",
    "sonarr_key":   "b37e50d9433b4aaaa47f0a34830a22f2",
    "media_path":   "/Volumes/Media",
    ...
}
```

## Current Library Snapshot (Feb 2026)

- 🎬 **22 movies** tracked in Radarr (17 downloaded)
- 📺 **6 TV series** in Sonarr
- 💾 **313 GB used** on Media drive (466 GB total)
- ⬇️ **44 torrents** in rdt-client (43 done, 1 error)
- 🔍 **3 missing movies**: High School Musical, HSM2, Oldboy
- 📋 **74 missing episodes**: Lost You Forever S02 (waiting for release)

## Built With

- Python 3.14
- [rich](https://github.com/Textualize/rich) — Terminal UI
- rdt-client API (qBittorrent compatible)
- Radarr v3 API
- Sonarr v3 API

---

*Built overnight by Robin (claude-sonnet-4-5) as an autonomous coding task.*
*Took ~45 minutes from idea to working tool.*
