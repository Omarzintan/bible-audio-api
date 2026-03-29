#!/usr/bin/env python3
"""
Test script for Bible Audio API endpoints
"""
import requests
import time

BASE_URL = "http://localhost:8000"

def test_endpoints():
    print("🧪 Testing Bible Audio API endpoints...")
    
    # Test health check
    print("\n1. Health Check:")
    try:
        response = requests.get(f"{BASE_URL}/api/health")
        print(f"   ✅ {response.json()}")
    except Exception as e:
        print(f"   ❌ {e}")
        return
    
    # Test verse info
    print("\n2. Verse Info (John 1:1):")
    try:
        response = requests.get(f"{BASE_URL}/api/verses/john/1/1/info")
        print(f"   ✅ {response.json()}")
    except Exception as e:
        print(f"   ❌ {e}")
    
    # Test chapter verses list
    print("\n3. Chapter Verses (John 1):")
    try:
        response = requests.get(f"{BASE_URL}/api/chapters/john/1/verses")
        verses = response.json()
        print(f"   ✅ Found {len(verses)} verses")
        print(f"   📋 Sample: {verses[0]}")
    except Exception as e:
        print(f"   ❌ {e}")
    
    # Test verse audio download
    print("\n4. Verse Audio (John 1:1):")
    try:
        response = requests.get(f"{BASE_URL}/api/verses/john/1/1/audio")
        if response.status_code == 200:
            print(f"   ✅ Audio stream ready ({len(response.content)} bytes)")
            # Save to test file
            with open("test_verse_john_1_1.mp3", "wb") as f:
                f.write(response.content)
            print("   💾 Saved as test_verse_john_1_1.mp3")
        else:
            print(f"   ❌ Status: {response.status_code}")
    except Exception as e:
        print(f"   ❌ {e}")
    
    # Test chapter audio download
    print("\n5. Chapter Audio (John 1):")
    try:
        response = requests.get(f"{BASE_URL}/api/chapters/john/1/audio")
        if response.status_code == 200:
            print(f"   ✅ Audio stream ready ({len(response.content)} bytes)")
        else:
            print(f"   ❌ Status: {response.status_code}")
    except Exception as e:
        print(f"   ❌ {e}")
    
    print("\n🎉 API testing completed!")

if __name__ == "__main__":
    print("🚀 Starting API server...")
    print("Make sure the server is running with: python src/api.py")
    print("Waiting 2 seconds for server to start...")
    time.sleep(2)
    test_endpoints()
