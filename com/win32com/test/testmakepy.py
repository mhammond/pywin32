# Test makepy - try and run it over every OCX in the windows system directory.

import multiprocessing
import os
import shutil
import sys
import traceback
from unittest import mock

import pythoncom
import win32com.test.util
import winerror
from win32com.client import gencache, makepy, selecttlb

# The "OLE Automation" type library ships with every Windows install
STDOLE_TLB = "stdole2.tlb"
MISSING_TLB = "pywin32-test-does-not-exist.tlb"


def GetStdOleAttr():
    tlb = pythoncom.LoadTypeLib(STDOLE_TLB)
    guid, lcid, _syskind, major, minor, _flags = tlb.GetLibAttr()
    return str(guid), lcid, major, minor


def TestBuildAll(verbose=1):
    num = 0
    tlbInfos = selecttlb.EnumTlbs()
    for info in tlbInfos:
        if verbose:
            print(f"{info.desc} ({info.dll})")
        try:
            makepy.GenerateFromTypeLibSpec(info)
            #          sys.stderr.write("Attr typeflags for coclass referenced object %s=%d (%d), typekind=%d\n" % (name, refAttr.wTypeFlags, refAttr.wTypeFlags & pythoncom.TYPEFLAG_FDUAL,refAttr.typekind))
            num += 1
        except pythoncom.com_error as details:
            # Ignore these 2 errors, as the are very common and can obscure
            # useful warnings.
            if details.hresult not in [
                winerror.TYPE_E_CANTLOADLIBRARY,
                winerror.TYPE_E_LIBNOTREGISTERED,
            ]:
                print("** COM error on", info.desc)
                print(details)
        except KeyboardInterrupt:
            print("Interrupted!")
            raise
        except:
            print("Failed:", info.desc)
            traceback.print_exc()
        if makepy.bForDemandDefault:
            # This only builds enums etc by default - build each
            # interface manually
            tinfo = (info.clsid, info.lcid, *info.GetVersion())
            mod = gencache.EnsureModule(*tinfo)
            for name in mod.NamesToIIDMap:
                makepy.GenerateChildFromTypeLibSpec(name, tinfo)
    return num


def _TestEnsureModule(info):
    # This used to fail when called concurrently from multiple processes. See mhammond/pywin32#1923 .
    # The issue only happens when bForDemand is set as that creates a package instead of
    # a single module.
    tinfo = (info.clsid, info.lcid, *info.GetVersion())
    mod = gencache.EnsureModule(*tinfo, bForDemand=True)
    if makepy.bForDemandDefault:
        for name in mod.NamesToIIDMap:
            makepy.GenerateChildFromTypeLibSpec(name, tinfo)


def TestBuildConcurrent(verbose=1):
    # Pick any type library
    info = next(iter(selecttlb.EnumTlbs()))

    if verbose:
        print(f"{info.desc} ({info.dll})")

    # Call EnsureModule from multiple processes concurrently.
    nprocs = 16
    with multiprocessing.Pool(nprocs) as p:
        p.map(_TestEnsureModule, [info] * nprocs)

    return nprocs


class TestParseTypelibVersion(win32com.test.util.TestCase):
    def testHex(self):
        self.assertEqual(selecttlb.ParseTypelibVersion("1.0"), (1, 0))
        self.assertEqual(selecttlb.ParseTypelibVersion("2.c"), (2, 12))
        self.assertEqual(selecttlb.ParseTypelibVersion("a.10"), (10, 16))

    def testMissingMinor(self):
        self.assertEqual(selecttlb.ParseTypelibVersion("8"), (8, 0))

    def testNotHex(self):
        for version in ("CS2", "CS2.0", "1.x", ""):
            with self.subTest(version=version):
                with self.assertRaises(ValueError):
                    selecttlb.ParseTypelibVersion(version)


class TestTypelibSpecGetVersion(win32com.test.util.TestCase):
    def setUp(self):
        self.clsid = str(pythoncom.CreateGuid())

    def testHexStrings(self):
        spec = selecttlb.TypelibSpec(self.clsid, 0, "2", "c")
        self.assertEqual(spec.GetVersion(), (2, 12))

    def testIntegers(self):
        spec = selecttlb.TypelibSpec(self.clsid, 0, 2, 12)
        self.assertEqual(spec.GetVersion(), (2, 12))

    def testNotHexReadsFile(self):
        _clsid, _lcid, major, minor = GetStdOleAttr()
        spec = selecttlb.TypelibSpec(self.clsid, 0, "CS2", "0")
        spec.dll = STDOLE_TLB
        self.assertEqual(spec.GetVersion(), (major, minor))

    def testNotHexWithoutFile(self):
        spec = selecttlb.TypelibSpec(self.clsid, 0, "CS2", "0")
        with self.assertRaises(ValueError):
            spec.GetVersion()

    def testNotHexWithUnloadableFile(self):
        spec = selecttlb.TypelibSpec(self.clsid, 0, "CS2", "0")
        spec.dll = MISSING_TLB
        with self.assertRaises(ValueError):
            spec.GetVersion()


class TestSelectTlb(win32com.test.util.TestCase):
    def testVersions(self):
        _clsid, _lcid, major, minor = GetStdOleAttr()
        register = win32com.test.util.RegisterTypelibForCurrentUser
        register(self, {"2.c": "pywin32 test hex"}, STDOLE_TLB)
        register(self, {"CS2": "pywin32 test not hex"}, STDOLE_TLB)
        register(self, {"CS2": "pywin32 test not hex unloadable"}, MISSING_TLB)

        with mock.patch(
            "pywin.dialogs.list.SelectFromLists", return_value=None
        ) as select_from_lists:
            self.assertIsNone(selecttlb.SelectTlb())

        items = {item.desc: item for item in select_from_lists.call_args.args[1]}
        self.assertEqual(
            (items["pywin32 test hex"].major, items["pywin32 test hex"].minor), (2, 12)
        )
        # Read from the type library file instead
        self.assertEqual(
            (items["pywin32 test not hex"].major, items["pywin32 test not hex"].minor),
            (major, minor),
        )
        self.assertNotIn("pywin32 test not hex unloadable", items)


class TestGenerateFromTypeLibSpec(win32com.test.util.TestCase):
    def setUp(self):
        self.clsid, self.lcid, self.major, self.minor = GetStdOleAttr()

    def assertGeneratedForTypelibVersion(self, spec: selecttlb.TypelibSpec):
        with mock.patch.object(gencache, "AddModuleToCache") as add_module_to_cache:
            makepy.GenerateFromTypeLibSpec(spec, bForDemand=False)
        # Generated and cached under the type library's own version, like gencache looks it up
        add_module_to_cache.assert_called_once_with(
            self.clsid, self.lcid, self.major, self.minor
        )

    def testRegistryVersionWithoutFile(self):
        # As registered: hex strings
        spec = selecttlb.TypelibSpec(
            self.clsid, self.lcid, f"{self.major:x}", f"{self.minor:x}"
        )
        self.assertGeneratedForTypelibVersion(spec)

    def testNotHexVersionWithFile(self):
        spec = selecttlb.TypelibSpec(self.clsid, self.lcid, "CS2", "0")
        spec.dll = STDOLE_TLB
        self.assertGeneratedForTypelibVersion(spec)
        # The caller's spec isn't modified
        self.assertEqual((spec.major, spec.minor), ("CS2", "0"))


def TestAll(verbose=0):
    gen_path = gencache.GetGeneratePath()
    if os.path.isdir(gen_path):
        shutil.rmtree(gen_path)

    nprocs = TestBuildConcurrent(verbose)
    print("Tested", nprocs, "concurrent processes")

    num = TestBuildAll(verbose)
    print("Generated and imported", num, "modules")

    win32com.test.util.CheckClean()


if __name__ == "__main__":
    TestAll("-q" not in sys.argv)
