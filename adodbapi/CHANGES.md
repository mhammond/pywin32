<!-- markdownlint-disable MD031 -->
# adodbapi changes

## 2.7.0

* This copy of adodbapi is part of pywin32 and runs on CPython 3.9 or later. Its version numbers start at 2.7 to keep them apart from the IronPython releases on PyPI, which continue the 2.6.x line.
* Type annotations throughout, checked by mypy and pyright.

## 2.6.2

* The definitive source has been moved to <https://github.com/mhammond/pywin32/tree/main/adodbapi> .
* Remote has proven too hard to configure and test with Pyro4. I am moving it to unsupported status until I can change to a different connection method.

## 2.6

* A `cursor.prepare()` method and support for prepared SQL statements.
* Lots of refactoring, especially of the Remote and Server modules (still to be treated as Beta code).
* The quick start document `quick_reference.odt` will export as a nice-looking pdf.
* Added paramstyles `pyformat` and `dynamic`. If your `paramstyle` is `named` you _must_ pass a dictionary of parameters to your .execute() method. If your `paramstyle` is `format` `pyformat` or `dynamic`, you _may_ pass a dictionary of parameters -- provided your SQL operation string is formatted correctly.

## 2.5

* Remote module: (works on Linux!) allows a Windows computer to serve ADO databases via PyRO
* Server module: PyRO server for ADO.  Run using a command like
    ```shell
    python -m adodbapi.server
    ```
   (server has simple connection string macros: `is64bit`, `getuser`, `sql_provider`, `auto_security`)
* Brief documentation included.  See [adodbapi/examples](/adodbapi/examples) folder adodbapi.rtf
* New connection method `conn.get_table_names()` --> list of names of tables in database
* Vastly refactored. Data conversion things have been moved to the new `adodbapi.apibase` module.
* Many former module-level attributes are now class attributes. (Should be more thread-safe)
* Connection objects are now context managers for transactions and will commit or rollback.
* `Cursor` objects are context managers and will automatically close themselves.
* Autocommit can be switched on and off.
* Keyword and positional arguments on the `connect()` method work as documented in [PEP 249](https://peps.python.org/pep-0249/) .
* Keyword arguments from the `connect` call can be formatted into the connection string.
* New keyword arguments defined, such as: `autocommit`, `paramstyle`, `remote_proxy`, `remote_port`.

**Breaking change:**

* `variantConversion` lookups are simplified: the following will raise `KeyError`:
    ```python
    oldconverter=adodbapi.variantConversions[adodbapi.adoStringTypes]
    ```
    Refactor as:
    ```python
    oldconverter=adodbapi.variantConversions[adodbapi.adoStringTypes[0]]
    ```
