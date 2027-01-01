# Test makepy - try and run it over every OCX in the windows system directory.

import multiprocessing
import os
import platform
import shutil
import sys
import traceback
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pythoncom
import win32com.test.util
import winerror
from pywintypes import IID
from win32com.client import build, gencache, makepy, selecttlb

# The "OLE Automation" type library ships with every Windows install
STDOLE_TLB = "stdole2.tlb"
MISSING_TLB = "pywin32-test-does-not-exist.tlb"

# Fixed by mhammond/pywin32#2844 . An unexpected success fails the run: remove this once it's merged.
fixed_by_typelib_version_parsing = unittest.expectedFailure


def GetStdOleAttr():
    tlb = pythoncom.LoadTypeLib(STDOLE_TLB)
    guid, lcid, _syskind, major, minor, _flags = tlb.GetLibAttr()
    return str(guid), lcid, major, minor


def TestBuildAll(verbose=True):
    """Run makepy over every registered type library.

    Returns the number of generated modules, and the descriptions of the type libraries it failed on.
    """
    num = 0
    failed = []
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
            failed.append(info.desc)
        if makepy.bForDemandDefault:
            # This only builds enums etc by default - build each
            # interface manually
            tinfo = (info.clsid, info.lcid, info.major, info.minor)
            mod = gencache.EnsureModule(info.clsid, info.lcid, info.major, info.minor)
            for name in mod.NamesToIIDMap:
                makepy.GenerateChildFromTypeLibSpec(name, tinfo)
    return num, failed


def _EnsureModuleForDemand(tinfo):
    # Module level, so multiprocessing can pickle it
    mod = gencache.EnsureModule(*tinfo, bForDemand=True)
    if makepy.bForDemandDefault:
        for name in mod.NamesToIIDMap:
            makepy.GenerateChildFromTypeLibSpec(name, tinfo)


class TestBuildAllTypelibs(win32com.test.util.TestCase):
    # The windows-11-arm GitHub runner image registers a type library with no file ("Help Service 1.0 Type Library"),
    # whose registry versions makepy passed to LoadRegTypeLib as strings.
    @(
        fixed_by_typelib_version_parsing
        if platform.machine() == "ARM64"
        else lambda test: test
    )
    def testBuildAll(self):
        _num, failed = TestBuildAll(verbose=False)
        self.assertEqual(failed, [], "makepy failed on these type libraries")


class TestEnsureModuleConcurrency(win32com.test.util.TestCase):
    def testEnsureModuleFromMultipleProcesses(self):
        # This used to fail when called concurrently from multiple processes. See mhammond/pywin32#1923 .
        # The issue only happens when bForDemand is set as that creates a package instead of
        # a single module.
        tinfo = GetStdOleAttr()

        # Other tests may have generated it already, then the processes would have nothing to race for
        gen_path = Path(gencache.GetGeneratePath())
        name = gencache.GetGeneratedFileName(*tinfo)
        if (gen_path / name).is_dir():
            shutil.rmtree(gen_path / name)
        (gen_path / f"{name}.py").unlink(missing_ok=True)

        nprocs = 16
        with multiprocessing.Pool(nprocs) as pool:
            pool.map(_EnsureModuleForDemand, [tinfo] * nprocs)


@fixed_by_typelib_version_parsing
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


@fixed_by_typelib_version_parsing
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
    @fixed_by_typelib_version_parsing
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


@fixed_by_typelib_version_parsing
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


IN_ARG = (pythoncom.VT_I4, pythoncom.PARAMFLAG_FIN, None, None)
OUT_RECORD_ARG = (
    pythoncom.VT_BYREF | pythoncom.VT_RECORD,
    pythoncom.PARAMFLAG_FOUT,
    None,
    # Any IID will do, GetRecordFromGuids is faked
    pythoncom.IID_IUnknown,
)


def call_generated_method(names, arg_descs, args, num_opt_args=0):
    """Generate a method, call it with `args`, and return the values it passes on to COM"""
    fdesc = (
        1,  # memid
        None,  # scodes
        arg_descs,
        pythoncom.FUNC_DISPATCH,
        pythoncom.INVOKE_FUNC,
        4,  # CC_STDCALL, which pythoncom doesn't expose
        num_opt_args,
        0,  # vtable offset
        (pythoncom.VT_VOID, 0, None, None),  # return type
        0,  # flags
    )
    entry = build.MapEntry(fdesc, names)
    lines = build.DispatchItem().MakeDispatchFuncMethod(entry, "Method", bMakeClass=0)
    namespace = {
        "pythoncom": SimpleNamespace(
            Missing=pythoncom.Missing,
            GetRecordFromGuids=lambda *args: "new record",
        ),
        "IID": IID,
        "CLSID": None,
        "MajorVersion": 1,
        "MinorVersion": 0,
        "LCID": 0,
    }
    exec("\n".join(lines), namespace)
    self = mock.Mock()
    namespace["Method"](self, *args)
    if self._ApplyTypes_.called:
        # dispid, wFlags, retType, argTypes, user, resultCLSID, *args
        return self._ApplyTypes_.call_args[0][6:]
    # dispid, LCID, wFlags, retType, argTypes, *args
    return self._oleobj_.InvokeTypes.call_args[0][5:]


class TestGeneratedMethodArgNames(win32com.test.util.TestCase):
    def testArgsReachCom(self):
        for names in (
            ("Method", "a", "b"),
            ("Method", "a", None),
            ("Method", None, "b"),
            ("Method", None, None),
            # Fewer names than args
            ("Method", "a"),
            ("Method",),
            # More names than args
            ("Method", "a", "b", "ret"),
            # Not usable as is in Python
            ("Method", "class", "None"),
        ):
            with self.subTest(names=names):
                self.assertEqual(
                    call_generated_method(names, (IN_ARG, IN_ARG), (1, 2)), (1, 2)
                )

    def testOmittedOutRecord(self):
        for names in (
            ("Method", "a", "record"),
            ("Method", "a", None),
            ("Method", "a"),
            ("Method", "a", "class"),
        ):
            with self.subTest(names=names):
                self.assertEqual(
                    call_generated_method(names, (IN_ARG, OUT_RECORD_ARG), (1,)),
                    (1, "new record"),
                )

    def testVarArgs(self):
        for names in (
            ("Method", "a", "rest"),
            ("Method", "a", None),
            ("Method", "a"),
            ("Method", "a", "rest", "ret"),
            ("Method", "a", "class"),
        ):
            with self.subTest(names=names):
                self.assertEqual(
                    call_generated_method(
                        names, (IN_ARG, IN_ARG), (1, 2, 3), num_opt_args=-1
                    ),
                    (1, (2, 3)),
                )


def TestAll(verbose=False):
    gen_path = gencache.GetGeneratePath()
    if os.path.isdir(gen_path):
        shutil.rmtree(gen_path)

    num, failed = TestBuildAll(verbose)
    print("Generated and imported", num, "modules")

    win32com.test.util.CheckClean()

    if failed:
        raise AssertionError(
            f"makepy failed on {len(failed)} type libraries: {', '.join(failed)}"
        )


if __name__ == "__main__":
    TestAll("-q" not in sys.argv)
