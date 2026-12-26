@echo off
rem Double-click it to see the page in your browser. Programs must use cueline-voice.exe in the data
rem folder: cmd can run a part of an argument, such as a file name with an ampersand, as a command.
setlocal DisableDelayedExpansion
rem A double-click inside the zip file extracts only this file. No goto, labels or blocks: this file
rem has LF line ends. After a double-click the window would close before a message can be read,
rem hence the pauses.
if not exist "%~dp0bootstrap.ps1" echo Extract the whole zip file first, then double-click cueline-voice.cmd in the extracted folder.>&2
if not exist "%~dp0bootstrap.ps1" if "%~1"=="" pause
if not exist "%~dp0bootstrap.ps1" exit /b 1
if not defined CUELINE_VOICE_DATA set "CUELINE_VOICE_DATA=%LOCALAPPDATA%\CuelineVoice"
set "PYTHON=%CUELINE_VOICE_DATA%\runtime\venv\Scripts\python.exe"
rem Before the large download only the computer check and the MCP server are of use.
if not exist "%PYTHON%" set "PYTHON=%CUELINE_VOICE_DATA%\runtime\python\cpython-3.12-windows-x86_64-none\python.exe"
if not exist "%PYTHON%" if not "%~1"=="" echo Cueline Voice is not installed yet. Double-click cueline-voice.cmd. >&2
set CODE=4
if exist "%PYTHON%" "%PYTHON%" -I -B -X utf8 "%~dp0cueline_voice\__main__.py" %*
if exist "%PYTHON%" set CODE=%ERRORLEVEL%
rem Only a double-click installs, and then starts the program. The full path, because cmd looks
rem for a program in the current folder first.
set "INSTALL="
if "%CODE%"=="4" if "%~1"=="" set INSTALL=1
if defined INSTALL echo The installation starts now.
rem Windows PowerShell cannot load the modules of PowerShell 7, which may have started this file.
set "PSModulePath="
if defined INSTALL "%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "%~dp0bootstrap.ps1"
if defined INSTALL set CODE=%ERRORLEVEL%
if defined INSTALL if "%CODE%"=="0" "%CUELINE_VOICE_DATA%\cueline-voice.exe"
if defined INSTALL if "%CODE%"=="0" set CODE=%ERRORLEVEL%
if not "%CODE%"=="0" if "%~1"=="" pause
exit /b %CODE%
