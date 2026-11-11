@echo off
chcp 65001 >nul
node "%~dp0bootstrap.mjs" %*
if errorlevel 1 pause
