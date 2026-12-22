<!-- markdownlint-disable MD003 MD031 -->
# adodbapi

A Python [DB-API 2.0 (PEP 249)](https://peps.python.org/pep-0249/) module that makes it easy to use Microsoft ADO for connecting with databases and other data sources using CPython.

Home page: <https://github.com/mhammond/pywin32/tree/main/adodbapi#readme>

Features
--------

* 100% [DB-API 2.0 (PEP 249)](https://peps.python.org/pep-0249/) compliant (including most extensions and recommendations).
* Includes [PyUnit](https://wiki.python.org/moin/PyUnit) testcases that describe how to use the module.
* Licensed under the LGPL license, which means that it can be used freely even in commercial programs subject to certain restrictions.
* The user can choose between paramstyles: `qmark`, `named`, `format`, `pyformat` or `dynamic`
* Supports data retrieval by column name e.g.:
  ```python
  for row in myCursor.execute("select name,age from students"):
      print("Student", row.name, "is", row.age, "years old.")
  ```
* Supports user-definable system-to-Python data conversion functions (selected by ADO data type, or by column)

Prerequisites
-------------

* Python 3.9 or higher

Installation
------------

* (CPython on Windows): Install [pywin32](https://pypi.org/project/pywin32/) (`python -m pip install pywin32`) which includes adodbapi.
* (IronPython on Windows): Refer to <https://sourceforge.net/projects/adodbapi/> instead.

NOTE
----

If you do not like the new default operation of returning `Numeric` columns as `decimal.Decimal`, you can select other options by the user defined conversion feature.

Try:

```python
import adodbapi.apibase as api
import adodbapi.ado_consts as adc

api.variantConversions[adc.adNumeric] = api.cvtString
```

or:

```python
import adodbapi.apibase as api
import adodbapi.ado_consts as adc

api.variantConversions[adc.adNumeric] = api.cvtFloat
```

or:

```python
import adodbapi.apibase as api
import adodbapi.ado_consts as adc

api.variantConversions[adc.adNumeric] = write_your_own_conversion_function
```

CHANGES
-------

See [CHANGES.md](CHANGES.md) for the release history.

License
-------

[LGPL-2.1](https://opensource.org/license/lgpl-2-1)

Documentation
-------------

Look at:

* [adodbapi/quick_reference.md](/adodbapi/quick_reference.md)
* <https://wiki.python.org/moin/DatabaseProgramming>
* read the examples in [adodbapi/examples](/adodbapi/examples)
* and the test cases in [adodbapi/test](/adodbapi/test) directory.

Mailing lists
-------------

The adodbapi mailing lists have been deactivated. Submit comments to the
[python-win32 mailing list](https://mail.python.org/mailman/listinfo/python-win32) .

* please use: <https://github.com/mhammond/pywin32/issues>
