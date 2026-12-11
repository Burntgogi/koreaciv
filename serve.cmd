@echo off
echo http://127.0.0.1:8000/  (koreaciv)
echo http://127.0.0.1:8000/yeojido/  (sinyeojido)
python -m http.server 8000 --bind 127.0.0.1 --directory "%~dp0site"
