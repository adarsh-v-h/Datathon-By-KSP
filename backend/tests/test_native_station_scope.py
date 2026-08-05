import os
import ctypes
import time
import pytest

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
_BACKEND_DIR = os.path.dirname(_THIS_DIR)
_SO_PATH = os.path.join(_BACKEND_DIR, "pipeline", "native_station_scope", "native_station_scope.so")

class ClauseResult(ctypes.Structure):
    _fields_ = [("clause_name", ctypes.c_void_p), ("offset", ctypes.c_int)]

_lib = ctypes.CDLL(_SO_PATH)
_lib.find_top_level_clause_c.argtypes = [ctypes.c_char_p]
_lib.find_top_level_clause_c.restype = ClauseResult

_lib.inject_scope_condition_c.argtypes = [ctypes.c_char_p, ctypes.c_char_p]
_lib.inject_scope_condition_c.restype = ctypes.c_void_p

_lib.free_station_scope_string_c.argtypes = [ctypes.c_void_p]
_lib.free_station_scope_string_c.restype = None


def test_native_find_top_level_clause():
    sql1 = "SELECT * FROM CaseMaster WHERE CaseStatusID = 1 ORDER BY CrimeRegisteredDate"
    res1 = _lib.find_top_level_clause_c(sql1.encode("utf-8"))
    clause1 = ctypes.string_at(res1.clause_name).decode("utf-8")
    assert clause1 == "WHERE"
    assert res1.offset == 25

    sql2 = "SELECT * FROM CaseMaster ORDER BY CrimeRegisteredDate DESC"
    res2 = _lib.find_top_level_clause_c(sql2.encode("utf-8"))
    clause2 = ctypes.string_at(res2.clause_name).decode("utf-8")
    assert clause2 == "ORDER BY"
    assert res2.offset == 25


def test_native_inject_condition():
    sql = "SELECT * FROM CaseMaster WHERE CaseStatusID = 1 GROUP BY UnitID"
    condition = "cm.PoliceStationID IN (101, 102)"
    
    ptr = _lib.inject_scope_condition_c(sql.encode("utf-8"), condition.encode("utf-8"))
    rewritten = ctypes.string_at(ptr).decode("utf-8")
    _lib.free_station_scope_string_c(ptr)

    assert "WHERE cm.PoliceStationID IN (101, 102) AND CaseStatusID = 1" in rewritten


def test_native_station_scope_benchmark():
    sql = "SELECT cm.CaseNo, cm.BriefFacts FROM CaseMaster AS cm JOIN Unit AS u ON u.UnitID = cm.PoliceStationID WHERE cm.CrimeRegisteredDate > '2025-01-01' GROUP BY cm.PoliceStationID ORDER BY cm.CrimeRegisteredDate DESC LIMIT 50"
    condition = "cm.PoliceStationID IN (101, 102, 103, 104, 105)"
    
    t0 = time.perf_counter()
    for _ in range(50000):
        ptr = _lib.inject_scope_condition_c(sql.encode("utf-8"), condition.encode("utf-8"))
        _lib.free_station_scope_string_c(ptr)
    t1 = time.perf_counter()

    elapsed_ms = (t1 - t0) * 1000.0
    print(f"\n[Optimized C++20 Station Scope Benchmark] Processed 50,000 SQL AST rewrites in {elapsed_ms:.2f} ms")
