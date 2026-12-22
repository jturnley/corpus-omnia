@echo off
rem Builds Corpus Omnia's two programs and the mod-manager zip next to them:
rem   dist\Corpus Omnia.exe        the window (both tools and their settings)
rem   dist\corpus-omnia-cli.exe    the command line: every tool and check, printing to the terminal (no Qt inside)
rem A build ships the tool only. Generated heads, corpora and models are personal-use output with no licence to
rem distribute; agents and scripts must never add them to the zip or a release (AGENTS.md).
rem Needs: python -m venv .buildvenv, then .buildvenv\Scripts\python -m pip install -r requirements.txt pyinstaller==6.22.3
rem PyNifly (third_party\pynifly, GPLv3) is bundled as data and imported from the unpack folder at run time.
rem Arguments are passed to package.py (--force replaces a zip of the same version).
rem Every test runs first; the build stops at the first one that fails, so a release never ships failing tests.
cd /d "%~dp0"
set PY=python
if exist "%~dp0.buildvenv\Scripts\python.exe" set PY="%~dp0.buildvenv\Scripts\python.exe"
echo Running the tests...
for %%T in (tests\test_*.py) do (
  %PY% -I "%%T" >nul 2>"%TEMP%\corpus_omnia_test.err" || (
    echo.
    echo FAILED: %%T
    type "%TEMP%\corpus_omnia_test.err"
    echo Build stopped: fix the failing test first.
    exit /b 1
  )
)
echo All tests passed.
set COMMON=--noconfirm --onefile --workpath build --distpath dist --specpath build ^
  --add-data "%~dp0third_party\pynifly;third_party\pynifly" --icon "%~dp0ui\assets\corpus_omnia.ico" ^
  --collect-submodules hph_male_plus --collect-submodules integrum --collect-submodules translatum ^
  --hidden-import omnia_cli --hidden-import corpus_renovatum --hidden-import corpus_integrum --hidden-import corpus_translatum --hidden-import detect ^
  --hidden-import gamelocate --hidden-import scipy.spatial --hidden-import scipy.linalg ^
  --hidden-import trimesh.triangles --hidden-import PIL.Image --hidden-import PIL.ImageDraw ^
  --hidden-import ctypes --hidden-import dataclasses --hidden-import enum --hidden-import typing ^
  --hidden-import json --hidden-import logging --hidden-import xml.etree.ElementTree --hidden-import hashlib ^
  --hidden-import struct --hidden-import math --hidden-import lz4.frame --hidden-import copy ^
  --hidden-import shutil --hidden-import subprocess --hidden-import tempfile --hidden-import sqlite3 ^
  --hidden-import tomllib --hidden-import neckseam --hidden-import skinbright --hidden-import skinout --hidden-import ddsblocks --hidden-import scipy.ndimage ^
  --exclude-module matplotlib --exclude-module PyQt5 --exclude-module PyQt6 --exclude-module tkinter ^
  --exclude-module IPython
%PY% -m PyInstaller %COMMON% --windowed --name "Corpus Omnia" ^
  --add-data "%~dp0ui\assets;ui\assets" --collect-submodules ui ^
  gui.py
if errorlevel 1 exit /b 1
%PY% -m PyInstaller %COMMON% --console --name "corpus-omnia-cli" ^
  --exclude-module PySide6 --exclude-module shiboken6 --exclude-module ui ^
  corpus_omnia_cli.py
if errorlevel 1 exit /b 1
%PY% package.py %*
