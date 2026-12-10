import json,sys
from eda_guard.rules import resistance_ohm
values = ["10000ohm", "10000Ohm", "10kohm", "10kOHM", "10MOhm", "10mohm", "10000Ω", "10mΩ", "10MΩ"]
for value in values:
    try:
        result = str(resistance_ohm(value))
        print(json.dumps({"input": value, "ohm": result}, ensure_ascii=False))
    except ValueError as exc:
        print(json.dumps({"input": value, "error": str(exc)}, ensure_ascii=False))
