# Cueline Voice
Text to speech on your own computer, in eight languages, with twelve built-in synthetic voices. No account and no cloud: the network is used only to install the program. Use it from a page in your browser, from the command line, or from another program.

| Sound | Voices |
| --- | --- |
| Women | Justyna (`cv-f1`), Sylwia (`cv-f2`), Dorota (`cv-f3`) |
| Men | Szymon (`cv-m1`), Mateusz (`cv-m2`), Leszek (`cv-m3`) |
| Young woman, young man | Martyna (`cv-f4`), Igor (`cv-m4`) |
| Boy, girl | Henio (`cv-k1`), Marysia (`cv-k2`) |
| Old man, old woman | Henryk (`cv-o1`), Jadwiga (`cv-o2`) |

The voices speak Polish, American English, British English, German, French, Spanish, Italian, Russian and Ukrainian. Each of the twelve characters keeps its name and sound and has a native-accent sample for each language. The speech model does not officially support Ukrainian: in our tests every voice misread a few words, so listen before you use it. The accents were not checked by native speakers yet; tell us if one sounds wrong.

## Requirements
- 64-bit Windows on an Intel or AMD processor, 16 GB of memory
- NVIDIA graphics card with 12 GB of video memory, compute capability 7.5 or higher, driver 580 or newer
- 11 GB of free disk space during installation, about 8.5 GB after it

## Install
1. Download `cueline-voice-<version>.zip` from https://github.com/cueline/cueline-voice/releases/latest. `SHA256SUMS` next to it holds its checksum; compare it with `Get-FileHash` if you like.
2. Right-click the file, choose **Extract All** and pick a folder in your user profile where the program can stay, for example Documents.
3. Open the new folder and the one inside it, then double-click `cueline-voice.cmd` (File Explorer may show it without `.cmd`). If Windows warns about an unknown publisher, choose to run it anyway. The program downloads about 90 MB, checks your computer, shows where the rest comes from and under which licenses, and asks before it downloads about 7 GB: type `y` and press Enter.
4. When the download is done, the page opens in your browser. Pick a voice, type a text, generate the speech, listen and save the file.

The same double-click starts the program from then on; close its window to stop it. If the download is interrupted, double-click again: it continues.

The files are not signed, so Smart App Control in Windows 11, when it is on, may block the program with no way to run it.

Your system Python and PATH stay unchanged; everything that is downloaded goes to `%LOCALAPPDATA%\CuelineVoice`. To use another folder, set the `CUELINE_VOICE_DATA` environment variable for every command and client. Other accounts on the computer can change files in a new folder directly under `C:\`; the installer warns about that.

**Update:** close the program, replace the program folder with the new one and double-click `cueline-voice.cmd`. It asks about the download again, but takes only what is new or changed. **Uninstall:** delete the program folder and the data folder.

## Use
For the other commands use `cueline-voice.exe`, which the installer puts in the data folder, for example `& "$env:LOCALAPPDATA\CuelineVoice\cueline-voice.exe" voices`:

| Command | What it does |
| --- | --- |
| `serve [--port N] [--no-browser]` | Runs the program on a free port (safer than a fixed one) and shows its page; the same as no command |
| `voices` | Lists the voices |
| `say --voice ID --out FILE [--language CODE] [--speed N] [--cfg N] [--steps N] [--seed N]` | Speaks UTF-8 text from stdin into a `.wav` or `.flac` file |
| `check [--characters 1800] [--json]` | Can this computer run it, and about how long will a text take |
| `detect FILE` | Does an audio file carry the AI-generated mark; no graphics card is used |
| `mcp` | The same computer check for AI assistants, as an MCP server over stdio |

`voices` and `say` need the running program. In Windows PowerShell set the encoding first, or letters outside ASCII are lost:
```powershell
$OutputEncoding = [Text.UTF8Encoding]::new()
"Dzień dobry." | & "$env:LOCALAPPDATA\CuelineVoice\cueline-voice.exe" say --voice cv-f1 --out "$HOME\hello.wav"
```
Exit codes: `0` done, `1` failed (also: `check` says NO, or `detect` finds no mark), `2` wrong usage, `3` the program is not running, `4` not installed: `serve` and `detect` need a finished installation (`detect` also when a model file is damaged or the check itself fails). `cueline-voice.cmd` without arguments then runs the installer itself; with arguments it never installs. From `bootstrap.ps1`, `4` means that the computer is not suitable or you said no.

**Programs, MCP clients and assistants must use `cueline-voice.exe` or the HTTP API.** `cueline-voice.cmd` is only for a double-click: a `.cmd` file can run a part of an argument, such as a file name with `&`, as a command.

One text is spoken at a time, slower than real time: about 2 seconds of work per second of speech on an RTX 5070 Ti Laptop. The first text also loads the model. The model leaves the graphics card after 5 idle minutes.

Firefox stops a request after 5 minutes without an answer. In Firefox, split texts longer than about 2000 characters, or use Chrome or Edge.

## AI assistants
An assistant that can run commands can install and use the program for you. `<folder>` is the folder of the program.
1. Run `"n" | powershell -NoProfile -ExecutionPolicy Bypass -File "<folder>\bootstrap.ps1"` in PowerShell. It downloads about 90 MB, prints the check and stops with exit code `4`.
2. On NO, tell the user the reasons. On YES, say that the download is about 7 GB, show the sites and licenses that the script printed, and ask for consent.
3. After a clear yes, run `powershell -NoProfile -ExecutionPolicy Bypass -File "<folder>\bootstrap.ps1" --yes` in the background. On exit code `1`, run it once more.
4. Start `cueline-voice.exe` with `Start-Process`, repeat `cueline-voice.exe voices` until its exit code is `0`, then use `say`.

Never print, log or store the token from `server.json`; the commands read it themselves. For the `check_computer` tool in Claude Code, put this in `.mcp.json`:
```json
{"mcpServers": {"cueline-voice": {"command": "${LOCALAPPDATA}\\CuelineVoice\\cueline-voice.exe", "args": ["mcp"]}}}
```

## HTTP API
The server listens on `127.0.0.1` only. Read `server.json` in the data folder every time: `{"url", "token", "apiVersion"}`. The port and the token are new after each start. If the file is missing or the connection is refused, the program is not running.

Another program could take over the port, so check the server before you send the token: call `GET /health?nonce=N` with a new random `N` (16–128 characters of `A-Z a-z 0-9 - _`) and compare `proof` with the hex HMAC-SHA256 of `N`, keyed with the token. Then send `Authorization: Bearer <token>`.

| Route | Answer |
| --- | --- |
| `GET /v1/health` | `device` (graphics card or `null`), `ready`, `loaded`, `maxCharacters`, `settings` (range and default of each one) |
| `GET /v1/audio/voices` | `{"voices": [{"id", "name", "languages", "revision", "sampleRate"}]}` |
| `POST /v1/audio/speech` | The audio file: 48 kHz, 16-bit, mono, with the header `X-Voice-Revision` |

The body of a speech request is a JSON object with a `Content-Length` header; chunked bodies are refused. Unknown fields are ignored.

| Field | Value |
| --- | --- |
| `input` | Required, up to 4096 characters; very short stanzas are read one by one, up to 100 parts |
| `voice` | Required, a voice id |
| `language` | `pl` (default), `en-US`, `en-GB`, `de`, `fr`, `es`, `it`, `ru` or `uk`; `en` means `en-US`. It chooses the accent. The text must already be in that language: nothing is translated |
| `response_format` | `wav` (default) or `flac` |
| `speed` | 0.7 to 1.3, default 1.0 |
| `cfg` | Closeness to the voice, 1.0 to 3.0, default 2.0 |
| `steps` | Quality steps, 5 to 30, default 10 |
| `seed` | 0 to 2147483647, default 7000; the same seed gives the same audio |

- **Timeout:** use 30 minutes. Three requests can wait; the next one gets `busy`. A request that disconnects while waiting is dropped, but one that has started runs to the end.
- **Cache:** the key must hold the voice id, its `revision`, the `language`, the text, the format and every setting you send.
- **Errors:** `{"error": {"code", "message"}}`. Decide by `code`: 400 `invalid_request`, `input_too_long`; 401 `unauthorized`; 403 `origin_not_allowed`; 404 `not_found`, `voice_not_found`; 405 `method_not_allowed`; 411 `length_required`; 413 `body_too_large`; 421 `host_not_allowed`; 500 `engine_failed`; 503 `busy` (with `Retry-After`), `model_not_ready`, `unsupported_device`. Requests that the HTTP library itself rejects have the code `invalid_request` with another 4xx status or 501.

Example in C# (.NET 9 or later; `PostAsJsonAsync` does not work, because it sends a chunked body):
```csharp
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
var data = Environment.GetEnvironmentVariable("CUELINE_VOICE_DATA") ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "CuelineVoice");
using var info = JsonDocument.Parse(File.ReadAllText(Path.Combine(data, "server.json")));
var url = info.RootElement.GetProperty("url").GetString()!;
var token = info.RootElement.GetProperty("token").GetString()!;
using var http = new HttpClient(new HttpClientHandler { UseProxy = false }) { Timeout = TimeSpan.FromMinutes(30) };
var nonce = Convert.ToHexString(RandomNumberGenerator.GetBytes(24));
using var health = JsonDocument.Parse(await http.GetStringAsync($"{url}/health?nonce={nonce}"));
var proof = Convert.ToHexStringLower(HMACSHA256.HashData(Encoding.UTF8.GetBytes(token), Encoding.UTF8.GetBytes(nonce)));
if (health.RootElement.GetProperty("proof").GetString() != proof) throw new Exception("Not Cueline Voice.");
http.DefaultRequestHeaders.Authorization = new("Bearer", token);
var body = JsonSerializer.Serialize(new { input = "Hello there.", voice = "cv-f1", language = "en-US" });
using var response = await http.PostAsync($"{url}/v1/audio/speech", new StringContent(body, Encoding.UTF8, "application/json"));
if (!response.IsSuccessStatusCode) throw new Exception(await response.Content.ReadAsStringAsync());
await File.WriteAllBytesAsync("hello.wav", await response.Content.ReadAsByteArrayAsync());
```

## Rules of use
Do not use this program to impersonate a person, for fraud or for disinformation, and tell listeners that the speech is AI-generated. The [VoxCPM2 model description](https://huggingface.co/openbmb/VoxCPM2) asks for the same. If you publish the audio, say that the voice is AI-generated; in the European Union this can be a legal duty (AI Act, Article 50(4)). Please do not remove the marks described below.

All twelve voices are synthetic: VoxCPM2 made them from text descriptions, and nobody was recorded. The names are made up: they point to no real person, and Henio and Marysia are not real children.

## AI marking
Every file that the program creates says that it is AI-generated: in its comment field (IPTC `trainedAlgorithmicMedia`) and with an [AudioSeal](https://github.com/facebookresearch/audioseal) watermark in the speech, meant to be inaudible. This cannot be turned off; without the mark no audio is returned. Check any file with `cueline-voice.exe detect FILE`: the watermark survived MP3, a lower volume and cutting in our tests. Heavier editing can remove it, so a missing mark does not prove that a recording is real. The samples in the `voices` folder are not marked.

Anyone can check a file without this program and without an NVIDIA card:
- **Comment:** look for `trainedAlgorithmicMedia` in the comment field of the WAV or FLAC file. Converting the file can remove it.
- **Watermark:** use the public AudioSeal detector (`audioseal` 0.2.1, `AudioSeal.load_detector("audioseal_detector_16bits")`, which is `detector_base.pth` with `nbits=16`) on 16 kHz mono audio, in blocks of 10 seconds. A block carries our mark when more than 15% of its samples have a mark probability above 0.5 and the 16-bit message is all zeros, with at most 2 wrong bits. One such block is enough. Without the message check other sounds, such as pure tones, can look marked.

## Development
Run in this folder before a change goes in; no graphics card is needed:
```powershell
$runtime = "$env:LOCALAPPDATA\CuelineVoice\runtime"
$env:UV_PROJECT_ENVIRONMENT = "$runtime\venv"
$uv = "$runtime\uv\uv.exe"
& $uv sync --locked
& $uv run --locked ruff format --check
& $uv run --locked ruff check
& $uv run --locked mypy
& $uv run --locked python -m unittest discover tests
```
The file for a release is made from its commit: `git -c core.autocrlf=false archive --format=zip --prefix=cueline-voice-0.1.2/ -o cueline-voice-0.1.2.zip HEAD`.

## License
The program and its voices: [MIT](LICENSE). Setup downloads other parts from their authors, each under its own license: [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) lists them all. PyTorch comes with NVIDIA libraries under the [CUDA EULA](https://docs.nvidia.com/cuda/eula/index.html) and the [cuDNN license](https://docs.nvidia.com/cudnn/reference/eula).

Cueline Voice is free, open-source software provided "as is", without warranty (see [LICENSE](LICENSE)). Generated speech can contain mistakes, so listen to it before you publish it.

Found a security problem? Please report it privately through the Security tab of this repository.
