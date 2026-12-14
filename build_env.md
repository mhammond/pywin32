# Build environment

This describes how to setup the build environment for pywin32.

Double check the compiler version you need in the [Python wiki](https://wiki.python.org/moin/WindowsCompilers)
but note that Python 3.5+ all use version 14.X of the compiler, which, confusingly,
report themselves as V.19XX (eg, note in Python's banner, 3.5's "MSC v.1900", even 3.13's "MSC v.1941")

This compiler first shipped with Visual Studio 2015, although Visual Studio 2017+
all have this compiler available, just not installed by default.

## For Visual Studio 2017

- Install the [Build Tools for Visual Studio 2017](https://my.visualstudio.com/Downloads?q=Build%20Tools%20for%20Visual%20Studio%202017) (Version 15.0)\
  Public landing page: <https://visualstudio.microsoft.com/vs/older-downloads/#visual-studio-2017-family>\

In the Visual Studio Installer:

Locate the "Desktop development with C++" section:

Ensure the following components are installed:

- `VC++ 2015.3 v14.00 (v140) toolset for desktop`
- `Windows 10 SDK and UCRT SDK`
- `Visual C++ MFC for x86 and x64`

if you want to cross-compile for ARM, you will need at least the following (from "Individual Components")

- `Visual C++ compilers and libraries for ARM64`
- `Visual C++ for MFC for ARM64`

(You should be able to check everything you need is installed by opening a
command prompt and executing:

```shell
"C:\Program Files (x86)\Microsoft Visual Studio\2017\Professional\VC\Auxiliary\Build\vcvarsall.bat" x86_amd64 10.0.18362.0 -vcvars_ver=14.0
```

if that works, then executing:

```shell
cl
```

should report the compiler version:
> Microsoft (R) C/C++ Optimizing Compiler Version 19.00.24234.1 for x64

)

Note however that it's *not* necessary to configure the environment in this way for a build matching your machine's architecture, when no other compiler (like MinGW's `gcc`) is on `PATH`: Meson then sets it up itself. See [Build](#build) for the other cases.

## For Visual Studio 2019

- Install the [Build Tools for Visual Studio 2019](https://my.visualstudio.com/Downloads?q=Build%20Tools%20for%20Visual%20Studio%202019) (Version 16.0)\
  Public landing page: <https://visualstudio.microsoft.com/vs/older-downloads/#visual-studio-2019-family>\
- Maybe stop your virus scanner
- In `Visual Studio Installer`:
  - Select `Visual Studio Build Tools 2019`
    - Press `Modify`
      - In `Visual Studio Build Tools 2019`
        - Check `C++ build tools`
          - In the menu to the right, check:
            - `MSVC v142 - VS 2019 C++ x64/x86 build tools`
            - `Windows 10 SDK` (latest offered I guess? At time of writing, 10.0.18362)
            - `C++ MFC for latest v142 build tools (x86 & x64)`
            - `C++ ATL for latest v142 build tools`
        - If building for ARM64 (optional), select the "Individual Components" tab, and search for and select:
              - `MSVC v142 - VS 2019 C++ ARM64 build tools`
              - `C++ MFC for latest v142 build tools (ARM64)`
              - `C++ ATL for latest v142 build tools (ARM64)`
        - Press `Install` (~ 4.6 GB shown in the overview, but ~ 1.1 GB shown during download; approximately double with the ARM64 components)
- Restart your virus scanner
- Restart

## For Visual Studio 2022

- Install the [Build Tools for Visual Studio 2022](https://my.visualstudio.com/Downloads?q=Build%20Tools%20for%20Visual%20Studio%202022) (Version 17.2 [LTSC] or 17.14)\
  Public landing page: <https://visualstudio.microsoft.com/vs/older-downloads/#visual-studio-2022-family>\
  Note that `17.6` is the last version that supports Windows 8.1. See [Evergreen bootstrappers](https://learn.microsoft.com/en-us/visualstudio/releases/2022/release-history#evergreen-bootstrappers).\
  Direct link for [Build Tools 17.6](https://aka.ms/vs/17/release.ltsc.17.6/vs_buildtools.exe).\
- Maybe stop your virus scanner
- In `Visual Studio Installer`:
  - Select `Visual Studio Build Tools 2022`
    - Press `Modify`
      - In `Visual Studio Build Tools 2022`
        - Check `Desktop development with C++`
          - In the menu to the right, check:
            - `MSVC v143 - VS 2022 C++ x64/x86 build tools`
            - `Windows 10 SDK`
            - `C++ MFC for latest v143 build tools (x86 & x64)`
            - `C++ ATL for latest v143 build tools`
        - If building for ARM64 (optional), select the "Individual Components" tab, and search for and select:
              - `MSVC v143 - VS 2022 C++ ARM64/ARM64EC build tools (Latest)`
              - `C++ MFC for latest v143 build tools (ARM64/ARM64EC)`
              - `C++ ATL for latest v143 build tools (ARM64/ARM64EC)`
        - Press `Install`
- Restart your virus scanner
- Restart

## For Visual Studio 2026

- Install the [Visual Studio 2026](https://visualstudio.microsoft.com/downloads/) (`VisualStudioSetup.exe`)\
- Maybe stop your virus scanner
- In `Visual Studio Installer`:
  - Select `Visual Studio Build Tools 2026`
    - Press `Modify`
      - In `Visual Studio Build Tools 2026`
        - Check `Desktop development with C++`
          - In the menu to the right, check:
            - `MSVC Build Tools fir x64/x86 (Latest)` (checked by default)
            - `Windows 11 SDK` (checked by default)
            - `C++ ATL for x64/x86 (Latest MSVC)`
            - `C++ MFC for x64/x86 (Latest MSVC)`
        - If building for ARM64 (optional), select the "Individual Components" tab, and search for and select:
              - `MSVC v145 - VS 2026 C++ ARM64/ARM64EC build tools (Latest)`
              - `C++ MFC for latest v145 build tools (ARM64/ARM64EC)`
              - `C++ ATL for latest v145 build tools (ARM64/ARM64EC)`
        - Press `Install`
- Restart your virus scanner
- Restart

### Microsoft Message Compiler

The Microsoft Message Compiler (`mc.exe`) comes with the Windows SDK. The MSVC environment (`vcvarsall.bat`, or the one Meson sets up) puts it on `PATH`. Test with

```shell
where mc
```

# Build

pywin32 builds with [meson-python](https://mesonbuild.com/meson-python/). Once everything is setup, just execute the following from the pywin32 directory:

```shell
pip install . -v
```

Meson sets up the MSVC environment for your machine's architecture by itself, unless it finds another compiler on `PATH`. In that case, either add `--config-settings=setup-args=--vsenv` to force it, or set up the environment yourself first. Setting it up yourself is also how to build for another architecture, like 32-bit Python on a 64-bit machine:

```shell
"C:\Program Files (x86)\Microsoft Visual Studio\XXXX\BuildTools\VC\Auxiliary\Build\vcvarsall.bat" x64_x86
py -3.14-32 -m pip install . -v
```

Some modules need SDKs that aren't always installed (MFC for Pythonwin, DirectSound). The build skips them and says so in its `-v` output. If the build actually fails with your configuration, please [open an issue](https://github.com/mhammond/pywin32/issues).

## Cross-compiling for ARM64 (Microsoft Visual C++ 14.1 and up)

- Follow the `For Visual Studio XXXX` instructions above and pick the optional ARM64 build tools

- Download prebuilt Python ARM64 binaries to a temporary location on your machine. You will need this location in a later step.
  - This script downloads a Python ARM64 build [from NuGet](https://www.nuget.org/packages/pythonarm64/#versions-tab) that matches the version you used to run it. It also writes a Meson cross file, `cross-arm64.ini`, that points the build at them.

    ```shell
    python .github\workflows\download-arm64-libs.py arm64libs
    ```

- Set up the ARM64 cross-compilation environment. Meson only ever sets up an environment for your machine's own architecture.

    ```shell
    "C:\Program Files (x86)\Microsoft Visual Studio\XXXX\BuildTools\VC\Auxiliary\Build\vcvarsall.bat" x64_arm64
    ```

- Build the wheel, passing the cross file from earlier by its absolute path.

    ```shell
    python -m build --wheel "--config-setting=setup-args=--cross-file=%CD%\arm64libs\cross-arm64.ini"
    ```

- Retag the wheel for ARM64. On Windows, Python's `sysconfig` always reports the running Python's platform, so the wheel comes out named like an x64 one (`win_amd64`), although its content is ARM64. This uses [`wheel`](https://pypi.org/project/wheel/) through [uv](https://docs.astral.sh/uv/):

    ```shell
    uvx --from wheel==0.48.0 wheel tags --platform-tag=win_arm64 --remove "<path to wheel>"
    ```

- Copy the built wheel to the target machine and install directly:

    ```shell
    pip install "<path to wheel>" -v
    ```
