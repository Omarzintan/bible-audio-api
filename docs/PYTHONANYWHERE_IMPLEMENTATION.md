# PythonAnywhere Implementation Guide

## 🚀 Quick Start: 3-Day Implementation

### **Day 1: Local Generation & Preparation**

#### **Step 1: Generate John Chapter 1 Audio**
```bash
# Run the local generation script
python generate_locally.py

# This should create:
# - john_1.mp3 (audio file)
# - john1.db (SQLite database)
```

#### **Step 2: Create PythonAnywhere Files**
```python
# main.py (Flask application)
from flask import Flask, jsonify, send_file
import sqlite3
import os

app = Flask(__name__)

@app.route('/')
def home():
    return jsonify({
        "message": "Bible Audio API - PythonAnywhere", 
        "scope": "john-1",
        "status": "testing"
    })

@app.route('/api/health')
def health():
    return {"status": "healthy", "scope": "john-1"}

@app.route('/api/verses/john/1/<verse_range>/audio')
def get_verse_audio(verse_range):
    """Get audio for John 1 verses"""
    
    # Parse verse range
    if '-' in verse_range:
        start_verse, end_verse = map(int, verse_range.split('-'))
    else:
        start_verse = end_verse = int(verse_range)
    
    # Validate range
    if start_verse < 1 or end_verse > 51 or start_verse > end_verse:
        return jsonify({"error": "Invalid verse range for John 1"}), 400
    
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
        return jsonify({"error": "Verse not found"}), 404
    
    return jsonify({
        "audio_url": "/audio/john_1.mp3",
        "start_ms": first_verse[0],
        "end_ms": last_verse[1],
        "duration_ms": last_verse[1] - first_verse[0],
        "verses": f"john 1:{start_verse}-{end_verse}",
        "chapter": "john 1"
    })

@app.route('/api/verses/john/1/<verse_range>/info')
def get_verse_info(verse_range):
    """Get timing info for John 1 verses"""
    
    # Parse verse range
    if '-' in verse_range:
        start_verse, end_verse = map(int, verse_range.split('-'))
    else:
        start_verse = end_verse = int(verse_range)
    
    # Validate range
    if start_verse < 1 or end_verse > 51 or start_verse > end_verse:
        return jsonify({"error": "Invalid verse range for John 1"}), 400
    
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
        return jsonify({"error": "No verses found"}), 404
    
    return {
        "book": "john",
        "chapter": 1,
        "start_verse": start_verse,
        "end_verse": end_verse,
        "verse_count": len(verses),
        "total_duration_ms": verses[-1]["end_ms"] - verses[0]["start_ms"],
        "verses": verses
    }

@app.route('/audio/john_1.mp3')
def serve_audio():
    """Serve the audio file"""
    return send_file('john_1.mp3', mimetype='audio/mpeg')

# Add CORS headers for Daily Dew
@app.after_request
def after_request(response):
    response.headers.add('Access-Control-Allow-Origin', '*')
    response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
    response.headers.add('Access-Control-Allow-Methods', 'GET,PUT,POST,DELETE,OPTIONS')
    return response

if __name__ == '__main__':
    app.run(debug=True)
```

```python
# wsgi.py (required by PythonAnywhere)
from main import app
application = app
```

```txt
# requirements.txt
flask==2.3.0
requests==2.31.0
```

#### **Step 3: Test Locally**
```bash
# Install dependencies
pip install -r requirements.txt

# Test the Flask app
python main.py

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

#### **Step 2: Create Flask Web App**
```bash
# In PythonAnywhere dashboard:
# 1. Go to "Web" tab
# 2. Click "Add a new web app"
# 3. Choose "Flask" framework
# 4. Select Python 3.9 or newer
# 5. Set domain: yourusername.pythonanywhere.com
```

#### **Step 3: Upload Files**
```bash
# In PythonAnywhere "Files" tab:
# Upload these files:
├── main.py (Flask app)
├── wsgi.py (WSGI configuration)
├── john_1.mp3 (audio file)
├── john1.db (SQLite database)
└── requirements.txt (dependencies)
```

#### **Step 4: Configure Web App**
```bash
# In PythonAnywhere "Web" tab:
# 1. Set working directory to /home/yourusername/mysite
# 2. Set WSGI configuration file to /home/yourusername/mysite/wsgi.py
# 3. Add virtualenv path: /home/yourusername/.virtualenvs/mysite/bin/python
# 4. Click "Reload" button
```

#### **Step 5: Test Deployment**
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
class PythonAnywhereAudio {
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
const audioPlayer = new PythonAnywhereAudio();

// Play John 1:1
audioPlayer.playVerse('1');

// Play John 1:1-5
audioPlayer.playVerse('1-5');
```

#### **Step 2: Automated Testing**
```python
# test_pythonanywhere.py
import requests
import json

API_BASE = "https://yourusername.pythonanywhere.com"

def test_api():
    print("🧪 Testing PythonAnywhere API...")
    
    # Test 1: Health check
    response = requests.get(f"{API_BASE}/api/health")
    assert response.status_code == 200
    print("✅ Health check passed")
    
    # Test 2: Single verse audio
    response = requests.get(f"{API_BASE}/api/verses/john/1/1/audio")
    assert response.status_code == 200
    data = response.json()
    assert "audio_url" in data
    assert "start_ms" in data
    assert "end_ms" in data
    print("✅ Single verse audio passed")
    
    # Test 3: Verse range audio
    response = requests.get(f"{API_BASE}/api/verses/john/1/1-5/audio")
    assert response.status_code == 200
    data = response.json()
    assert data["verses"] == "john 1:1-5"
    print("✅ Verse range audio passed")
    
    # Test 4: Verse info
    response = requests.get(f"{API_BASE}/api/verses/john/1/1-3/info")
    assert response.status_code == 200
    data = response.json()
    assert data["verse_count"] == 3
    assert len(data["verses"]) == 3
    print("✅ Verse info passed")
    
    # Test 5: Audio file access
    response = requests.get(f"{API_BASE}/audio/john_1.mp3")
    assert response.status_code == 200
    assert response.headers['content-type'] == 'audio/mpeg'
    print("✅ Audio file access passed")
    
    print("🎉 All tests passed!")

if __name__ == "__main__":
    test_api()
```

#### **Step 3: User Testing**
```bash
# Release to 10-20 Daily Dew users
# Collect feedback:
# 1. Audio quality (1-5 stars)
# 2. Loading speed (1-5 stars)
# 3. User experience (1-5 stars)
# 4. Would they use it again? (yes/no)
# 5. Any issues or suggestions
```

---

## 📊 Success Metrics

### **Technical Success:**
- [ ] All API endpoints return 200 status
- [ ] Audio files serve correctly
- [ ] Response time <5 seconds
- [ ] No error messages in logs
- [ ] Monthly cost < $15

### **User Success:**
- [ ] 10+ Daily Dew users try it
- [ ] 3+ star average rating
- [ ] Users request more chapters
- [ ] No major complaints
- [ ] Daily Dew session duration increases

### **Business Success:**
- [ ] Cost per request < $0.02
- [ ] Users want more content
- [ ] Technical feasibility confirmed
- [ ] Clear migration path to DigitalOcean

---

## 🚨 Troubleshooting

### **Common Issues:**
```bash
# Issue: 502 Bad Gateway
# Solution: Reload web app in PythonAnywhere dashboard

# Issue: Module not found
# Solution: Install requirements in virtualenv
pip install -r requirements.txt

# Issue: Database locked
# Solution: Close all connections properly
conn.close()

# Issue: CORS errors
# Solution: Check after_request headers in Flask app

# Issue: Audio not playing
# Solution: Check audio file path and MIME type
```

### **Debug Mode:**
```python
# Add this to main.py for debugging
import logging
logging.basicConfig(level=logging.DEBUG)

@app.before_request
def log_request_info():
    app.logger.debug('Headers: %s', request.headers)
    app.logger.debug('Body: %s', request.get_data())
```

---

## 📈 Next Steps

### **If Successful:**
1. **Week 1-2**: Add Genesis Chapter 1
2. **Week 3-4**: Migrate to DigitalOcean
3. **Week 5-8**: Build full generation pipeline
4. **Week 9-12**: Add developer API features

### **If Not Successful:**
1. **Analyze feedback**: What went wrong?
2. **Fix issues**: Technical or UX problems
3. **Iterate**: Improve and test again
4. **Pivot if needed**: Focus on other features

---

## 💡 Pro Tips

### **Performance Optimization:**
```python
# Add caching to Flask app
from flask_caching import Cache

cache = Cache(app, config={'CACHE_TYPE': 'simple'})

@app.route('/api/verses/john/1/<verse_range>/audio')
@cache.cached(timeout=300)  # Cache for 5 minutes
def get_verse_audio(verse_range):
    # Existing code
```

### **Monitoring:**
```python
# Add basic logging
import logging
from datetime import datetime

@app.after_request
def log_request(response):
    app.logger.info(f'{datetime.utcnow()} - {request.method} - {request.path} - {response.status_code}')
    return response
```

### **Cost Monitoring:**
```bash
# Check PythonAnywhere usage regularly
# Monitor:
# - CPU time usage
# - Disk space usage
# - Bandwidth usage
# - Monthly costs
```

---

**This guide should get you from zero to a working PythonAnywhere prototype in 3 days!** 🚀

**Remember: The goal is to validate demand with minimal investment. If users love it, migrate to DigitalOcean. If not, you've saved time and money!** 🛹
