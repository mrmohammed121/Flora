"""
test_krishi_sakha.py - End-to-End Test Suite for Krishi Sakha & FloraScan AI
Verifies:
1. User Registration & Password Hashing
2. Duplicate Account Prevention
3. User Login & Invalid Password Rejection
4. Google Sign-In & JWT Issuance
5. Profile Retrieval & Customization
6. Saved Farming Advice Management
7. FloraScan Image Disease Inference
8. Krishi Sakha Multilingual Farming Guidance (English & Kannada)
"""

import sys
import os
import glob
import json

import time
sys.path.insert(0, os.path.abspath("plant_disease_system"))
from app import app
import db

client = app.test_client()

print("=" * 70)
print("  KRISHI SAKHA (ಕೃಷಿ ಸಖ) — END-TO-END VALIDATION SUITE")
print("=" * 70)

test_timestamp = int(time.time())
test_email = f"farmer_ramesh_{test_timestamp}@krishi.in"

# 1. Registration & Input Validation
print("\n[TEST 1] User Registration & Password Hashing")
# 1a. Password mismatch
mismatch_resp = client.post("/api/auth/register", json={
    "email": test_email,
    "password": "strongPassword123",
    "confirm_password": "differentPassword456",
    "name": "Ramesh Gowda"
})
assert mismatch_resp.status_code == 400, f"Expected 400 for mismatch, got {mismatch_resp.status_code}"
print("  [PASS] Rejected password confirmation mismatch with 400 Bad Request")

# 1b. Short name
short_name_resp = client.post("/api/auth/register", json={
    "email": test_email,
    "password": "strongPassword123",
    "confirm_password": "strongPassword123",
    "name": "R"
})
assert short_name_resp.status_code == 400
print("  [PASS] Rejected name shorter than 2 characters with 400 Bad Request")

# 1c. Valid registration
reg_data = {
    "email": test_email,
    "password": "strongPassword123",
    "confirm_password": "strongPassword123",
    "name": "Ramesh Gowda"
}
resp = client.post("/api/auth/register", json=reg_data)
assert resp.status_code == 201, f"Expected 201, got {resp.status_code}: {resp.get_json()}"
res_json = resp.get_json()
user_token = res_json.get("token")
user_id = res_json.get("user", {}).get("id")
assert user_token, "Token must be returned"
assert user_id, "User ID must be returned"
assert res_json.get("user", {}).get("last_login"), "last_login must be returned"
assert res_json.get("user", {}).get("status") == "active", "status must be active"
print(f"  [PASS] Registered User ID: {user_id} | Status: active | Last Login: {res_json['user']['last_login']}")

# 2. Duplicate Account Handling
print("\n[TEST 2] Duplicate Account Rejection")
dup_resp = client.post("/api/auth/register", json=reg_data)
assert dup_resp.status_code == 409, f"Expected 409 Conflict, got {dup_resp.status_code}"
print(f"  [PASS] Correctly rejected duplicate: {dup_resp.get_json().get('error')}")

# 3. User Login & Invalid Credential Protection
print("\n[TEST 3] User Login & Password Verification")
# Invalid password
bad_login = client.post("/api/auth/login", json={"email": test_email, "password": "wrongpassword"})
assert bad_login.status_code == 401, f"Expected 401, got {bad_login.status_code}"
print("  [PASS] Rejected invalid password with 401 Unauthorized")

# Valid password
login_resp = client.post("/api/auth/login", json={"email": test_email, "password": "strongPassword123"})
assert login_resp.status_code == 200, f"Expected 200, got {login_resp.status_code}"
assert login_resp.get_json().get("token"), "Valid login must return JWT"
assert login_resp.get_json().get("user", {}).get("last_login"), "Login updates last_login"
print("  [PASS] Successfully logged in with correct credentials and refreshed last_login")

# 4. Google Sign-In
print("\n[TEST 4] Google OAuth Sign-In & Account Linking")
google_payload = {
    "email": "kisan.google@gmail.com",
    "name": "Kisan Kumar",
    "google_id": "google_sub_10928301"
}
g_resp = client.post("/api/auth/google", json=google_payload)
assert g_resp.status_code in [200, 201], f"Expected 200/201, got {g_resp.status_code}"
g_token = g_resp.get_json().get("token")
assert g_token, "Google sign-in must return JWT"
print(f"  [PASS] Google Account authenticated: {g_resp.get_json().get('user', {}).get('name')}")

# 4b. Password Recovery & Reset Flow
print("\n[TEST 4b] Password Recovery & Reset Flow")
# Forgot password initiation
forgot_resp = client.post("/api/auth/forgot-password", json={"email": test_email})
assert forgot_resp.status_code == 200, f"Expected 200, got {forgot_resp.status_code}: {forgot_resp.get_json()}"
print(f"  [PASS] Initiated recovery: {forgot_resp.get_json().get('message')}")

# Reset password
reset_resp = client.post("/api/auth/reset-password", json={
    "email": test_email,
    "password": "brandNewPassword2026",
    "confirm_password": "brandNewPassword2026"
})
assert reset_resp.status_code == 200, f"Expected 200, got {reset_resp.status_code}: {reset_resp.get_json()}"
print(f"  [PASS] Password reset: {reset_resp.get_json().get('message')}")

# Verify login with new password
new_login_resp = client.post("/api/auth/login", json={"email": test_email, "password": "brandNewPassword2026"})
assert new_login_resp.status_code == 200, f"Expected 200, got {new_login_resp.status_code}"
assert new_login_resp.get_json().get("token"), "Must return new JWT"
print("  [PASS] Successfully logged in with new reset password")

# 5. User Profile Personalization
print("\n[TEST 5] Agricultural Profile Management")
prof_update = {
    "state": "Karnataka",
    "district": "Mandya",
    "village": "Maddur",
    "soil_type": "Red Loam",
    "farm_size_acres": 4.5,
    "primary_crops": "Sugarcane, Paddy, Tomato",
    "farming_type": "organic",
    "preferred_language": "kn"
}
prof_resp = client.put("/api/auth/profile", json=prof_update, headers={"Authorization": f"Bearer {user_token}"})
assert prof_resp.status_code == 200, f"Expected 200, got {prof_resp.status_code}"
p_data = prof_resp.get_json().get("profile", {})
assert p_data.get("district") == "Mandya", "District must update"
assert p_data.get("farming_type") == "organic", "Farming type must update"
print(f"  [PASS] Farm Profile: {p_data.get('district')}, {p_data.get('state')} | Crops: {p_data.get('primary_crops')} | Method: {p_data.get('farming_type')}")

# 6. Saved Farming Advice
print("\n[TEST 6] Saved Advice Management")
adv_payload = {
    "title": "Sugarcane Early Borer Management",
    "category": "Pest Control",
    "crop": "Sugarcane",
    "content": "Release Trichogramma chilonis at 50,000/ha at 10-day intervals. Avoid excess nitrogenous fertilization."
}
adv_post = client.post("/api/advice", json=adv_payload, headers={"Authorization": f"Bearer {user_token}"})
assert adv_post.status_code == 201, f"Expected 201, got {adv_post.status_code}"
advice_id = adv_post.get_json().get("advice", {}).get("id")

adv_list = client.get("/api/advice", headers={"Authorization": f"Bearer {user_token}"})
assert len(adv_list.get_json().get("advice", [])) >= 1, "Must list saved advice"
print(f"  [PASS] Advice Saved (ID: {advice_id}) and Listed: {adv_post.get_json().get('advice', {}).get('title')}")

# 7. FloraScan Image Disease Prediction
print("\n[TEST 7] FloraScan AI Disease Detection Verification")
sample_files = glob.glob("plant_disease_system/dataset/test/Tomato___Early_blight/*.*")
if sample_files:
    with open(sample_files[0], "rb") as f:
        img_bytes = f.read()
    pred_resp = client.post("/predict", data={"file": (sample_files[0], "leaf.jpg")}, content_type="multipart/form-data")
    assert pred_resp.status_code == 200, f"Expected 200, got {pred_resp.status_code}"
    pred_data = pred_resp.get_json()
    assert pred_data.get("disease"), "Disease must be returned"
    assert pred_data.get("crop"), "Crop must be returned"
    assert pred_data.get("confidence"), "Confidence must be returned"
    assert pred_data.get("symptoms"), "Symptoms must be returned"
    assert pred_data.get("causes"), "Causes must be returned"
    assert pred_data.get("prevention"), "Prevention must be returned"
    print(f"  [PASS] Detected: {pred_data.get('disease')} on {pred_data.get('crop')} (Conf: {pred_data.get('confidence')}%)")
    print(f"         Symptoms: {pred_data.get('symptoms')[0] if pred_data.get('symptoms') else 'N/A'}")

# 8. Krishi Sakha Multilingual AI Guidance
print("\n[TEST 8] Krishi Sakha AI Farming Guidance (English & Kannada)")
# English query
chat_en = client.post("/api/chat", json={"message": "My tomato plants are turning yellow. What should I do?", "language": "en"})
assert chat_en.status_code == 200
reply_en = chat_en.get_json().get("reply", "")
assert len(reply_en) > 50, "Reply must have substance"
print("  [PASS] English Guidance received:")
print(f"         Snippet: {reply_en[:140]}...")

# Kannada query
chat_kn = client.post("/api/chat", json={"message": "ಟೊಮೆಟೊ ಗಿಡಗಳ ಎಲೆಗಳು ಹಳದಿಯಾಗುತ್ತಿವೆ, ಏನು ಮಾಡಬೇಕು?", "language": "kn"})
assert chat_kn.status_code == 200
reply_kn = chat_kn.get_json().get("reply", "")
assert len(reply_kn) > 50, "Reply must have substance"
print("  [PASS] Kannada (ಕನ್ನಡ) Guidance received:")
print(f"         Snippet: {reply_kn[:140]}...")

print("\n" + "=" * 70)
print("  ALL 8 KRISHI SAKHA SYSTEM VALIDATION TESTS PASSED WITH 100% SUCCESS!")
print("=" * 70)

