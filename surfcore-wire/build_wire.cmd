@echo off
rem SPDX-License-Identifier: Apache-2.0
rem Builds surfcore_wire.exe against the OpenModel headers and import library of an installed Alias
rem (ALIAS_LOCATION; nothing of Autodesk's is copied into the program, libalias_api.dll is loaded at run time).
setlocal
cd /d "%~dp0"
if not defined ALIAS_LOCATION set "ALIAS_LOCATION=C:\Program Files\Autodesk\AliasLearningEdition2027.1"
if not defined VCVARS set "VCVARS=C:\Program Files (x86)\Microsoft Visual Studio\2019\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
call "%VCVARS%" >nul || exit /b 1
if not exist build mkdir build
rem /Brepro: no time stamp; no /DEBUG: no path of this machine in the program
cl /nologo /std:c++17 /O2 /EHsc /MD /W3 /wd4996 /D_CRT_SECURE_NO_WARNINGS /I"%ALIAS_LOCATION%\ODS\Common\include" ^
   /Fobuild\ /Febuild\surfcore_wire.exe surfcore_wire.cpp ^
   /link /nologo /Brepro /SUBSYSTEM:CONSOLE /STACK:0xa00000 /LIBPATH:"%ALIAS_LOCATION%\lib" libalias_api.lib || exit /b 1
copy /y build\surfcore_wire.exe ..\blender_addon\surfcore_surfacing\surfcore_wire.exe >nul || exit /b 1
echo === DONE ===
