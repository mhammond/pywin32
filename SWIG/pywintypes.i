/* File : pywin32.i

The start of an interface file for SWIG and the Win32 Python extensions.

Much of the support in here requires the extension linking with
"PyWinTypes.lib", as core Win32 Python object support lives in PyWinTypes.dll

Not complete, but a pretty good start!

Maintained by MHammond@skippinet.com.au, and my version is almost guaranteed later
than the one you are looking at - please forward any changes on, and I'll send you
a new integrated one!
*/

// Like SWIG 1.1, wrap functions with default arguments as a single function
// with optional arguments, instead of overloads (which need typecheck typemaps).
%feature("compactdefaultargs");

typedef char * LPCSTR;
%apply char * {LPCSTR};

typedef const char * LPCTSTR;
%apply const char * {LPCTSTR};

typedef unsigned short WORD;
%apply unsigned short {WORD};

typedef unsigned long DWORD;
%apply unsigned long {DWORD};

typedef int BOOL;
%apply int {BOOL};

typedef long LONG;
%apply long {LONG};

typedef unsigned long ULONG;
%apply unsigned long {ULONG};


%{
#ifndef PyInt_FromLong // SWIG's runtime may already define it
#define PyInt_FromLong PyLong_FromLong // py3k pain.
#endif

#include "PyWinTypes.h"
#ifdef NEED_PYWINOBJECTS_H
#include "PyWinObjects.h"
#endif
#include "tchar.h"
%}

// DWORDs can use longs so long as they fit in 32 unsigned bits
// Like SWIG 1.1 did, other unsigned ints also accept negative values (eg: -1 for 0xFFFFFFFF)
%typemap(python,in) DWORD, ULONG, unsigned long, unsigned int {
	// PyLong_AsUnsignedLongMask isn't ideal - no overflow checking - but
	// this is what the 'k' format specifier in PyArg_ParseTuple uses, and
	// that is what much of pywin32 uses for DWORDS, so we use it here too
	$target = PyLong_AsUnsignedLongMask($source);
	if ($target==(DWORD)-1 && PyErr_Occurred())
		return NULL;
}

// Like SWIG 1.1 did, return unsigned ints as signed, so failure values like
// INVALID_FILE_ATTRIBUTES and WAIT_FAILED (0xFFFFFFFF) still compare equal to -1
// and to our constants
%typemap(python,out) DWORD, ULONG, unsigned long, unsigned int {
	$target = PyLong_FromLong((long)$source);
}

// Parse other numbers with the same PyArg_ParseTuple formats SWIG 1.1 used.
// SWIG's own conversions only accept int and float subclasses,
// but we also accept objects implementing __index__ (eg: NumPy integers).
// The %apply'd typedefs above copied SWIG's typemaps, so we list them too.
%typemap(python,in) int, BOOL {
	if (!PyArg_Parse($source, "i", &$target))
		SWIG_fail;
}
%typemap(python,in) long, LONG {
	if (!PyArg_Parse($source, "l", &$target))
		SWIG_fail;
}
%typemap(python,in) short, unsigned short, WORD {
	if (!PyArg_Parse($source, "h", &$target))
		SWIG_fail;
}
%typemap(python,in) char {
	if (!PyArg_Parse($source, "c", &$target))
		SWIG_fail;
}
%typemap(python,in) float {
	if (!PyArg_Parse($source, "f", &$target))
		SWIG_fail;
}

// Override the SWIG default for this.
%typemap(python,out) PyObject *{
	if ($source==NULL) return NULL; // get out now!
	$target = $source;
}

//
// Map API functions that return BOOL to
// functions that return None, but raise exceptions.
// These functions must set the win32 LastError.
%inline %{ typedef BOOL BOOLAPI; %}

%typemap(python,out) BOOLAPI {
	$target = Py_None;
	Py_INCREF(Py_None);
}

%typemap(python,except) BOOLAPI {
      Py_BEGIN_ALLOW_THREADS
      $function
      Py_END_ALLOW_THREADS
      if (!$1)  {
           PyWin_SetAPIError("$name");
           SWIG_fail;
      }
}

%inline %{ typedef DWORD DWORDAPI; %}

%typemap(python,out) DWORDAPI {
	$target = Py_None;
	Py_INCREF(Py_None);
}

%typemap(python,except) DWORDAPI {
      Py_BEGIN_ALLOW_THREADS
      $function
      Py_END_ALLOW_THREADS
      if ($1!=0)  {
           PyWin_SetAPIError("$name", $1);
           SWIG_fail;
      }
}

// String support
%typemap(python,in) char *inNullString {
	if ($source==Py_None) {
		$target = NULL;
	} else if (PyBytes_Check($source)) {
		$target = PyBytes_AsString($source);
	} else {
		PyErr_SetString(PyExc_TypeError, "Argument must be None or a string");
		return NULL;
	}
}

%typemap(python,in) TCHAR * {
	if (!PyWinObject_AsTCHAR($source, &$target, FALSE))
		return NULL;
}

%typemap(python,arginit) TCHAR *,OLECHAR *, WCHAR *
{
	$target = NULL;
}

%typemap(python,in) TCHAR *inNullString{
	if (!PyWinObject_AsTCHAR($source, &$target, TRUE))
		return NULL;
}
%typemap(python,in) TCHAR *INPUT_NULLOK = TCHAR *inNullString;

%typemap(python,freearg) TCHAR *{
	PyWinObject_FreeTCHAR($source);
}

// Delete this!
%typemap(python,freearg) TCHAR *inNullWideString {
	PyWinObject_FreeTCHAR($source);
}

%typemap(python,freearg) TCHAR *inNullString {
	PyWinObject_FreeTCHAR($source);
}


%typemap(python,in) OLECHAR *, WCHAR *{
	// Wide string code!
	if (!PyWinObject_AsWCHAR($source, &$target, FALSE))
		return NULL;
}

%typemap(python,in) OLECHAR *inNullWideString,
                    WCHAR *inNullWideString {
	// Wide string code!
	if (!PyWinObject_AsWCHAR($source, &$target, TRUE))
		return NULL;
}

%typemap(python,in) WCHAR *inNullWideString = OLECHAR *inNullWideString;
%typemap(python,in) WCHAR *INPUT_NULLOK = WCHAR *inNullWideString;

%typemap(python,freearg) OLECHAR *, WCHAR *{
	// Wide string cleanup
	PyWinObject_FreeWCHAR($source);
}

%typemap(python,ignore) BSTR *OUTPUT (BSTR temp) {
	$target = &temp;
}

%typemap(python,argout) BSTR *OUTPUT {
    PyObject *o;
    o = PyWinObject_FromBstr(*$source, TRUE);
    if (!$target) {
      $target = o;
    } else if ($target == Py_None) {
      Py_DECREF(Py_None);
      $target = o;
    } else {
      if (!PyList_Check($target)) {
	PyObject *o2 = $target;
	$target = PyList_New(0);
	PyList_Append($target,o2);
	Py_XDECREF(o2);
      }
      PyList_Append($target,o);
      Py_XDECREF(o);
    }
}


// An object that can be used in place of a BSTR, but guarantees
// cleanup of the string.
%typemap(python,in) PyWin_AutoFreeBstr inWideString {
	// Auto-free Wide string code!
	if (!PyWinObject_AsAutoFreeBstr($source, &$target, FALSE))
		return NULL;
}

%typemap(python,in) PyWin_AutoFreeBstr inNullWideString {
	// Auto-free Wide string code!
	if (!PyWinObject_AsAutoFreeBstr($source, &$target, TRUE))
		return NULL;
}

%typemap(python,in) OVERLAPPED *
{
	if (!PyWinObject_AsOVERLAPPED($source, &$target, TRUE))
		return NULL;
}
%typemap(python,argout) OVERLAPPED *OUTPUT {
    PyObject *o;
    o = PyWinObject_FromOVERLAPPED(*$source);
    if (!$target) {
      $target = o;
    } else if ($target == Py_None) {
      Py_DECREF(Py_None);
      $target = o;
    } else {
      if (!PyList_Check($target)) {
	PyObject *o2 = $target;
	$target = PyList_New(0);
	PyList_Append($target,o2);
	Py_XDECREF(o2);
      }
      PyList_Append($target,o);
      Py_XDECREF(o);
    }
}
%typemap(python,ignore) OVERLAPPED *OUTPUT(OVERLAPPED temp)
{
  $target = &temp;
}

%typemap(python,argout) OVERLAPPED **OUTPUT {
    PyObject *o;
    o = PyWinObject_FromOVERLAPPED(*$source);
    if (!$target) {
      $target = o;
    } else if ($target == Py_None) {
      Py_DECREF(Py_None);
      $target = o;
    } else {
      if (!PyList_Check($target)) {
	PyObject *o2 = $target;
	$target = PyList_New(0);
	PyList_Append($target,o2);
	Py_XDECREF(o2);
      }
      PyList_Append($target,o);
      Py_XDECREF(o);
    }
}
%typemap(python,ignore) OVERLAPPED **OUTPUT(OVERLAPPED *temp)
{
  $target = &temp;
}



%typemap(python,in) SECURITY_ATTRIBUTES *{
	if (!PyWinObject_AsSECURITY_ATTRIBUTES($source, &$target))
		return NULL;
}
//---------------------------------------------------------------------------
//
// HANDLE support
//
// PyHANDLE will use a PyHANDLE object.
// PyHKEY will use a PyHKEY object
// HANDLE, HWND will use an integer.
//---------------------------------------------------------------------------
//typedef void *HANDLE;

%typemap(python,ignore) HANDLE *OUTPUT(HANDLE temp)
{
  $target = &temp;
}

%typemap(python,except) PyHANDLE {
      Py_BEGIN_ALLOW_THREADS
      $function
      Py_END_ALLOW_THREADS
      if ($1==0 || $1==INVALID_HANDLE_VALUE)  {
           PyWin_SetAPIError("$name");
           SWIG_fail;
      }
}

%typemap(python,except) PyHKEY {
      Py_BEGIN_ALLOW_THREADS
      $function
      Py_END_ALLOW_THREADS
      if ($1==0 || $1==INVALID_HANDLE_VALUE)  {
           PyWin_SetAPIError("$name");
           SWIG_fail;
      }
}

%typemap(python,except) HANDLE {
      Py_BEGIN_ALLOW_THREADS
      $function
      Py_END_ALLOW_THREADS
      if ($1==0 || $1==INVALID_HANDLE_VALUE)  {
           PyWin_SetAPIError("$name");
           SWIG_fail;
      }
}

typedef long HANDLE;
typedef HANDLE PyHANDLE;
%{
#define PyHANDLE HANDLE // Use a #define so we can undef it later if we need the true defn.
//typedef HANDLE PyHKEY;
%}

%typemap(python,in) HANDLE {
	if (!PyWinObject_AsHANDLE($source, &$target))
		return NULL;
}

%typemap(python,in) PyHANDLE {
	if (!PyWinObject_AsHANDLE($source, &$target))
		return NULL;
}
%typemap(python,in) PyHKEY {
	if (!PyWinObject_AsHKEY($source, &$target))
		return NULL;
}

%typemap(python,in) PyHANDLE INPUT_NULLOK {
	if (!PyWinObject_AsHANDLE($source, &$target))
		return NULL;
}
%typemap(python,in) PyHKEY INPUT_NULLOK {
	if (!PyWinObject_AsHKEY($source, &$target))
		return NULL;
}

%typemap(python,ignore) PyHANDLE *OUTPUT(HANDLE handle_output)
{
  $target = &handle_output;
}
%typemap(python,ignore) PyHKEY *OUTPUT(HKEY hkey_output)
{
  $target = &hkey_output;
}

%typemap(python,out) PyHANDLE {
  $target = PyWinObject_FromHANDLE($source);
}
%typemap(python,out) PyHKEY {
  $target = PyWinObject_FromHKEY($source);
}
%typemap(python,out) HANDLE {
  // Cast, as typedefs of HANDLE in our .i files (eg: LRESULT) needn't be one in C
  $target = PyWinLong_FromHANDLE((HANDLE)$source);
}

%typemap(python,argout) PyHANDLE *OUTPUT {
    PyObject *o;
    o = PyWinObject_FromHANDLE(*$source);
    if (!$target) {
      $target = o;
    } else if ($target == Py_None) {
      Py_DECREF(Py_None);
      $target = o;
    } else {
      if (!PyList_Check($target)) {
	PyObject *o2 = $target;
	$target = PyList_New(0);
	PyList_Append($target,o2);
	Py_XDECREF(o2);
      }
      PyList_Append($target,o);
      Py_XDECREF(o);
    }
}
%typemap(python,argout) PyHKEY *OUTPUT {
    PyObject *o;
    o = PyWinObject_FromHKEY(*$source);
    if (!$target) {
      $target = o;
    } else if ($target == Py_None) {
      Py_DECREF(Py_None);
      $target = o;
    } else {
      if (!PyList_Check($target)) {
	PyObject *o2 = $target;
	$target = PyList_New(0);
	PyList_Append($target,o2);
	Py_XDECREF(o2);
      }
      PyList_Append($target,o);
      Py_XDECREF(o);
    }
}

// HWND (used in win32process, adsi, win32inet, win32crypt)
// Has to be typedef'ed to a non-pointer type or the typemaps are ignored
typedef float HWND;
%typemap(python, in) HWND{
	if (!PyWinObject_AsHANDLE($source, (HANDLE *)&$target))
		return NULL;
}
%typemap(python, out) HWND{
	$target=PyWinLong_FromHANDLE($source);
}

%typemap(python, out) HDESK {
    $target = PyWinLong_FromHANDLE($source);
}

//---------------------------------------------------------------------------
//
// LARGE_INTEGER support
//
//---------------------------------------------------------------------------
%typemap(python,in) LARGE_INTEGER {
	if (!PyWinObject_AsLARGE_INTEGER($source, &$target))
		return NULL;
}
%typemap(python,in) LARGE_INTEGER * (LARGE_INTEGER temp) {
	$target = &temp;
	if (!PyWinObject_AsLARGE_INTEGER($source, $target))
		return NULL;
}
%typemap(python,in) ULARGE_INTEGER {
	if (!PyWinObject_AsULARGE_INTEGER($source, &$target))
		return NULL;
}
%typemap(python,in) ULARGE_INTEGER * (ULARGE_INTEGER temp) {
	$target = &temp;
	if (!PyWinObject_AsULARGE_INTEGER($source, $target))
		return NULL;
}

%typemap(python,ignore) LARGE_INTEGER *OUTPUT(LARGE_INTEGER temp)
{
  $target = &temp;
}
%typemap(python,ignore) ULARGE_INTEGER *OUTPUT(ULARGE_INTEGER temp)
{
  $target = &temp;
}

%typemap(python,out) LARGE_INTEGER {
  $target = PyWinObject_FromLARGE_INTEGER($source);
}
%typemap(python,out) ULARGE_INTEGER {
  $target = PyWinObject_FromULARGE_INTEGER($source);
}

%typemap(python,argout) LARGE_INTEGER *OUTPUT {
    PyObject *o;
    o = PyWinObject_FromLARGE_INTEGER(*$source);
    if (!$target) {
      $target = o;
    } else if ($target == Py_None) {
      Py_DECREF(Py_None);
      $target = o;
    } else {
      if (!PyList_Check($target)) {
	PyObject *o2 = $target;
	$target = PyList_New(0);
	PyList_Append($target,o2);
	Py_XDECREF(o2);
      }
      PyList_Append($target,o);
      Py_XDECREF(o);
    }
}
%typemap(python,argout) ULARGE_INTEGER *OUTPUT {
    PyObject *o;
    o = PyWinObject_FromULARGE_INTEGER(*$source);
    if (!$target) {
      $target = o;
    } else if ($target == Py_None) {
      Py_DECREF(Py_None);
      $target = o;
    } else {
      if (!PyList_Check($target)) {
	PyObject *o2 = $target;
	$target = PyList_New(0);
	PyList_Append($target,o2);
	Py_XDECREF(o2);
      }
      PyList_Append($target,o);
      Py_XDECREF(o);
    }
}

//--------------------------------------------------------------------------
//
// ULONG_PTR
//
//--------------------------------------------------------------------------
%typemap(python, in) ULONG_PTR
{
	if (!PyWinLong_AsULONG_PTR($source, &$target))
		return NULL;
}
%typemap(python, in) ULONG_PTR * (ULONG_PTR temp)
{
	$target = &temp;
	if (!PyWinLong_AsULONG_PTR($source, $target))
		return NULL;
}
%typemap(python, ignore) ULONG_PTR *OUTPUT(ULONG_PTR temp)
{
	$target = &temp;
}
%typemap(python, out) ULONG_PTR
{
	$target = PyWinObject_FromULONG_PTR($source)
}
%typemap(python,argout) ULONG_PTR *OUTPUT {
	PyObject *o;
	o = PyWinObject_FromULONG_PTR(*$source);
	if (!$target) {
		$target = o;
	} else if ($target == Py_None) {
		Py_DECREF(Py_None);
		$target = o;
	} else {
		if (!PyList_Check($target)) {
			PyObject *o2 = $target;
			$target = PyList_New(0);
			PyList_Append($target,o2);
			Py_XDECREF(o2);
		}
		PyList_Append($target,o);
		Py_XDECREF(o);
	}
}

//---------------------------------------------------------------------------
//
// TIME
//
//---------------------------------------------------------------------------
%typemap(python,in) FILETIME * {
	if (!PyWinObject_AsFILETIME($source, $target, FALSE))
		return NULL;
}
%typemap(python,ignore) FILETIME *(FILETIME temp)
{
  $target = &temp;
}

%typemap(python,out) FILETIME * {
  $target = PyWinObject_FromFILETIME($source);
}

%typemap(python,argout) FILETIME *OUTPUT {
    PyObject *o;
    o = PyWinObject_FromFILETIME(*$source);
    if (!$target) {
      $target = o;
    } else if ($target == Py_None) {
      Py_DECREF(Py_None);
      $target = o;
    } else {
      if (!PyList_Check($target)) {
	PyObject *o2 = $target;
	$target = PyList_New(0);
	PyList_Append($target,o2);
	Py_XDECREF(o2);
      }
      PyList_Append($target,o);
      Py_XDECREF(o);
    }
}

//---------------------------------------------------------------------------
//
// SOCKET support.
//
//---------------------------------------------------------------------------
%typemap(python,in) SOCKET *(SOCKET sockettemp)
{
	$target = &sockettemp;
	if (!PySocket_AsSOCKET($source, $target))
	{
		return NULL;
	}
}


//---------------------------------------------------------------------------
//
// Module initialization
//
//---------------------------------------------------------------------------
%init %{
#ifdef Py_GIL_DISABLED
  PyUnstable_Module_SetGIL(m, Py_MOD_GIL_NOT_USED);
#endif
  // SWIG adds this for its proxy classes, which we don't use (-noproxy)
  if (PyDict_DelItemString(d, "SWIG_PyInstanceMethod_New") < 0)
    PyErr_Clear();
#ifndef SWIG_PYTHONCOM
/* This code only valid if non COM SWIG builds */
  PyWinGlobals_Ensure();
  PyDict_SetItemString(d, "error", PyWinExc_ApiError);
#endif SWIG_PYTHONCOM
%}
