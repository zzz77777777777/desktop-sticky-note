@echo off
setlocal
set "SCRIPT=%~dp0sticky_note.py"
if not exist "%SCRIPT%" (
  echo [ERROR] sticky_note.py not found next to this file.
  pause
  exit /b 1
)
set "PYW="
for %%P in ("%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe" "%LOCALAPPDATA%\Programs\Python\Python314\pythonw.exe" "%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe" "%LOCALAPPDATA%\Programs\Python\Python311\pythonw.exe") do if not defined PYW if exist %%P set "PYW=%%~P"
if not defined PYW for /f "delims=" %%i in ('where pythonw 2^>nul') do if not defined PYW set "PYW=%%i"
if not defined PYW (
  echo [ERROR] Python 3 with tkinter was not found. Install Python 3 and run this again.
  pause
  exit /b 1
)
start "" "%PYW%" "%SCRIPT%"
exit /b 0