@echo off
rem CrashDetector Startup Doctor: for a Revit version that will not start.
rem Opens the Startup Doctor window. StartupDoctor.vbs does the same with no console flash.
start "" wscript.exe "%~dp0StartupDoctor.vbs" %1
