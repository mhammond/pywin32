project('win32_extension', 'cpp')

py = import('python').find_installation(pure: false)

# Where pywin32 installed its .h and .lib files.
# If you are doing a win32com extension, you will also need
# win32com/include and win32com/libs/pythoncom.lib.
pywin32_dir = py.get_path('platlib')
pywintypes_dep = declare_dependency(
  include_directories: include_directories(pywin32_dir / 'win32' / 'include'),
  link_args: [pywin32_dir / 'win32' / 'libs' / 'pywintypes.lib'],
)

py.extension_module(
  'win32_extension',
  'win32_extension.cpp',
  dependencies: [py.dependency(), pywintypes_dep],
  install: true,
)
