#!/usr/bin/env python3
"""
Test the new verse range endpoints
"""

import requests
import json

BASE_URL = "http://localhost:8000"

def test_verse_range_endpoints():
    print("🧪 Testing verse range endpoints...")
    
    # Test 1: Get info for verses 1-3
    print("\n1. Testing verse range info (John 1:1-3)...")
    try:
        response = requests.get(f"{BASE_URL}/api/verses/john/1/1-3/info")
        if response.status_code == 200:
            data = response.json()
            print(f"✅ Success! Found {data['verse_count']} verses")
            print(f"   Total duration: {data['total_duration_ms']}ms")
            print(f"   Range: {data['start_verse']} to {data['end_verse']}")
        else:
            print(f"❌ Error: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"❌ Exception: {e}")
    
    # Test 2: Get info for verses 10-15
    print("\n2. Testing verse range info (John 1:10-15)...")
    try:
        response = requests.get(f"{BASE_URL}/api/verses/john/1/10-15/info")
        if response.status_code == 200:
            data = response.json()
            print(f"✅ Success! Found {data['verse_count']} verses")
            print(f"   Total duration: {data['total_duration_ms']}ms")
            print(f"   Range: {data['start_verse']} to {data['end_verse']}")
        else:
            print(f"❌ Error: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"❌ Exception: {e}")
    
    # Test 3: Get audio for verses 1-2 (small range for quick test)
    print("\n3. Testing verse range audio (John 1:1-2)...")
    try:
        response = requests.get(f"{BASE_URL}/api/verses/john/1/1-2/audio")
        if response.status_code == 200:
            print(f"✅ Success! Audio stream returned")
            print(f"   Content-Type: {response.headers.get('content-type')}")
            print(f"   Content-Disposition: {response.headers.get('content-disposition')}")
            print(f"   Audio size: {len(response.content)} bytes")
        else:
            print(f"❌ Error: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"❌ Exception: {e}")
    
    # Test 4: Test single verse (should work like range)
    print("\n4. Testing single verse as range (John 1:5)...")
    try:
        response = requests.get(f"{BASE_URL}/api/verses/john/1/5/info")
        if response.status_code == 200:
            data = response.json()
            print(f"✅ Success! Single verse handled as range")
            print(f"   Verse count: {data['verse_count']}")
            print(f"   Duration: {data['total_duration_ms']}ms")
        else:
            print(f"❌ Error: {response.status_code} - {response.text}")
    except Exception as e:
        print(f"❌ Exception: {e}")
    
    # Test 5: Test invalid range
    print("\n5. Testing invalid range (John 1:5-3)...")
    try:
        response = requests.get(f"{BASE_URL}/api/verses/john/1/5-3/info")
        if response.status_code == 400:
            print("✅ Success! Invalid range properly rejected")
        else:
            print(f"❌ Expected 400 error, got {response.status_code}")
    except Exception as e:
        print(f"❌ Exception: {e}")
    
    # Test 6: Test non-existent range
    print("\n6. Testing non-existent range (John 1:100-105)...")
    try:
        response = requests.get(f"{BASE_URL}/api/verses/john/1/100-105/info")
        if response.status_code == 404:
            print("✅ Success! Non-existent range properly rejected")
        else:
            print(f"❌ Expected 404 error, got {response.status_code}")
    except Exception as e:
        print(f"❌ Exception: {e}")

if __name__ == "__main__":
    test_verse_range_endpoints()
    print("\n🎉 Verse range endpoint testing completed!")
