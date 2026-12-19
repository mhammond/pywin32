from collections.abc import Callable
from typing import cast


def try_connection(verbose, *args, **kwargs):
    # Must lazy import to make sure we respect --package sys.path hack
    import adodbapi

    dbconnect = adodbapi.connect
    try:
        s = dbconnect(*args, **kwargs)  # connect to server
        if verbose:
            print("Connected to:", s.connection_string)
            print("which has tables:", s.get_table_names())
        s.close()  # thanks, it worked, goodbye
    except adodbapi.DatabaseError as inst:
        print(inst.args[0])  # should be the error message
        print(f"***Failed getting connection using= {args!r} {kwargs!r}")
        # Note: For test typing purposes, pretend this method can't return None
        # It'll rapidly fail elsewhere anyway
        return False, (args, kwargs), cast("Callable[..., adodbapi.Connection]", None)

    print("  (successful)")

    return True, (args, kwargs), dbconnect


def try_operation_with_expected_exception(
    expected_exception_list, some_function, *args, **kwargs
):
    try:
        some_function(*args, **kwargs)
    except expected_exception_list as e:
        return True, e
    except:
        raise  # an exception other than the expected occurred
    return False, "The expected exception did not occur"
