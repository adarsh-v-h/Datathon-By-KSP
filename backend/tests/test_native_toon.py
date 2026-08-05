import time
import pytest
from llm.toon_encoder import encode_to_toon

def test_toon_encoder_basic():
    data = [
        {"id": 1, "name": "Kavitha Raj", "city": "Bengaluru", "active": True},
        {"id": 2, "name": "Rajendra Prasad", "city": "Mysuru", "active": False},
    ]
    result = encode_to_toon(data, name="officers")
    expected_header = "officers[2]{id,name,city,active}:"
    assert expected_header in result
    assert "1,Kavitha Raj,Bengaluru,true" in result
    assert "2,Rajendra Prasad,Mysuru,false" in result


def test_toon_encoder_escaping():
    data = [
        {"case_id": "C-101", "notes": 'Suspect said, "No comments"', "location": "MG Road, Zone 1"},
        {"case_id": "C-102", "notes": "Line1\nLine2", "location": "Normal"},
    ]
    result = encode_to_toon(data, name="cases")
    assert 'C-101,"Suspect said, \\"No comments\\"","MG Road, Zone 1"' in result
    assert 'C-102,"Line1\\nLine2",Normal' in result


def test_toon_encoder_benchmark():
    # Benchmark native C binary performance
    rows = [{"id": i, "title": f"Case #{i}", "status": "Open", "notes": "Details..."} for i in range(5000)]
    
    t0 = time.perf_counter()
    res = encode_to_toon(rows, name="cases")
    t1 = time.perf_counter()
    
    elapsed_ms = (t1 - t0) * 1000.0
    print(f"\n[Native C Binary Benchmark] Encoded 5,000 rows in {elapsed_ms:.2f} ms")
    assert "cases[5000]{id,title,status,notes}:" in res
