@echo off
rem SPDX-License-Identifier: Apache-2.0
rem Portable build: Rust tests, release build of the bridge, copy of the .dll into the add-on folder.
rem Needs cargo on PATH and the Visual Studio build tools.
cd /d "%~dp0surfcore" || exit /b 1
cargo test --release -q || exit /b 1
cd /d "%~dp0surfcore-py" || exit /b 1
cargo build --release || exit /b 1
copy /y "%~dp0surfcore-py\target\release\surfcore_py.dll" "%~dp0blender_addon\surfcore_surfacing\surfcore_py.pyd"
echo === DONE ===
