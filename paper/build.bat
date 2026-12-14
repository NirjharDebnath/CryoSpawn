@echo off
rem Build main.pdf from main.tex and references.bib.
setlocal
cd /d "%~dp0"

for %%T in (pdflatex bibtex) do (
    where %%T >nul 2>nul || (
        echo %%T not found. Install MiKTeX or TeX Live, then run this script again.
        goto :fail
    )
)

if not exist build mkdir build
copy /y references.bib build\ >nul || goto :fail
copy /y IEEEtran.bst build\ >nul || goto :fail

call :latex || goto :fail
pushd build
bibtex main >nul
if errorlevel 1 (
    popd
    echo BibTeX failed. Read paper\build\main.blg.
    goto :fail
)
popd
call :latex || goto :fail
call :latex || goto :fail

copy /y build\main.pdf main.pdf >nul || (
    echo Cannot write main.pdf. Close the program that has it open.
    goto :fail
)
rmdir /s /q build
echo Done: paper\main.pdf
exit /b 0

:latex
pdflatex -interaction=nonstopmode -halt-on-error -output-directory=build main.tex >nul
if errorlevel 1 (
    echo LaTeX failed. Read paper\build\main.log.
    exit /b 1
)
exit /b 0

:fail
pause
exit /b 1
