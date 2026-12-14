/* File : exchange.i */

/*
   This is designed to be an interface to the Exchange specific
   MAPI API

   Note that the "mapi" module provides the "official" MAPI API.

   Sometimes it is unclear if a function a truly MAPI or not.
*/

%module exchange // A COM interface to Exchange's API

%include "typemaps.i"
%include "pywin32.i"
%include "pythoncom.i"
%include "mapilib.i"

%{
#include "PythonCOMServer.h"
#include "PythonCOMRegister.h"

#include "MAPIUtil.h"
#include "EdkMdb.h"

#define USES_IID_IExchangeManageStore
#include <EdkGuid.h>

#include "PyIExchangeManageStore.h"
#include "IExchangeManageStoreEx.h"
#include "PyIExchangeManageStoreEx.h"

%}


%{
static int AddIID(PyObject *dict, const char *key, REFGUID guid)
{
	PyObject *obiid = PyWinObject_FromIID(guid);
	if (!obiid) return 1;
	int rc = PyDict_SetItemString(dict, (char*)key, obiid);
	Py_DECREF(obiid);
	return rc;
}


#define ADD_IID(tok) AddIID(d, #tok, tok)

%}


// IExchangeManageStore::CreateStoreEntryId flags
#define OPENSTORE_USE_ADMIN_PRIVILEGE OPENSTORE_USE_ADMIN_PRIVILEGE
#define OPENSTORE_PUBLIC OPENSTORE_PUBLIC
#define OPENSTORE_HOME_LOGON OPENSTORE_HOME_LOGON
#define OPENSTORE_TAKE_OWNERSHIP OPENSTORE_TAKE_OWNERSHIP
#define OPENSTORE_OVERRIDE_HOME_MDB OPENSTORE_OVERRIDE_HOME_MDB


%init %{
	if ( PyCom_RegisterClientType(&PyIExchangeManageStore::type, &IID_IExchangeManageStore) != 0 ) return NULL;
	ADD_IID(IID_IExchangeManageStore);
	if ( PyCom_RegisterClientType(&PyIExchangeManageStoreEx::type, &IID_IExchangeManageStoreEx) != 0 ) return NULL;
	ADD_IID(IID_IExchangeManageStoreEx);
%}
