# COM Test Suite Readme

## Running the test suite

- Open a command prompt
- Change to the `win32com\test` directory.
- Run `testall.py`. This will perform level 2 testing. You may specify a level on the command line (`testall.py 3`) to execute fewer or more tests. Each level includes the levels before it. See `usage` in [`testall.py`](testall.py) (also printed by `testall.py -h`) for what each level needs, and `unittest_modules` for which tests it runs.

In general, this should just run the best it can, utilizing what is available on the machine. It is likely some tests will refuse to run due to objects not being locally available. This is normal.

The [`com/TestSources/`](../../TestSources/) directory has source code to a C++ and VB component used purely for testing. You may like to build and register these, particularly if you are doing anything related to argument/result handling. You can run [`com/TestSources/PyCOMTest/buildAndRegister.bat`](../../TestSources/PyCOMTest/buildAndRegister.bat) directly.
