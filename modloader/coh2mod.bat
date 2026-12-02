@echo off
rem coh2mod build <project> | preview <project> | dump <blueprint> | new <project> <id>
set "PYTHONPATH=%~dp0;%PYTHONPATH%"
python -m coh2mod %*
