This is a copy of [Scintilla 4.4.6](https://www.scintilla.org/ScintillaHistory.html#:~:text=Release%204.4.6) used for Pythonwin.

Scintilla's home is <https://www.scintilla.org/>

Only the sources relevant to Scintilla under Pythonwin are included (plus the Scintilla `License.txt` and `README`).\
For the full set of Scintilla sources, including its documentation and companion editor SciTE, see <https://www.scintilla.org/>.

`lexers/LexCaml.cxx` is deliberately removed because of [CVE-2019-16294](https://nvd.nist.gov/vuln/detail/CVE-2019-16294), and Pythonwin doesn't use it.

Notepad++ 7.7 is reported as the fix, but the likely cause (Unicode code points passed to `ctype.h` functions) was only [removed in Lexilla 5.6.0](https://github.com/ScintillaOrg/lexilla/issues/396).

When updating to sources older than [Lexilla 5.6.0](https://www.scintilla.org/LexillaHistory.html), remove it again, along with its entries in `src/Catalogue.cxx`, `win32/scintilla.mak`, `win32/deps.mak` and `win32/nmdeps.mak`. From Lexilla 5.6.0 onwards, it no longer needs to be removed.

When updating the Scintilla source, also update the copyright year in `pythonwin/pywin/framework/app.py` and regenerate `pythonwin/pywin/scintilla/scintillacon.py` by running `nmake /f makefile_pythonwin scintillacon.py`.
(nmake will be found in your VS Build Tools, for instance: `C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Tools\MSVC\14.41.34120\bin\Hostx86\x86\nmake.exe`)
