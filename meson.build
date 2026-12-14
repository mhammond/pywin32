project(
  'pywin32',
  'cpp',
  meson_version: '>=1.10.0',
  default_options: [
    'buildtype=release',
    'b_ndebug=if-release',
    # vc++17 rather than c++17 for MSVC: c++17 adds /permissive-, and the code still relies on
    # non-conforming idioms, like passing string literals to char * parameters.
    # TODO: Make the code conform, then use c++17 for MSVC too.
    'cpp_std=vc++17,c++17',
  ],
)

fs = import('fs')
windows = import('windows')
py = import('python').find_installation(pure: false)
cxx = meson.get_compiler('cpp')

is_msvc = cxx.get_argument_syntax() == 'msvc'
cpu = host_machine.cpu_family()
py_version = py.language_version()
py_ver = py_version.replace('.', '')
pkg_dir = py.get_install_dir()

# Building for a debug Python (python_d.exe): every binary gets the _d suffix it looks for
python_debug = get_option('python_debug')
is_debug_python = python_debug.enabled() or (
  python_debug.auto()
  and not meson.is_cross_build()
  and py.get_variable('EXT_SUFFIX', '').startswith('_d.')
)
dbg = is_debug_python ? '_d' : ''

# The build number, from pyproject.toml's [project] table. fs.read() also reconfigures when it changes.
build_id = fs.read('pyproject.toml').split('\nversion = "')[1].split('"')[0]
# For the version resources. The build number gets a patch level if it has none, eg: 3.14.312.0
build_id_patch = build_id
if not build_id_patch.contains('.')
  build_id_patch += '.0'
endif
pywin32_version = f'@py_version@.@build_id_patch@'
message(f'Building pywin32 @pywin32_version@')

if meson.is_cross_build()
  # The build machine's Python can't be linked into Windows binaries,
  # so the cross file points at the target Windows Python instead.
  python_dep = declare_dependency(
    include_directories: include_directories(
      meson.get_external_property('python_include_dir'),
      is_system: true,
    ),
    link_args: [meson.get_external_property('python_library')]
    # MSVC's pyconfig.h also asks the linker for python3XX.lib by name
    + (is_msvc ? ['/LIBPATH:' + fs.parent(meson.get_external_property('python_library'))] : []),
  )
else
  python_dep = py.dependency()
endif

################################################################
# Compiler and linker flags

add_project_arguments(
  '-D_CRT_SECURE_NO_WARNINGS',
  # CRYPT_DECRYPT_MESSAGE_PARA.dwflags is in an ifdef for some unknown reason, see mhammond/pywin32#1444
  '-DCRYPT_DECRYPT_MESSAGE_PARA_HAS_EXTRA_FIELDS',
  # Minimum Windows version supported (Windows 7)
  # https://learn.microsoft.com/en-us/cpp/porting/modifying-winver-and-win32-winnt
  '-D_WIN32_WINNT=0x601',
  '-DWINVER=0x601',
  # Always Unicode since Python 3
  '-DUNICODE',
  '-D_UNICODE',
  language: 'cpp',
)

if is_msvc
  # Like Python, always produce debug info, even in release builds.
  # /Z7 keeps it in each object, so parallel compiles don't fight over a shared .pdb
  add_project_arguments('/Z7', language: 'cpp')
  add_project_link_arguments(
    '/DEBUG',
    # Our .rc files provide their own manifest
    '/MANIFEST:NO',
    # PyWinTypes.h, PythonCOM.h and win32ui.h ask for their import library by name with
    # #pragma comment(lib), for third party extensions. Here, link_with passes the real ones.
    f'/NODEFAULTLIB:pywintypes@dbg@.lib',
    f'/NODEFAULTLIB:pythoncom@dbg@.lib',
    f'/NODEFAULTLIB:win32ui@dbg@.lib',
    language: 'cpp',
  )
else
  arch_defines = {
    'x86_64': ['-D_M_X64', '-D_AMD64_'],
    'aarch64': ['-D_M_ARM64', '-D_ARM64_'],
    'x86': ['-D_M_IX86', '-D_X86_'],
  }
  add_project_arguments(
    # Required for Windows-specific Python C API, like PyUnicode_DecodeMBCS
    '-DMS_WINDOWS',
    arch_defines[cpu],
    # More lenient about non-standard C++ code, as this project was based on MSVC
    '-fpermissive',
    # MS-specific syntax and idioms, namely anonymous structs/unions
    '-fms-extensions',
    language: 'cpp',
  )
  if not get_option('debug')
    # Strip release binaries. meson-python packs the build outputs as they are,
    # so the strip option would only apply to a `meson install`.
    add_project_link_arguments('-s', language: 'cpp')
  endif
  if cxx.get_linker_id() == 'ld.lld'
    # Clang honors PythonCOM.h's #pragma comment(lib) as well, and lld fails on a missing default library.
    # Like with MSVC above, link_with passes the real one.
    add_project_link_arguments(f'-Wl,-Xlink=-nodefaultlib:pythoncom@dbg@.lib', language: 'cpp')
  endif
endif

common_inc = include_directories('com/win32com/src/include', 'win32/src')

# Optional SDKs: their extensions are skipped when the headers can't be found
features = {
  # MinGW has no MFC
  'mfc': cxx.has_header('afxwin.h'),
  'dsound': cxx.has_header('dsound.h'),
}

################################################################
# Code generators

if build_machine.system() == 'windows'
  swig = [find_program('SWIG/swig.exe')]
else
  swig = [find_program('wine'), files('SWIG/swig.exe')]
endif
swig_lib = meson.current_source_dir() / 'SWIG' / 'swig_lib'
swig_deps = files(
  'SWIG/swig_lib/python/defarg.swg',
  'SWIG/swig_lib/python/pyexp.swg',
  'SWIG/swig_lib/python/python.swg',
  'SWIG/swig_lib/python/pythoncom.i',
  'SWIG/swig_lib/python/pywin32.i',
  'SWIG/swig_lib/python/pywintypes.i',
  'SWIG/swig_lib/python/typemaps.i',
)

# SWIG interfaces generating a COM class rather than a module, and the interface it derives from.
# Besides the .cpp, SWIG writes the class's header to its working directory (the build directory).
swig_com_classes = {
  'PyIMailUser': 'IMAPIContainer',
  'PyIABContainer': 'IMAPIContainer',
  'PyIAddrBook': 'IMAPIProp',
  'PyIAttach': 'IMAPIProp',
  'PyIDistList': 'IMAPIContainer',
  'PyIMAPIContainer': 'IMAPIProp',
  'PyIMAPIFolder': 'IMAPIContainer',
  'PyIMAPIProp': '',  # '' == default base
  'PyIMAPISession': '',
  'PyIMAPIStatus': 'IMAPIProp',
  'PyIMAPITable': '',
  'PyIMessage': 'IMAPIProp',
  'PyIMsgServiceAdmin': '',
  'PyIMsgServiceAdmin2': 'IMsgServiceAdmin',
  'PyIProviderAdmin': '',
  'PyIMsgStore': 'IMAPIProp',
  'PyIProfAdmin': '',
  'PyIProfSect': 'IMAPIProp',
  'PyIConverterSession': '',
  'PyIExchangeManageStore': '',
  'PyIExchangeManageStoreEx': '',
  # ADSI
  'PyIADsContainer': 'IDispatch',
  'PyIADsDeleteOps': 'IDispatch',
  'PyIADsUser': 'IADs',
  'PyIDirectoryObject': '',
  'PyIDirectorySearch': '',
  'PyIDsObjectPicker': '',
  'PyIADs': 'IDispatch',
}
# .i files that are only %include'd by others
swig_include_files = ['mapilib', 'adsilib']

# Message compiler: .mc -> .h for the C++ sources, and .rc + .bin for the resources.
# -b prefixes the .bin with the .mc name, so several .mc can share one build dir.
# mc.exe numbers the .bin after the LANGID (English: 0x409), windmc after the language's position.
mc = find_program(is_msvc ? 'mc' : 'windmc')
mc_bin_suffix = is_msvc ? '_MSG00409.bin' : '_MSG00001.bin'

# Version information resource for each binary
version_rc_in = files('build_tools/version.rc.in')
version_config = {
  'VERSION': pywin32_version,
  'VERSION_COMMAS': pywin32_version.replace('.', ','),
  'FILE_FLAGS': is_debug_python ? '0x3L' : '0x0L',
}

################################################################
# Binaries
#
# In dependency order: a target can link with the ones above it.
# Keys:
# - dir: install directory, relative to site-packages
# - kind: module (the default, a .pyd), library (a .pyd others link with), system32 (pywintypesXY.dll
#   and pythoncomXY.dll), dll (a plain DLL), console_exe or windows_exe
# - sources: .cpp, .i (SWIG), .mc (message compiler) and .rc files
# - libs: system libraries. delay_load: system DLLs loaded on first use, with MSVC
# - link_with: other binaries from this table. pywintypes is always linked,
#   pythoncom for everything in win32comext and win32ui for the rest of Pythonwin.
# - ship_implib: install a copy of the import library there, for third party extensions
# - requires: an optional SDK from `features`. Everything in Pythonwin requires MFC.

binaries = {
  'pywintypes': {
    'dir': 'pywin32_system32',
    'kind': 'system32',
    'sources': [
      'win32/src/PyACL.cpp',
      'win32/src/PyDEVMODE.cpp',
      'win32/src/PyHANDLE.cpp',
      'win32/src/PyIID.cpp',
      'win32/src/PyLARGE_INTEGER.cpp',
      'win32/src/PyOVERLAPPED.cpp',
      'win32/src/PySECURITY_ATTRIBUTES.cpp',
      'win32/src/PySECURITY_DESCRIPTOR.cpp',
      'win32/src/PySID.cpp',
      'win32/src/PyTime.cpp',
      'win32/src/PyUnicode.cpp',
      'win32/src/PyWAVEFORMATEX.cpp',
      'win32/src/PyWinTypesmodule.cpp',
    ],
    'libs': ['advapi32', 'user32', 'ole32', 'oleaut32'],
    'cpp_args': ['-DBUILD_PYWINTYPES'],
    'ship_implib': 'win32/libs',
  },
  'pythoncom': {
    'dir': 'pywin32_system32',
    'kind': 'system32',
    'sources': [
      'com/win32com/src/dllmain.cpp',
      'com/win32com/src/ErrorUtils.cpp',
      'com/win32com/src/MinGWGUIDs.cpp',
      'com/win32com/src/MiscTypes.cpp',
      'com/win32com/src/oleargs.cpp',
      'com/win32com/src/PyComHelpers.cpp',
      'com/win32com/src/PyFactory.cpp',
      'com/win32com/src/PyGatewayBase.cpp',
      'com/win32com/src/PyIBase.cpp',
      'com/win32com/src/PyIClassFactory.cpp',
      'com/win32com/src/PyIDispatch.cpp',
      'com/win32com/src/PyIUnknown.cpp',
      'com/win32com/src/PyRecord.cpp',
      'com/win32com/src/extensions/PySTGMEDIUM.cpp',
      'com/win32com/src/PyStorage.cpp',
      'com/win32com/src/PythonCOM.cpp',
      'com/win32com/src/Register.cpp',
      'com/win32com/src/stdafx.cpp',
      'com/win32com/src/univgw.cpp',
      'com/win32com/src/univgw_dataconv.cpp',
      'com/win32com/src/extensions/PyFUNCDESC.cpp',
      'com/win32com/src/extensions/PyGConnectionPoint.cpp',
      'com/win32com/src/extensions/PyGConnectionPointContainer.cpp',
      'com/win32com/src/extensions/PyGEnumVariant.cpp',
      'com/win32com/src/extensions/PyGErrorLog.cpp',
      'com/win32com/src/extensions/PyGPersist.cpp',
      'com/win32com/src/extensions/PyGPersistPropertyBag.cpp',
      'com/win32com/src/extensions/PyGPersistStorage.cpp',
      'com/win32com/src/extensions/PyGPersistStream.cpp',
      'com/win32com/src/extensions/PyGPersistStreamInit.cpp',
      'com/win32com/src/extensions/PyGPropertyBag.cpp',
      'com/win32com/src/extensions/PyGStream.cpp',
      'com/win32com/src/extensions/PyIBindCtx.cpp',
      'com/win32com/src/extensions/PyICatInformation.cpp',
      'com/win32com/src/extensions/PyICatRegister.cpp',
      'com/win32com/src/extensions/PyIConnectionPoint.cpp',
      'com/win32com/src/extensions/PyIConnectionPointContainer.cpp',
      'com/win32com/src/extensions/PyICreateTypeInfo.cpp',
      'com/win32com/src/extensions/PyICreateTypeLib.cpp',
      'com/win32com/src/extensions/PyICreateTypeLib2.cpp',
      'com/win32com/src/extensions/PyIDataObject.cpp',
      'com/win32com/src/extensions/PyIDropSource.cpp',
      'com/win32com/src/extensions/PyIDropTarget.cpp',
      'com/win32com/src/extensions/PyIEnumCATEGORYINFO.cpp',
      'com/win32com/src/extensions/PyIEnumConnectionPoints.cpp',
      'com/win32com/src/extensions/PyIEnumConnections.cpp',
      'com/win32com/src/extensions/PyIEnumFORMATETC.cpp',
      'com/win32com/src/extensions/PyIEnumGUID.cpp',
      'com/win32com/src/extensions/PyIEnumSTATPROPSETSTG.cpp',
      'com/win32com/src/extensions/PyIEnumSTATPROPSTG.cpp',
      'com/win32com/src/extensions/PyIEnumSTATSTG.cpp',
      'com/win32com/src/extensions/PyIEnumString.cpp',
      'com/win32com/src/extensions/PyIEnumVARIANT.cpp',
      'com/win32com/src/extensions/PyIErrorLog.cpp',
      'com/win32com/src/extensions/PyIExternalConnection.cpp',
      'com/win32com/src/extensions/PyIGlobalInterfaceTable.cpp',
      'com/win32com/src/extensions/PyILockBytes.cpp',
      'com/win32com/src/extensions/PyIMoniker.cpp',
      'com/win32com/src/extensions/PyIOleWindow.cpp',
      'com/win32com/src/extensions/PyIPersist.cpp',
      'com/win32com/src/extensions/PyIPersistFile.cpp',
      'com/win32com/src/extensions/PyIPersistPropertyBag.cpp',
      'com/win32com/src/extensions/PyIPersistStorage.cpp',
      'com/win32com/src/extensions/PyIPersistStream.cpp',
      'com/win32com/src/extensions/PyIPersistStreamInit.cpp',
      'com/win32com/src/extensions/PyIPropertyBag.cpp',
      'com/win32com/src/extensions/PyIPropertySetStorage.cpp',
      'com/win32com/src/extensions/PyIPropertyStorage.cpp',
      'com/win32com/src/extensions/PyIProvideClassInfo.cpp',
      'com/win32com/src/extensions/PyIRunningObjectTable.cpp',
      'com/win32com/src/extensions/PyIServiceProvider.cpp',
      'com/win32com/src/extensions/PyIStorage.cpp',
      'com/win32com/src/extensions/PyIStream.cpp',
      'com/win32com/src/extensions/PyIType.cpp',
      'com/win32com/src/extensions/PyITypeObjects.cpp',
      'com/win32com/src/extensions/PyTYPEATTR.cpp',
      'com/win32com/src/extensions/PyVARDESC.cpp',
      'com/win32com/src/extensions/PyICancelMethodCalls.cpp',
      'com/win32com/src/extensions/PyIContext.cpp',
      'com/win32com/src/extensions/PyIEnumContextProps.cpp',
      'com/win32com/src/extensions/PyIClientSecurity.cpp',
      'com/win32com/src/extensions/PyIServerSecurity.cpp',
    ],
    'libs': ['oleaut32', 'ole32', 'user32', 'urlmon', 'oleacc', 'uuid'],
    'cpp_args': ['-DBUILD_PYTHONCOM'],
    # Only MSVC builds have ever used this .def
    'msvc_module_defs': 'com/win32com/src/PythonCOM.def',
    'ship_implib': 'win32com/libs',
  },
  'axscript': {
    'dir': 'win32comext/axscript',
    'kind': 'library',
    'sources': [
      'com/win32comext/axscript/src/AXScript.cpp',
      'com/win32comext/axscript/src/GUIDs.cpp',
      'com/win32comext/axscript/src/PyGActiveScript.cpp',
      'com/win32comext/axscript/src/PyGActiveScriptError.cpp',
      'com/win32comext/axscript/src/PyGActiveScriptParse.cpp',
      'com/win32comext/axscript/src/PyGActiveScriptSite.cpp',
      'com/win32comext/axscript/src/PyGObjectSafety.cpp',
      'com/win32comext/axscript/src/PyIActiveScript.cpp',
      'com/win32comext/axscript/src/PyIActiveScriptError.cpp',
      'com/win32comext/axscript/src/PyIActiveScriptParse.cpp',
      'com/win32comext/axscript/src/PyIActiveScriptParseProcedure.cpp',
      'com/win32comext/axscript/src/PyIActiveScriptSite.cpp',
      'com/win32comext/axscript/src/PyIMultiInfos.cpp',
      'com/win32comext/axscript/src/PyIObjectSafety.cpp',
      'com/win32comext/axscript/src/stdafx.cpp',
    ],
    'cpp_args': ['-DPY_BUILD_AXSCRIPT'],
    'ship_implib': 'win32com/libs',
  },
  'win32ui': {
    'dir': 'pythonwin',
    'kind': 'library',
    'sources': [
      'pythonwin/dbgthread.cpp',
      'pythonwin/dibapi.cpp',
      'pythonwin/dllmain.cpp',
      'pythonwin/pythondoc.cpp',
      'pythonwin/pythonppage.cpp',
      'pythonwin/pythonpsheet.cpp',
      'pythonwin/pythonRichEditCntr.cpp',
      'pythonwin/pythonRichEditDoc.cpp',
      'pythonwin/pythonview.cpp',
      'pythonwin/stdafx.cpp',
      'pythonwin/win32app.cpp',
      'pythonwin/win32assoc.cpp',
      'pythonwin/win32bitmap.cpp',
      'pythonwin/win32brush.cpp',
      'pythonwin/win32cmd.cpp',
      'pythonwin/win32cmdui.cpp',
      'pythonwin/win32context.cpp',
      'pythonwin/win32control.cpp',
      'pythonwin/win32ctledit.cpp',
      'pythonwin/win32ctrlList.cpp',
      'pythonwin/win32ctrlRichEdit.cpp',
      'pythonwin/win32ctrlTree.cpp',
      'pythonwin/win32dc.cpp',
      'pythonwin/win32dlg.cpp',
      'pythonwin/win32dlgbar.cpp',
      'pythonwin/win32dll.cpp',
      'pythonwin/win32doc.cpp',
      'win32/src/win32dynamicdialog.cpp',
      'pythonwin/win32font.cpp',
      'pythonwin/win32gdi.cpp',
      'pythonwin/win32ImageList.cpp',
      'pythonwin/win32menu.cpp',
      'pythonwin/win32notify.cpp',
      'pythonwin/win32pen.cpp',
      'pythonwin/win32prinfo.cpp',
      'pythonwin/win32prop.cpp',
      'pythonwin/win32rgn.cpp',
      'pythonwin/win32RichEdit.cpp',
      'pythonwin/win32RichEditDocTemplate.cpp',
      'pythonwin/win32splitter.cpp',
      'pythonwin/win32template.cpp',
      'pythonwin/win32thread.cpp',
      'pythonwin/win32toolbar.cpp',
      'pythonwin/win32tooltip.cpp',
      'pythonwin/win32ui.rc',
      'pythonwin/win32uimodule.cpp',
      'pythonwin/win32util.cpp',
      'pythonwin/win32view.cpp',
      'pythonwin/win32virt.cpp',
      'pythonwin/win32win.cpp',
    ],
    'cpp_args': ['-DBUILD_PYW'],
  },
  'perfmondata': {
    'dir': 'win32',
    'sources': [
      'win32/src/PerfMon/PyPerfMsgs.mc',
      'win32/src/PerfMon/perfmondata.cpp',
    ],
    'libs': ['advapi32'],
    # Loaded by Windows performance monitoring, not Python
    'kind': 'dll',
    # Only MSVC builds have ever used this .def
    'msvc_module_defs': 'win32/src/PerfMon/perfmondata.def',
  },
  'mmapfile': {
    'dir': 'win32',
    'sources': ['win32/src/mmapfilemodule.cpp'],
  },
  'odbc': {
    'dir': 'win32',
    'sources': ['win32/src/odbc.cpp'],
    'libs': ['odbc32', 'odbccp32'],
  },
  'perfmon': {
    'dir': 'win32',
    'sources': [
      'win32/src/PerfMon/MappingManager.cpp',
      'win32/src/PerfMon/PerfCounterDefn.cpp',
      'win32/src/PerfMon/PerfObjectType.cpp',
      'win32/src/PerfMon/PyPerfMon.cpp',
    ],
    'libs': ['loadperf'],
  },
  'timer': {
    'dir': 'win32',
    'sources': ['win32/src/timermodule.cpp'],
    'libs': ['user32'],
  },
  'win32cred': {
    'dir': 'win32',
    'sources': ['win32/src/win32credmodule.cpp'],
    'libs': ['advapi32', 'credui'],
  },
  'win32crypt': {
    'dir': 'win32',
    'sources': [
      'win32/src/win32crypt/win32cryptmodule.cpp',
      'win32/src/win32crypt/win32crypt_structs.cpp',
      'win32/src/win32crypt/PyCERTSTORE.cpp',
      'win32/src/win32crypt/PyCERT_CONTEXT.cpp',
      'win32/src/win32crypt/PyCRYPTHASH.cpp',
      'win32/src/win32crypt/PyCRYPTKEY.cpp',
      'win32/src/win32crypt/PyCRYPTMSG.cpp',
      'win32/src/win32crypt/PyCRYPTPROV.cpp',
      'win32/src/win32crypt/PyCTL_CONTEXT.cpp',
    ],
    'libs': ['crypt32', 'advapi32'],
  },
  'win32file': {
    'dir': 'win32',
    'sources': [
      'win32/src/win32file.i',
      'win32/src/win32file_comm.cpp',
    ],
    'libs': ['ws2_32', 'mswsock', 'sfc', 'advapi32'],
  },
  'win32event': {
    'dir': 'win32',
    'sources': ['win32/src/win32event.i'],
    'libs': ['user32'],
  },
  'win32clipboard': {
    'dir': 'win32',
    'sources': ['win32/src/win32clipboardmodule.cpp'],
    'libs': ['gdi32', 'user32', 'shell32'],
  },
  'win32job': {
    'dir': 'win32',
    'sources': ['win32/src/win32job.i'],
    'libs': ['user32'],
  },
  'win32lz': {
    'dir': 'win32',
    'sources': ['win32/src/win32lzmodule.cpp'],
    'libs': ['lz32'],
  },
  'win32net': {
    'dir': 'win32',
    'sources': [
      'win32/src/win32net/win32netfile.cpp',
      'win32/src/win32net/win32netgroup.cpp',
      'win32/src/win32net/win32netmisc.cpp',
      'win32/src/win32net/win32netmodule.cpp',
      'win32/src/win32net/win32netsession.cpp',
      'win32/src/win32net/win32netuse.cpp',
      'win32/src/win32net/win32netuser.cpp',
    ],
    'libs': ['netapi32', 'advapi32'],
  },
  'win32pdh': {
    'dir': 'win32',
    'sources': ['win32/src/win32pdhmodule.cpp'],
    'libs': ['pdh'],
  },
  'win32pipe': {
    'dir': 'win32',
    'sources': ['win32/src/win32pipe.i'],
  },
  'win32print': {
    'dir': 'win32',
    'sources': ['win32/src/win32print/win32print.cpp'],
    'libs': ['winspool', 'user32', 'gdi32'],
  },
  'win32process': {
    'dir': 'win32',
    'sources': ['win32/src/win32process.i'],
    'libs': ['advapi32', 'user32'],
  },
  'win32profile': {
    'dir': 'win32',
    'sources': ['win32/src/win32profilemodule.cpp'],
    'libs': ['userenv'],
  },
  'win32ras': {
    'dir': 'win32',
    'sources': ['win32/src/win32rasmodule.cpp'],
    'libs': ['rasapi32', 'user32'],
  },
  'win32security': {
    'dir': 'win32',
    'sources': [
      'win32/src/win32security.i',
      'win32/src/win32security_sspi.cpp',
      'win32/src/win32security_ds.cpp',
    ],
    'libs': ['advapi32', 'user32', 'netapi32', 'secur32', 'ntdsapi'],
  },
  'win32service': {
    'dir': 'win32',
    'sources': [
      'win32/src/win32service_messages.mc',
      'win32/src/win32service.i',
    ],
    'libs': ['advapi32', 'oleaut32', 'user32'],
  },
  'win32trace': {
    'dir': 'win32',
    'sources': ['win32/src/win32trace.cpp'],
    'libs': ['advapi32'],
  },
  'win32wnet': {
    'dir': 'win32',
    'sources': [
      'win32/src/win32wnet/PyNCB.cpp',
      'win32/src/win32wnet/PyNetresource.cpp',
      'win32/src/win32wnet/win32wnet.cpp',
    ],
    'libs': ['netapi32', 'mpr'],
  },
  'win32inet': {
    'dir': 'win32',
    'sources': [
      'win32/src/win32inet.i',
      'win32/src/win32inet_winhttp.cpp',
    ],
    'libs': ['wininet', 'winhttp'],
  },
  'win32console': {
    'dir': 'win32',
    'sources': ['win32/src/win32consolemodule.cpp'],
    'libs': ['kernel32'],
  },
  'win32ts': {
    'dir': 'win32',
    'sources': ['win32/src/win32tsmodule.cpp'],
    'libs': ['wtsapi32'],
  },
  '_win32sysloader': {
    'dir': 'win32',
    'sources': ['win32/src/_win32sysloader.cpp'],
  },
  'win32transaction': {
    'dir': 'win32',
    'sources': ['win32/src/win32transactionmodule.cpp'],
    'libs': ['kernel32', 'ktmw32'],
  },
  'win32evtlog': {
    'dir': 'win32',
    'sources': [
      'win32/src/win32evtlog_messages.mc',
      'win32/src/win32evtlog.i',
    ],
    'libs': ['advapi32', 'oleaut32'],
    'delay_load': ['wevtapi'],
  },
  'win32api': {
    'dir': 'win32',
    'sources': [
      'win32/src/win32apimodule.cpp',
      'win32/src/win32api_display.cpp',
      'win32/src/win32api_cputopo.cpp',
    ],
    'libs': ['user32', 'advapi32', 'shell32', 'version', 'secur32'],
    'delay_load': ['powrprof'],
  },
  'win32gui': {
    'dir': 'win32',
    'sources': [
      'win32/src/win32dynamicdialog.cpp',
      'win32/src/win32gui.i',
    ],
    'libs': ['gdi32', 'user32', 'comdlg32', 'comctl32', 'shell32', 'msimg32'],
    'cpp_args': ['-DWIN32GUI'],
  },
  '_winxptheme': {
    'dir': 'win32',
    'sources': ['win32/src/_winxptheme.i'],
    'libs': ['gdi32', 'user32', 'comdlg32', 'comctl32', 'shell32', 'uxtheme'],
  },
  'servicemanager': {
    'dir': 'win32',
    'sources': [
      'win32/src/PythonServiceMessages.mc',
      'win32/src/PythonService.cpp',
    ],
    'libs': ['user32', 'ole32', 'advapi32', 'shell32'],
    'cpp_args': ['-DPYSERVICE_BUILD_DLL'],
  },
  'win32help': {
    'dir': 'win32',
    'sources': ['win32/src/win32helpmodule.cpp'],
    'libs': ['htmlhelp', 'user32', 'advapi32'],
  },
  'adsi': {
    'dir': 'win32comext/adsi',
    'sources': [
      'com/win32comext/adsi/src/adsi.i',
      'com/win32comext/adsi/src/PyIADsContainer.i',
      'com/win32comext/adsi/src/PyIADsUser.i',
      'com/win32comext/adsi/src/PyIADsDeleteOps.i',
      'com/win32comext/adsi/src/PyIDirectoryObject.i',
      'com/win32comext/adsi/src/PyIDirectorySearch.i',
      'com/win32comext/adsi/src/PyIDsObjectPicker.i',
      'com/win32comext/adsi/src/adsilib.i',
      'com/win32comext/adsi/src/PyADSIUtil.cpp',
      'com/win32comext/adsi/src/PyDSOPObjects.cpp',
      'com/win32comext/adsi/src/PyIADs.cpp',
    ],
    'libs': ['activeds', 'adsiid', 'user32', 'advapi32'],
  },
  'axcontrol': {
    'dir': 'win32comext/axcontrol',
    'sources': [
      'com/win32comext/axcontrol/src/AXControl.cpp',
      'com/win32comext/axcontrol/src/PyIOleControl.cpp',
      'com/win32comext/axcontrol/src/PyIOleControlSite.cpp',
      'com/win32comext/axcontrol/src/PyIOleInPlaceActiveObject.cpp',
      'com/win32comext/axcontrol/src/PyIOleInPlaceSiteEx.cpp',
      'com/win32comext/axcontrol/src/PyISpecifyPropertyPages.cpp',
      'com/win32comext/axcontrol/src/PyIOleInPlaceUIWindow.cpp',
      'com/win32comext/axcontrol/src/PyIOleInPlaceFrame.cpp',
      'com/win32comext/axcontrol/src/PyIObjectWithSite.cpp',
      'com/win32comext/axcontrol/src/PyIOleInPlaceObject.cpp',
      'com/win32comext/axcontrol/src/PyIOleInPlaceSiteWindowless.cpp',
      'com/win32comext/axcontrol/src/PyIViewObject.cpp',
      'com/win32comext/axcontrol/src/PyIOleClientSite.cpp',
      'com/win32comext/axcontrol/src/PyIOleInPlaceSite.cpp',
      'com/win32comext/axcontrol/src/PyIOleObject.cpp',
      'com/win32comext/axcontrol/src/PyIViewObject2.cpp',
      'com/win32comext/axcontrol/src/PyIOleCommandTarget.cpp',
    ],
  },
  'axdebug': {
    'dir': 'win32comext/axdebug',
    'sources': [
      'com/win32comext/axdebug/src/MinGWGUIDs.cpp',
      'com/win32comext/axdebug/src/AXDebug.cpp',
      'com/win32comext/axdebug/src/PyIActiveScriptDebug.cpp',
      'com/win32comext/axdebug/src/PyIActiveScriptErrorDebug.cpp',
      'com/win32comext/axdebug/src/PyIActiveScriptSiteDebug.cpp',
      'com/win32comext/axdebug/src/PyIApplicationDebugger.cpp',
      'com/win32comext/axdebug/src/PyIDebugApplication.cpp',
      'com/win32comext/axdebug/src/PyIDebugApplicationNode.cpp',
      'com/win32comext/axdebug/src/PyIDebugApplicationNodeEvents.cpp',
      'com/win32comext/axdebug/src/PyIDebugApplicationThread.cpp',
      'com/win32comext/axdebug/src/PyIDebugCodeContext.cpp',
      'com/win32comext/axdebug/src/PyIDebugDocument.cpp',
      'com/win32comext/axdebug/src/PyIDebugDocumentContext.cpp',
      'com/win32comext/axdebug/src/PyIDebugDocumentHelper.cpp',
      'com/win32comext/axdebug/src/PyIDebugDocumentHost.cpp',
      'com/win32comext/axdebug/src/PyIDebugDocumentInfo.cpp',
      'com/win32comext/axdebug/src/PyIDebugDocumentProvider.cpp',
      'com/win32comext/axdebug/src/PyIDebugDocumentText.cpp',
      'com/win32comext/axdebug/src/PyIDebugDocumentTextAuthor.cpp',
      'com/win32comext/axdebug/src/PyIDebugDocumentTextEvents.cpp',
      'com/win32comext/axdebug/src/PyIDebugDocumentTextExternalAuthor.cpp',
      'com/win32comext/axdebug/src/PyIDebugExpression.cpp',
      'com/win32comext/axdebug/src/PyIDebugExpressionCallBack.cpp',
      'com/win32comext/axdebug/src/PyIDebugExpressionContext.cpp',
      'com/win32comext/axdebug/src/PyIDebugProperties.cpp',
      'com/win32comext/axdebug/src/PyIDebugSessionProvider.cpp',
      'com/win32comext/axdebug/src/PyIDebugStackFrame.cpp',
      'com/win32comext/axdebug/src/PyIDebugStackFrameSniffer.cpp',
      'com/win32comext/axdebug/src/PyIDebugStackFrameSnifferEx.cpp',
      'com/win32comext/axdebug/src/PyIDebugSyncOperation.cpp',
      'com/win32comext/axdebug/src/PyIEnumDebugApplicationNodes.cpp',
      'com/win32comext/axdebug/src/PyIEnumDebugCodeContexts.cpp',
      'com/win32comext/axdebug/src/PyIEnumDebugExpressionContexts.cpp',
      'com/win32comext/axdebug/src/PyIEnumDebugPropertyInfo.cpp',
      'com/win32comext/axdebug/src/PyIEnumDebugStackFrames.cpp',
      'com/win32comext/axdebug/src/PyIEnumRemoteDebugApplications.cpp',
      'com/win32comext/axdebug/src/PyIEnumRemoteDebugApplicationThreads.cpp',
      'com/win32comext/axdebug/src/PyIMachineDebugManager.cpp',
      'com/win32comext/axdebug/src/PyIMachineDebugManagerEvents.cpp',
      'com/win32comext/axdebug/src/PyIProcessDebugManager.cpp',
      'com/win32comext/axdebug/src/PyIProvideExpressionContexts.cpp',
      'com/win32comext/axdebug/src/PyIRemoteDebugApplication.cpp',
      'com/win32comext/axdebug/src/PyIRemoteDebugApplicationEvents.cpp',
      'com/win32comext/axdebug/src/PyIRemoteDebugApplicationThread.cpp',
      'com/win32comext/axdebug/src/stdafx.cpp',
    ],
    'link_with': ['axscript'],
  },
  'internet': {
    'dir': 'win32comext/internet',
    'sources': [
      'com/win32comext/internet/src/internet.cpp',
      'com/win32comext/internet/src/PyIDocHostUIHandler.cpp',
      'com/win32comext/internet/src/PyIHTMLOMWindowServices.cpp',
      'com/win32comext/internet/src/PyIInternetBindInfo.cpp',
      'com/win32comext/internet/src/PyIInternetPriority.cpp',
      'com/win32comext/internet/src/PyIInternetProtocol.cpp',
      'com/win32comext/internet/src/PyIInternetProtocolInfo.cpp',
      'com/win32comext/internet/src/PyIInternetProtocolRoot.cpp',
      'com/win32comext/internet/src/PyIInternetProtocolSink.cpp',
      'com/win32comext/internet/src/PyIInternetSecurityManager.cpp',
    ],
    'libs': ['urlmon'],
  },
  'mapi': {
    'dir': 'win32comext/mapi',
    'sources': [
      'com/win32comext/mapi/src/mapi.i',
      'com/win32comext/mapi/src/PyIABContainer.i',
      'com/win32comext/mapi/src/PyIAddrBook.i',
      'com/win32comext/mapi/src/PyIAttach.i',
      'com/win32comext/mapi/src/PyIDistList.i',
      'com/win32comext/mapi/src/PyIMailUser.i',
      'com/win32comext/mapi/src/PyIMAPIContainer.i',
      'com/win32comext/mapi/src/PyIMAPIFolder.i',
      'com/win32comext/mapi/src/PyIMAPIProp.i',
      'com/win32comext/mapi/src/PyIMAPISession.i',
      'com/win32comext/mapi/src/PyIMAPIStatus.i',
      'com/win32comext/mapi/src/PyIMAPITable.i',
      'com/win32comext/mapi/src/PyIMessage.i',
      'com/win32comext/mapi/src/PyIMsgServiceAdmin.i',
      'com/win32comext/mapi/src/PyIMsgServiceAdmin2.i',
      'com/win32comext/mapi/src/PyIProviderAdmin.i',
      'com/win32comext/mapi/src/PyIMsgStore.i',
      'com/win32comext/mapi/src/PyIProfAdmin.i',
      'com/win32comext/mapi/src/PyIProfSect.i',
      'com/win32comext/mapi/src/PyIConverterSession.i',
      'com/win32comext/mapi/src/PyIMAPIAdviseSink.cpp',
      'com/win32comext/mapi/src/mapiutil.cpp',
      'com/win32comext/mapi/src/mapiguids.cpp',
      'com/win32comext/mapi/src/mapiStubLibrary.cpp',
      'com/win32comext/mapi/src/MAPIStubLibrary/library/stubutils.cpp',
    ],
    'libs': ['advapi32'],
    'include_dirs': ['com/win32comext/mapi/src/MAPIStubLibrary/include'],
  },
  'exchange': {
    'dir': 'win32comext/mapi',
    'sources': [
      'com/win32comext/mapi/src/exchange.i',
      'com/win32comext/mapi/src/PyIExchangeManageStore.i',
      'com/win32comext/mapi/src/PyIExchangeManageStoreEx.i',
      'com/win32comext/mapi/src/mapiutil.cpp',
      'com/win32comext/mapi/src/exchangeguids.cpp',
      'com/win32comext/mapi/src/mapiStubLibrary.cpp',
      'com/win32comext/mapi/src/MAPIStubLibrary/library/stubutils.cpp',
    ],
    'libs': ['advapi32'],
    'include_dirs': ['com/win32comext/mapi/src/MAPIStubLibrary/include'],
  },
  'shell': {
    'dir': 'win32comext/shell',
    'sources': [
      'com/win32comext/shell/src/PyIActiveDesktop.cpp',
      'com/win32comext/shell/src/PyIApplicationDestinations.cpp',
      'com/win32comext/shell/src/PyIApplicationDocumentLists.cpp',
      'com/win32comext/shell/src/PyIAsyncOperation.cpp',
      'com/win32comext/shell/src/PyIBrowserFrameOptions.cpp',
      'com/win32comext/shell/src/PyICategorizer.cpp',
      'com/win32comext/shell/src/PyICategoryProvider.cpp',
      'com/win32comext/shell/src/PyIColumnProvider.cpp',
      'com/win32comext/shell/src/PyIContextMenu.cpp',
      'com/win32comext/shell/src/PyIContextMenu2.cpp',
      'com/win32comext/shell/src/PyIContextMenu3.cpp',
      'com/win32comext/shell/src/PyICopyHook.cpp',
      'com/win32comext/shell/src/PyICurrentItem.cpp',
      'com/win32comext/shell/src/PyICustomDestinationList.cpp',
      'com/win32comext/shell/src/PyIDefaultExtractIconInit.cpp',
      'com/win32comext/shell/src/PyIDeskBand.cpp',
      'com/win32comext/shell/src/PyIDisplayItem.cpp',
      'com/win32comext/shell/src/PyIDockingWindow.cpp',
      'com/win32comext/shell/src/PyIDropTargetHelper.cpp',
      'com/win32comext/shell/src/PyIEnumExplorerCommand.cpp',
      'com/win32comext/shell/src/PyIEnumIDList.cpp',
      'com/win32comext/shell/src/PyIEnumObjects.cpp',
      'com/win32comext/shell/src/PyIEnumResources.cpp',
      'com/win32comext/shell/src/PyIEnumShellItems.cpp',
      'com/win32comext/shell/src/PyIEmptyVolumeCache.cpp',
      'com/win32comext/shell/src/PyIEmptyVolumeCacheCallBack.cpp',
      'com/win32comext/shell/src/PyIExplorerBrowser.cpp',
      'com/win32comext/shell/src/PyIExplorerBrowserEvents.cpp',
      'com/win32comext/shell/src/PyIExplorerCommand.cpp',
      'com/win32comext/shell/src/PyIExplorerCommandProvider.cpp',
      'com/win32comext/shell/src/PyIExplorerPaneVisibility.cpp',
      'com/win32comext/shell/src/PyIExtractIcon.cpp',
      'com/win32comext/shell/src/PyIExtractIconW.cpp',
      'com/win32comext/shell/src/PyIExtractImage.cpp',
      'com/win32comext/shell/src/PyIFileOperation.cpp',
      'com/win32comext/shell/src/PyIFileOperationProgressSink.cpp',
      'com/win32comext/shell/src/PyIFolderView.cpp',
      'com/win32comext/shell/src/PyIIdentityName.cpp',
      'com/win32comext/shell/src/PyIInputObject.cpp',
      'com/win32comext/shell/src/PyIKnownFolder.cpp',
      'com/win32comext/shell/src/PyIKnownFolderManager.cpp',
      'com/win32comext/shell/src/PyINameSpaceTreeControl.cpp',
      'com/win32comext/shell/src/PyIObjectArray.cpp',
      'com/win32comext/shell/src/PyIObjectCollection.cpp',
      'com/win32comext/shell/src/PyIPersistFolder.cpp',
      'com/win32comext/shell/src/PyIPersistFolder2.cpp',
      'com/win32comext/shell/src/PyIQueryAssociations.cpp',
      'com/win32comext/shell/src/PyIRelatedItem.cpp',
      'com/win32comext/shell/src/PyIShellBrowser.cpp',
      'com/win32comext/shell/src/PyIShellExtInit.cpp',
      'com/win32comext/shell/src/PyIShellFolder.cpp',
      'com/win32comext/shell/src/PyIShellFolder2.cpp',
      'com/win32comext/shell/src/PyIShellIcon.cpp',
      'com/win32comext/shell/src/PyIShellIconOverlay.cpp',
      'com/win32comext/shell/src/PyIShellIconOverlayIdentifier.cpp',
      'com/win32comext/shell/src/PyIShellIconOverlayManager.cpp',
      'com/win32comext/shell/src/PyIShellItem.cpp',
      'com/win32comext/shell/src/PyIShellItem2.cpp',
      'com/win32comext/shell/src/PyIShellItemArray.cpp',
      'com/win32comext/shell/src/PyIShellItemResources.cpp',
      'com/win32comext/shell/src/PyIShellLibrary.cpp',
      'com/win32comext/shell/src/PyIShellLink.cpp',
      'com/win32comext/shell/src/PyIShellLinkDataList.cpp',
      'com/win32comext/shell/src/PyIShellView.cpp',
      'com/win32comext/shell/src/PyITaskbarList.cpp',
      'com/win32comext/shell/src/PyITransferAdviseSink.cpp',
      'com/win32comext/shell/src/PyITransferDestination.cpp',
      'com/win32comext/shell/src/PyITransferMediumItem.cpp',
      'com/win32comext/shell/src/PyITransferSource.cpp',
      'com/win32comext/shell/src/PyIUniformResourceLocator.cpp',
      'com/win32comext/shell/src/shell.cpp',
    ],
    'libs': ['shell32', 'shlwapi'],
  },
  'propsys': {
    'dir': 'win32comext/propsys',
    'sources': [
      'com/win32comext/propsys/src/propsys.cpp',
      'com/win32comext/propsys/src/PyIInitializeWithFile.cpp',
      'com/win32comext/propsys/src/PyIInitializeWithStream.cpp',
      'com/win32comext/propsys/src/PyINamedPropertyStore.cpp',
      'com/win32comext/propsys/src/PyIPropertyDescription.cpp',
      'com/win32comext/propsys/src/PyIPropertyDescriptionAliasInfo.cpp',
      'com/win32comext/propsys/src/PyIPropertyDescriptionList.cpp',
      'com/win32comext/propsys/src/PyIPropertyDescriptionSearchInfo.cpp',
      'com/win32comext/propsys/src/PyIPropertyEnumType.cpp',
      'com/win32comext/propsys/src/PyIPropertyEnumTypeList.cpp',
      'com/win32comext/propsys/src/PyIPropertyStore.cpp',
      'com/win32comext/propsys/src/PyIPropertyStoreCache.cpp',
      'com/win32comext/propsys/src/PyIPropertyStoreCapabilities.cpp',
      'com/win32comext/propsys/src/PyIPropertySystem.cpp',
      'com/win32comext/propsys/src/PyPROPVARIANT.cpp',
      'com/win32comext/propsys/src/PyIPersistSerializedPropStorage.cpp',
      'com/win32comext/propsys/src/PyIObjectWithPropertyKey.cpp',
      'com/win32comext/propsys/src/PyIPropertyChange.cpp',
      'com/win32comext/propsys/src/PyIPropertyChangeArray.cpp',
    ],
    'libs': ['propsys'],
    'delay_load': ['shell32'],
  },
  'taskscheduler': {
    'dir': 'win32comext/taskscheduler',
    'sources': [
      'com/win32comext/taskscheduler/src/taskscheduler.cpp',
      'com/win32comext/taskscheduler/src/PyIProvideTaskPage.cpp',
      'com/win32comext/taskscheduler/src/PyIScheduledWorkItem.cpp',
      'com/win32comext/taskscheduler/src/PyITask.cpp',
      'com/win32comext/taskscheduler/src/PyITaskScheduler.cpp',
      'com/win32comext/taskscheduler/src/PyITaskTrigger.cpp',
    ],
    'libs': ['mstask'],
  },
  'bits': {
    'dir': 'win32comext/bits',
    'sources': [
      'com/win32comext/bits/src/bits.cpp',
      'com/win32comext/bits/src/PyIBackgroundCopyManager.cpp',
      'com/win32comext/bits/src/PyIBackgroundCopyCallback.cpp',
      'com/win32comext/bits/src/PyIBackgroundCopyError.cpp',
      'com/win32comext/bits/src/PyIBackgroundCopyJob.cpp',
      'com/win32comext/bits/src/PyIBackgroundCopyJob2.cpp',
      'com/win32comext/bits/src/PyIBackgroundCopyJob3.cpp',
      'com/win32comext/bits/src/PyIBackgroundCopyFile.cpp',
      'com/win32comext/bits/src/PyIBackgroundCopyFile2.cpp',
      'com/win32comext/bits/src/PyIEnumBackgroundCopyJobs.cpp',
      'com/win32comext/bits/src/PyIEnumBackgroundCopyFiles.cpp',
    ],
    'libs': ['bits'],
  },
  'ifilter': {
    'dir': 'win32comext/ifilter',
    'sources': ['com/win32comext/ifilter/src/PyIFilter.cpp'],
    'libs': ['ntquery'],
  },
  'directsound': {
    'dir': 'win32comext/directsound',
    'sources': [
      'com/win32comext/directsound/src/directsound.cpp',
      'com/win32comext/directsound/src/PyDSBCAPS.cpp',
      'com/win32comext/directsound/src/PyDSBUFFERDESC.cpp',
      'com/win32comext/directsound/src/PyDSCAPS.cpp',
      'com/win32comext/directsound/src/PyDSCBCAPS.cpp',
      'com/win32comext/directsound/src/PyDSCBUFFERDESC.cpp',
      'com/win32comext/directsound/src/PyDSCCAPS.cpp',
      'com/win32comext/directsound/src/PyIDirectSound.cpp',
      'com/win32comext/directsound/src/PyIDirectSoundBuffer.cpp',
      'com/win32comext/directsound/src/PyIDirectSoundCapture.cpp',
      'com/win32comext/directsound/src/PyIDirectSoundCaptureBuffer.cpp',
      'com/win32comext/directsound/src/PyIDirectSoundNotify.cpp',
    ],
    'libs': ['user32', 'dsound', 'dxguid'],
    'requires': 'dsound',
  },
  'authorization': {
    'dir': 'win32comext/authorization',
    'sources': [
      'com/win32comext/authorization/src/authorization.cpp',
      'com/win32comext/authorization/src/PyGSecurityInformation.cpp',
    ],
    'libs': ['aclui', 'advapi32'],
  },
  'win32uiole': {
    'dir': 'pythonwin',
    'sources': [
      'pythonwin/stdafxole.cpp',
      'pythonwin/win32oleDlgInsert.cpp',
      'pythonwin/win32oleDlgs.cpp',
      'pythonwin/win32uiole.cpp',
      'pythonwin/win32uioleClientItem.cpp',
      'pythonwin/win32uioledoc.cpp',
    ],
    'libs': ['uuid'],
    'link_with': ['pythoncom'],
  },
  'dde': {
    'dir': 'pythonwin',
    'sources': [
      'pythonwin/stddde.cpp',
      'pythonwin/ddetopic.cpp',
      'pythonwin/ddeconv.cpp',
      'pythonwin/ddeitem.cpp',
      'pythonwin/ddemodule.cpp',
      'pythonwin/ddeserver.cpp',
    ],
  },
  'PyISAPI_loader': {
    'dir': 'isapi',
    'sources': [
      'isapi/src/PyExtensionObjects.cpp',
      'isapi/src/PyFilterObjects.cpp',
      'isapi/src/pyISAPI.cpp',
      'isapi/src/pyISAPI_messages.mc',
      'isapi/src/PythonEng.cpp',
      'isapi/src/StdAfx.cpp',
      'isapi/src/Utils.cpp',
    ],
    'libs': ['advapi32'],
    # Loaded by IIS, not Python
    'kind': 'dll',
    'module_defs': 'isapi/src/PyISAPI_loader.def',
  },
  # pythonservice.exe goes in win32, where it doesn't actually work,
  # but win32serviceutil manages to copy it to where it does.
  'pythonservice': {
    'dir': 'win32',
    'kind': 'console_exe',
    'sources': ['win32/src/PythonService.cpp', 'win32/src/PythonService.rc'],
    # Includes the header, but not the messages: those are in servicemanager
    'mc_headers': ['win32/src/PythonServiceMessages.mc'],
    'libs': ['user32', 'advapi32', 'ole32', 'shell32'],
  },
  'Pythonwin': {
    'dir': 'pythonwin',
    'kind': 'windows_exe',
    'sources': [
      'pythonwin/pythonwin.cpp',
      'pythonwin/pythonwin.rc',
      'pythonwin/stdafxpw.cpp',
    ],
  },
}

kind_suffixes = {
  'module': 'pyd',
  'library': 'pyd',
  'system32': 'dll',
  'dll': 'dll',
  'console_exe': 'exe',
  'windows_exe': 'exe',
}
# Copies of import libraries are made in build_tools/meson.build, so the copy of
# axscript.lib can't collide with Meson's own axscript.lib in this directory.
# Meson names import libraries foo.lib with MSVC, foo.dll.a (or libfoo.dll.a) with GCC.
implib_template = is_msvc ? '@0@.lib' : '@0@.dll.a'
shipped_implibs = []

targets = {}
swig_targets = {}
mc_targets = {}
syslibs = {}

foreach name, binary : binaries
  kind = binary.get('kind', 'module')
  requires = binary.get('requires', binary['dir'] == 'pythonwin' ? 'mfc' : '')
  if requires != '' and not features[requires]
    message(f'Skipping @name@: no @requires@ headers')
    continue
  endif

  basename = name + dbg
  if kind == 'system32'
    basename = f'@name@@py_ver@@dbg@'
  endif
  filename = basename + '.' + kind_suffixes[kind]

  sources = []
  include_dirs = [common_inc]
  foreach dir : binary.get('include_dirs', [])
    include_dirs += include_directories(dir)
  endforeach
  foreach source : binary['sources'] + binary.get('mc_headers', [])
    source_name = fs.stem(source)
    if source.endswith('.i')
      if source_name in swig_include_files
        continue
      endif
      if source not in swig_targets
        swig_args = []
        outputs = [f'@source_name@_swig.cpp']
        if source_name in swig_com_classes
          swig_args += '-pythoncom'
          if swig_com_classes[source_name] != ''
            swig_args += ['-com_interface_parent', swig_com_classes[source_name]]
          endif
          outputs += f'@source_name@.h'
        endif
        swig_include_deps = []
        foreach include_name : swig_include_files
          include_path = fs.parent(source) / f'@include_name@.i'
          if fs.exists(include_path)
            swig_include_deps += files(include_path)
          endif
        endforeach
        swig_targets += {
          source: custom_target(
            f'@source_name@_swig',
            input: source,
            output: outputs,
            command: [
              swig,
              '-python',
              # we never use the .doc files
              '-dnone',
              '-c++',
              # No SWIG_PY32BIT, even for 32-bit builds: exchange.i's SWIG_PY32BIT code wraps
              # Exchange 2000 SDK utilities (EdkMAPI.h, Ex2KSdk.lib), an SDK that is no longer available.
              # TODO: Remove that code from exchange.i
              swig_args,
              '-I' + meson.current_source_dir() / fs.parent(source),
              '-o', '@OUTPUT0@',
              '@INPUT@',
            ],
            env: {'SWIG_LIB': swig_lib},
            depend_files: swig_deps + swig_include_deps,
          ),
        }
      endif
      sources += swig_targets[source]
      # For the headers next to the .i, now that the generated .cpp isn't there
      include_dirs += include_directories(fs.parent(source))
    elif source.endswith('.mc')
      if source not in mc_targets
        generated = custom_target(
          f'@source_name@_mc',
          input: source,
          output: [f'@source_name@.h', f'@source_name@.rc', source_name + mc_bin_suffix],
          command: [mc, '-b', '-h', '@OUTDIR@', '-r', '@OUTDIR@', '@INPUT@'],
        )
        mc_targets += {
          source: {
            'header': generated[0],
            'resources': windows.compile_resources(generated[1], depends: generated),
          },
        }
      endif
      sources += mc_targets[source]['header']
      if source in binary['sources']
        sources += mc_targets[source]['resources']
      endif
    elif source.endswith('.rc')
      sources += windows.compile_resources(source, include_directories: common_inc)
    else
      sources += source
    endif
  endforeach

  sources += windows.compile_resources(
    configure_file(
      input: version_rc_in,
      output: f'@basename@_version.rc',
      configuration: version_config + {
        'FILENAME': filename,
        # VFT_APP or VFT_DLL
        'FILE_TYPE': kind.endswith('_exe') ? '0x1L' : '0x2L',
      },
    ),
  )

  deps = [python_dep]
  libs = binary.get('libs', [])
  delay_load = binary.get('delay_load', [])
  link_with = binary.get('link_with', [])
  cpp_args = binary.get('cpp_args', [])
  link_args = []
  if name != 'pywintypes'
    link_with += 'pywintypes'
  endif
  if binary['dir'].startswith('win32comext/')
    libs += ['oleaut32', 'ole32', 'uuid']
    link_with += 'pythoncom'
  endif
  if binary['dir'] == 'pythonwin'
    cpp_args += ['-D_AFXDLL', '-D_AFXEXT']
    if name != 'win32ui'
      link_with += 'win32ui'
    endif
  endif
  if kind == 'console_exe' and not is_msvc
    link_args += '-municode'
  elif kind == 'windows_exe' and is_msvc
    # Unicode Windows executables need this entry point
    link_args += '/ENTRY:wWinMainCRTStartup'
  endif
  if is_msvc and delay_load.length() > 0
    libs += 'delayimp'
    foreach lib : delay_load
      link_args += f'/DELAYLOAD:@lib@.dll'
    endforeach
  endif
  # MinGW links delay-loaded DLLs normally
  foreach lib : libs + delay_load
    if lib not in syslibs
      syslibs += {lib: cxx.find_library(lib)}
    endif
    deps += syslibs[lib]
  endforeach
  link_targets = []
  foreach target_name : link_with
    link_targets += targets[target_name]
  endforeach

  kwargs = {
    'name_suffix': kind_suffixes[kind],
    'cpp_args': cpp_args,
    'link_args': link_args,
    'include_directories': include_dirs,
    'link_with': link_targets,
    'dependencies': deps,
    'install': true,
    'install_dir': pkg_dir / binary['dir'],
  }
  if binary.has_key('module_defs')
    kwargs += {'vs_module_defs': binary['module_defs']}
  elif is_msvc and binary.has_key('msvc_module_defs')
    kwargs += {'vs_module_defs': binary['msvc_module_defs']}
  endif

  if kind in ['library', 'system32']
    target = shared_library(basename, sources, name_prefix: '', kwargs: kwargs)
  elif kind == 'console_exe'
    target = executable(basename, sources, win_subsystem: 'console', kwargs: kwargs)
  elif kind == 'windows_exe'
    target = executable(basename, sources, win_subsystem: 'windows', kwargs: kwargs)
  else
    target = shared_module(basename, sources, name_prefix: '', kwargs: kwargs)
  endif
  targets += {name: target}

  if binary.has_key('ship_implib')
    shipped_implibs += [
      [target, implib_template.format(basename), f'@name@@dbg@.lib', binary['ship_implib']],
    ]
  endif
endforeach

subdir('build_tools')

################################################################
# Pythonwin's dependencies: Scintilla and the MFC DLL

if 'win32ui' in targets
  # Built with its own makefiles, by nmake: Pythonwin always builds with MSVC
  custom_target(
    'scintilla',
    output: f'Scintilla@dbg@.dll',
    command: [
      py,
      files('build_tools/build_scintilla.py'),
      meson.current_build_dir(),
      is_debug_python ? '--debug' : [],
    ],
    # nmake knows when Scintilla is up to date
    build_always_stale: true,
    install: true,
    install_dir: pkg_dir / 'pythonwin',
    install_tag: 'runtime',
  )

  # The MFC redistributable, only available from the Visual Studio Installer.
  # Only mfcNNNu is required (mfcmNNNX is Windows Forms, the rest is ANSI).
  # The Visual Studio environment Meson builds in gives the redistributables' location.
  redist_dir = {'x86_64': 'x64', 'aarch64': 'arm64', 'x86': 'x86'}[cpu]
  mfc_dll = run_command(
    py,
    '-c',
    'import glob, os, sys; print(*glob.glob(os.path.join(os.environ.get("VCToolsRedistDir", ""), sys.argv[1], "Microsoft.*.MFC", "mfc140u.dll"))[:1])',
    redist_dir,
    check: true,
  ).stdout().strip()
  if mfc_dll == ''
    error('MFC redist DLLs not found in %VCToolsRedistDir%: run from a Visual Studio developer environment, or pass --vsenv')
  endif
  install_data(mfc_dll, install_dir: pkg_dir / 'pythonwin', install_tag: 'runtime')
endif

################################################################
# Pure Python and data files

foreach line : run_command(py, files('build_tools/list_install_files.py'), check: true).stdout().strip().split('\n')
  destination_and_source = line.split('\t')
  install_data(
    destination_and_source[1],
    install_dir: pkg_dir / destination_and_source[0],
    install_tag: 'python-runtime',
  )
endforeach

install_data(
  'pythonwin/Scintilla/License.txt',
  rename: 'Scintilla-License.txt',
  install_dir: pkg_dir / 'pythonwin',
  install_tag: 'python-runtime',
)
install_data(
  'com/win32comext/mapi/src/MAPIStubLibrary/LICENSE',
  rename: 'MAPIStubLibrary-License.txt',
  install_dir: pkg_dir / 'win32comext' / 'mapi',
  install_tag: 'python-runtime',
)
# Read by Pythonwin's About box
configure_file(
  output: 'pywin32.version.txt',
  command: [py, '-c', 'import sys; open(sys.argv[1], "w").write(sys.argv[2] + "\\n")', '@OUTPUT@', build_id],
  install: true,
  install_dir: pkg_dir,
  install_tag: 'python-runtime',
)

# Meson's install plan, which meson-python builds the wheel from, holds a single destination per source file.
# Files installed a second time go through a copy in the build directory.
fs.copyfile(
  'com/License.txt',
  install: true,
  install_dir: pkg_dir / 'win32comext',
  install_tag: 'python-runtime',
)
# Python scripts, also reachable as `pywin32_postinstall` and `pywin32_testall`, see pyproject.toml
foreach script : ['pywin32_postinstall.py', 'pywin32_testall.py']
  fs.copyfile(
    'win32/scripts' / script,
    install: true,
    install_dir: get_option('bindir'),
    install_tag: 'python-runtime',
  )
endforeach
