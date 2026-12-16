#!/usr/bin/env python3
"""Record, transcribe, and retry Dictation Desk recordings."""

import argparse
from contextlib import suppress
from datetime import datetime
import errno
import fcntl
import getpass
import os
from pathlib import Path
import select
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import wave

from .core_sounds import play
from .providers import PROVIDERS, active_provider, config_dir, key_filename, load_key, save_key, transcribe
from .recording_history import recordings_dir, register_recording, save_result


APP = "Dictation Desk"
RATE = 16_000
MAX_SECONDS = 120
LOCAL_WL_COPY = Path(__file__).resolve().parents[1] / ".local" / "usr" / "bin" / "wl-copy"


def notify(message):
    print(message, file=sys.stderr, flush=True)
    if shutil.which("notify-send"):
        try:
            subprocess.run(
                ["notify-send", "--transient", APP, message],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2, check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass  # Terminal output is still available.


def prompt_for_key(provider_id):
    provider = PROVIDERS[provider_id]
    hint = f"Run python3 gemini_flow.py setup --provider {provider_id} to save your API key."
    if not shutil.which("zenity"):
        raise RuntimeError(hint)
    dialog = subprocess.run(
        [
            "zenity", "--entry", "--hide-text", f"--title=Set up {provider.name}",
            f"--text=Create an API key at {provider.key_url} and paste it below.",
        ],
        text=True, stdout=subprocess.PIPE, check=False,
    )
    if dialog.returncode == 0:
        save_key(provider_id, dialog.stdout)
    elif dialog.returncode != 1:
        raise RuntimeError(f"Could not open the key dialog. {hint}")


def runtime_dir():
    return Path(os.environ["XDG_RUNTIME_DIR"]) / "gemini-flow"


def active_phase():
    directory = runtime_dir()
    try:
        with (directory / "lock").open("rb") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return (directory / "phase").read_text()
    except FileNotFoundError:
        pass
    return "idle"


def write_phase(phase):
    runtime = runtime_dir()
    pending = runtime / "phase.new"
    pending.write_text(phase)
    pending.replace(runtime / "phase")


def recently_copied():
    try:
        age = time.time() - (runtime_dir() / "last-copied").stat().st_mtime
    except OSError:
        return False
    return 0 <= age < 1.4


def clipboard_command():
    clipboard = shutil.which("wl-copy")
    if not clipboard and os.access(LOCAL_WL_COPY, os.X_OK):
        clipboard = str(LOCAL_WL_COPY)
    if not clipboard:
        raise RuntimeError("Install wl-clipboard to copy the transcript.")
    return [clipboard, "--type", "text/plain;charset=utf-8"]


def report_transcript_ready(path):
    target = runtime_dir() / "last-transcript"
    pending = target.with_suffix(".new")
    with suppress(OSError):
        pending.write_text(str(path.resolve()))
        pending.replace(target)


def record(control):
    directory = recordings_dir()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    handle, name = tempfile.mkstemp(prefix=f".{stamp}_", suffix=".wav", dir=directory)
    os.close(handle)
    pending = Path(name)
    interrupted = "The microphone recorder stopped on its own."
    try:
        command = [
            "pw-record", "--rate", str(RATE), "--channels", "1", "--format", "s16",
            "--container", "wav", str(pending),
        ]
        with subprocess.Popen(command, start_new_session=True) as recorder:
            deadline = time.monotonic() + MAX_SECONDS
            try:
                write_phase("listening")
                while recorder.poll() is None:
                    if time.monotonic() >= deadline:
                        interrupted = "Recording reached the two-minute limit."
                        break
                    readable, _, _ = select.select([control], [], [], 0.15)
                    if readable:
                        signal = control.read(1)
                        if signal == b"S":
                            interrupted = None
                            break
                        if not signal:
                            interrupted = "The push-to-talk session closed before the shortcut was released."
                            break
            finally:
                if recorder.poll() is None:
                    recorder.terminate()
                try:
                    recorder.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    recorder.kill()
                    recorder.wait()

        # Some PipeWire versions return 1 on a normal stop after writing a valid WAV.
        try:
            verify_wav(pending)
        except RuntimeError as error:
            raise RuntimeError(f"Could not save microphone audio. {error}") from None

        saved = pending.with_name(pending.name[1:])
        pending.replace(saved)
        print(f"Saved recording: {saved}", file=sys.stderr, flush=True)
        register_recording(saved)
        if interrupted:
            save_result(saved, "saved", detail=interrupted)
            raise RuntimeError(f"{interrupted} Audio saved as {saved.name}. You can retry it.")
        return saved
    finally:
        pending.unlink(missing_ok=True)


def verify_wav(path):
    try:
        with wave.open(str(path), "rb") as audio:
            frames = audio.getnframes()
            frame_size = audio.getnchannels() * audio.getsampwidth()
            if frames and frames * frame_size <= path.stat().st_size:
                audio.setpos(frames - 1)
                if len(audio.readframes(1)) == frame_size:
                    return
    except (EOFError, wave.Error):
        pass
    raise RuntimeError("The WAV contains no complete recording.")


def transcribe_saved(path, provider_id, *, auto_paste=False):
    provider = PROVIDERS[provider_id]
    verify_wav(path)
    register_recording(path)
    try:
        key = load_key(provider_id)
        if not key:
            auto_paste = False
            write_phase("setup")
            prompt_for_key(provider_id)
            key = load_key(provider_id)
            if not key:
                notify(f"Audio saved as {path.name}. Add a {provider.name} API key to transcribe it.")
                return False
        write_phase("transcribing")
        notify(f"Audio saved. Transcribing with {provider.name}…")
        transcript = transcribe(provider_id, path.read_bytes(), key)
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        save_result(path, "failed", detail=str(error))
        raise RuntimeError(f"{error} Recording kept as {path.name}.") from None

    if not transcript:
        save_result(path, "no_speech")
        notify(f"No speech detected. Audio saved as {path.name}.")
        return False
    save_result(path, "transcribed", transcript=transcript, provider=provider_id)
    report_transcript_ready(path)

    if auto_paste:
        from .desktop_paste import paste_focused
        from gi.repository import GLib

        try:
            paste_focused(transcript)
        except (GLib.Error, OSError, RuntimeError) as error:
            print(f"Automatic paste: {error}", file=sys.stderr, flush=True)
            notify("Automatic paste didn’t finish. Use Copy in Core’s transcript preview.")
        else:
            with suppress(OSError):
                (runtime_dir() / "last-copied").touch()
        return True

    try:
        subprocess.run(
            clipboard_command(),
            input=transcript.encode("utf-8"), timeout=5, check=True,
        )
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
        raise RuntimeError(f"{error} Transcript saved in Dictation Desk history.") from None

    with suppress(OSError):
        (runtime_dir() / "last-copied").touch()
    notify("Copied. Press Ctrl+V to paste.")
    return True


def toggle(retry=None, *, held_control=None, auto_paste=False, sound_effects=False):
    runtime = runtime_dir()
    runtime.mkdir(mode=0o700, exist_ok=True)
    control_path = runtime / "control"
    with (runtime / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if retry is not None:
                raise RuntimeError("Wait for the current recording or transcription to finish.")
            if held_control is not None:
                return
            # The first invocation may still be opening the pipe.
            for _ in range(10):
                try:
                    fd = os.open(control_path, os.O_WRONLY | os.O_NONBLOCK)
                    with os.fdopen(fd, "wb", buffering=0) as control:
                        control.write(b"S")
                    return
                except OSError as error:
                    if error.errno not in (errno.ENOENT, errno.ENXIO, errno.EPIPE):
                        raise
                    time.sleep(0.03)
            return

        try:
            write_phase("starting")
            provider_id = active_provider()
            if retry is not None:
                transcribe_saved(retry, provider_id)
                return
            if not shutil.which("pw-record"):
                raise RuntimeError("pw-record is missing. Install the pipewire-bin package.")
            if held_control is not None:
                saved = record(held_control)
                transcribe_saved(saved, provider_id, auto_paste=True)
                return
            control_path.unlink(missing_ok=True)
            os.mkfifo(control_path, mode=0o600)
            fd = os.open(control_path, os.O_RDWR | os.O_NONBLOCK)
            with os.fdopen(fd, "rb", buffering=0) as control:
                if sound_effects:
                    play("start")
                saved = record(control)
            if sound_effects:
                play("stop")
            ready = transcribe_saved(saved, provider_id, auto_paste=auto_paste)
            if sound_effects and ready:
                play("ready")
        finally:
            control_path.unlink(missing_ok=True)
            (runtime / "phase").unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("toggle", "hold", "setup", "retry"), nargs="?", default="toggle")
    parser.add_argument("recording", type=Path, nargs="?")
    parser.add_argument("--provider", choices=PROVIDERS, help="Provider whose API key to save")
    parser.add_argument("--auto-paste", action="store_true", help="Paste a new recording into the focused app")
    parser.add_argument("--sound-effects", action="store_true", help="Play Core’s recording and completion sounds")
    args = parser.parse_args()
    if (args.action == "retry") != (args.recording is not None):
        parser.error("Pass a saved WAV path with retry.")
    if args.provider is not None and args.action != "setup":
        parser.error("--provider is only used with setup.")
    if (args.auto_paste or args.sound_effects) and args.action != "toggle":
        parser.error("--auto-paste and --sound-effects are only used with toggle.")
    try:
        if args.action == "setup":
            provider_id = args.provider or active_provider()
            provider = PROVIDERS[provider_id]
            save_key(provider_id, getpass.getpass(f"{provider.name} API key from {provider.key_url}: "))
            print(f"Saved the key to {config_dir() / key_filename(provider_id)}.")
        else:
            if not os.environ.get("XDG_RUNTIME_DIR"):
                raise RuntimeError("Run Dictation Desk from your GNOME desktop session.")
            toggle(
                retry=args.recording, held_control=sys.stdin.buffer if args.action == "hold" else None,
                auto_paste=args.auto_paste,
                sound_effects=args.sound_effects,
            )
    except (RuntimeError, OSError, ValueError, sqlite3.Error, subprocess.SubprocessError, EOFError) as error:
        notify(str(error))
        return 1
    except KeyboardInterrupt:
        notify("Cancelled.")
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
