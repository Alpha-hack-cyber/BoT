#!/usr/bin/env python3
"""
Voicegain API Key Test Script
API Key کو validate کریں
"""

import os
import requests
import json

VOICEGAIN_API_KEY = os.getenv("VOICEGAIN_API_KEY", "")

if not VOICEGAIN_API_KEY:
    print("❌ VOICEGAIN_API_KEY محیط متغیر موجود نیست!")
    exit(1)

print("🔍 API Key Testing...")
print(f"API Key (first 20 chars): {VOICEGAIN_API_KEY[:20]}...")

# Test 1: Simple ping
headers = {
    "Authorization": f"Bearer {VOICEGAIN_API_KEY}",
    "Content-Type": "application/json"
}

print("\n📡 Test 1: Checking authentication...")
response = requests.get(
    "https://api.voicegain.ai/v1/asr/transcribe/async",
    headers=headers,
    timeout=10
)

print(f"Status: {response.status_code}")
print(f"Response: {response.text}")

if response.status_code == 401:
    print("\n❌ 401 Unauthorized")
    print("⚠️ API Key غلط ہے یا قبول نہیں ہو رہی")
    print("\nحل:")
    print("1. https://console.voicegain.ai/ پر جائیں")
    print("2. اپنے account میں log in کریں")
    print("3. API section میں JWT token دیکھیں")
    print("4. پوری JWT token کو کاپی کریں (Bearer سے پہلے)")
    exit(1)
elif response.status_code == 404:
    print("\n⚠️ 404 Not Found")
    print("Endpoint غلط ہے")
    exit(1)
elif response.status_code == 405:
    print("\n✅ 405 Method Not Allowed")
    print("یہ ٹھیک ہے - یہ صرف GET نہیں لیتا")
    print("POST request کے ساتھ test کریں")
elif response.status_code in [200, 201]:
    print("\n✅ Success!")
else:
    print(f"\n⚠️ Unexpected status: {response.status_code}")

print("\n" + "="*50)
print("✅ API Key معلومات:")
print(f"- JWT Token موجود: {'ہاں' if VOICEGAIN_API_KEY else 'نہیں'}")
print(f"- Format: Bearer token")
print(f"- Endpoint: https://api.voicegain.ai/v1/asr/transcribe/async")
