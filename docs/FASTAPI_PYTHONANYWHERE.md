# FastAPI PythonAnywhere Implementation Guide

## 🚀 Quick Start: Using Your Existing api.py

### **Day 1: Prepare FastAPI for PythonAnywhere**

#### **Step 1: Update api.py for PythonAnywhere**
```python
# Add to your existing api.py file
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import sqlite3
import os

app = FastAPI(title="Bible Audio API - PythonAnywhere", version="0.1.0")

# CORS for Daily Dew
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all origins for testing
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Update your existing endpoints for PythonAnywhere paths
@app.get("/")
async def root():
    return {
        "message": "Bible Audio API - PythonAnywhere", 
        "scope": "john-1",
        "status": "testing"
    }

@app.get("/api/health")
async def health():
    return {"status": "healthy", "scope": "john-1"}

# Update your existing verse endpoints to use local files
@app.get("/api/verses/john/1/{verse_range}/audio")
async def get_verse_audio(verse_range: str):
    """Get audio for John 1 verses"""
    
    # Parse verse range
    if '-' in verse_range:
        start_verse, end_verse = map(int, verse_range.split('-'))
    else:
        start_verse = end_verse = int(verse_range)
    
    # Validate range
    if start_verse < 1 or end_verse > 51 or start_verse > end_verse:
        raise HTTPException(status_code=400, detail="Invalid verse range for John 1")
    
    # Get timestamps from SQLite
    conn = sqlite3.connect('john1.db')
    cursor = conn.cursor()
    
    cursor.execute(
        "SELECT start_ms, end_ms FROM timestamps WHERE verse_ref = ?",
        (f"john.1.{start_verse}",)
    )
    first_verse = cursor.fetchone()
    
    cursor.execute(
        "SELECT start_ms, end_ms FROM timestamps WHERE verse_ref = ?",
        (f"john.1.{end_verse}",)
    )
    last_verse = cursor.fetchone()
    
    conn.close()
    
    if not first_verse or not last_verse:
        raise HTTPException(status_code=404, detail="Verse not found")
    
    return {
        "audio_url": "/audio/john_1.mp3",  # Local file path
        "start_ms": first_verse[0],
        "end_ms": last_verse[1],
        "duration_ms": last_verse[1] - first_verse[0],
        "verses": f"john 1:{start_verse}-{end_verse}",
        "chapter": "john 1"
    }

@app.get("/api/verses/john/1/{verse_range}/info")
async def get_verse_info(verse_range: str):
    """Get timing info for John 1 verses"""
    
    # Parse verse range
    if '-' in verse_range:
        start_verse, end_verse = map(int, verse_range.split('-'))
    else:
        start_verse = end_verse = int(verse_range)
    
    # Validate range
    if start_verse < 1 or end_verse > 51 or start_verse > end_verse:
        raise HTTPException(status_code=400, detail="Invalid verse range for John 1")
    
    conn = sqlite3.connect('john1.db')
    cursor = conn.cursor()
    
    verses = []
    for verse_num in range(start_verse, end_verse + 1):
        cursor.execute(
            "SELECT start_ms, end_ms FROM timestamps WHERE verse_ref = ?",
            (f"john.1.{verse_num}",)
        )
        result = cursor.fetchone()
        if result:
            verses.append({
                "verse_ref": f"john.1.{verse_num}",
                "start_ms": result[0],
                "end_ms": result[1],
                "duration_ms": result[1] - result[0]
            })
    
    conn.close()
    
    if not verses:
        raise HTTPException(status_code=404, detail="No verses found")
    
    return {
        "book": "john",
        "chapter": 1,
        "start_verse": start_verse,
        "end_verse": end_verse,
        "verse_count": len(verses),
        "total_duration_ms": verses[-1]["end_ms"] - verses[0]["start_ms"],
        "verses": verses
    }

@app.get("/audio/john_1.mp3")
async def serve_audio():
    """Serve the audio file"""
    return FileResponse('john_1.mp3', media_type='audio/mpeg')

# Keep your other existing endpoints, but update paths if needed
```

#### **Step 2: Create PythonAnywhere WSGI File**
```python
# wsgi.py (required by PythonAnywhere for FastAPI)
import os
import sys

# Add your project directory to Python path
project_home = "/home/yourusername/mysite"
if project_home not in sys.path:
    sys.path = [project_home] + sys.path

# Import your FastAPI app
from api import app

# Set the application for PythonAnywhere
application = app
```

#### **Step 3: Update requirements.txt**
```txt
# requirements.txt
fastapi==0.104.1
uvicorn[standard]==0.24.0
python-multipart==0.0.6
sqlite3  # Built-in, no installation needed
```

#### **Step 4: Test Locally**
```bash
# Test your FastAPI app locally
uvicorn api:app --host 0.0.0.0 --port 5000

# Test endpoints in another terminal:
curl http://localhost:5000/api/health
curl http://localhost:5000/api/verses/john/1/1/audio
curl http://localhost:5000/api/verses/john/1/1-5/info
```

---

### **Day 2: PythonAnywhere Setup**

#### **Step 1: Create PythonAnywhere Account**
```bash
# 1. Go to pythonanywhere.com
# 2. Sign up for Basic plan ($5/month)
# 3. Verify email and set up billing
```

#### **Step 2: Create Web App**
```bash
# In PythonAnywhere dashboard:
# 1. Go to "Web" tab
# 2. Click "Add a new web app"
# 3. Choose "Manual configuration" (not Flask)
# 4. Select Python 3.9 or newer
# 5. Set domain: yourusername.pythonanywhere.com
```

#### **Step 3: Upload Files**
```bash
# In PythonAnywhere "Files" tab:
# Upload these files to /home/yourusername/mysite/:
├── api.py (your existing FastAPI file)
├── wsgi.py (new WSGI configuration)
├── john_1.mp3 (your audio file)
├── john1.db (your database file)
└── requirements.txt (dependencies)
```

#### **Step 4: Configure Web App**
```bash
# In PythonAnywhere "Web" tab:
# 1. Set working directory to /home/yourusername/mysite
# 2. Set WSGI configuration file to /home/yourusername/mysite/wsgi.py
# 3. Add virtualenv path: /home/yourusername/.virtualenvs/mysite/bin/python
# 4. Set startup command: uvicorn api:app --host 0.0.0.0 --port 5000
# 5. Click "Reload" button
```

#### **Step 5: Install Dependencies**
```bash
# In PythonAnywhere "Bash" console:
cd /home/yourusername/mysite
pip install -r requirements.txt
```

#### **Step 6: Test Deployment**
```bash
# Test your live API:
curl https://yourusername.pythonanywhere.com/api/health
curl https://yourusername.pythonanywhere.com/api/verses/john/1/1/audio
curl https://yourusername.pythonanywhere.com/api/verses/john/1/1-5/info
```

---

### **Day 3: Daily Dew Integration & Testing**

#### **Step 1: Daily Dew Integration**
```javascript
// Add this to Daily Dew app
class FastAPIAudio {
    constructor() {
        this.apiEndpoint = 'https://yourusername.pythonanywhere.com';
        this.currentAudio = null;
    }

    async playVerse(verseRange) {
        try {
            const response = await fetch(
                `${this.apiEndpoint}/api/verses/john/1/${verseRange}/audio`
            );
            const data = await response.json();
            
            // Stop current audio
            if (this.currentAudio) {
                this.currentAudio.pause();
            }
            
            // Create new audio element
            this.currentAudio = new Audio(
                `${this.apiEndpoint}${data.audio_url}`
            );
            this.currentAudio.currentTime = data.start_ms / 1000;
            
            // Stop at end time
            this.currentAudio.addEventListener('timeupdate', () => {
                if (this.currentAudio.currentTime * 1000 >= data.end_ms) {
                    this.currentAudio.pause();
                }
            });
            
            // Play audio
            await this.currentAudio.play();
            
            return data;
            
        } catch (error) {
            console.error('Audio playback failed:', error);
            throw error;
        }
    }

    stop() {
        if (this.currentAudio) {
            this.currentAudio.pause();
            this.currentAudio = null;
        }
    }
}

// Usage
const audioPlayer = new FastAPIAudio();

// Play John 1:1
audioPlayer.playVerse('1');

// Play John 1:1-5
audioPlayer.playVerse('1-5');
```

#### **Step 2: Automated Testing**
```python
# test_fastapi_pythonanywhere.py
import requests
import json

API_BASE = "https://yourusername.pythonanywhere.com"

def test_fastapi_api():
    print("🧪 Testing FastAPI on PythonAnywhere...")
    
    # Test 1: Health check
    response = requests.get(f"{API_BASE}/api/health")
    assert response.status_code == 200
    print("✅ Health check passed")
    
    # Test 2: Root endpoint
    response = requests.get(f"{API_BASE}/")
    assert response.status_code == 200
    data = response.json()
    assert "message" in data
    print("✅ Root endpoint passed")
    
    # Test 3: Single verse audio
    response = requests.get(f"{API_BASE}/api/verses/john/1/1/audio")
    assert response.status_code == 200
    data = response.json()
    assert "audio_url" in data
    assert "start_ms" in data
    assert "end_ms" in data
    print("✅ Single verse audio passed")
    
    # Test 4: Verse range audio
    response = requests.get(f"{API_BASE}/api/verses/john/1/1-5/audio")
    assert response.status_code == 200
    data = response.json()
    assert data["verses"] == "john 1:1-5"
    print("✅ Verse range audio passed")
    
    # Test 5: Verse info
    response = requests.get(f"{API_BASE}/api/verses/john/1/1-3/info")
    assert response.status_code == 200
    data = response.json()
    assert data["verse_count"] == 3
    assert len(data["verses"]) == 3
    print("✅ Verse info passed")
    
    # Test 6: Audio file access
    response = requests.get(f"{API_BASE}/audio/john_1.mp3")
    assert response.status_code == 200
    assert response.headers['content-type'] == 'audio/mpeg'
    print("✅ Audio file access passed")
    
    print("🎉 All FastAPI tests passed!")

if __name__ == "__main__":
    test_fastapi_api()
```

#### **Step 3: Performance Testing**
```python
# test_performance.py
import requests
import time
import statistics

API_BASE = "https://yourusername.pythonanywhere.com"

def test_performance():
    print("⚡ Testing API performance...")
    
    # Test response times
    response_times = []
    
    for i in range(10):
        start_time = time.time()
        response = requests.get(f"{API_BASE}/api/verses/john/1/1/audio")
        end_time = time.time()
        
        if response.status_code == 200:
            response_times.append((end_time - start_time) * 1000)
    
    if response_times:
        avg_time = statistics.mean(response_times)
        p95_time = statistics.quantiles(response_times, n=20)[18]  # 95th percentile
        
        print(f"📊 Performance Results:")
        print(f"   Average response time: {avg_time:.0f}ms")
        print(f"   95th percentile: {p95_time:.0f}ms")
        print(f"   Success rate: {len(response_times)}/10")
        
        if avg_time < 5000:  # Less than 5 seconds
            print("✅ Performance is acceptable for PythonAnywhere")
        else:
            print("⚠️ Performance is slow, consider optimization")
    
    return response_times

if __name__ == "__main__":
    test_performance()
```

---

## 🚨 FastAPI-Specific Troubleshooting

### **Common Issues:**
```python
# Issue: FastAPI not found in WSGI
# Solution: Make sure api.py has the app variable
# In api.py:
app = FastAPI(title="Bible Audio API")

# Issue: Port already in use
# Solution: Kill existing processes
# In PythonAnywhere bash:
pkill -f uvicorn

# Issue: Static files not serving
# Solution: Use FileResponse for audio
from fastapi.responses import FileResponse

@app.get("/audio/john_1.mp3")
async def serve_audio():
    return FileResponse('john_1.mp3', media_type='audio/mpeg')

# Issue: CORS errors
# Solution: Add CORS middleware
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

### **Debug Mode:**
```python
# Add debug logging to api.py
import logging
from fastapi import Request

logging.basicConfig(level=logging.INFO)

@app.middleware("http")
async def log_requests(request: Request, call_next):
    logging.info(f"Request: {request.method} {request.url}")
    response = await call_next(request)
    logging.info(f"Response: {response.status_code}")
    return response
```

---

## 📊 FastAPI Success Metrics

### **Technical Success:**
- [ ] All FastAPI endpoints return 200 status
- [ ] OpenAPI docs accessible at /docs
- [ ] Audio files serve via FileResponse
- [ ] Response time <5 seconds (PythonAnywhere limit)
- [ ] Monthly cost < $15

### **FastAPI-Specific Benefits:**
- [ ] Automatic API documentation at /docs
- [ ] Type validation and serialization
- [ ] Interactive API testing
- [ ] Better error handling
- [ ] Modern async/await support

### **User Success:**
- [ ] 10+ Daily Dew users try it
- [ ] 3+ star average rating
- [ ] Users request more chapters
- [ ] No major complaints
- [ ] Daily Dew session duration increases

---

## 🔄 Migration Path to DigitalOcean

### **FastAPI Migration Benefits:**
```python
# When migrating to DigitalOcean:
# 1. Keep same FastAPI code
# 2. Update environment variables
# 3. Change file paths from local to S3/Spaces
# 4. Add authentication and rate limiting
# 5. Scale horizontally with multiple workers
```

### **Code Changes for Migration:**
```python
# Current (PythonAnywhere):
@app.get("/audio/john_1.mp3")
async def serve_audio():
    return FileResponse('john_1.mp3', media_type='audio/mpeg')

# Future (DigitalOcean):
@app.get("/audio/{book}_{chapter}.mp3")
async def serve_audio(book: str, chapter: int):
    # Serve from DigitalOcean Spaces
    return RedirectResponse(f"https://cdn.digitaloceanspaces.com/audio/{book}_{chapter}.mp3")
```

---

## 💡 FastAPI Pro Tips

### **Automatic Documentation:**
```bash
# Access interactive API docs:
https://yourusername.pythonanywhere.com/docs
https://yourusername.pythonanywhere.com/redoc
```

### **Request Validation:**
```python
# Add Pydantic models for validation
from pydantic import BaseModel

class VerseRange(BaseModel):
    book: str
    chapter: int
    verse_range: str

@app.post("/api/play")
async def play_verse(request: VerseRange):
    # Automatic validation
    pass
```

### **Error Handling:**
```python
from fastapi.exceptions import RequestValidationError

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    return JSONResponse(
        status_code=422,
        content={"detail": exc.errors(), "body": exc.body},
    )
```

---

**This FastAPI-specific guide leverages your existing api.py file and gets you running on PythonAnywhere in 3 days!** 🚀

**The beauty of FastAPI is that you get automatic API documentation and type safety, making it perfect for both the skateboard prototype and the eventual DigitalOcean migration!** 🎯
