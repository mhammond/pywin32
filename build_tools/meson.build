# Copies of import libraries, under the names pywin32's headers and third party extensions expect.
# In their own build directory, so axscript.lib can't collide with Meson's own axscript.lib.
copy_file = [py, '-c', 'import shutil, sys; shutil.copyfile(*sys.argv[1:])']
foreach implib : shipped_implibs
  target = implib[0]
  custom_target(
    implib[2],
    output: implib[2],
    command: [copy_file, meson.project_build_root() / implib[1], '@OUTPUT@'],
    depends: target,
    install: true,
    install_dir: pkg_dir / implib[3],
    # Not 'devel': that would also ship the import libraries Meson installs next to each DLL
    install_tag: 'pywin32-devel',
  )
endforeach
