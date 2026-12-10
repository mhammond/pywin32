"""Tests for the in-memory caches of win32com.client.gencache"""

import unittest
from unittest import mock

import pythoncom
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


if __name__ == "__main__":
    unittest.main()
