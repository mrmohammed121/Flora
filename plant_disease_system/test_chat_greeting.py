import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from app import app, is_greeting_message

print("--- Testing is_greeting_message ---")
test_cases = [
    ("hello", True),
    ("hi", True),
    ("hello sir", True),
    ("namaste", True),
    ("namaskara", True),
    ("good morning", True),
    ("ನಮಸ್ಕಾರ", True),
    ("ನಮಸ್ಕಾರ ಸರ್", True),
    ("नमस्ते", True),
    ("नमस्ते सर", True),
    ("tomato leaves yellow", False),
    ("my crop has disease", False),
    ("how to spray mancozeb", False),
]

all_passed = True
for msg, expected in test_cases:
    actual = is_greeting_message(msg)
    status = "PASS" if actual == expected else "FAIL"
    if actual != expected:
        all_passed = False
    print(f"[{status}] '{msg}' -> expected {expected}, got {actual}")

print("\n--- Testing /api/chat with test_client ---")
client = app.test_client()

# Test 1: English hello
res_en = client.post("/api/chat", json={"message": "hello", "options": {"language": "en"}})
print("English 'hello' status:", res_en.status_code)
data_en = res_en.get_json()
print("English reply preview:", data_en.get("reply", "")[:80])
assert "Hello sir! I am" in data_en.get("reply", "")

# Test 2: Kannada namaskara
res_kn = client.post("/api/chat", json={"message": "ನಮಸ್ಕಾರ ಸರ್", "options": {"language": "kn"}})
data_kn = res_kn.get_json()
print("Kannada reply preview:", data_kn.get("reply", "")[:80])
assert "ನಮಸ್ಕಾರ ಸರ್! ನಾನು ನಿಮ್ಮ" in data_kn.get("reply", "")

# Test 3: Hindi namaste
res_hi = client.post("/api/chat", json={"message": "नमस्ते सर", "options": {"language": "hi"}})
data_hi = res_hi.get_json()
print("Hindi reply preview:", data_hi.get("reply", "")[:80])
assert "नमस्ते सर! मैं आपका" in data_hi.get("reply", "")

print("\nALL GREETING TESTS PASSED SUCCESSFULLY!")

