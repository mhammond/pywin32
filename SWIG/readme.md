# SWIG support files for pywin32

pywin32 uses [SWIG](https://www.swig.org) to generate some of its extension modules (`win32file`, `win32gui`, `win32security`, etc.) and the MAPI/ADSI COM interface types. SWIG itself is a build requirement (see `pyproject.toml`), installed from
[PyPI](https://pypi.org/project/swig/).

This directory holds the SWIG library files specific to pywin32. They are passed to SWIG with `-I`:

- `pywintypes.i` / `pywin32.i`: Typemaps for the types in `pywintypes`, like `PyHANDLE`.
- `pythoncom.i`: Typemaps for COM types, like `HRESULT` and interface pointers.
- `typemaps.i`: SWIG 1.1's `INPUT`/`OUTPUT`/`BOTH` typemaps, used instead of SWIG's own. See `Copyright` for its license.

Our `.i` files still use SWIG 1.1 syntax, which SWIG 3 supports but which was removed in SWIG 4: \
language-specific `%typemap(python,...)`, `$source`/`$target`, `%typemap(ignore)`, `%typemap(except)`, `%name`.

## COM interface types

We used to vendor a patched SWIG 1.1, with a `-pythoncom` option to generate COM interface types. `setup.py`'s `_make_swig_com_class` now does the same from SWIG's regular output, for the `.i` files listed in its `swig_interface_parents`.
