@echo off
REM Double-click or run  run_dev.cmd  from the JEEDuel folder.
REM Launches run_dev.ps1 with a per-process ExecutionPolicy bypass, so the
REM machine's "running scripts is disabled" policy does not block it.
REM This does NOT change any system setting.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_dev.ps1" %*
