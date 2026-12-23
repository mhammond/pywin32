/* Definitions for Windows/Unix exporting */
/* Backport of upstream SWIG 1.3.25's SWIGEXPORT: compilers predefine _WIN32, not __WIN32__ */
#if defined(_WIN32) || defined(__WIN32__) || defined(__CYGWIN__)
#	define SWIGEXPORT(a,b) __declspec(dllexport) a b
#else
#   define SWIGEXPORT(a,b) a b
#endif

#ifdef __cplusplus
extern "C" {
#endif
#include "Python.h"
extern void SWIG_MakePtr(char *, void *, char *);
extern void SWIG_RegisterMapping(char *, char *, void *(*)(void *));
extern char *SWIG_GetPtr(char *, void **, char *);
extern void SWIG_addvarlink(PyObject *, char *, PyObject *(*)(void), int (*)(PyObject *));
extern PyObject *SWIG_newvarlink(void);
#ifdef __cplusplus
}
#endif
