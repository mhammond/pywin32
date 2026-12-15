"""This is a distutils setup-script for the pywin32 extensions.

The canonical source of truth for supported versions and build environments
is [the GitHub CI](https://github.com/mhammond/pywin32/tree/main/.github/workflows).

To build and install locally for testing etc, you need a build environment
which is capable of building the version of Python you are targeting, then:
  pip install . -v

For a debug (_d) version, you need a local debug build of Python, but must use
the release version executable for the build. eg:
  pip install . -v --config-setting=--build-option="build --debug"

Cross-compilation from x86 to ARM is well supported (assuming installed vs tools etc) - eg:
  python -m build --wheel --config-setting=--build-option="build_ext --plat-name=win-arm64 build --plat-name=win-arm64 bdist_wheel --plat-name=win-arm64"

Some modules require special SDKs or toolkits to build (eg, ATL/MFC), which
often aren't available in all environments. The build process treats them as optional -
instead of a failing, it will report what was skipped, and why. See also
build_env.md, which is getting out of date but might help getting everything
required for an official build - see README.md for that process.

Originally by Thomas Heller, started in 2000 or so.
"""

from __future__ import annotations

import logging
import os
import platform
import re
import shutil
import subprocess
import sys
from abc import abstractmethod
from collections.abc import Iterable, Iterator, Sequence
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait
from functools import cached_property
from itertools import chain, dropwhile, takewhile
from pathlib import Path
from setuptools import Extension, setup
from setuptools.command.build import build
from setuptools.modified import newer_group
from tempfile import gettempdir
from typing import TYPE_CHECKING

import swig

# We must import from distutils directly at runtime
# But this prevents typing issues across Python 3.11-3.12
if TYPE_CHECKING:
    from setuptools._distutils import ccompiler
    from setuptools._distutils._msvccompiler import MSVCCompiler
    from setuptools._distutils.command.install_data import install_data
    from setuptools._distutils.compilers.C.cygwin import (  # type: ignore[import-not-found, unused-ignore] # Diff type from types-setuptools on Python 3.9
        Compiler as CygwinCompiler,
        MinGW32Compiler,
    )
    from setuptools._distutils.compilers.C.errors import CompileError
    from setuptools._distutils.errors import DistutilsExecError

    from typing_extensions import TypeAlias
else:
    from distutils import ccompiler
    from distutils._msvccompiler import MSVCCompiler
    from distutils.command.install_data import install_data
    from distutils.compilers.C.cygwin import Compiler as CygwinCompiler, MinGW32Compiler
    from distutils.compilers.C.errors import CompileError
    from distutils.errors import DistutilsExecError

is_mingw = "MSC" not in sys.version


def my_new_compiler(**kw):
    if is_mingw:
        return MyCygwinCompiler()
    if "compiler" in kw and kw["compiler"] in (None, "msvc"):
        return MyMSVCCompiler()
    return orig_new_compiler(**kw)


# No way to cleanly wedge our compiler sub-class in.
orig_new_compiler = ccompiler.new_compiler
ccompiler.new_compiler = my_new_compiler  # type: ignore[assignment] # Assuming the caller will always use only kwargs


# This import has to be delayed to AFTER the compiler hack
from setuptools.command.build_ext import build_ext  # noqa: E402

build_id = "312.1"  # may optionally include a ".{patchno}" suffix.
build_id_patch = build_id
if not "." in build_id_patch:
    build_id_patch += ".0"
pywin32_version = "%d.%d.%s" % (
    sys.version_info.major,
    sys.version_info.minor,
    build_id_patch,
)
print("Building pywin32", pywin32_version)

this_file = os.path.abspath(__file__)
# We get upset if the cwd is not our source dir, but it is a PITA to
# insist people manually CD there first!
if os.path.dirname(this_file):
    os.chdir(os.path.dirname(this_file))

version_file_path = Path(gettempdir(), "pywin32.version.txt")
scintilla_licence_path = Path(gettempdir(), "Scintilla-License.txt")
mapi_stubs_licence_path = Path(gettempdir(), "MAPIStubLibrary-License.txt")


def remove_manifest_flags(ldflags: list[str]):
    ldflags[:] = [ldflag for ldflag in ldflags if not ldflag.startswith("/MANIFEST")]


class WinExt(Extension):
    # Base class for all win32 extensions, with some predefined
    # library and include dirs, and predefined windows libraries.
    # Additionally a method to parse .def files into lists of exported
    # symbols, and to read
    def __init__(
        self,
        name,
        sources,
        include_dirs=[],
        define_macros=None,
        undef_macros=None,
        library_dirs=[],
        libraries="",
        runtime_library_dirs=None,
        extra_objects=None,
        extra_compile_args=None,
        extra_link_args=None,
        export_symbols=None,
        export_symbol_file=None,
        is_regular_dll=False,  # regular Windows DLL?
        # list of headers which may not be installed forcing us to
        # skip this extension
        optional_headers=[],
        depends=None,
        implib_name=None,
        delay_load_libraries="",
    ):
        include_dirs = ["com/win32com/src/include", "win32/src"] + include_dirs
        libraries = libraries.split()
        self.delay_load_libraries = delay_load_libraries.split()
        libraries.extend(self.delay_load_libraries)

        extra_link_args = extra_link_args or []
        if export_symbol_file and not is_mingw:
            extra_link_args.append("/DEF:" + export_symbol_file)

        define_macros = define_macros or []
        define_macros.extend(
            (
                ("_CRT_SECURE_NO_WARNINGS", None),
                # CRYPT_DECRYPT_MESSAGE_PARA.dwflags is in an ifdef for some unknown reason
                # See GitHub PR #1444 for more details...
                ("CRYPT_DECRYPT_MESSAGE_PARA_HAS_EXTRA_FIELDS", None),
                # Minimum Windows version supported (Windows 7)
                # https://learn.microsoft.com/en-us/cpp/porting/modifying-winver-and-win32-winnt
                # Technically official Python 3.9 builds require at least Windows 8.1, but we had no reason to bump this
                ("_WIN32_WINNT", hex(0x0601)),
                ("WINVER", hex(0x0601)),
                # Always Unicode since Python 3
                ("UNICODE", None),
                ("_UNICODE", None),
            )
        )

        # MinGW doesn't define these.
        if is_mingw:
            # Required for Windows-specific Python C API
            # Like PyUnicode_DecodeMBCS and PyUnicode_AsMBCSString
            define_macros.append(("MS_WINDOWS", None))
            # Extra compile args (mapi, pythoncom & win32ui)
            if "AMD64" in sys.version:
                define_macros.extend((("_M_X64", None), ("_AMD64_", None)))
            elif "ARM64" in sys.version:
                define_macros.extend((("_M_ARM64", None), ("_ARM64_", None)))
            else:
                define_macros.extend((("_M_IX86", None), ("_X86_", None)))
        self.optional_headers = optional_headers
        self.is_regular_dll = is_regular_dll
        self.implib_name = implib_name
        super().__init__(
            name,
            sources,
            include_dirs,
            define_macros,
            undef_macros,
            library_dirs,
            libraries,
            runtime_library_dirs,
            extra_objects,
            extra_compile_args,
            extra_link_args,
            export_symbols,
            depends=depends,
        )

    def finalize_options(self, build_ext):
        # distutils doesn't define this function for an Extension - it is
        # our own invention, and called just before the extension is built.
        if not is_mingw:
            # like Python, always use debug info, even in release builds
            # (note the compiler doesn't include debug info, so you only get
            # basic info - but it's better than nothing!)
            # For now use the temp dir - later we may package them, so should
            # maybe move them next to the output file.
            pch_dir = os.path.join(build_ext.build_temp)
            if not build_ext.debug:
                self.extra_compile_args.append("/Zi")
            self.extra_compile_args.append(f"/Fd{pch_dir}\\{self.name}_vc.pdb")
            self.extra_link_args.append("/DEBUG")
            self.extra_link_args.append(f"/PDB:{pch_dir}\\{self.name}.pdb")

            # Enable unwind semantics - some stuff needs it and I can't see it hurting
            self.extra_compile_args.append("/EHsc")

            if self.delay_load_libraries:
                self.libraries.append("delayimp")
                for delay_lib in self.delay_load_libraries:
                    self.extra_link_args.append(f"/delayload:{delay_lib}.dll")

            # If someone needs a specially named implib created, handle that
            if self.implib_name:
                implib = os.path.join(build_ext.build_temp, self.implib_name)
                suffix = "_d" if build_ext.debug else ""
                self.extra_link_args.append(f"/IMPLIB:{implib}{suffix}.lib")
        else:
            # Set our C++ standard
            self.extra_compile_args.append("-std=c++17")
            # More lenient about non-standard C++ code as this project was based on MSVC
            self.extra_compile_args.append("-fpermissive")
            # Enables MS-specific syntax and MS-specific idioms: namely anonymous structs/unions which C++ lacks
            self.extra_compile_args.append("-fms-extensions")

            # If someone needs a specially named implib created, handle that.
            if self.implib_name:
                implib = os.path.join(build_ext.build_temp, self.implib_name)
                suffix = "_d" if build_ext.debug else ""
                # We always use a .lib extension (even on MinGW, where ld accepts
                # any name) so the import libraries match the names expected by
                # clib_files below and the #pragma comment(lib, ...) directives.
                self.extra_link_args.append(f"-Wl,--out-implib,{implib}{suffix}.lib")

        # Link pywin32's own import libraries. MSVC also resolves these via the
        # #pragma comment(lib, ...) in PyWinTypes.h/PythonCOM.h, so
        # listing them is redundant there but harmless; GCC ignores the pragmas.
        #
        # pywintypes is used by virtually every extension (PyWinTypes.h).
        # pythoncom is added by WinExt_win32com.
        # Each library built before its consumers (see the ext_modules ordering).
        macros = {name for name, _ in self.define_macros}
        if "BUILD_PYWINTYPES" not in macros:
            suffix = "_d" if build_ext.debug else ""
            self.libraries.append(f"pywintypes{suffix}")

    @abstractmethod
    def get_pywin32_dir(self) -> str:
        raise NotImplementedError


class WinExt_pythonwin(WinExt):
    def __init__(self, name, **kw):
        kw.setdefault("define_macros", []).extend(
            [("_AFXDLL", None), ("_AFXEXT", None)]
        )
        super().__init__(name, **kw)

    def get_pywin32_dir(self):
        return "pythonwin"


class WinExt_pythonwin_subsys_win(WinExt_pythonwin):
    def finalize_options(self, build_ext):
        WinExt_pythonwin.finalize_options(self, build_ext)

        if is_mingw:
            self.extra_link_args.append("-mwindows")
        else:
            self.extra_link_args.append("/SUBSYSTEM:WINDOWS")

            # Unicode, Windows executables seem to need this magic:
            self.extra_link_args.append("/ENTRY:wWinMainCRTStartup")


class WinExt_win32(WinExt):
    def get_pywin32_dir(self):
        return "win32"


class WinExt_ISAPI(WinExt):
    def get_pywin32_dir(self):
        return "isapi"


# Note this is used only for "win32com extensions", not pythoncom
# itself - thus, output is "win32comext"
class WinExt_win32com(WinExt):
    def finalize_options(self, build_ext):
        super().finalize_options(build_ext)
        suffix = "_d" if build_ext.debug else ""
        self.libraries += ["oleaut32", "ole32", "uuid", f"pythoncom{suffix}"]

    def get_pywin32_dir(self):
        return "win32comext/" + self.name


class WinExt_win32com_mapi(WinExt_win32com):
    def __init__(self, name, **kw):
        libs = kw.get("libraries", "")
        # The stand-alone exchange SDK has these libs
        # Additional utility functions are only available for 32-bit builds.
        if not platform.machine() in ("AMD64", "ARM64", "x86_64"):
            libs += " version user32 advapi32 Ex2KSdk sadapi netapi32"
        kw["libraries"] = libs
        super().__init__(name, **kw)

    def get_pywin32_dir(self):
        # 'win32com.mapi.exchange' is currently the only
        # one with this special requirement
        return "win32comext/mapi"


# A hacky extension class for pywintypesXX.dll and pythoncomXX.dll
class WinExt_system32(WinExt):
    def get_pywin32_dir(self):
        return "pywin32_system32"


class WinExt_pythonservice(WinExt):
    # special handling because it's a "console" exe.
    def finalize_options(self, build_ext):
        WinExt.finalize_options(self, build_ext)

        if is_mingw:
            self.extra_link_args.append("-mconsole")
            self.extra_link_args.append("-municode")
        else:
            self.extra_link_args.append("/SUBSYSTEM:CONSOLE")

    # pythonservice.exe goes in win32, where it doesn't actually work, but
    # win32serviceutil manages to copy it to where it does.
    def get_pywin32_dir(self):
        return "win32"


################################################################
# Extensions to the distutils commands.


class my_build(build):
    def run(self) -> None:
        super().run()
        version_file_path.write_text(f"{build_id}\n")
        shutil.copyfile("pythonwin/Scintilla/License.txt", scintilla_licence_path)
        shutil.copyfile(
            "com/win32comext/mapi/src/MAPIStubLibrary/LICENSE", mapi_stubs_licence_path
        )


class my_build_ext(build_ext):
    compiler: ccompiler.CCompiler
    extensions: list[WinExt]

    def finalize_options(self) -> None:
        super().finalize_options()

        self.plat_dir = {
            "win-amd64": "x64",
            "win-arm64": "arm64",
        }.get(self.plat_name, "x86")

        # The pywintypes library is created in the build_temp
        # directory, so we need to add this to library_dirs
        self.library_dirs.append(self.build_temp)
        if is_mingw:
            self.libraries.append("stdc++")
            # When cross-compiling from another OS, distutils doesn't link
            # libpython, so link it from the Windows Python lib dir passed through env
            if win_python_lib := os.environ.get("WIN_PYTHON_LIB"):
                self.library_dirs.insert(0, win_python_lib)
                pyver = f"{sys.version_info.major}.{sys.version_info.minor}"
                self.libraries.append(f"python{pyver}")

        self.excluded_extensions: list[tuple[WinExt, str]] = []
        """List of excluded extensions and their reason"""
        self.swig_opts.append("-c++")

    @cached_property
    def _gcc_include_dirs(self) -> list[str]:
        """Query gcc's built-in include search paths.

        Cached: the compiler doesn't change during a build,
        this saves on process spawn, and parsing on non-MSVC, once per extension.
        """
        # MSVC's cc is a cl.exe path, which shlex.split would mangle
        if self.compiler.compiler_type == "msvc":
            return []
        cc = getattr(self.compiler, "cc", "")
        if not cc:
            return []
        import shlex

        try:
            output = subprocess.check_output(
                # CC may carry flags (e.g. "ccache gcc" or "gcc -nostdinc ...")
                [*shlex.split(cc), "-xc", "-E", "-", "-v"],
                input=b"",
                stderr=subprocess.STDOUT,
            ).decode(errors="replace")
        except subprocess.CalledProcessError:
            return []  # probably wasn't gcc
        # All lines between the start and end markers will be include directories
        dirs: Iterator[str] = dropwhile(
            lambda line: line != "#include <...> search starts here:",
            output.splitlines(),
        )
        next(dirs)
        dirs = takewhile(lambda line: line != "End of search list.", dirs)
        return [os.path.normpath(line.strip()) for line in dirs]

    def _why_cant_build_extension(self, ext):
        """Return None, or a reason it can't be built."""
        include_dirs = (
            self.compiler.include_dirs
            + os.environ.get("INCLUDE", "").split(os.pathsep)  # MSVC INCLUDE Env
            + self._gcc_include_dirs
        )

        for h in ext.optional_headers:
            for d in include_dirs:
                if os.path.isfile(os.path.join(d, h)):
                    break
            else:
                logging.debug("Header '%s' not found in %s", h, include_dirs)
                return f"The header '{h}' can not be located."

        if not is_mingw:
            look_dirs = (
                self.compiler.library_dirs
                + os.environ.get("LIB", "").split(os.pathsep)
                + ext.library_dirs
            )
            patched_libs = []
            for lib in ext.libraries:
                lib_lower = lib.lower()
                if lib_lower in self.found_libraries:
                    found = self.found_libraries[lib_lower]
                else:
                    found = self.compiler.find_library_file(look_dirs, lib, self.debug)
                    if not found:
                        logging.debug("Lib '%s' not found in %s", lib, look_dirs)
                        return f"No library '{lib}'"
                    self.found_libraries[lib_lower] = found
                patched_libs.append(os.path.splitext(os.path.basename(found))[0])

            # We update the .libraries list with the resolved library name.
            # This is really only so "_d" works.
            ext.libraries = patched_libs
        return None  # no reason - it can be built!

    def _build_scintilla(self):
        scintilla_path = "pythonwin/Scintilla"
        makefile = "makefile_pythonwin"
        makeargs = []

        if self.debug:
            makeargs.append("DEBUG=1")
        if not self.verbose:
            makeargs.append("/C")  # nmake: /C Suppress output messages
            makeargs.append("QUIET=1")
        # We build the DLL into our own temp directory, then copy it to the
        # real directory - this avoids the generated .lib/.exp
        build_temp = os.path.abspath(os.path.join(self.build_temp, "scintilla"))
        self.mkpath(build_temp)
        # Use short-names, as the scintilla makefiles barf with spaces.
        if " " in build_temp:
            # ack - can't use win32api!!!  This is the best I could come up
            # with:
            # C:\>for %I in ("C:\Program Files",) do @echo %~sI
            # C:\PROGRA~1
            cs = os.environ.get("comspec", "cmd.exe")
            cmd = f'{cs} /c for %I in ("{build_temp}",) do @echo %~sI'
            build_temp = os.popen(cmd).read().strip()
            assert os.path.isdir(build_temp), build_temp
        makeargs.append(f"SUB_DIR_O={build_temp}")
        makeargs.append(f"SUB_DIR_BIN={build_temp}")

        nmake = "nmake.exe"
        # Attempt to resolve nmake to the same one that our compiler object
        # would use. compiler.spawn() ought to do this, but it does not search
        # its own PATH value for the initial command. It does, however, set it
        # correctly for any subsequent commands.
        try:
            for p in self.compiler._paths.split(os.pathsep):
                if os.path.isfile(os.path.join(p, nmake)):
                    nmake = os.path.join(p, nmake)
                    break
        except (AttributeError, TypeError):
            pass

        cwd = os.getcwd()
        old_env = os.environ.copy()
        os.environ["INCLUDE"] = os.pathsep.join(self.compiler.include_dirs)
        os.environ["LIB"] = os.pathsep.join(self.compiler.library_dirs)
        os.chdir(scintilla_path)
        try:
            cmd = [nmake, "/nologo", "/f", makefile] + makeargs
            self.compiler.spawn(cmd)
        finally:
            os.chdir(cwd)
            os.environ["INCLUDE"] = old_env.get("INCLUDE", "")
            os.environ["LIB"] = old_env.get("LIB", "")

        # The DLL goes in the pythonwin directory.
        if self.debug:
            base_name = "scintilla_d.dll"
        else:
            base_name = "scintilla.dll"
        self.copy_file(
            os.path.join(self.build_temp, "scintilla", base_name),
            os.path.join(self.build_lib, "pythonwin"),
        )

    def _verstamp(self, filename):
        """
        Stamp the version of the built target.
        Do this externally to avoid suddenly dragging in the
        modules needed by this process.
        """
        # Verstamping relies on Windows runtime, don't attempt if cross-compiling
        # from another OS. Non-Windows builds are never official anyway
        if sys.platform == "win32":
            self.spawn(
                [
                    sys.executable,
                    Path(__file__).parent / "win32" / "Lib" / "win32verstamp.py",
                    f"--version={pywin32_version}",
                    "--comments=https://github.com/mhammond/pywin32",
                    f"--original-filename={os.path.basename(filename)}",
                    "--product=PyWin32",
                    "--quiet" if "-v" not in sys.argv else "",
                    filename,
                ]
            )

    def build_extensions(self):
        # First, sanity-check the 'extensions' list
        self.check_extensions_list(self.extensions)

        self.found_libraries = {}

        if isinstance(self.compiler, MSVCCompiler) and not self.compiler.initialized:
            self.compiler.initialize()

        # XXX this distutils class var peek hack should become obsolete
        # (silently) when https://github.com/pypa/distutils/pull/172 is
        # resolved.
        # _why_cant_build_extension() and _build_scintilla() at least need
        # complete VC+SDK inspectable inc / lib dirs.
        classincs = getattr(self.compiler.__class__, "include_dirs", [])
        if classincs:
            print("-- distutils hack to expose all include & lib dirs")
            print("-- orig compiler.include_dirs:", self.compiler.include_dirs)
            print("-- orig compiler.library_dirs:", self.compiler.library_dirs)
            self.compiler.include_dirs += classincs
            self.compiler.__class__.include_dirs = []
            classlibs = getattr(self.compiler.__class__, "library_dirs", [])
            self.compiler.library_dirs += classlibs
            self.compiler.__class__.library_dirs = []
        else:
            print("-- FIX ME ! distutils may expose complete inc/lib dirs again")

        # Here we hack a "pywin32" directory (one of 'win32', 'win32com',
        # 'pythonwin' etc), as distutils doesn't seem to like the concept
        # of multiple top-level directories.
        assert self.package is None

        if self.compiler.compiler_type == "msvc":
            # We provide our own manifest, so pass in "/MANIFEST:NO",
            # then remove "/MANIFESTFILE:", "/MANIFEST:EMBED", and "/MANIFESTUAC:"
            # to avoid LNK4075 warning spam
            for ext in self.extensions:
                remove_manifest_flags(ext.extra_link_args)
                ext.extra_link_args.append("/MANIFEST:NO")
            remove_manifest_flags(self.compiler.ldflags_exe)
            remove_manifest_flags(self.compiler.ldflags_exe_debug)
            remove_manifest_flags(self.compiler.ldflags_shared)
            remove_manifest_flags(self.compiler.ldflags_shared_debug)
        else:
            # When cross-compiling from another OS, distutils adds the host
            # Python include dir. Put the Windows Python include dir first so
            # its Python.h and pyconfig.h shadow the host ones.
            if win_python_inc := os.environ.get("WIN_PYTHON_INC"):
                self.compiler.include_dirs.insert(0, win_python_inc)

        for ext in self.extensions:
            if not isinstance(ext, WinExt):
                raise RuntimeError("Not a win32 package!")
            self.package = ext.get_pywin32_dir()
            self.build_extension(ext)

        for ext in W32_exe_files:
            self.package = ext.get_pywin32_dir()
            ext.finalize_options(self)
            why = self._why_cant_build_extension(ext)
            if why is not None:
                self.excluded_extensions.append((ext, why))
                assert why, "please give a reason, or None"
                print(f"Skipping {ext.name}: {why}")
                continue
            self.build_exefile(ext)

            # If Pythonwin can't be built, then no need to build scintilla either
            if ext.name == "Pythonwin":
                # Not sure how to make this completely generic,
                # and there is no need at this stage.
                self._build_scintilla()

        # Error when too many skips
        if len(self.excluded_extensions) > 0.3 * (
            len(self.extensions) + len(W32_exe_files)
        ):
            print("-- compiler.include_dirs:", self.compiler.include_dirs)
            print("-- compiler.library_dirs:", self.compiler.library_dirs)
            raise RuntimeError("Too many extensions skipped, check build environment")

        # Copy cpp lib files needed to create Python COM extensions
        clib_files = (
            ["win32", "pywintypes%s.lib"],
            ["win32com", "pythoncom%s.lib"],
            ["win32com", "axscript%s.lib"],
        )
        for clib_file in clib_files:
            target_dir = os.path.join(self.build_lib, clib_file[0], "libs")
            if not os.path.exists(target_dir):
                self.mkpath(target_dir)
            suffix = "_d" if self.debug else ""
            fname = clib_file[1] % suffix
            self.copy_file(os.path.join(self.build_temp, fname), target_dir)

        # Finally find and copy the MFC redistributable DLLs.
        # This is only available from the Visual Studio Installer.
        # Skip if Pythonwin was also skipped.
        win32ui_ext = pythonwin_extensions[0]
        if not any(win32ui_ext is ext for ext, why in self.excluded_extensions):
            vc_path = next(p for p in Path(self.compiler.cc).parents if p.name == "VC")
            msvc_version = next(
                p for p in Path(self.compiler.cc).parents if p.parent.name == "MSVC"
            ).name
            # Only mfcNNNu DLL is required (mfcmNNNX is Windows Forms, rest is ANSI)
            # prefer corresponding version but accept different version
            redist_globs = [
                f"Redist/MSVC/{msvc_version}/{self.plat_dir}/Microsoft.*.MFC/mfc140u.dll",
                f"Redist/MSVC/*/{self.plat_dir}/Microsoft.*.MFC/mfc140u.dll",
            ]

            mfc_dll = next(chain.from_iterable(map(vc_path.glob, redist_globs)), None)
            if not mfc_dll:
                raise RuntimeError(
                    f"MFC redist DLLs not found like '{vc_path / redist_globs[-1]}'!"
                )

            target_dir = os.path.join(self.build_lib, win32ui_ext.get_pywin32_dir())
            self.copy_file(mfc_dll, target_dir)

    def build_exefile(self, ext):
        suffix = "_d" if self.debug else ""
        logging.info("building exe '%s'", ext.name)
        full_name = os.path.join(
            self.build_lib, ext.get_pywin32_dir(), f"{ext.name}{suffix}.exe"
        )

        sources = list(ext.sources)
        depends = sources + ext.depends
        # unclear why we need to check this!?
        if not (self.force or newer_group(depends, full_name, "newer")):
            logging.debug("skipping '%s' executable (up-to-date)", ext.name)
            return
        else:
            logging.info("building '%s' executable", ext.name)

        objects = self.compiler.compile(
            sources,
            output_dir=os.path.join(self.build_temp, ext.name),
            macros=ext.define_macros,
            include_dirs=ext.include_dirs,
            debug=self.debug,
            extra_postargs=ext.extra_compile_args,
            depends=ext.depends,
        )

        self.compiler.link(
            "executable",
            objects,
            full_name,
            libraries=self.get_libraries(ext),
            library_dirs=ext.library_dirs,
            runtime_library_dirs=ext.runtime_library_dirs,
            extra_postargs=ext.extra_link_args,
            debug=self.debug,
            build_temp=self.build_temp,
        )

        self._verstamp(full_name)

    def build_extension(self, ext: WinExt) -> None:
        # Some of these extensions are difficult to build, requiring various
        # hard-to-track libraries (eg, ATL/MFC, etc).  So we
        # check the extension list for the extra libraries explicitly
        # listed.  We then search for this library the same way the C
        # compiler would - if we can't find a library, we exclude the
        # extension from the build.
        # Note we can't do this in advance, as some of the .lib files
        # we depend on may be built as part of the process - thus we can
        # only check an extension's lib files as we are building it.
        why = self._why_cant_build_extension(ext)
        if why is not None:
            assert why, "please give a reason, or None"
            self.excluded_extensions.append((ext, why))
            print(f"Skipping {ext.name}: {why}")
            return

        ext.finalize_options(self)

        # ensure the SWIG .i files are treated as dependencies.
        if any(os.fspath(source).endswith(".i") for source in ext.sources):
            ext.depends.extend(SWIG_LIB_DEPS)

        # some source files are compiled for different extensions
        # with special defines. So we cannot use a shared
        # directory for objects, we must use a special one for each extension.
        old_build_temp = self.build_temp

        try:
            build_ext.build_extension(self, ext)
            self._verstamp(self.get_ext_fullpath(ext.name))
        finally:
            self.build_temp = old_build_temp

    def get_ext_filename(self, name):
        # We need to fixup some target filenames.
        suffix = "_d" if self.debug else ""
        if name in ["pywintypes", "pythoncom"]:
            ver = f"{sys.version_info.major}{sys.version_info.minor}"
            return f"{name}{ver}{suffix}.dll"
        if name in ["perfmondata", "PyISAPI_loader"]:
            return f"{name}{suffix}.dll"
        # everything else a .pyd - calling base-class might give us a more
        # complicated name, so return a simple one.
        return f"{name}{suffix}.pyd"

    def get_export_symbols(self, ext):
        if ext.is_regular_dll:
            return ext.export_symbols
        return build_ext.get_export_symbols(self, ext)

    def swig_sources(self, sources: Iterable[str], ext: WinExt) -> list[str]:
        new_sources = []
        swig_sources = []
        swig_targets = {}
        # XXX this drops generated C/C++ files into the source tree, which
        # is fine for developers who want to distribute the generated
        # source -- but there should be an option to put SWIG output in
        # the temp dir.
        # Adding py3k to the mix means we *really* need to move to generating
        # to the temp dir...
        target_ext = ".cpp"
        for source in sources:
            (base, sext) = os.path.splitext(source)
            if sext == ".i":  # SWIG interface file
                if os.path.split(base)[1] in swig_include_files:
                    continue
                swig_sources.append(source)
                # Patch up the filenames for various special cases...
                if os.path.basename(base) in swig_interface_parents:
                    swig_targets[source] = base + target_ext
                else:
                    new_target = f"{base}_swig{target_ext}"
                    new_sources.append(new_target)
                    swig_targets[source] = new_target
            else:
                new_sources.append(source)

        if not swig_sources:
            return new_sources

        for source in swig_sources:
            swig_cmd = [
                os.path.join(swig.BIN_DIR, "swig"),
                "-python",
                # The extension module is used directly, without a Python proxy module.
                "-noproxy",
                f"-I{SWIG_LIB_DIR}",
                *self.swig_opts,
                *ext.swig_opts,
            ]
            if platform.machine() in ("AMD64", "ARM64", "x86_64"):
                swig_cmd.append("-DSWIG_PY64BIT")
            else:
                swig_cmd.append("-DSWIG_PY32BIT")
            target = swig_targets[source]
            interface_parent = swig_interface_parents.get(
                os.path.basename(os.path.splitext(source)[0]),
                None,  # "normal" swig file - no special win32 issues.
            )
            # This 'newer' check helps Python 2.2 builds, which otherwise
            # *always* regenerate the .cpp files, meaning every future
            # build for any platform sees these as dirty.
            # This could probably go once we generate .cpp into the temp dir.
            fqsource = os.path.abspath(source)
            fqtarget = os.path.abspath(target)
            rebuild = self.force or newer_group([*SWIG_LIB_DEPS, fqsource], fqtarget)

            # can remove once edklib is no longer used for 32-bit builds
            # (see edk-related includes in that file)
            if source == "com/win32comext/mapi/src/exchange.i":
                rebuild = True

            logging.debug("should swig %s->%s=%s", source, target, rebuild)
            if rebuild:
                swig_cmd.extend(["-o", fqtarget, fqsource])
                logging.info("swigging %s to %s", source, target)
                out_dir = os.path.dirname(source)
                cwd = os.getcwd()
                os.chdir(out_dir)
                try:
                    self.spawn(swig_cmd)
                finally:
                    os.chdir(cwd)
                # generating a COM interface class, not a module.
                if interface_parent is not None:
                    try:
                        _make_swig_com_class(
                            Path(fqtarget), interface_parent or "IUnknown"
                        )
                    except BaseException:
                        # Don't leave SWIG's output looking up-to-date, even on keyboard interrupt
                        os.remove(fqtarget)
                        raise
            else:
                logging.info("skipping swig of %s", source)

        return new_sources


def _build_jobs() -> int:
    """How many compiler invocations to run at once.

    Defaults to the number of CPUs. Set env `PYWIN32_BUILD_JOBS=1` to disable.
    Useful to get readable diagnostics out of a failing build,
    or to check whether a problem is caused by building in parallel.
    """
    override = os.environ.get("PYWIN32_BUILD_JOBS")
    if override:
        try:
            return max(1, int(override))
        except ValueError as e:
            raise ValueError(f"{e}. PYWIN32_BUILD_JOBS set to {override!r}")
    if sys.version_info >= (3, 13):
        # Respects affinity masks and PYTHON_CPU_COUNT/-X cpu_count
        return os.process_cpu_count() or 1
    else:
        return os.cpu_count() or 1


if sys.platform == "cygwin":
    BaseCygwinCompiler: TypeAlias = CygwinCompiler
else:
    BaseCygwinCompiler: TypeAlias = MinGW32Compiler
_Macro: TypeAlias = "tuple[str] | tuple[str, str | None]"


class MyCygwinCompiler(BaseCygwinCompiler):
    _resource_extensions = frozenset({".mc", ".rc", ".res"})
    """
    Sources built by windmc/windres rather than by the compiler, and that generate
    files other sources then read (.mc writes a .h). Neither batchable nor
    parallelizable, and must be built before anything that might include them.
    """

    if TYPE_CHECKING:
        # Untyped distutils internals
        def _setup_compile(
            self,
            outdir: str | None,
            macros: list[_Macro] | None,
            incdirs: list[str] | tuple[str, ...] | None,
            sources,
            depends,
            extra,
        ) -> tuple[
            list[_Macro],
            list[str],
            str | list[str],
            list[str],
            dict[str, tuple[str, str]],
        ]: ...
        def _get_cc_args(self, pp_opts, debug, before) -> list[str]: ...

    def compile(
        self,
        sources: Sequence[str | os.PathLike[str]],
        output_dir=None,
        macros=None,
        include_dirs=None,
        debug=False,
        extra_preargs=None,
        extra_postargs=None,
        depends=None,
    ) -> list[str]:
        # Work around python/cpython#80483 / python/cpython#86175
        # it sorts sources but this breaks support for building .mc files etc :(
        # See pypa/setuptools#4986 / pypa/distutils#370 for potential upstream fix.
        # Move .mc files to the start of the list, otherwise keep the same order
        sources = sorted(sources, key=lambda source: Path(source).suffix != ".mc")

        jobs = _build_jobs()
        if jobs == 1:
            # Let distutils run its own serial `for obj in objects` loop.
            return super().compile(  # type: ignore[no-any-return, unused-ignore] # Untyped in types-setuptools on Python 3.9
                sources,
                output_dir=output_dir,
                macros=macros,
                include_dirs=include_dirs,
                debug=debug,
                extra_preargs=extra_preargs,
                extra_postargs=extra_postargs,
                depends=depends,
            )

        # Compile each source, running several compiler processes concurrently.
        # This reimplements Compiler.compile()'s serial `for obj in objects` loop over
        # _compile(). GCC has no equivalent of MSVC's /MP (see MyMSVCCompiler.compile),
        # so the only way to use more than one core is to run more than one process.

        macros, objects, extra_postargs, pp_opts, build = self._setup_compile(
            output_dir, macros, include_dirs, sources, depends, extra_postargs
        )
        cc_args = self._get_cc_args(pp_opts, debug, extra_preargs)

        resources = []
        compilations = []
        for obj in objects:
            try:
                src, ext = build[obj]
            except KeyError:
                continue
            args = (obj, src, ext, cc_args, extra_postargs, pp_opts)
            if ext in self._resource_extensions:
                resources.append(args)
            else:
                compilations.append(args)

        for args in resources:
            self._compile(*args)

        # Safe to run concurrently: every gcc writes only its own `-o <obj>`,
        # there is no shared debugging info (pdb) to serialize on (that's MSVC concern),
        # and _compile() only reads self.
        pool = ThreadPoolExecutor(jobs)
        try:
            futures = [pool.submit(self._compile, *args) for args in compilations]
            # Awaiting each in turn would sit on a slow early source long after a
            # later one already failed. Only futures wait() reports as done are
            # guaranteed not to block, so re-raise from those.
            done, _ = wait(futures, return_when=FIRST_EXCEPTION)
            for future in done:
                future.result()  # Re-raise a worker's CompileError here
        finally:
            # cancel_futures so the first failure stops the build promptly, instead
            # of every queued source compiling and interleaving its diagnostics.
            pool.shutdown(cancel_futures=True)

        # Return *all* object filenames, not just the ones we just built.
        return objects

    # Work around missing .mc support in CygwinCompiler+MinGW32Compiler pypa/distutils#405
    src_extensions = (BaseCygwinCompiler.src_extensions or []) + [".mc"]

    def _compile(
        self,
        obj: str | os.PathLike[str],
        src: str | os.PathLike[str],
        ext: str,
        cc_args: list[str],
        extra_postargs: list[str],
        pp_opts: object,
    ) -> None:
        """Compiles the source by spawning GCC and windres, and/or windmc if needed."""
        try:
            if ext == ".mc":
                h_dir = os.path.dirname(src)
                rc_dir = os.path.dirname(obj)
                # first compile .mc to .rc and .h file
                self.spawn(
                    [os.environ.get("WINDMC", "windmc"), "-h", h_dir, "-r", rc_dir, src]
                )
                # then compile .rc to .res file
                base, _ = os.path.splitext(os.path.basename(src))
                src = os.path.join(rc_dir, base + ".rc")
            if ext in self._resource_extensions:
                # gcc needs '.res' and '.rc' compiled to object files !!!
                self.spawn([os.environ.get("WINDRES", "windres"), "-i", src, "-o", obj])
            else:  # for other files use the C-compiler
                if self.detect_language(src) == "c++":  # type: ignore[arg-type, unused-ignore] # Diff type from types-setuptools on Python 3.9
                    compiler_so = self.compiler_so_cxx
                else:
                    compiler_so = self.compiler_so
                self.spawn(compiler_so + cc_args + [src, "-o", obj] + extra_postargs)
        except DistutilsExecError as msg:
            raise CompileError(msg)


class MyMSVCCompiler(MSVCCompiler):
    # While compile() runs, collects the cl.exe invocations MSVCCompiler.compile()
    # would otherwise run one at a time. None at all other times.
    _pending_compiles: list[list[str]] | None = None

    def compile(
        self,
        sources: Sequence[str | os.PathLike[str]],
        output_dir=None,
        macros=None,
        include_dirs=None,
        debug=False,
        extra_preargs=None,
        extra_postargs=None,
        depends=None,
    ) -> list[str]:
        # Work around python/cpython#80483 / python/cpython#86175
        # it sorts sources but this breaks support for building .mc files etc :(
        # See pypa/setuptools#4986 / pypa/distutils#370 for potential upstream fix.
        # Move .mc files to the start of the list, otherwise keep the same order
        sources = sorted(
            sources, key=lambda source: Path(source).suffix not in self._mc_extensions
        )

        kwargs = {
            "output_dir": output_dir,
            "macros": macros,
            "include_dirs": include_dirs,
            "debug": debug,
            "extra_preargs": extra_preargs,
            "extra_postargs": extra_postargs,
            "depends": depends,
        }
        jobs = _build_jobs()
        if jobs == 1:
            # Let distutils run its own one cl.exe per source, unbatched.
            return super().compile(sources, **kwargs)  # type: ignore[no-any-return, unused-ignore] # Untyped in types-setuptools on Python 3.9

        # Batch sources into as few cl.exe /MP runs as possible.
        # MSVCCompiler.compile() runs one cl.exe per source, so /MP in
        # extra_compile_args would only ever get a single input. It also replaces
        # Compiler.compile() entirely, leaving no per-file _compile() hook. So let it
        # build the command lines, collect them instead of running them, then merge.

        compilable = {*self._c_extensions, *self._cpp_extensions}
        expected = sum(Path(source).suffix in compilable for source in sources)
        if self._pending_compiles is not None:
            raise RuntimeError(
                "compile() is already collecting cl.exe command lines. Extensions must "
                "be built one at a time, each has its own /Fo directory and /Fd pdb. "
                "Set env `PYWIN32_BUILD_JOBS=1` to compile without batching."
            )
        self._pending_compiles = []
        try:
            objects: list[str] = super().compile(sources, **kwargs)
            if len(self._pending_compiles) != expected:
                # call() recognizes cl.exe by cmd[0]. If that stops matching we would
                # silently fall back to one cl.exe per source, so fail instead.
                raise RuntimeError(
                    f"Collected {len(self._pending_compiles)} cl.exe command lines for "
                    f"{expected} compilable sources, did distutils change? "
                    "Set env `PYWIN32_BUILD_JOBS=1` to compile without batching."
                )
            commands = list(self._batch_compiles(self._pending_compiles, jobs))
        finally:
            self._pending_compiles = None

        for cmd in commands:
            try:
                self.call(cmd)
            except (subprocess.CalledProcessError, OSError) as msg:
                raise CompileError(msg)
        return objects

    def call(self, cmd, **kwargs):
        # Defer compiler invocations to compile(). Everything else has to happen now,
        # in the order distutils asked for it, notably the rc.exe/mc.exe runs that
        # generate the .h and .rc files the compiler then reads.
        if self._pending_compiles is not None and cmd[0] == self.cc:
            self._pending_compiles.append(list(cmd))
            return None

        # setuptools <81 (Python 3.9) has no Compiler.call(), use deprecated spawn()
        if sys.version_info < (3, 10):
            return super().spawn(cmd, **kwargs)
        else:
            return super().call(cmd, **kwargs)

    if sys.version_info < (3, 10):
        spawn = call

    @staticmethod
    def _batch_compiles(
        commands: Iterable[list[str]], jobs: int
    ) -> Iterator[list[str]]:
        """Merge per-source cl.exe command lines into one cl.exe /MP each.

        The commands distutils builds for one extension differ only in their
        /Tp<source> (or /Tc<source>) and /Fo<object> arguments. Those that agree on
        everything else and write to the same directory are merged: given several
        inputs and a /Fo naming a directory, cl names each object after its source's
        basename, which is how distutils derived the paths it expects back. /MP then
        compiles them in parallel.

        Sources sharing a basename live in different directories, so they land in
        different groups and can't collide.

        Groups are yielded to be run one at a time, never overlapped. Within a group
        /MP still runs several cl.exe against the extension's shared /Fd<name>_vc.pdb,
        which is safe because "the /MP option enables /FS by default", serializing
        those writes through MSPDBSRV.EXE. So this needs neither an explicit /FS nor a
        switch to /Z7:
        https://learn.microsoft.com/en-us/cpp/build/reference/fs-force-synchronous-pdb-writes

        Raises RuntimeError if a command line isn't the expected shape, or if a group
        would write the same object twice, since merging it would be guesswork.
        """
        groups: dict[
            tuple[
                tuple[str, ...],  # args before the input
                tuple[str, ...],  # args after the object
                str,  # object directory
            ],
            list[list[str]],  # commands
        ] = {}
        for cmd in commands:
            inputs = [i for i, arg in enumerate(cmd) if arg.startswith(("/Tp", "/Tc"))]
            outputs = [i for i, arg in enumerate(cmd) if arg.startswith("/Fo")]
            if len(inputs) != 1 or outputs != [inputs[0] + 1]:
                raise RuntimeError(
                    "Unexpected cl.exe command line, did distutils change? "
                    "Set env `PYWIN32_BUILD_JOBS=1` to compile without batching.\n"
                    f"{cmd}"
                )
            key = (
                tuple(cmd[: inputs[0]]),
                tuple(cmd[outputs[0] + 1 :]),
                os.path.dirname(cmd[outputs[0]].removeprefix("/Fo")),
            )
            groups.setdefault(key, []).append(cmd)

        for (head, tail, obj_dir), cmds in groups.items():
            if len(cmds) == 1:
                yield from cmds
                continue

            objs = [
                os.path.basename(cmd[len(head) + 1].removeprefix("/Fo")) for cmd in cmds
            ]
            collisions = sorted({obj for obj in objs if objs.count(obj) > 1})
            if collisions:
                raise RuntimeError(
                    f"Refusing to batch {collisions} in {obj_dir!r}: merged, cl names "
                    "every object after its source's basename, so several /MP children "
                    "would write the same object file. "
                    "Set env `PYWIN32_BUILD_JOBS=1` to compile without batching."
                )

            yield [
                *head,
                f"/MP{jobs}",
                *(cmd[len(head)] for cmd in cmds),
                # The trailing separator is what makes cl treat this as a directory
                # to write into, rather than as the object's filename.
                "/Fo" + os.path.join(obj_dir, ""),
                *tail,
            ]

    # CCompiler's implementations of these methods completely replace the values
    # determined by the build environment. This seems like a design that must
    # always have been broken, but we work around it here.
    def set_include_dirs(self, dirs):
        self.include_dirs[:0] = dirs

    def set_library_dirs(self, dirs):
        self.library_dirs[:0] = dirs

    def set_libraries(self, libs):
        self.libraries.extend(libs)


################################################################


class my_install_data(install_data):
    """A custom install_data command, which will install it's files
    into the standard directories (normally lib/site-packages).
    """

    def finalize_options(self):
        if self.install_dir is None:
            installobj = self.distribution.get_command_obj("install")
            self.install_dir = installobj.install_lib
        print("Installing data files to %s" % self.install_dir)
        install_data.finalize_options(self)


################################################################

pywintypes = WinExt_system32(
    "pywintypes",
    sources=[
        "win32/src/PyACL.cpp",
        "win32/src/PyDEVMODE.cpp",
        "win32/src/PyHANDLE.cpp",
        "win32/src/PyIID.cpp",
        "win32/src/PyLARGE_INTEGER.cpp",
        "win32/src/PyOVERLAPPED.cpp",
        "win32/src/PySECURITY_ATTRIBUTES.cpp",
        "win32/src/PySECURITY_DESCRIPTOR.cpp",
        "win32/src/PySID.cpp",
        "win32/src/PyTime.cpp",
        "win32/src/PyUnicode.cpp",
        "win32/src/PyWAVEFORMATEX.cpp",
        "win32/src/PyWinTypesmodule.cpp",
    ],
    depends=[
        "win32/src/PyWinObjects.h",
        "win32/src/PyWinTypes.h",
        "win32/src/PySoundObjects.h",
        "win32/src/PySecurityObjects.h",
    ],
    define_macros=[("BUILD_PYWINTYPES", None)],
    libraries="advapi32 user32 ole32 oleaut32",
    implib_name="pywintypes",
)

win32_extensions: list[WinExt] = [pywintypes]

win32_extensions.append(
    WinExt_win32(
        "perfmondata",
        sources=[
            "win32/src/PerfMon/PyPerfMsgs.mc",
            "win32/src/PerfMon/perfmondata.cpp",
        ],
        libraries="advapi32",
        export_symbol_file="win32/src/PerfMon/perfmondata.def",
        is_regular_dll=1,
        depends=[
            "win32/src/PerfMon/perfutil.h",
            "win32/src/PerfMon/PyPerfMonControl.h",
        ],
    ),
)

for name, libraries, sources in (
    ("mmapfile", "", "win32/src/mmapfilemodule.cpp"),
    ("odbc", "odbc32 odbccp32", "win32/src/odbc.cpp"),
    (
        "perfmon",
        "loadperf",
        """
        win32/src/PerfMon/MappingManager.cpp
        win32/src/PerfMon/PerfCounterDefn.cpp
        win32/src/PerfMon/PerfObjectType.cpp
        win32/src/PerfMon/PyPerfMon.cpp
        """,
    ),
    ("timer", "user32", "win32/src/timermodule.cpp"),
    ("win32cred", "advapi32 credui", "win32/src/win32credmodule.cpp"),
    (
        "win32crypt",
        "crypt32 advapi32",
        """
        win32/src/win32crypt/win32cryptmodule.cpp
        win32/src/win32crypt/win32crypt_structs.cpp
        win32/src/win32crypt/PyCERTSTORE.cpp
        win32/src/win32crypt/PyCERT_CONTEXT.cpp
        win32/src/win32crypt/PyCRYPTHASH.cpp
        win32/src/win32crypt/PyCRYPTKEY.cpp
        win32/src/win32crypt/PyCRYPTMSG.cpp
        win32/src/win32crypt/PyCRYPTPROV.cpp
        win32/src/win32crypt/PyCTL_CONTEXT.cpp
        """,
    ),
    (
        "win32file",
        "ws2_32 mswsock sfc advapi32",
        """
        win32/src/win32file.i
        win32/src/win32file_comm.cpp
        """,
    ),
    ("win32event", "user32", "win32/src/win32event.i"),
    (
        "win32clipboard",
        "gdi32 user32 shell32",
        "win32/src/win32clipboardmodule.cpp",
    ),
    # win32gui handled below
    ("win32job", "user32", "win32/src/win32job.i"),
    ("win32lz", "lz32", "win32/src/win32lzmodule.cpp"),
    (
        "win32net",
        "netapi32 advapi32",
        """
        win32/src/win32net/win32netfile.cpp
        win32/src/win32net/win32netgroup.cpp
        win32/src/win32net/win32netmisc.cpp
        win32/src/win32net/win32netmodule.cpp
        win32/src/win32net/win32netsession.cpp
        win32/src/win32net/win32netuse.cpp
        win32/src/win32net/win32netuser.cpp
        """,
    ),
    ("win32pdh", "pdh", "win32/src/win32pdhmodule.cpp"),
    ("win32pipe", "", "win32/src/win32pipe.i"),
    (
        "win32print",
        "winspool user32 gdi32",
        "win32/src/win32print/win32print.cpp",
    ),
    ("win32process", "advapi32 user32", "win32/src/win32process.i"),
    ("win32profile", "userenv", "win32/src/win32profilemodule.cpp"),
    ("win32ras", "rasapi32 user32", "win32/src/win32rasmodule.cpp"),
    (
        "win32security",
        "advapi32 user32 netapi32 secur32 ntdsapi",
        """
        win32/src/win32security.i
        win32/src/win32security_sspi.cpp
        win32/src/win32security_ds.cpp
        """,
    ),
    (
        "win32service",
        "advapi32 oleaut32 user32",
        """
        win32/src/win32service_messages.mc
        win32/src/win32service.i
        """,
    ),
    ("win32trace", "advapi32", "win32/src/win32trace.cpp"),
    (
        "win32wnet",
        "netapi32 mpr",
        """
        win32/src/win32wnet/PyNCB.cpp
        win32/src/win32wnet/PyNetresource.cpp
        win32/src/win32wnet/win32wnet.cpp
        """,
    ),
    (
        "win32inet",
        "wininet winhttp",
        """
        win32/src/win32inet.i
        win32/src/win32inet_winhttp.cpp
        """,
    ),
    ("win32console", "kernel32", "win32/src/win32consolemodule.cpp"),
    ("win32ts", "wtsapi32", "win32/src/win32tsmodule.cpp"),
    ("_win32sysloader", "", "win32/src/_win32sysloader.cpp"),
    ("win32transaction", "kernel32 ktmw32", "win32/src/win32transactionmodule.cpp"),
):
    ext = WinExt_win32(
        name,
        libraries=libraries,
        extra_compile_args=[],
        sources=sources.split(),
    )
    win32_extensions.append(ext)

# The few that need slightly special treatment
win32_extensions += [
    WinExt_win32(
        "win32evtlog",
        sources="""
                win32/src/win32evtlog_messages.mc win32/src/win32evtlog.i
                """.split(),
        libraries="advapi32 oleaut32",
        delay_load_libraries="wevtapi",
    ),
    WinExt_win32(
        "win32api",
        sources="""
                win32/src/win32apimodule.cpp win32/src/win32api_display.cpp win32/src/win32api_cputopo.cpp
                """.split(),
        libraries="user32 advapi32 shell32 version secur32",
        delay_load_libraries="powrprof",
    ),
    WinExt_win32(
        "win32gui",
        sources="""
                win32/src/win32dynamicdialog.cpp
                win32/src/win32gui.i
               """.split(),
        libraries="gdi32 user32 comdlg32 comctl32 shell32 msimg32",
        define_macros=[("WIN32GUI", None)],
    ),
    WinExt_win32(
        "_winxptheme",
        sources=["win32/src/_winxptheme.i"],
        libraries="gdi32 user32 comdlg32 comctl32 shell32 uxtheme",
    ),
]
win32_extensions += [
    WinExt_win32(
        "servicemanager",
        sources=["win32/src/PythonServiceMessages.mc", "win32/src/PythonService.cpp"],
        define_macros=[("PYSERVICE_BUILD_DLL", None)],
        libraries="user32 ole32 advapi32 shell32",
    ),
]

win32_extensions += [
    WinExt_win32(
        "win32help",
        sources=["win32/src/win32helpmodule.cpp"],
        libraries="htmlhelp user32 advapi32",
    ),
]

dirs = {
    "adsi": "com/win32comext/adsi/src",
    "propsys": "com/win32comext/propsys/src",
    "shell": "com/win32comext/shell/src",
    "axcontrol": "com/win32comext/axcontrol/src",
    "axdebug": "com/win32comext/axdebug/src",
    "axscript": "com/win32comext/axscript/src",
    "directsound": "com/win32comext/directsound/src",
    "ifilter": "com/win32comext/ifilter/src",
    "internet": "com/win32comext/internet/src",
    "mapi": "com/win32comext/mapi/src",
    "authorization": "com/win32comext/authorization/src",
    "taskscheduler": "com/win32comext/taskscheduler/src",
    "bits": "com/win32comext/bits/src",
    "win32com": "com/win32com/src",
}

# The COM modules.
pythoncom = WinExt_system32(
    "pythoncom",
    sources=(
        """
                        {win32com}/dllmain.cpp            {win32com}/ErrorUtils.cpp
                        {win32com}/MinGWGUIDs.cpp
                        {win32com}/MiscTypes.cpp          {win32com}/oleargs.cpp
                        {win32com}/PyComHelpers.cpp       {win32com}/PyFactory.cpp
                        {win32com}/PyGatewayBase.cpp      {win32com}/PyIBase.cpp
                        {win32com}/PyIClassFactory.cpp    {win32com}/PyIDispatch.cpp
                        {win32com}/PyIUnknown.cpp         {win32com}/PyRecord.cpp
                        {win32com}/extensions/PySTGMEDIUM.cpp {win32com}/PyStorage.cpp
                        {win32com}/PythonCOM.cpp          {win32com}/Register.cpp
                        {win32com}/stdafx.cpp             {win32com}/univgw.cpp
                        {win32com}/univgw_dataconv.cpp    {win32com}/extensions/PyFUNCDESC.cpp
                        {win32com}/extensions/PyGConnectionPoint.cpp      {win32com}/extensions/PyGConnectionPointContainer.cpp
                        {win32com}/extensions/PyGEnumVariant.cpp          {win32com}/extensions/PyGErrorLog.cpp
                        {win32com}/extensions/PyGPersist.cpp              {win32com}/extensions/PyGPersistPropertyBag.cpp
                        {win32com}/extensions/PyGPersistStorage.cpp       {win32com}/extensions/PyGPersistStream.cpp
                        {win32com}/extensions/PyGPersistStreamInit.cpp    {win32com}/extensions/PyGPropertyBag.cpp
                        {win32com}/extensions/PyGStream.cpp               {win32com}/extensions/PyIBindCtx.cpp
                        {win32com}/extensions/PyICatInformation.cpp       {win32com}/extensions/PyICatRegister.cpp
                        {win32com}/extensions/PyIConnectionPoint.cpp      {win32com}/extensions/PyIConnectionPointContainer.cpp
                        {win32com}/extensions/PyICreateTypeInfo.cpp       {win32com}/extensions/PyICreateTypeLib.cpp
                        {win32com}/extensions/PyICreateTypeLib2.cpp       {win32com}/extensions/PyIDataObject.cpp
                        {win32com}/extensions/PyIDropSource.cpp           {win32com}/extensions/PyIDropTarget.cpp
                        {win32com}/extensions/PyIEnumCATEGORYINFO.cpp     {win32com}/extensions/PyIEnumConnectionPoints.cpp
                        {win32com}/extensions/PyIEnumConnections.cpp      {win32com}/extensions/PyIEnumFORMATETC.cpp
                        {win32com}/extensions/PyIEnumGUID.cpp             {win32com}/extensions/PyIEnumSTATPROPSETSTG.cpp
                        {win32com}/extensions/PyIEnumSTATPROPSTG.cpp      {win32com}/extensions/PyIEnumSTATSTG.cpp
                        {win32com}/extensions/PyIEnumString.cpp           {win32com}/extensions/PyIEnumVARIANT.cpp
                        {win32com}/extensions/PyIErrorLog.cpp             {win32com}/extensions/PyIExternalConnection.cpp
                        {win32com}/extensions/PyIGlobalInterfaceTable.cpp {win32com}/extensions/PyILockBytes.cpp
                        {win32com}/extensions/PyIMoniker.cpp              {win32com}/extensions/PyIOleWindow.cpp
                        {win32com}/extensions/PyIPersist.cpp              {win32com}/extensions/PyIPersistFile.cpp
                        {win32com}/extensions/PyIPersistPropertyBag.cpp   {win32com}/extensions/PyIPersistStorage.cpp
                        {win32com}/extensions/PyIPersistStream.cpp        {win32com}/extensions/PyIPersistStreamInit.cpp
                        {win32com}/extensions/PyIPropertyBag.cpp          {win32com}/extensions/PyIPropertySetStorage.cpp
                        {win32com}/extensions/PyIPropertyStorage.cpp      {win32com}/extensions/PyIProvideClassInfo.cpp
                        {win32com}/extensions/PyIRunningObjectTable.cpp   {win32com}/extensions/PyIServiceProvider.cpp
                        {win32com}/extensions/PyIStorage.cpp              {win32com}/extensions/PyIStream.cpp
                        {win32com}/extensions/PyIType.cpp                 {win32com}/extensions/PyITypeObjects.cpp
                        {win32com}/extensions/PyTYPEATTR.cpp              {win32com}/extensions/PyVARDESC.cpp
                        {win32com}/extensions/PyICancelMethodCalls.cpp    {win32com}/extensions/PyIContext.cpp
                        {win32com}/extensions/PyIEnumContextProps.cpp     {win32com}/extensions/PyIClientSecurity.cpp
                        {win32com}/extensions/PyIServerSecurity.cpp
                        """.format(**dirs)
    ).split(),
    depends=(
        """
                        {win32com}/include/propbag.h          {win32com}/include/PyComTypeObjects.h
                        {win32com}/include/PyFactory.h        {win32com}/include/PyGConnectionPoint.h
                        {win32com}/include/PyGConnectionPointContainer.h
                        {win32com}/include/PyGPersistStorage.h {win32com}/include/PyIBindCtx.h
                        {win32com}/include/PyICatInformation.h {win32com}/include/PyICatRegister.h
                        {win32com}/include/PyIDataObject.h    {win32com}/include/PyIDropSource.h
                        {win32com}/include/PyIDropTarget.h    {win32com}/include/PyIEnumConnectionPoints.h
                        {win32com}/include/PyIEnumConnections.h {win32com}/include/PyIEnumFORMATETC.h
                        {win32com}/include/PyIEnumGUID.h      {win32com}/include/PyIEnumSTATPROPSETSTG.h
                        {win32com}/include/PyIEnumSTATSTG.h   {win32com}/include/PyIEnumString.h
                        {win32com}/include/PyIEnumVARIANT.h   {win32com}/include/PyIExternalConnection.h
                        {win32com}/include/PyIGlobalInterfaceTable.h {win32com}/include/PyILockBytes.h
                        {win32com}/include/PyIMoniker.h       {win32com}/include/PyIOleWindow.h
                        {win32com}/include/PyIPersist.h       {win32com}/include/PyIPersistFile.h
                        {win32com}/include/PyIPersistStorage.h {win32com}/include/PyIPersistStream.h
                        {win32com}/include/PyIPersistStreamInit.h {win32com}/include/PyIRunningObjectTable.h
                        {win32com}/include/PyIStorage.h       {win32com}/include/PyIStream.h
                        {win32com}/include/PythonCOM.h        {win32com}/include/PythonCOMRegister.h
                        {win32com}/include/PythonCOMServer.h  {win32com}/include/stdafx.h
                        {win32com}/include/univgw_dataconv.h
                        {win32com}/include/PyICancelMethodCalls.h    {win32com}/include/PyIContext.h
                        {win32com}/include/PyIEnumContextProps.h     {win32com}/include/PyIClientSecurity.h
                        {win32com}/include/PyIServerSecurity.h
                        """.format(**dirs)
    ).split(),
    libraries="oleaut32 ole32 user32 urlmon oleacc uuid",
    export_symbol_file="com/win32com/src/PythonCOM.def",
    define_macros=[("BUILD_PYTHONCOM", None)],
    implib_name="pythoncom",
)
com_extensions = [
    pythoncom,
    WinExt_win32com(
        "adsi",
        libraries="activeds adsiid user32 advapi32",
        sources=(
            """
                        {adsi}/adsi.i                 {adsi}/adsi.cpp
                        {adsi}/PyIADsContainer.i      {adsi}/PyIADsContainer.cpp
                        {adsi}/PyIADsUser.i           {adsi}/PyIADsUser.cpp
                        {adsi}/PyIADsDeleteOps.i      {adsi}/PyIADsDeleteOps.cpp
                        {adsi}/PyIDirectoryObject.i   {adsi}/PyIDirectoryObject.cpp
                        {adsi}/PyIDirectorySearch.i   {adsi}/PyIDirectorySearch.cpp
                        {adsi}/PyIDsObjectPicker.i    {adsi}/PyIDsObjectPicker.cpp

                        {adsi}/adsilib.i
                        {adsi}/PyADSIUtil.cpp         {adsi}/PyDSOPObjects.cpp
                        {adsi}/PyIADs.cpp
                        """.format(**dirs)
        ).split(),
    ),
    WinExt_win32com(
        "axcontrol",
        sources=(
            """
                        {axcontrol}/AXControl.cpp
                        {axcontrol}/PyIOleControl.cpp          {axcontrol}/PyIOleControlSite.cpp
                        {axcontrol}/PyIOleInPlaceActiveObject.cpp
                        {axcontrol}/PyIOleInPlaceSiteEx.cpp    {axcontrol}/PyISpecifyPropertyPages.cpp
                        {axcontrol}/PyIOleInPlaceUIWindow.cpp  {axcontrol}/PyIOleInPlaceFrame.cpp
                        {axcontrol}/PyIObjectWithSite.cpp      {axcontrol}/PyIOleInPlaceObject.cpp
                        {axcontrol}/PyIOleInPlaceSiteWindowless.cpp  {axcontrol}/PyIViewObject.cpp
                        {axcontrol}/PyIOleClientSite.cpp       {axcontrol}/PyIOleInPlaceSite.cpp
                        {axcontrol}/PyIOleObject.cpp           {axcontrol}/PyIViewObject2.cpp
                        {axcontrol}/PyIOleCommandTarget.cpp
                        """.format(**dirs)
        ).split(),
    ),
    WinExt_win32com(
        "axscript",
        sources=(
            """
                        {axscript}/AXScript.cpp
                        {axscript}/GUIDs.cpp                   {axscript}/PyGActiveScript.cpp
                        {axscript}/PyGActiveScriptError.cpp    {axscript}/PyGActiveScriptParse.cpp
                        {axscript}/PyGActiveScriptSite.cpp     {axscript}/PyGObjectSafety.cpp
                        {axscript}/PyIActiveScript.cpp         {axscript}/PyIActiveScriptError.cpp
                        {axscript}/PyIActiveScriptParse.cpp    {axscript}/PyIActiveScriptParseProcedure.cpp
                        {axscript}/PyIActiveScriptSite.cpp     {axscript}/PyIMultiInfos.cpp
                        {axscript}/PyIObjectSafety.cpp         {axscript}/stdafx.cpp
                        """.format(**dirs)
        ).split(),
        depends=(
            """
                             {axscript}/AXScript.h
                             {axscript}/GUIDs.h                {axscript}/PyGActiveScriptError.h
                             {axscript}/PyIActiveScriptError.h {axscript}/PyIObjectSafety.h
                             {axscript}/PyIProvideMultipleClassInfo.h
                             {axscript}/stdafx.h
                             """.format(**dirs)
        ).split(),
        define_macros=[("PY_BUILD_AXSCRIPT", None)],
        implib_name="axscript",
    ),
    WinExt_win32com(
        "axdebug",
        libraries="axscript",
        sources=(
            """
                    {axdebug}/MinGWGUIDs.cpp
                    {axdebug}/AXDebug.cpp
                    {axdebug}/PyIActiveScriptDebug.cpp
                    {axdebug}/PyIActiveScriptErrorDebug.cpp
                    {axdebug}/PyIActiveScriptSiteDebug.cpp
                    {axdebug}/PyIApplicationDebugger.cpp
                    {axdebug}/PyIDebugApplication.cpp
                    {axdebug}/PyIDebugApplicationNode.cpp
                    {axdebug}/PyIDebugApplicationNodeEvents.cpp
                    {axdebug}/PyIDebugApplicationThread.cpp
                    {axdebug}/PyIDebugCodeContext.cpp
                    {axdebug}/PyIDebugDocument.cpp
                    {axdebug}/PyIDebugDocumentContext.cpp
                    {axdebug}/PyIDebugDocumentHelper.cpp
                    {axdebug}/PyIDebugDocumentHost.cpp
                    {axdebug}/PyIDebugDocumentInfo.cpp
                    {axdebug}/PyIDebugDocumentProvider.cpp
                    {axdebug}/PyIDebugDocumentText.cpp
                    {axdebug}/PyIDebugDocumentTextAuthor.cpp
                    {axdebug}/PyIDebugDocumentTextEvents.cpp
                    {axdebug}/PyIDebugDocumentTextExternalAuthor.cpp
                    {axdebug}/PyIDebugExpression.cpp
                    {axdebug}/PyIDebugExpressionCallBack.cpp
                    {axdebug}/PyIDebugExpressionContext.cpp
                    {axdebug}/PyIDebugProperties.cpp
                    {axdebug}/PyIDebugSessionProvider.cpp
                    {axdebug}/PyIDebugStackFrame.cpp
                    {axdebug}/PyIDebugStackFrameSniffer.cpp
                    {axdebug}/PyIDebugStackFrameSnifferEx.cpp
                    {axdebug}/PyIDebugSyncOperation.cpp
                    {axdebug}/PyIEnumDebugApplicationNodes.cpp
                    {axdebug}/PyIEnumDebugCodeContexts.cpp
                    {axdebug}/PyIEnumDebugExpressionContexts.cpp
                    {axdebug}/PyIEnumDebugPropertyInfo.cpp
                    {axdebug}/PyIEnumDebugStackFrames.cpp
                    {axdebug}/PyIEnumRemoteDebugApplications.cpp
                    {axdebug}/PyIEnumRemoteDebugApplicationThreads.cpp
                    {axdebug}/PyIMachineDebugManager.cpp
                    {axdebug}/PyIMachineDebugManagerEvents.cpp
                    {axdebug}/PyIProcessDebugManager.cpp
                    {axdebug}/PyIProvideExpressionContexts.cpp
                    {axdebug}/PyIRemoteDebugApplication.cpp
                    {axdebug}/PyIRemoteDebugApplicationEvents.cpp
                    {axdebug}/PyIRemoteDebugApplicationThread.cpp
                    {axdebug}/stdafx.cpp
                     """.format(**dirs)
        ).split(),
    ),
    WinExt_win32com(
        "internet",
        libraries="urlmon",
        sources=(
            """
                        {internet}/internet.cpp                   {internet}/PyIDocHostUIHandler.cpp
                        {internet}/PyIHTMLOMWindowServices.cpp    {internet}/PyIInternetBindInfo.cpp
                        {internet}/PyIInternetPriority.cpp        {internet}/PyIInternetProtocol.cpp
                        {internet}/PyIInternetProtocolInfo.cpp    {internet}/PyIInternetProtocolRoot.cpp
                        {internet}/PyIInternetProtocolSink.cpp    {internet}/PyIInternetSecurityManager.cpp
                    """.format(**dirs)
        ).split(),
        depends=["{internet}/internet_pch.h".format(**dirs)],
    ),
    WinExt_win32com(
        "mapi",
        libraries="advapi32",
        include_dirs=["{mapi}/MAPIStubLibrary/include".format(**dirs)],
        sources="""
            {mapi}/mapi.i                 {mapi}/mapi.cpp
            {mapi}/PyIABContainer.i       {mapi}/PyIABContainer.cpp
            {mapi}/PyIAddrBook.i          {mapi}/PyIAddrBook.cpp
            {mapi}/PyIAttach.i            {mapi}/PyIAttach.cpp
            {mapi}/PyIDistList.i          {mapi}/PyIDistList.cpp
            {mapi}/PyIMailUser.i          {mapi}/PyIMailUser.cpp
            {mapi}/PyIMAPIContainer.i     {mapi}/PyIMAPIContainer.cpp
            {mapi}/PyIMAPIFolder.i        {mapi}/PyIMAPIFolder.cpp
            {mapi}/PyIMAPIProp.i          {mapi}/PyIMAPIProp.cpp
            {mapi}/PyIMAPISession.i       {mapi}/PyIMAPISession.cpp
            {mapi}/PyIMAPIStatus.i        {mapi}/PyIMAPIStatus.cpp
            {mapi}/PyIMAPITable.i         {mapi}/PyIMAPITable.cpp
            {mapi}/PyIMessage.i           {mapi}/PyIMessage.cpp
            {mapi}/PyIMsgServiceAdmin.i   {mapi}/PyIMsgServiceAdmin.cpp
            {mapi}/PyIMsgServiceAdmin2.i  {mapi}/PyIMsgServiceAdmin2.cpp
            {mapi}/PyIProviderAdmin.i     {mapi}/PyIProviderAdmin.cpp
            {mapi}/PyIMsgStore.i          {mapi}/PyIMsgStore.cpp
            {mapi}/PyIProfAdmin.i         {mapi}/PyIProfAdmin.cpp
            {mapi}/PyIProfSect.i          {mapi}/PyIProfSect.cpp
            {mapi}/PyIConverterSession.i  {mapi}/PyIConverterSession.cpp
            {mapi}/PyIMAPIAdviseSink.cpp
            {mapi}/mapiutil.cpp
            {mapi}/mapiguids.cpp
            {mapi}/mapiStubLibrary.cpp
            {mapi}/MAPIStubLibrary/library/stubutils.cpp
        """.format(**dirs).split(),
    ),
    WinExt_win32com_mapi(
        "exchange",
        libraries="advapi32",
        include_dirs=["{mapi}/MAPIStubLibrary/include".format(**dirs)],
        sources="""
            {mapi}/exchange.i                   {mapi}/exchange.cpp
            {mapi}/PyIExchangeManageStore.i     {mapi}/PyIExchangeManageStore.cpp
            {mapi}/PyIExchangeManageStoreEx.i   {mapi}/PyIExchangeManageStoreEx.cpp
            {mapi}/mapiutil.cpp
            {mapi}/exchangeguids.cpp
            {mapi}/mapiStubLibrary.cpp
            {mapi}/MAPIStubLibrary/library/stubutils.cpp
        """.format(**dirs).split(),
    ),
    WinExt_win32com(
        "shell",
        libraries="shell32 shlwapi",
        sources=(
            """
                        {shell}/PyIActiveDesktop.cpp
                        {shell}/PyIApplicationDestinations.cpp
                        {shell}/PyIApplicationDocumentLists.cpp
                        {shell}/PyIAsyncOperation.cpp
                        {shell}/PyIBrowserFrameOptions.cpp
                        {shell}/PyICategorizer.cpp
                        {shell}/PyICategoryProvider.cpp
                        {shell}/PyIColumnProvider.cpp
                        {shell}/PyIContextMenu.cpp
                        {shell}/PyIContextMenu2.cpp
                        {shell}/PyIContextMenu3.cpp
                        {shell}/PyICopyHook.cpp
                        {shell}/PyICurrentItem.cpp
                        {shell}/PyICustomDestinationList.cpp
                        {shell}/PyIDefaultExtractIconInit.cpp
                        {shell}/PyIDeskBand.cpp
                        {shell}/PyIDisplayItem.cpp
                        {shell}/PyIDockingWindow.cpp
                        {shell}/PyIDropTargetHelper.cpp
                        {shell}/PyIEnumExplorerCommand.cpp
                        {shell}/PyIEnumIDList.cpp
                        {shell}/PyIEnumObjects.cpp
                        {shell}/PyIEnumResources.cpp
                        {shell}/PyIEnumShellItems.cpp
                        {shell}/PyIEmptyVolumeCache.cpp
                        {shell}/PyIEmptyVolumeCacheCallBack.cpp
                        {shell}/PyIExplorerBrowser.cpp
                        {shell}/PyIExplorerBrowserEvents.cpp
                        {shell}/PyIExplorerCommand.cpp
                        {shell}/PyIExplorerCommandProvider.cpp
                        {shell}/PyIExplorerPaneVisibility.cpp
                        {shell}/PyIExtractIcon.cpp
                        {shell}/PyIExtractIconW.cpp
                        {shell}/PyIExtractImage.cpp
                        {shell}/PyIFileOperation.cpp
                        {shell}/PyIFileOperationProgressSink.cpp
                        {shell}/PyIFolderView.cpp
                        {shell}/PyIIdentityName.cpp
                        {shell}/PyIInputObject.cpp
                        {shell}/PyIKnownFolder.cpp
                        {shell}/PyIKnownFolderManager.cpp
                        {shell}/PyINameSpaceTreeControl.cpp
                        {shell}/PyIObjectArray.cpp
                        {shell}/PyIObjectCollection.cpp
                        {shell}/PyIPersistFolder.cpp
                        {shell}/PyIPersistFolder2.cpp
                        {shell}/PyIQueryAssociations.cpp
                        {shell}/PyIRelatedItem.cpp
                        {shell}/PyIShellBrowser.cpp
                        {shell}/PyIShellExtInit.cpp
                        {shell}/PyIShellFolder.cpp
                        {shell}/PyIShellFolder2.cpp
                        {shell}/PyIShellIcon.cpp
                        {shell}/PyIShellIconOverlay.cpp
                        {shell}/PyIShellIconOverlayIdentifier.cpp
                        {shell}/PyIShellIconOverlayManager.cpp
                        {shell}/PyIShellItem.cpp
                        {shell}/PyIShellItem2.cpp
                        {shell}/PyIShellItemArray.cpp
                        {shell}/PyIShellItemResources.cpp
                        {shell}/PyIShellLibrary.cpp
                        {shell}/PyIShellLink.cpp
                        {shell}/PyIShellLinkDataList.cpp
                        {shell}/PyIShellView.cpp
                        {shell}/PyITaskbarList.cpp
                        {shell}/PyITransferAdviseSink.cpp
                        {shell}/PyITransferDestination.cpp
                        {shell}/PyITransferMediumItem.cpp
                        {shell}/PyITransferSource.cpp
                        {shell}/PyIUniformResourceLocator.cpp
                        {shell}/shell.cpp

                        """.format(**dirs)
        ).split(),
    ),
    WinExt_win32com(
        "propsys",
        libraries="propsys",
        delay_load_libraries="shell32",
        sources=(
            """
                        {propsys}/propsys.cpp
                        {propsys}/PyIInitializeWithFile.cpp
                        {propsys}/PyIInitializeWithStream.cpp
                        {propsys}/PyINamedPropertyStore.cpp
                        {propsys}/PyIPropertyDescription.cpp
                        {propsys}/PyIPropertyDescriptionAliasInfo.cpp
                        {propsys}/PyIPropertyDescriptionList.cpp
                        {propsys}/PyIPropertyDescriptionSearchInfo.cpp
                        {propsys}/PyIPropertyEnumType.cpp
                        {propsys}/PyIPropertyEnumTypeList.cpp
                        {propsys}/PyIPropertyStore.cpp
                        {propsys}/PyIPropertyStoreCache.cpp
                        {propsys}/PyIPropertyStoreCapabilities.cpp
                        {propsys}/PyIPropertySystem.cpp
                        {propsys}/PyPROPVARIANT.cpp
                        {propsys}/PyIPersistSerializedPropStorage.cpp
                        {propsys}/PyIObjectWithPropertyKey.cpp
                        {propsys}/PyIPropertyChange.cpp
                        {propsys}/PyIPropertyChangeArray.cpp
                        """.format(**dirs)
        ).split(),
        implib_name="pypropsys",
    ),
    WinExt_win32com(
        "taskscheduler",
        libraries="mstask",
        sources=(
            """
                        {taskscheduler}/taskscheduler.cpp
                        {taskscheduler}/PyIProvideTaskPage.cpp
                        {taskscheduler}/PyIScheduledWorkItem.cpp
                        {taskscheduler}/PyITask.cpp
                        {taskscheduler}/PyITaskScheduler.cpp
                        {taskscheduler}/PyITaskTrigger.cpp

                        """.format(**dirs)
        ).split(),
    ),
    WinExt_win32com(
        "bits",
        libraries="bits",
        sources=(
            """
                        {bits}/bits.cpp
                        {bits}/PyIBackgroundCopyManager.cpp
                        {bits}/PyIBackgroundCopyCallback.cpp
                        {bits}/PyIBackgroundCopyError.cpp
                        {bits}/PyIBackgroundCopyJob.cpp
                        {bits}/PyIBackgroundCopyJob2.cpp
                        {bits}/PyIBackgroundCopyJob3.cpp
                        {bits}/PyIBackgroundCopyFile.cpp
                        {bits}/PyIBackgroundCopyFile2.cpp
                        {bits}/PyIEnumBackgroundCopyJobs.cpp
                        {bits}/PyIEnumBackgroundCopyFiles.cpp

                        """.format(**dirs)
        ).split(),
    ),
    WinExt_win32com(
        "ifilter",
        libraries="ntquery",
        sources=("{ifilter}/PyIFilter.cpp".format(**dirs)).split(),
        depends=("{ifilter}/PyIFilter.h {ifilter}/stdafx.h".format(**dirs)).split(),
    ),
    WinExt_win32com(
        "directsound",
        sources=(
            """
                        {directsound}/directsound.cpp     {directsound}/PyDSBCAPS.cpp
                        {directsound}/PyDSBUFFERDESC.cpp  {directsound}/PyDSCAPS.cpp
                        {directsound}/PyDSCBCAPS.cpp      {directsound}/PyDSCBUFFERDESC.cpp
                        {directsound}/PyDSCCAPS.cpp       {directsound}/PyIDirectSound.cpp
                        {directsound}/PyIDirectSoundBuffer.cpp {directsound}/PyIDirectSoundCapture.cpp
                        {directsound}/PyIDirectSoundCaptureBuffer.cpp
                        {directsound}/PyIDirectSoundNotify.cpp
                        """.format(**dirs)
        ).split(),
        depends=(
            """
                        {directsound}/directsound_pch.h   {directsound}/PyIDirectSound.h
                        {directsound}/PyIDirectSoundBuffer.h {directsound}/PyIDirectSoundCapture.h
                        {directsound}/PyIDirectSoundCaptureBuffer.h {directsound}/PyIDirectSoundNotify.h
                        """.format(**dirs)
        ).split(),
        optional_headers=["dsound.h"],
        libraries="user32 dsound dxguid",
    ),
    WinExt_win32com(
        "authorization",
        libraries="aclui advapi32",
        sources=(
            """
                        {authorization}/authorization.cpp
                        {authorization}/PyGSecurityInformation.cpp
                        """.format(**dirs)
        ).split(),
    ),
]

pythonwin_extensions = [
    WinExt_pythonwin(
        "win32ui",
        sources=[
            "pythonwin/dbgthread.cpp",
            "pythonwin/dibapi.cpp",
            "pythonwin/dllmain.cpp",
            "pythonwin/pythondoc.cpp",
            "pythonwin/pythonppage.cpp",
            "pythonwin/pythonpsheet.cpp",
            "pythonwin/pythonRichEditCntr.cpp",
            "pythonwin/pythonRichEditDoc.cpp",
            "pythonwin/pythonview.cpp",
            "pythonwin/stdafx.cpp",
            "pythonwin/win32app.cpp",
            "pythonwin/win32assoc.cpp",
            "pythonwin/win32bitmap.cpp",
            "pythonwin/win32brush.cpp",
            "pythonwin/win32cmd.cpp",
            "pythonwin/win32cmdui.cpp",
            "pythonwin/win32context.cpp",
            "pythonwin/win32control.cpp",
            "pythonwin/win32ctledit.cpp",
            "pythonwin/win32ctrlList.cpp",
            "pythonwin/win32ctrlRichEdit.cpp",
            "pythonwin/win32ctrlTree.cpp",
            "pythonwin/win32dc.cpp",
            "pythonwin/win32dlg.cpp",
            "pythonwin/win32dlgbar.cpp",
            "pythonwin/win32dll.cpp",
            "pythonwin/win32doc.cpp",
            "win32/src/win32dynamicdialog.cpp",
            "pythonwin/win32font.cpp",
            "pythonwin/win32gdi.cpp",
            "pythonwin/win32ImageList.cpp",
            "pythonwin/win32menu.cpp",
            "pythonwin/win32notify.cpp",
            "pythonwin/win32pen.cpp",
            "pythonwin/win32prinfo.cpp",
            "pythonwin/win32prop.cpp",
            "pythonwin/win32rgn.cpp",
            "pythonwin/win32RichEdit.cpp",
            "pythonwin/win32RichEditDocTemplate.cpp",
            "pythonwin/win32splitter.cpp",
            "pythonwin/win32template.cpp",
            "pythonwin/win32thread.cpp",
            "pythonwin/win32toolbar.cpp",
            "pythonwin/win32tooltip.cpp",
            "pythonwin/win32ui.rc",
            "pythonwin/win32uimodule.cpp",
            "pythonwin/win32util.cpp",
            "pythonwin/win32view.cpp",
            "pythonwin/win32virt.cpp",
            "pythonwin/win32win.cpp",
        ],
        define_macros=[("BUILD_PYW", None)],
        depends=[
            "pythonwin/stdafx.h",
            "pythonwin/win32uiExt.h",
            "win32/src/PyWinTypes.h",
            "pythonwin/dibapi.h",
            "pythonwin/pythoncbar.h",
            "pythonwin/pythondoc.h",
            "pythonwin/pythonframe.h",
            "pythonwin/pythonppage.h",
            "pythonwin/pythonpsheet.h",
            "pythonwin/pythonRichEdit.h",
            "pythonwin/pythonRichEditCntr.h",
            "pythonwin/pythonRichEditDoc.h",
            "pythonwin/pythonview.h",
            "pythonwin/pythonwin.h",
            "pythonwin/win32app.h",
            "pythonwin/win32assoc.h",
            "pythonwin/win32bitmap.h",
            "pythonwin/win32brush.h",
            "pythonwin/win32cmd.h",
            "pythonwin/win32cmdui.h",
            "pythonwin/win32control.h",
            "pythonwin/win32ctrlList.h",
            "pythonwin/win32ctrlTree.h",
            "pythonwin/win32dc.h",
            "pythonwin/win32dlg.h",
            "pythonwin/win32dlgbar.h",
            "win32/src/win32dynamicdialog.h",
            "pythonwin/win32dll.h",
            "pythonwin/win32doc.h",
            "pythonwin/win32font.h",
            "pythonwin/win32gdi.h",
            "pythonwin/win32hl.h",
            "pythonwin/win32ImageList.h",
            "pythonwin/win32menu.h",
            "pythonwin/win32pen.h",
            "pythonwin/win32prinfo.h",
            "pythonwin/win32prop.h",
            "pythonwin/win32rgn.h",
            "pythonwin/win32RichEdit.h",
            "pythonwin/win32RichEditDocTemplate.h",
            "pythonwin/win32splitter.h",
            "pythonwin/win32template.h",
            "pythonwin/win32toolbar.h",
            "pythonwin/win32ui.h",
            "pythonwin/Win32uiHostGlue.h",
            "pythonwin/win32win.h",
        ],
        optional_headers=["afxwin.h"],
        implib_name="win32ui",
    ),
    WinExt_pythonwin(
        "win32uiole",
        sources=[
            "pythonwin/stdafxole.cpp",
            "pythonwin/win32oleDlgInsert.cpp",
            "pythonwin/win32oleDlgs.cpp",
            "pythonwin/win32uiole.cpp",
            "pythonwin/win32uioleClientItem.cpp",
            "pythonwin/win32uioledoc.cpp",
        ],
        depends=[
            "pythonwin/stdafxole.h",
            "pythonwin/win32oleDlgs.h",
            "pythonwin/win32uioledoc.h",
        ],
        optional_headers=["afxwin.h"],
    ),
    WinExt_pythonwin(
        "dde",
        sources=[
            "pythonwin/stddde.cpp",
            "pythonwin/ddetopic.cpp",
            "pythonwin/ddeconv.cpp",
            "pythonwin/ddeitem.cpp",
            "pythonwin/ddemodule.cpp",
            "pythonwin/ddeserver.cpp",
        ],
        depends=["win32/src/stddde.h", "pythonwin/ddemodule.h"],
        optional_headers=["afxwin.h"],
    ),
]

other_extensions = [
    WinExt_ISAPI(
        "PyISAPI_loader",
        sources=[
            os.path.join("isapi", "src", s)
            for s in """PyExtensionObjects.cpp PyFilterObjects.cpp
                  pyISAPI.cpp pyISAPI_messages.mc
                  PythonEng.cpp StdAfx.cpp Utils.cpp
               """.split()
        ],
        # We keep pyISAPI_messages.h out of the depends list, as it is
        # generated and we aren't smart enough to say *only* the .cpp etc
        # depend on it - so the generated .h says the .mc needs to be
        # rebuilt, which re-creates the .h...
        depends=[
            os.path.join("isapi", "src", s)
            for s in """ControlBlock.h FilterContext.h PyExtensionObjects.h
                  PyFilterObjects.h pyISAPI.h
                  PythonEng.h StdAfx.h Utils.h
               """.split()
        ],
        is_regular_dll=1,
        export_symbols="""HttpExtensionProc GetExtensionVersion
                           TerminateExtension GetFilterVersion
                           HttpFilterProc TerminateFilter
                           PyISAPISetOptions WriteEventLogMessage
                           """.split(),
        libraries="advapi32",
    )
]

W32_exe_files: list[WinExt] = [
    WinExt_pythonservice(
        "pythonservice",
        sources=[
            os.path.join("win32", "src", s)
            for s in "PythonService.cpp PythonService.rc".split()
        ],
        libraries="user32 advapi32 ole32 shell32",
    ),
    WinExt_pythonwin_subsys_win(
        "Pythonwin",
        sources=[
            "pythonwin/pythonwin.cpp",
            "pythonwin/pythonwin.rc",
            "pythonwin/stdafxpw.cpp",
        ],
        depends=[
            "pythonwin/Win32uiHostGlue.h",
            "pythonwin/pythonwin.h",
        ],
        optional_headers=["afxwin.h"],
    ),
]

swig_interface_parents = {
    # source file base,     "base class" for generated COM support
    "mapi": None,  # not a class, but module
    "PyIMailUser": "IMAPIContainer",
    "PyIABContainer": "IMAPIContainer",
    "PyIAddrBook": "IMAPIProp",
    "PyIAttach": "IMAPIProp",
    "PyIDistList": "IMAPIContainer",
    "PyIMailUser": "IMAPIContainer",
    "PyIMAPIContainer": "IMAPIProp",
    "PyIMAPIFolder": "IMAPIContainer",
    "PyIMAPIProp": "",  # '' == default base
    "PyIMAPISession": "",
    "PyIMAPIStatus": "IMAPIProp",
    "PyIMAPITable": "",
    "PyIMessage": "IMAPIProp",
    "PyIMsgServiceAdmin": "",
    "PyIMsgServiceAdmin2": "IMsgServiceAdmin",
    "PyIProviderAdmin": "",
    "PyIMsgStore": "IMAPIProp",
    "PyIProfAdmin": "",
    "PyIProfSect": "IMAPIProp",
    "PyIConverterSession": "",
    "exchange": None,  # mapi module
    "PyIExchangeManageStore": "",
    "PyIExchangeManageStoreEx": "",
    # ADSI
    "adsi": None,  # module
    "PyIADsContainer": "IDispatch",
    "PyIADsDeleteOps": "IDispatch",
    "PyIADsUser": "IADs",
    "PyIDirectoryObject": "",
    "PyIDirectorySearch": "",
    "PyIDsObjectPicker": "",
    "PyIADs": "IDispatch",
}
"""Special definitions for SWIG."""

swig_include_files = {"mapilib", "adsilib"}
""".i files that are #included, and hence are not part of the build.
Our .dsp parser isn't smart enough to differentiate these."""

SWIG_LIB_DIR = Path("SWIG").absolute()
"""Our own SWIG library: typemaps for pywin32 types, and SWIG 1.1's typemaps.i"""
SWIG_LIB_DEPS = [str(path) for path in SWIG_LIB_DIR.glob("*.i")]
"""Our own SWIG library .i files, for dependency tracking."""


def _make_swig_com_class(cpp: Path, parent: str) -> None:
    """Turn SWIG's output for a COM interface (eg: IMAPIProp) into a `Py{module}` class
    deriving from `Py{parent}`, declared in a generated `Py{module}.h`.

    Replaces the `-pythoncom` option of our old patched SWIG 1.1.
    """
    code = cpp.read_text()
    unexpected = RuntimeError(f"Unexpected SWIG output for COM interface {cpp}")
    module_match = re.search(r'^#define SWIG_name\s+"(\w+)"$', code, re.M)
    table = re.search(
        r"^static PyMethodDef SwigMethods\[\] = \{\n(.*?)^\};\n", code, re.M | re.S
    )
    if not module_match or not table:
        raise unexpected
    module = module_match[1]
    cls = f"Py{module}"
    # Some interfaces only have %native methods, and no wrappers
    wrappers_start = code.find("\nSWIGINTERN PyObject *_wrap_", 0, table.start()) + 1
    if not wrappers_start:
        wrappers_start = table.start()
    wrappers = code[wrappers_start : table.start()]

    # The wrappers become static methods, called with `self` as the PyIUnknown object.
    wrappers, count = re.subn(
        r"^SWIGINTERN PyObject \*_wrap_(\w+)\(PyObject \*SWIGUNUSEDPARM\(self\), PyObject \*args\) \{$",
        rf"PyObject *{cls}::\1(PyObject *self, PyObject *args) {{\n"
        + f"  {module} *_swig_self;\n"
        + "  if ((_swig_self=GetI(self))==NULL) return NULL;",
        wrappers,
        flags=re.M,
    )
    # They call the method on the COM interface, rather than a function.
    # (all our COM methods return an HRESULT, so have a `result`)
    wrappers, calls = re.subn(
        r"(\bresult = \([^()]*\))(\w+)\(", r"\1_swig_self->\2(", wrappers
    )
    if calls != count or "_wrap_" in wrappers:
        raise unexpected

    # SWIG gives its wrappers and method table C linkage, which C++ class members can't have.
    # (MSVC ignores it, GCC doesn't)
    extern_c_start = '#ifdef __cplusplus\nextern "C" {\n#endif\n'
    extern_c_end = "#ifdef __cplusplus\n}\n#endif\n"
    if not (
        code.rfind(extern_c_end, 0, wrappers_start)
        < code.rfind(extern_c_start, 0, wrappers_start)
        and code.find(extern_c_end, table.end()) != -1
    ):
        raise unexpected

    methods: dict[str, None] = {}  # ordered set
    entries: list[str] = []
    for name, func, flags, doc in re.findall(
        r'^\s*\{ \(char \*\)"(\w+)", (?:\(PyCFunction\))?(\w+), (\w+), (.*?)\},$',
        table[1],
        re.M,
    ):
        if func == "SWIG_PyInstanceMethod_New":  # Only used by proxy classes
            continue
        func = func.removeprefix("_wrap_")
        methods[func] = None
        entries.append(f'\t {{ "{name}", {cls}::{func}, {flags}, {doc} }},\n')

    code = (
        # Don't export SWIG's unused module init function.
        # (It can't be static: it has C linkage)
        "#define SWIGEXPORT\n"
        + code[:wrappers_start]
        + extern_c_end
        + wrappers
        + "static PyMethodDef SwigMethods[] = {\n"
        + "".join(entries)
        + "\t { NULL, NULL, 0, NULL }\n};\n"
        + f'PyComTypeObject {cls}::type("{cls}",\n'
        + f"\t&Py{parent}::type,\n"
        + f"\tsizeof({cls}),\n"
        + "\tSwigMethods,\n"
        + f"\tGET_PYCOM_CTOR({cls}));\n"
        + extern_c_start
        + code[table.end() :]
    )
    cpp.write_text(code)

    header = (
        f"class {cls} : public Py{parent}\n"
        + "{\npublic:\n"
        + f"MAKE_PYCOM_CTOR({cls});\n"
        + "static PyComTypeObject type;\n"
        + f"static {module} *GetI(PyObject *self);\n"
        + "".join(
            f"\tstatic PyObject *{method}(PyObject *self, PyObject *args);\n"
            for method in methods
        )
        + f"protected:\n\t{cls}(IUnknown *);\n\t~{cls}();\n"
        + "};\n\n"
    )
    header_path = cpp.with_name(f"{cls}.h")
    # Don't touch an unchanged header, so dependent sources aren't rebuilt.
    if not header_path.exists() or header_path.read_text() != header:
        header_path.write_text(header)


def expand_modules(module_dir: str | os.PathLike[str]):
    """Helper to allow our script specifications to include wildcards."""
    return [str(path.with_suffix("")) for path in Path(module_dir).rglob("*.py")]


# NOTE: somewhat counter-intuitively, a result list a-la:
# [('Lib/site-packages/pythonwin', ('pythonwin/License.txt',)),]
# will 'do the right thing' in terms of installing License.txt into
# 'Lib/site-packages/pythonwin/License.txt'.  We exploit this to
# get 'com/win32com/whatever' installed to 'win32com/whatever'
def convert_data_files(files: Iterable[str]):
    ret: list[tuple[str, tuple[str]]] = []
    for file in files:
        file = os.path.normpath(file)
        if file.find("*") >= 0:
            files_use = tuple(
                str(path)
                for path in Path(file).parent.rglob(os.path.basename(file))
                # Ignore pre-compiled bytecode
                if path.suffix != ".pyc"
            )
            if not files_use:
                raise RuntimeError(f"No files match '{file}'")
        else:
            if not os.path.isfile(file):
                raise RuntimeError(f"No file '{file}'")
            files_use = (file,)
        for fname in files_use:
            path_use = os.path.dirname(fname).removeprefix(f"com{os.sep}")
            ret.append((path_use, (fname,)))
    return ret


def convert_optional_data_files(files):
    ret = []
    for file in files:
        try:
            temp = convert_data_files([file])
        except RuntimeError as details:
            if not str(details.args[0]).startswith("No file"):
                raise
            logging.info("NOTE: Optional file %s not found - skipping", file)
        else:
            ret.append(temp[0])
    return ret


################################################################
if len(sys.argv) == 1:
    # distutils will print usage - print our docstring first.
    print(__doc__)
    print("Standard usage information follows:")

packages = [
    "win32com",
    "win32com.client",
    "win32com.demos",
    "win32com.makegw",
    "win32com.server",
    "win32com.servers",
    "win32com.test",
    "win32comext.adsi",
    "win32comext.axscript",
    "win32comext.axscript.client",
    "win32comext.axscript.server",
    "win32comext.axdebug",
    "win32comext.propsys",
    "win32comext.shell",
    "win32comext.mapi",
    "win32comext.ifilter",
    "win32comext.internet",
    "win32comext.axcontrol",
    "win32comext.taskscheduler",
    "win32comext.directsound",
    "win32comext.directsound.test",
    "win32comext.authorization",
    "win32comext.bits",
    "pythonwin.pywin",
    "pythonwin.pywin.debugger",
    "pythonwin.pywin.dialogs",
    "pythonwin.pywin.docking",
    "pythonwin.pywin.framework",
    "pythonwin.pywin.framework.editor",
    "pythonwin.pywin.framework.editor.color",
    "pythonwin.pywin.idle",
    "pythonwin.pywin.mfc",
    "pythonwin.pywin.scintilla",
    "pythonwin.pywin.tools",
    "isapi",
    "adodbapi",
]

py_modules = [*expand_modules("win32/lib"), "win32/winxpgui"]
ext_modules = (
    win32_extensions + com_extensions + pythonwin_extensions + other_extensions
)

cmdclass = {
    "build": my_build,
    "build_ext": my_build_ext,
    "install_data": my_install_data,
}

classifiers = [
    "Environment :: Win32 (MS Windows)",
    "Intended Audience :: Developers",
    "License :: OSI Approved :: Python Software Foundation License",
    "Development Status :: 5 - Production/Stable",
    "Operating System :: Microsoft :: Windows",
    "Programming Language :: Python :: 3.9",
    "Programming Language :: Python :: 3.10",
    "Programming Language :: Python :: 3.11",
    "Programming Language :: Python :: 3.12",
    "Programming Language :: Python :: 3.13",
    "Programming Language :: Python :: 3.14",
    "Programming Language :: Python :: 3.15",
    "Programming Language :: Python :: Free Threading :: 1 - Unstable",
    "Programming Language :: Python :: Implementation :: CPython",
]

dist = setup(
    name="pywin32",
    version=build_id,
    description="Python for Windows Extensions",
    long_description=(Path(__file__).parent / "README.md").read_text(),
    long_description_content_type="text/markdown",
    author="Mark Hammond (et al)",
    author_email="mhammond@skippinet.com.au",
    python_requires=">=3.9",
    project_urls={
        # https://docs.pypi.org/project_metadata/#general-url
        "Homepage": "https://github.com/mhammond/pywin32",
        "Changes": "https://github.com/mhammond/pywin32/blob/main/CHANGES.md",
        "Docs": "https://mhammond.github.io/pywin32/",
        "Bugs": "https://github.com/mhammond/pywin32/issues",
        # Arbitrary URLs (icons still recognized)
        "Support Requests": "https://github.com/mhammond/pywin32/discussions",
        "Mailing List": "https://mail.python.org/mailman/listinfo/python-win32",
    },
    # `license` must contain all licenses for the *distribution*
    # in the form of a SPDX license expression. See:
    # https://packaging.python.org/en/latest/specifications/pyproject-toml/#license
    # https://packaging.python.org/en/latest/specifications/core-metadata/#core-metadata-license-expression
    # https://packaging.python.org/en/latest/specifications/license-expression/
    license=" AND ".join(  # noqa: FLY002 # Entries broken by comment for readability and maintainability
        (
            "PSF-2.0",  # project root (explicit license file), https://github.com/mhammond/pywin32/issues/1127#issuecomment-393364022
            "BSD-3-Clause",  # Pythonwin, com, win32, win32com, win32comext, pywin32_system32 (explicit license file), https://github.com/mhammond/pywin32/issues/1127#issuecomment-393364022
            "(PSF-2.0 OR BSD-3-Clause)",  # isapi, https://github.com/mhammond/pywin32/issues/1744#issuecomment-917368167
            "Python-2.0.1",  # IDLE (bundled with Pythonwin)
            "MIT",  # MAPI
            "LGPL-2.1-or-later",  # ADO DB-API
        )
    ),
    license_files=(
        "**/[Ll]icense.txt",
        "**/LICENSE*",
        "isapi/README.txt",
    ),
    classifiers=classifiers,
    cmdclass=cmdclass,
    # This adds the scripts under Python3XX/Scripts, but doesn't actually do much
    scripts=[
        "win32/scripts/pywin32_postinstall.py",
        "win32/scripts/pywin32_testall.py",
    ],
    # This shortcuts `python -m win32.scripts.some_script` to just `some_script`
    entry_points={
        "console_scripts": [
            "pywin32_postinstall = win32.scripts.pywin32_postinstall:main",
            "pywin32_testall = win32.scripts.pywin32_testall:main",
        ]
    },
    ext_modules=ext_modules,
    package_dir={
        "win32com": "com/win32com",
        "win32comext": "com/win32comext",
        "pythonwin": "pythonwin",
    },
    packages=packages,
    py_modules=py_modules,
    data_files=convert_optional_data_files(["PyWin32.chm"])
    + convert_data_files(
        [
            "pythonwin/start_pythonwin.pyw",
            "pythonwin/pywin/*.cfg",
            "pythonwin/pywin/Demos/*.py",
            "pythonwin/pywin/Demos/app/*.py",
            "pythonwin/pywin/Demos/ocx/*.py",
            "win32/scripts/*.py",
            "win32/test/*.py",
            "win32/test/win32rcparser/test.rc",
            "win32/test/win32rcparser/test.h",
            "win32/test/win32rcparser/python.ico",
            "win32/test/win32rcparser/python.bmp",
            "win32/Demos/*.py",
            "win32/Demos/images/*.bmp",
            "com/win32com/readme.html",
            # Licenses
            "com/win32comext/mapi/NOTICE.md",
            "pythonwin/License.txt",
            "pythonwin/pywin/idle/*.txt",
            "win32/License.txt",
            # win32com test utility files.
            "com/win32com/test/*.idl",
            "com/win32com/test/*.js",
            "com/win32com/test/*.sct",
            "com/win32com/test/*.txt",
            "com/win32com/test/*.vbs",
            "com/win32com/test/*.xsl",
            # win32com docs
            "com/win32com/HTML/*.html",
            "com/win32com/HTML/image/*.gif",
            "com/win32comext/adsi/demos/*.py",
            # Active Scripting test and demos.
            "com/win32comext/axscript/test/*.py",
            "com/win32comext/axscript/test/*.pys",
            "com/win32comext/axscript/test/*.vbs",
            "com/win32comext/axscript/demos/*.pys",
            "com/win32comext/axscript/demos/*.htm*",
            "com/win32comext/axscript/demos/*.gif",
            "com/win32comext/axscript/demos/*.asp",
            "com/win32comext/mapi/demos/*.py",
            "com/win32comext/propsys/test/*.py",
            "com/win32comext/shell/test/*.py",
            "com/win32comext/shell/demos/servers/*.py",
            "com/win32comext/shell/demos/*.py",
            "com/win32comext/taskscheduler/test/*.py",
            "com/win32comext/ifilter/demos/*.py",
            "com/win32comext/authorization/demos/*.py",
            "com/win32comext/bits/test/*.py",
            # ISAPI
            "isapi/*.txt",
            "isapi/samples/*.py",
            "isapi/samples/*.txt",
            "isapi/doc/*.html",
            "isapi/test/*.py",
            "isapi/test/*.txt",
            # adodbapi
            "adodbapi/*.txt",
            "adodbapi/test/*.py",
            "adodbapi/examples/*.py",
        ]
    )
    # The headers and .lib files
    + [
        ("win32/include", ("win32/src/PyWinTypes.h",)),
        (
            "win32com/include",
            (
                "com/win32com/src/include/PythonCOM.h",
                "com/win32com/src/include/PythonCOMRegister.h",
                "com/win32com/src/include/PythonCOMServer.h",
            ),
        ),
    ]
    # And data files convert_data_files can't handle.
    + [
        ("", (str(version_file_path),)),
        ("pythonwin", (str(scintilla_licence_path),)),
        ("win32comext/mapi", (str(mapi_stubs_licence_path),)),
        ("win32com", ("com/License.txt",)),
        ("win32comext", ("com/License.txt",)),
        # pythoncom.py doesn't quite fit anywhere else.
        # Note we don't get an auto .pyc - but who cares?
        ("", ("com/pythoncom.py",)),
        ("", ("pywin32.pth",)),
    ],
)

# If we did any extension building, and report if we skipped any.
if "build_ext" in dist.command_obj:
    what_string = "built"
    if "install" in dist.command_obj:  # just to be purdy
        what_string += "/installed"
    # Print the list of extension modules we skipped building.
    excluded_extensions = dist.command_obj["build_ext"].excluded_extensions
    if excluded_extensions:
        # Set of extension names that are acceptable to skip for a release build
        skip_whitelist = set()
        if is_mingw:
            # On MinGW, allow excluded ext/exe due to missing ATL/MFC headers (typically PythonWin)
            skip_whitelist |= {
                ext.name
                for ext in [*pythonwin_extensions, *W32_exe_files]
                if "afxwin.h" in ext.optional_headers
            }
        skipped_ex = []
        print(f"*** NOTE: The following extensions were NOT {what_string}:")
        for ext, why in excluded_extensions:
            print(f" {ext.name}: {why}")
            if ext.name not in skip_whitelist:
                skipped_ex.append(ext.name)
        print("For more details on installing the correct libraries and headers,")
        print("please execute this script with no arguments (or see the docstring)")
        if skipped_ex:
            print(
                f"*** Non-zero exit status. Missing for complete release build: {skipped_ex}"
            )
            sys.exit(1000 + len(skipped_ex))
    else:
        print(f"All extension modules {what_string} OK")
