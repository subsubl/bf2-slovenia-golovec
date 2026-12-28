@echo off
REM Compile pre-generated GTSData\output\{infantry,vehicle}.obj into binary BF2
REM AIPathFinding\{Infantry,Vehicle}.{qtr,clb} files using BF2's NavMesh tool.
REM
REM Prerequisites (Windows or Wine):
REM   1. Copy this GTSData folder into:
REM        <BF2>\mods\bf2\Levels\slovenia_golovec_v2\GTSData\
REM   2. Ensure NavMesh\navmesh.exe (from BF2 Editor) is on your PATH or set NAVMESH_EXE below.
REM   3. Run this script from <BF2>\mods\bf2\Levels\slovenia_golovec_v2\GTSData\
REM      and then repack AIPathFinding\ into server.zip.

set LEVEL_DIR=%~dp0..
if "%NAVMESH_EXE%"=="" set NAVMESH_EXE=navmesh.exe

echo Compiling Infantry and Vehicle navmeshes for slovenia_golovec_v2...
"%NAVMESH_EXE%" -dir "%LEVEL_DIR%" -cmd compile
if errorlevel 1 (
    echo ERROR: navmesh.exe failed. Verify BF2 Editor NavMesh tools are installed.
    exit /b 1
)
echo Done. Repack %LEVEL_DIR%\AIPathFinding\ into server.zip.
