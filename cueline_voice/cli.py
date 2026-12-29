"""Command line.

Exit codes: 0 done, 1 failed, 2 wrong usage, 3 server not running, 4 setup not done.
"""

import argparse
import contextlib
import http.client
import json
import logging
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Any

from cueline_voice import api, check, connection, detect, launcher, mcp, models, setup
from cueline_voice.data import DataInUseError, lock_data
from cueline_voice.speech import Engine, Speaker
from cueline_voice.voices import LANGUAGES, load_voices

NOT_INSTALLED = "Cueline Voice is not installed yet. Double-click cueline-voice.cmd."


class CommandError(Exception):
    """A message for the user and the exit code."""

    def __init__(self, message: str, exit_code: int = 1) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def make_engine() -> Engine:
    # Not at the top: it needs the packages that setup installs.
    from cueline_voice.engine import VoxCpmEngine

    gpu = check.usable_gpu()
    if gpu is None:
        raise RuntimeError("the graphics card is gone")
    return VoxCpmEngine(gpu.uuid)


def serve(args: argparse.Namespace) -> None:
    running = connection.find_server()
    if running:
        print(f"Cueline Voice is already running at {running[0]}.")
        if not args.no_browser:
            open_page(running[0], json.loads(call("/v1/page-code", {}))["code"])
        return
    if not setup.installed():
        raise CommandError(NOT_INSTALLED, 4)
    with contextlib.suppress(OSError):  # the page works also with an old launcher
        launcher.create()  # an update may be in another folder
    logging.basicConfig(format="%(asctime)s %(message)s")
    with contextlib.ExitStack() as stack:
        try:
            stack.enter_context(lock_data())
            speaker = Speaker(make_engine)
            server = stack.enter_context(
                api.Server(args.port, load_voices(), speaker, check.usable_gpu, setup.installed)
            )
            connection.publish(server.url, server.token)
            print(
                f"Cueline Voice runs at {server.url}. Press Ctrl+C or close this window to stop.",
                flush=True,
            )
            if not args.no_browser:
                open_page(server.url, server.new_code())
        except DataInUseError as error:
            raise CommandError(str(error)) from None
        except (OSError, subprocess.SubprocessError) as error:
            raise CommandError(
                f"Cueline Voice could not start ({type(error).__name__}). "
                f"{f'Port {args.port} may be taken. ' if args.port else ''}"
                "The data folder must be on an NTFS disk with free space."
            ) from None
        server.serve_forever()


def open_page(url: str, code: str) -> None:
    webbrowser.open(f"{url}/#{code}")


def voices(_: argparse.Namespace) -> None:
    for voice in json.loads(call("/v1/audio/voices"))["voices"]:
        print(f"{voice['id']:<8} {voice['name']}")


def say(args: argparse.Namespace) -> None:
    file_format = args.out.suffix.lower().removeprefix(".")
    if file_format not in ("wav", "flac") or args.out.is_dir() or not args.out.parent.is_dir():
        raise CommandError("--out must be a .wav or .flac file in a folder that exists.", 2)
    # The text comes from stdin: arguments are visible in the process list.
    text = sys.stdin.buffer.read().decode("utf-8-sig", "replace")
    settings = {name: getattr(args, name) for name in api.SETTINGS}
    audio = call(
        "/v1/audio/speech",
        {
            "input": text,
            "voice": args.voice,
            "language": args.language,
            "response_format": file_format,
        }
        | settings,
    )
    try:
        args.out.write_bytes(audio)
    except OSError as error:
        raise CommandError(f"The file could not be saved ({type(error).__name__}).") from None
    print("Saved.")


def call(path: str, body: dict[str, Any] | None = None) -> bytes:
    server = connection.find_server()
    if not server:
        raise CommandError("Cueline Voice is not running. Start it with cueline-voice.cmd", 3)
    try:
        with connection.request(server, path, body) as response:
            answer = response.read()
    except (OSError, http.client.HTTPException) as error:
        raise CommandError(f"The server did not answer ({type(error).__name__}).") from None
    if response.status != 200:
        detail = json.loads(answer)["error"]
        raise CommandError(f"{detail['code']}: {detail['message']}")
    return answer


def check_computer(args: argparse.Namespace) -> int:
    try:
        result = check.check(args.characters)
    except check.CharactersError as error:
        raise CommandError(str(error), 2) from None
    print(json.dumps(result, indent=2) if args.json else check.report(result))
    return 0 if result["canRun"] else 1


def detect_mark(args: argparse.Namespace) -> int:
    if not setup.installed():
        raise CommandError(NOT_INSTALLED, 4)
    if not args.file.is_file():
        raise CommandError("There is no such file.", 2)
    try:
        found = detect.has_mark(args.file)
    except detect.NotAudioError as error:
        raise CommandError(str(error), 2) from None
    except models.DamagedFileError as error:
        raise CommandError(str(error), 4) from None
    except Exception as error:  # noqa: BLE001 - exit code 1 would mean that there is no mark
        raise CommandError(f"The file was not checked ({type(error).__name__}).", 4) from None
    print(
        "YES - the file carries the AI-generated mark of Cueline Voice."
        if found
        else "NO - no mark was found. That does not prove that the recording is real."
    )
    return 0 if found else 1


def port(text: str) -> int:
    if not 1024 <= int(text) <= 65535:
        raise argparse.ArgumentTypeError("use a port from 1024 to 65535")
    return int(text)


def parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="cueline-voice")
    commands = parser.add_subparsers(required=True, metavar="command")

    command = commands.add_parser("serve", help="run the program and show its page (default)")
    command.set_defaults(run=serve)
    command.add_argument("--port", type=port, default=0, help="default: any free port")
    command.add_argument("--no-browser", action="store_true")

    command = commands.add_parser("say", help="speak text from stdin")
    command.set_defaults(run=say)
    command.add_argument("--voice", required=True)
    command.add_argument("--language", choices=LANGUAGES, help="default: pl")
    command.add_argument("--out", type=Path, required=True, help="a .wav or .flac file")
    for name, limits in api.SETTINGS.items():
        command.add_argument(f"--{name}", type=type(limits.default))

    command = commands.add_parser("voices", help="list the voices")
    command.set_defaults(run=voices)

    command = commands.add_parser(
        "check", help="can this computer run it, and how long will a text take"
    )
    command.set_defaults(run=check_computer)
    command.add_argument("--characters", type=int, default=1800)
    command.add_argument("--json", action="store_true")

    command = commands.add_parser("detect", help="does an audio file carry the AI-generated mark")
    command.set_defaults(run=detect_mark)
    command.add_argument("file", type=Path)

    command = commands.add_parser("mcp", help="the same check as an MCP server over stdio")
    command.set_defaults(run=lambda _: mcp.serve())

    command = commands.add_parser("setup", help="used by bootstrap.ps1")
    command.set_defaults(run=lambda args: setup.setup(args.yes))
    command.add_argument("--yes", action="store_true")
    return parser.parse_args(argv or ["serve"])


def main(argv: list[str] | None = None) -> int:
    args = parse(sys.argv[1:] if argv is None else argv)
    try:
        return int(args.run(args) or 0)
    except CommandError as error:
        print(error, file=sys.stderr)
        return error.exit_code
    except KeyboardInterrupt:
        print("Stopped.")
        return 0 if args.run is serve else 1
