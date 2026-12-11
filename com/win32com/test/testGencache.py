"""Tests for the in-memory caches of win32com.client.gencache"""

import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import pythoncom
import win32com
import win32com.test.util
from win32com.client import gencache


class TestRememberedGeneratedTypeLibraries(win32com.test.util.TestCase):
    def setUp(self):
        # The "OLE Automation" type library ships with every Windows install
        self.typelib_ob = pythoncom.LoadTypeLib("stdole2.tlb")
        guid, lcid, _syskind, major, minor, _flags = self.typelib_ob.GetLibAttr()
        self.info = str(guid), lcid, major, minor
        # A version of the same type library that is neither registered nor generated,
        # so that gencache has to redirect it to the version we have.
        self.requested_info = str(guid), lcid, major, minor + 1
        # Make sure the type library isn't already remembered, or that defeats the point of this test
        self.assertNotIn(self.info, gencache.demandGeneratedTypeLibraries)
        self.assertNotIn(self.requested_info, gencache.versionRedirectMap)

    def tearDown(self):
        # Don't leak into other tests if an assertion failed before ForgetAboutTypelibInterface
        gencache.demandGeneratedTypeLibraries.pop(self.info, None)
        gencache.versionRedirectMap.pop(self.requested_info, None)
        # The test runner checks that no COM interface outlives the test
        del self.typelib_ob

    def testForgetAboutTypelibInterface(self):
        module = gencache.EnsureModuleForTypelibInterface(
            self.typelib_ob, bForDemand=True
        )
        self.assertIsNotNone(module)
        self.assertIs(gencache.demandGeneratedTypeLibraries[self.info], self.typelib_ob)

        # A read-only gencache (like a frozen app's) can't generate the requested version,
        # so EnsureModule redirects it to the generated module with the same major version.
        # bValidateFile must be passed: its default is computed from is_readonly at import time.
        with mock.patch.object(gencache, "is_readonly", True):
            redirected_module = gencache.EnsureModule(
                *self.requested_info, bValidateFile=False
            )
        self.assertIs(redirected_module, module)
        self.assertIs(gencache.versionRedirectMap[self.requested_info], module)

        gencache.ForgetAboutTypelibInterface(self.typelib_ob)
        self.assertNotIn(self.info, gencache.demandGeneratedTypeLibraries)
        self.assertNotIn(self.requested_info, gencache.versionRedirectMap)


# The Scripting.FileSystemObject typelib - part of Windows itself, so no
# particular application is needed for the integration test below.
FSO_TYPELIB_CLSID = "{420B2830-E718-11CF-893D-00A0C9054228}"


class TestGetModule(unittest.TestCase):
    def setUp(self):
        self.gen_dir = tempfile.mkdtemp()
        self._orig_gen_path = win32com.__gen_path__
        self._orig_gen_py_path = list(win32com.gen_py.__path__)
        self._orig_clsid_to_typelib = dict(gencache.clsidToTypelib)
        self._orig_version_redirects = dict(gencache.versionRedirectMap)
        self._orig_map_clsid_to_class = dict(
            win32com.client.CLSIDToClass.mapCLSIDToClass
        )
        self._gen_py_modules_at_setup = frozenset(
            name for name in sys.modules if name.startswith("win32com.gen_py.")
        )
        win32com.__gen_path__ = self.gen_dir
        win32com.gen_py.__path__[0] = self.gen_dir

    def tearDown(self):
        win32com.__gen_path__ = self._orig_gen_path
        win32com.gen_py.__path__[:] = self._orig_gen_py_path
        gencache.clsidToTypelib.clear()
        gencache.clsidToTypelib.update(self._orig_clsid_to_typelib)
        gencache.versionRedirectMap.clear()
        gencache.versionRedirectMap.update(self._orig_version_redirects)
        win32com.client.CLSIDToClass.mapCLSIDToClass.clear()
        win32com.client.CLSIDToClass.mapCLSIDToClass.update(
            self._orig_map_clsid_to_class
        )
        # Only forget modules this test imported: testall runs the level-1
        # tests in one process, and dropping gen_py modules loaded by earlier
        # tests would force them to be imported again as new module objects.
        self._clear_gen_py_modules(self._gen_py_modules_at_setup)
        shutil.rmtree(self.gen_dir, ignore_errors=True)

    def _clear_gen_py_modules(self, loaded_at_setup=frozenset()):
        """Forget win32com.gen_py.* modules from sys.modules.

        Pass loaded_at_setup to keep the modules that already existed when the
        test started.
        """
        for module_name in [
            name
            for name in sys.modules
            if name.startswith("win32com.gen_py.") and name not in loaded_at_setup
        ]:
            del sys.modules[module_name]

    def test_regular_module(self):
        fname = "AAAAAAAA000000000000000000000000x0x1x0"
        with open(os.path.join(self.gen_dir, fname + ".py"), "w") as f:
            f.write("CLSIDToClassMap = {}\n")
        mod = gencache._GetModule(fname)
        self.assertIsNotNone(mod.__file__)
        self.assertIn("CLSIDToClassMap", mod.__dict__)

    def test_regular_package(self):
        # A demand-generated module is a package directory with __init__.py.
        fname = "AAAAAAAA000000000000000000000001x0x1x0"
        os.makedirs(os.path.join(self.gen_dir, fname))
        with open(os.path.join(self.gen_dir, fname, "__init__.py"), "w") as f:
            f.write("CLSIDToClassMap = {}\n")
        mod = gencache._GetModule(fname)
        self.assertIsNotNone(mod.__file__)
        self.assertIn("CLSIDToClassMap", mod.__dict__)

    def test_namespace_package_raises_and_is_evicted(self):
        # The directory exists but __init__.py is missing, so the import
        # succeeds as a PEP 420 namespace package.  _GetModule must not return
        # it: it has none of the generated attributes and would only fail
        # later with a confusing AttributeError (mhammond/pywin32#2813).
        fname = "AAAAAAAA000000000000000000000002x0x1x0"
        os.makedirs(os.path.join(self.gen_dir, fname))
        with open(os.path.join(self.gen_dir, fname, "child.py"), "w") as f:
            f.write("# a generated child module\n")
        mod_name = "win32com.gen_py." + fname
        with self.assertRaises(ImportError) as ctx:
            gencache._GetModule(fname)
        self.assertIn("namespace package", str(ctx.exception))
        # The import succeeded, so the broken object is cached in
        # sys.modules - it must have been evicted, or any retry would get it
        # straight back from memory.
        self.assertNotIn(mod_name, sys.modules)

    def test_ensure_module_recovers_from_missing_init_py(self):
        # End to end: after __init__.py of a generated package goes missing,
        # EnsureModule must regenerate the module instead of dying with
        # "module 'win32com.gen_py.<clsid>' has no attribute 'CLSIDToClassMap'".
        try:
            tla = pythoncom.LoadRegTypeLib(FSO_TYPELIB_CLSID, 1, 0, 0).GetLibAttr()
        except pythoncom.com_error:
            self.skipTest("the Scripting typelib is not installed")
        info = (str(tla[0]), tla[1], tla[3], tla[4])

        mod = gencache.EnsureModule(*info, bForDemand=True)
        self.assertIsNotNone(mod)
        fname = gencache.GetGeneratedFileName(*info)
        pkg_dir = os.path.join(self.gen_dir, fname)
        self.assertTrue(os.path.isfile(os.path.join(pkg_dir, "__init__.py")))

        # Break it the way %TEMP% cleanup, antivirus quarantine or a failed
        # regeneration do: remove only __init__.py, keep the child modules.
        os.unlink(os.path.join(pkg_dir, "__init__.py"))
        self._clear_gen_py_modules()

        mod = gencache.EnsureModule(*info, bForDemand=True)
        self.assertIsNotNone(mod)
        self.assertIsNotNone(mod.__file__)
        self.assertIn("CLSIDToClassMap", mod.__dict__)


if __name__ == "__main__":
    unittest.main()
