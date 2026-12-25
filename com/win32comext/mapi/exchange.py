# ruff: noqa: PLC0414 # Explicit re-exports
"""The `win32comext.mapi.exchange` module is obsolete.
`win32comext.mapi.mapi` now includes the `IExchangeManageStore` and `IExchangeManageStoreEx` \
interfaces, their IIDs and the `OPENSTORE_*` flags. Use that instead.
"""

import warnings
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    # Get the names from typeshed stubs
    from win32comext.mapi.mapi import (
        OPENSTORE_HOME_LOGON as OPENSTORE_HOME_LOGON,
        OPENSTORE_OVERRIDE_HOME_MDB as OPENSTORE_OVERRIDE_HOME_MDB,
        OPENSTORE_PUBLIC as OPENSTORE_PUBLIC,
        OPENSTORE_TAKE_OWNERSHIP as OPENSTORE_TAKE_OWNERSHIP,
        OPENSTORE_USE_ADMIN_PRIVILEGE as OPENSTORE_USE_ADMIN_PRIVILEGE,
        IID_IExchangeManageStore as IID_IExchangeManageStore,
        IID_IExchangeManageStoreEx as IID_IExchangeManageStoreEx,
    )
else:
    # Must stay relative: this package is also importable as `win32com.mapi`,
    # an absolute import would load a second copy of the package and its .pyd
    from .mapi import (
        OPENSTORE_HOME_LOGON as OPENSTORE_HOME_LOGON,
        OPENSTORE_OVERRIDE_HOME_MDB as OPENSTORE_OVERRIDE_HOME_MDB,
        OPENSTORE_PUBLIC as OPENSTORE_PUBLIC,
        OPENSTORE_TAKE_OWNERSHIP as OPENSTORE_TAKE_OWNERSHIP,
        OPENSTORE_USE_ADMIN_PRIVILEGE as OPENSTORE_USE_ADMIN_PRIVILEGE,
        IID_IExchangeManageStore as IID_IExchangeManageStore,
        IID_IExchangeManageStoreEx as IID_IExchangeManageStoreEx,
    )

warnings.warn(str(__doc__), category=DeprecationWarning, stacklevel=2)
