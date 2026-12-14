# Test makepy - try and run it over every OCX in the windows system directory.

import multiprocessing
import os
import shutil
import sys
import traceback
from pathlib import Path

import pythoncom
import win32com.test.util
import winerror
from win32com.client import gencache, makepy, selecttlb

# The "OLE Automation" type library ships with every Windows install
STDOLE_TLB = "stdole2.tlb"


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
