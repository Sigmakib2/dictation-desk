# Dictation Desk — Linux voice typing and speech-to-text

Dictation Desk is a Python desktop app for **voice typing on GNOME Wayland**. Use the waveform button below the floating Core mascot to record and transcribe. It supports **Groq Whisper, Gemini, AssemblyAI, and Deepgram**, with local WAV recordings, transcript history, and word-frequency statistics.

[Website](https://sigmakib2.github.io/dictation-desk/) · [Installation](https://sigmakib2.github.io/dictation-desk/install/) · [Providers](https://sigmakib2.github.io/dictation-desk/providers/) · [User guide](https://sigmakib2.github.io/dictation-desk/guide/) · [Documentation for agents](https://sigmakib2.github.io/dictation-desk/llms.txt)

## Quick start on Ubuntu

Tested on **Ubuntu 26.04 with GNOME 50 on Wayland**. The floating button uses XWayland.

```bash
sudo apt install git python3-gi gir1.2-gtk-3.0 pipewire-bin wl-clipboard libei1 xwayland zenity
git clone https://github.com/Sigmakib2/dictation-desk.git
cd dictation-desk
/usr/bin/python3 install.py
```

Run the installer as your regular user from the desktop session. It registers the GNOME launcher. Keep the checkout in place, or rerun the installer after moving it.

1. Open **Dictation Desk** from the app launcher.
2. In **Providers**, choose **Add key**, paste a provider API key, and select **Save and test**. A green **Key verified** check confirms API access. Select **Use provider** to make it active.
3. Select **Show Dictate** to open Core. Focus the text field where you want to dictate, click the waveform below Core, and click the stop icon to finish. Drag Core itself to move it, or use the grid button to open the main app.
4. The transcript pastes at the focused text cursor when it is ready. Select **Copy** in Core’s preview to copy it again.

## Transcription providers

Bring your own API key. Provider eligibility, credits, and quotas depend on your account.

| Provider | Model | Free access |
| --- | --- | --- |
| Groq | Whisper Large v3 Turbo | [Free-tier rate limits](https://console.groq.com/docs/rate-limits) |
| Gemini | Gemini 3.1 Flash-Lite | [Free tier for eligible projects](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite) |
| AssemblyAI | AssemblyAI-STT-3.7 with Universal-2 fallback | [Starter credits](https://www.assemblyai.com/pricing) |
| Deepgram | Nova-3 | [Starter credits](https://deepgram.com/pricing) |

The **Test key** action checks provider access without uploading a recording. To use environment variables, set `GROQ_API_KEY`, `GEMINI_API_KEY`, `ASSEMBLYAI_API_KEY`, or `DEEPGRAM_API_KEY` in the app process environment. The key form is the quickest setup for app-launcher users.

## Recordings and dashboard

- **Recordings** lists saved clips and transcripts. Play a WAV, copy its transcript, or retry with a different provider without recording again.
- **Dashboard** charts words from saved transcripts over time and ranks repeated words. Retrying a clip updates that recording's count.

The app saves a local WAV before sending audio to your selected provider. WAV files and the SQLite history live in `~/.local/share/gemini-flow/` by default. Keys and preferences live in `~/.config/gemini-flow/`. The app respects `XDG_DATA_HOME` and `XDG_CONFIG_HOME`. Dashboard calculations run locally.

## Screenshots

### Recording with Core

Click the waveform below Core to start recording. The pink stop button appears while Core is listening.

![Core floating over a blank GNOME text editor with the pink stop button visible](docs/assets/screenshots/core-recording.png)

### Transcript in the editor

After transcription, Dictation Desk attempts to paste into the focused editor. Core’s preview also lets you copy the result.

![Dictated sentence pasted into the GNOME text editor beside Core’s transcript preview and Copy button](docs/assets/screenshots/core-transcript-preview.png)

### Recordings and transcripts

Select a clip to play the original audio, retry transcription, or copy its text.

![Recordings tab with a selected clip, its transcript, and playback, retry, and copy buttons](docs/assets/screenshots/recordings.png)

### Transcription providers

Add and test an API key, then choose which provider the app should use.

![Providers tab listing Gemini, Groq, AssemblyAI, and Deepgram with key status and selection controls](docs/assets/screenshots/providers.png)

### Dictation activity

See words dictated by day, totals across recordings, and your most-used words.

![Dashboard with a daily word count chart, recording totals, and a most-used words table](docs/assets/screenshots/dashboard.png)

### Local WAV files

Use the folder button in Dictation Desk to find the audio saved on your device.

![GNOME Files showing WAV clips in the local recordings folder](docs/assets/screenshots/local-wav-files.png)

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Transcription failed | Check the provider status, correct the key or switch providers, then retry the saved WAV from **Recordings**. |
| The transcript is ready but the field is empty | Keep the intended text field focused. Paste from the clipboard with **Ctrl+V** or **Ctrl+Shift+V** in most terminal emulators. |

## Development

Run the UI from the checkout with `/usr/bin/python3 -B history_app.py`. The desktop UI uses GTK 3 and PyGObject. [Report a bug or request a feature](https://github.com/Sigmakib2/dictation-desk/issues).

| Path | Purpose |
| --- | --- |
| `dictation_desk/` | Python package for the desktop UI, recording, providers, and history |
| `dictation_desk/assets/` | Desktop stylesheet and icon artwork |
| `install.py` | GNOME launcher installer |
| `history_app.py`, `floating_button.py`, `gemini_flow.py` | Stable entry points for the main window, floating control, and recording worker |
| `docs/` | Static website, install guide for agents, and sitemap |

## GitHub Pages

Preview the site locally with `python3 -m http.server --directory docs`, then open `http://localhost:8000/`. In GitHub, set **Settings → Pages → Build and deployment** to **Deploy from a branch**, with **main** and **/docs** selected. The site entry point is `docs/index.html`.

The website serves static HTML. Keep installation commands, provider details, and data paths in sync with [the plain-text guide](docs/llms-full.txt). When adding a public page, link it from the documentation, give it a unique title and a canonical URL, and update [the sitemap](docs/sitemap.xml) and [agent index](docs/llms.txt).

For search reporting, verify the project’s full URL as a URL-prefix property in Google Search Console and submit `sitemap.xml`. The project is hosted under `/dictation-desk/`. Crawler rules apply at the host’s `/robots.txt`, outside this repository’s Pages path.
