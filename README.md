# Dictation Desk — Linux voice typing and speech-to-text

Dictation Desk is a Python desktop app for **push-to-talk voice typing on GNOME Wayland**. Hold a keyboard shortcut to record, release it to transcribe, and paste the result into the focused text field automatically. It supports **Groq Whisper, Gemini, AssemblyAI, and Deepgram**, with local WAV recordings, transcript history, and word-frequency statistics.

## Quick start on Ubuntu

Tested on **Ubuntu 26.04 with GNOME 50 on Wayland**. Push-to-talk uses GNOME's Global Shortcuts portal. The floating button uses XWayland.

```bash
sudo apt install git python3-gi gir1.2-gtk-3.0 pipewire-bin wl-clipboard libei1 xwayland xdg-desktop-portal-gnome zenity
git clone https://github.com/Sigmakib2/dictation-desk.git
cd dictation-desk
/usr/bin/python3 install.py
```

Run the installer as your regular user from the desktop session. It registers the GNOME launcher and starts a user service for the keyboard shortcut. Keep the checkout in place, or rerun the installer after moving it.

1. Open **Dictation Desk** from the app launcher.
2. In **Providers**, choose **Add key**, paste a provider API key, and select **Save and test**. A green **Key verified** check confirms API access. Select **Use provider** to make it active.
3. In **Settings**, pick a shortcut and choose **Apply shortcut**. Approve GNOME's prompt.
4. Focus a text field, hold the shortcut, speak, then release. The app transcribes the saved clip and sends **Ctrl+V** once the shortcut keys are up.

You can also select **Show Dictate** for the floating button. Click **Dictate** to start and **Listening…** to stop, then paste the transcript manually.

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
- **Settings** includes presets such as **Windows + Left Alt** and **Ctrl + Windows + Space**. Choose **Off** to use the floating button.

The app saves a local WAV before sending audio to your selected provider. WAV files and the SQLite history live in `~/.local/share/gemini-flow/` by default. Keys and preferences live in `~/.config/gemini-flow/`. The app respects `XDG_DATA_HOME` and `XDG_CONFIG_HOME`. Dashboard calculations run locally.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The shortcut never starts recording | In **Settings**, apply the preset and check for a GNOME approval prompt. For **Windows + Left Alt**, hold Windows first. |
| Transcription failed | Check the provider status, correct the key or switch providers, then retry the saved WAV from **Recordings**. |
| The transcript is ready but the field is empty | Keep the intended text field focused. Paste from the clipboard with **Ctrl+V** or **Ctrl+Shift+V** in most terminal emulators. |

## Development

Run the UI from the checkout with `/usr/bin/python3 -B history_app.py`. The desktop UI uses GTK 3 and PyGObject. [Report a bug or request a feature](https://github.com/Sigmakib2/dictation-desk/issues).
