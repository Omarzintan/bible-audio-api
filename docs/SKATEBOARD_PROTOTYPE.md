# Skateboard Prototype: John Chapter 1 MVP (PythonAnywhere)

## 🛹 Prototype Overview

**Build a skateboard before the car** - Test the core Bible Audio API hypothesis with minimal investment and maximum learning using PythonAnywhere for simple, cheap hosting.

### **Core Hypothesis:**
> Users want word-perfect audio timing in Bible study apps, and PythonAnywhere can deliver this profitably for the prototype phase.

### **Prototype Scope:**
```
Skateboard Features:
├── 1 book (John) × 1 chapter (Chapter 1) = 51 verses
├── 1 voice (Rachel) × 1 translation (KJV)
├── Basic Flask API endpoints (no user accounts)
├── Direct Daily Dew integration
└── PythonAnywhere hosting ($5-12/month)
```

---

## 📦 Technical Architecture

### **PythonAnywhere Stack:**
```
Simple Hosting Setup:
├── PythonAnywhere Basic: $5-12/month
├── Flask web app: Simple API framework
├── SQLite database: Local timestamp storage
├── Static file serving: Audio files
└── Manual upload: Audio generated locally
```

### **Hybrid Approach:**
```
Generation (Local) + Hosting (PythonAnywhere):
├── Local: Audio generation (your computer)
├── PythonAnywhere: API hosting
├── Manual upload: Audio files to PythonAnywhere
└── SQLite: Timestamps storage
```

### **Flask Application:**
```python
# main.py (PythonAnywhere web app)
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
    """Get audio for John 1 verses (skateboard scope)"""
    
    # Parse verse range (simple)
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
    
    # Get first and last verse timestamps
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
    
    # Return local audio URL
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

### **PythonAnywhere WSGI Configuration:**
```python
# wsgi.py (required by PythonAnywhere)
from main import app
application = app
```

### **Dependencies:**
```txt
# requirements.txt
flask==2.3.0
requests==2.31.0
```

---

## 🎵 Audio Generation Pipeline (Local)

### **Local Generation Script:**
```python
# generate_locally.py
import os
import sqlite3
from src.audio_synthesis import AudioSynthesis

class LocalAudioGenerator:
    def __init__(self):
        self.synthesis = AudioSynthesis()
        
    def generate_john_chapter_1(self):
        """Generate John Chapter 1 locally for upload"""
        print("🛹 Generating John Chapter 1 locally for PythonAnywhere...")
        
        # Generate chapter with alignment
        result = self.synthesis.synthesize_chapter_with_alignment(
            "john", 1, voice_name="Rachel"
        )
        
        # Save audio file for upload
        audio_path = "john_1.mp3"
        with open(audio_path, "wb") as f:
            f.write(result['audio_data'])
        
        # Save timestamps to SQLite
        self.save_timestamps_sqlite(result['timestamps'])
        
        print(f"✅ Generated files ready for upload:")
        print(f"   📁 {audio_path} (audio file)")
        print(f"   📁 john1.db (database)")
        print(f"   📁 main.py (Flask app)")
        print(f"   📁 requirements.txt (dependencies)")
        
        return True
    
    def save_timestamps_sqlite(self, timestamps):
        """Save timestamps to SQLite for PythonAnywhere"""
        conn = sqlite3.connect('john1.db')
        conn.execute('''
            CREATE TABLE IF NOT EXISTS timestamps (
                verse_ref TEXT PRIMARY KEY,
                start_ms INTEGER,
                end_ms INTEGER,
                file_path TEXT
            )
        ''')
        
        for timestamp in timestamps:
            conn.execute(
                "INSERT OR REPLACE INTO timestamps VALUES (?, ?, ?, ?)",
                (timestamp['verse_ref'], timestamp['start_ms'], 
                 timestamp['end_ms'], timestamp['file_path'])
            )
        conn.commit()
        conn.close()

if __name__ == "__main__":
    generator = LocalAudioGenerator()
    generator.generate_john_chapter_1()
```

### **Database Schema:**
```sql
-- SQLite schema (john1.db)
CREATE TABLE timestamps (
    verse_ref TEXT PRIMARY KEY,  -- "john.1.1", "john.1.2", etc.
    start_ms INTEGER,           -- Start time in milliseconds
    end_ms INTEGER,             -- End time in milliseconds
    file_path TEXT              -- Path to audio file
);
```

---

## 🚀 PythonAnywhere Deployment

### **Account Setup:**
```bash
# 1. Sign up for PythonAnywhere
#    - Go to pythonanywhere.com
#    - Choose Basic plan ($5/month) or Plus ($12/month)

# 2. Create new web app
#    - Web tab → Create a new web app
#    - Choose Flask framework
#    - Set Python version (3.9+)
#    - Set domain (yourusername.pythonanywhere.com)
```

### **File Upload Process:**
```bash
# Upload files via PythonAnywhere web interface:
Files tab → Upload files → Select files:
├── main.py (Flask app)
├── wsgi.py (WSGI configuration)
├── john_1.mp3 (audio file - ~2MB)
├── john1.db (SQLite database - ~1KB)
└── requirements.txt (dependencies)
```

### **Web App Configuration:**
```python
# In PythonAnywhere Web tab:
# 1. Set working directory to /home/yourusername/mysite
# 2. Set WSGI configuration file to /home/yourusername/mysite/wsgi.py
# 3. Add virtualenv path
# 4. Reload web app
```

### **Environment Variables:**
```python
# In PythonAnywhere Web tab → Web → Variables:
# No special variables needed for skateboard
# All configuration is in the code
```

---

## 📱 Daily Dew Integration

### **JavaScript Integration (Updated for PythonAnywhere):**
```javascript
// pythonanywhere_integration.js - Daily Dew integration
class PythonAnywhereAudio {
    constructor() {
        this.apiEndpoint = 'https://yourusername.pythonanywhere.com'; // Replace with your domain
        this.currentAudio = null;
    }

    async playVerse(verseRange) {
        try {
            // Get audio info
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
                `${this.apiEndpoint}${data.audio_url}`  // Full URL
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
            
            // Start highlighting
            this.startHighlighting(verseRange, data);
            
            return data;
            
        } catch (error) {
            console.error('Audio playback failed:', error);
            throw error;
        }
    }

    async getVerseInfo(verseRange) {
        const response = await fetch(
            `${this.apiEndpoint}/api/verses/john/1/${verseRange}/info`
        );
        return await response.json();
    }

    startHighlighting(verseRange, audioData) {
        // Simple word highlighting (basic implementation)
        const verseText = document.querySelector('.verse-text');
        if (verseText) {
            verseText.classList.add('audio-playing');
            
            // Remove highlighting when audio ends
            setTimeout(() => {
                verseText.classList.remove('audio-playing');
            }, audioData.duration_ms);
        }
    }

    stop() {
        if (this.currentAudio) {
            this.currentAudio.pause();
            this.currentAudio = null;
        }
    }
}

// Usage in Daily Dew
const pythonAnywhereAudio = new PythonAnywhereAudio();

// Play John 1:1
pythonAnywhereAudio.playVerse('1');

// Play John 1:1-5
pythonAnywhereAudio.playVerse('1-5');

// Play full chapter
pythonAnywhereAudio.playVerse('1-51');
```

---

## 🧪 Testing Framework

### **Automated Tests:**
```python
# test_pythonanywhere.py
import requests
import sqlite3

API_BASE = "https://yourusername.pythonanywhere.com"  # Replace with your domain

class TestPythonAnywhereAPI:
    def test_health_check(self):
        response = requests.get(f"{API_BASE}/api/health")
        assert response.status_code == 200
        assert response.json()["status"] == "healthy"
    
    def test_single_verse_audio(self):
        response = requests.get(f"{API_BASE}/api/verses/john/1/1/audio")
        assert response.status_code == 200
        data = response.json()
        assert "audio_url" in data
        assert "start_ms" in data
        assert "end_ms" in data
        assert data["duration_ms"] > 0
    
    def test_verse_range_audio(self):
        response = requests.get(f"{API_BASE}/api/verses/john/1/1-5/audio")
        assert response.status_code == 200
        data = response.json()
        assert data["verses"] == "john 1:1-5"
        assert data["duration_ms"] > 0
    
    def test_invalid_verse_range(self):
        response = requests.get(f"{API_BASE}/api/verses/john/1/0-5/audio")
        assert response.status_code == 400
        
        response = requests.get(f"{API_BASE}/api/verses/john/1/1-52/audio")
        assert response.status_code == 400
    
    def test_verse_info(self):
        response = requests.get(f"{API_BASE}/api/verses/john/1/1-3/info")
        assert response.status_code == 200
        data = response.json()
        assert data["verse_count"] == 3
        assert len(data["verses"]) == 3
        assert all("verse_ref" in verse for verse in data["verses"])
    
    def test_audio_file_access(self):
        response = requests.get(f"{API_BASE}/audio/john_1.mp3")
        assert response.status_code == 200
        assert response.headers['content-type'] == 'audio/mpeg'

if __name__ == "__main__":
    import pytest
    pytest.main([__file__])
```

---

## 💰 Cost Analysis

### **PythonAnywhere Costs:**
```
One-Time Costs:
├── John Chapter 1 generation: $5-10 (ElevenLabs API)
├── PythonAnywhere setup: $0 (free to try)
├── Development time: 1-2 days
└── Total: $5-10

Monthly Operating Costs:
├── Basic Plan: $5/month (1GB storage)
├── Plus Plan: $12/month (5GB storage)
├── No additional costs (no data transfer fees)
└── Total: $5-12/month
```

### **Cost per Request:**
```
At 1,000 requests/month:
├── PythonAnywhere infrastructure: $5-12/month
├── Cost per request: $0.005-0.012
├── Profit margin at $0.10/request: 800-1900%
└── Break-even at 100-200 requests/month
```

### **vs. AWS Comparison:**
```
PythonAnywhere: $5-12/month
├── Simple setup
├── No server management
├── Manual audio upload
└── Limited scalability

AWS: $25-35/month
├── Complex setup
├── Server management
├── Automated generation
└── Unlimited scalability
```

---

## 📊 Success Metrics

### **PythonAnywhere Success Criteria:**
```python
# success_criteria.py
PYTHONANYWHERE_SUCCESS = {
    'technical': {
        'api_response_time_p95': 5000,  # <5 seconds (PythonAnywhere is slower)
        'audio_playback_success': 0.8,   # 80% success rate
        'uptime_percentage': 0.90,       # 90% uptime (PythonAnywhere limitation)
        'error_rate': 0.1,               # <10% error rate
        'monthly_cost_limit': 15         # <$15/month
    },
    'user': {
        'daily_dew_users_tested': 10,    # 10+ users try it
        'average_user_rating': 3.0,      # 3+ star average
        'session_duration_increase': 1.2, # 20% longer sessions
        'feature_adoption_rate': 0.3     # 30% try audio features
    },
    'business': {
        'cost_per_request': 0.02,        # <$0.02 per request
        'user_demand_confirmed': True,    # Users want more
        'technical_feasibility': True,    # PythonAnywhere works
        'migration_path_clear': True      # Can migrate to AWS later
    }
}
```

---

## 🚀 3-Day Implementation Plan (PythonAnywhere)

### **Day 1: Local Generation**
```
Tasks:
├── Run generate_locally.py
├── Generate John Chapter 1 audio
├── Create SQLite database
├── Test audio quality
└── Prepare files for upload
```

### **Day 2: PythonAnywhere Setup**
```
Tasks:
├── Create PythonAnywhere account
├── Set up Flask web app
├── Upload files via web interface
├── Configure WSGI
└── Test basic endpoints
```

### **Day 3: Integration & Testing**
```
Tasks:
├── Integrate with Daily Dew app
├── Test audio playback
├── Run automated tests
├── Release to users
└── Collect feedback
```

---

## 🛠️ PythonAnywhere Setup Checklist

### **Prerequisites:**
- [ ] PythonAnywhere account (Basic or Plus plan)
- [ ] ElevenLabs API key with credits
- [ ] Daily Dew app access for testing
- [ ] Local Python environment for generation

### **Files to Generate Locally:**
- [ ] john_1.mp3 (audio file)
- [ ] john1.db (SQLite database)
- [ ] main.py (Flask app)
- [ ] wsgi.py (WSGI configuration)
- [ ] requirements.txt (dependencies)

### **PythonAnywhere Configuration:**
- [ ] Create Flask web app
- [ ] Set working directory
- [ ] Configure WSGI file
- [ ] Upload all files
- [ ] Test web app
- [ ] Set custom domain (optional)

### **Tests to Run:**
- [ ] API health check
- [ ] Single verse audio
- [ ] Verse range audio
- [ ] Verse info endpoint
- [ ] Audio file serving
- [ ] Daily Dew integration

---

## 🚨 PythonAnywhere Limitations

### **Technical Limitations:**
- **Slower response**: Shared hosting vs. dedicated server
- **No background tasks**: Can't generate audio on server
- **Storage limits**: 1-5GB vs. unlimited S3
- **No CDN**: Slower audio delivery globally
- **Single thread**: Limited concurrent users

### **Workarounds:**
- **Generate locally**: Run audio generation on your computer
- **Manual uploads**: Upload new audio files as needed
- **Optimize audio**: Compress MP3 files for smaller size
- **Cache responses**: Implement client-side caching
- **Monitor usage**: Stay within plan limits

---

## 🔄 Migration Path to AWS

### **When to Migrate:**
- **Success criteria met**: Users love the skateboard
- **Performance issues**: PythonAnywhere too slow
- **Storage limits**: Need more than 5GB
- **Scaling needed**: More users than PythonAnywhere can handle

### **Migration Steps:**
```
Phase 1: Keep API the same
├── Daily Dew integration unchanged
├── Same endpoint structure
├── Same response format
└── Users see no difference

Phase 2: Add cloud generation
├── Automated audio generation
├── S3 storage for audio files
├── CloudFront CDN for delivery
└── Auto-scaling capabilities

Phase 3: Advanced features
├── User accounts and API keys
├── Rate limiting and billing
├── Multiple voices and translations
└── Enterprise features
```

---

## 🎯 Success Scenarios

### **Best Case (Migrate to AWS):**
- 10/10 tests pass
- 4.5+ star user rating
- 20+ users request more chapters
- PythonAnywhere performance limits hit
- Ready to build the car

### **Good Case (Stay on PythonAnywhere):**
- 8/10 tests pass
- 3.5+ star user rating
- 10+ users happy with performance
- Costs stay low ($5-12/month)
- Good for small-scale use

### **Worst Case (Pivot or Stop):**
- <5/10 tests pass
- <2 star user rating
- <5 users try it
- Major technical issues
- Better to focus on other features

---

## 💡 PythonAnywhere Benefits for Skateboard

### **Why PythonAnywhere is Perfect for Prototype:**
1. **Low cost**: $5-12/month vs. $25-35/month for AWS
2. **Simple setup**: No AWS configuration needed
3. **Fast deployment**: 2-3 days vs. 1 week for AWS
4. **No server management**: Focus on code, not infrastructure
5. **Easy migration**: Can move to AWS later if needed

### **The Skateboard Philosophy:**
> "PythonAnywhere lets us test the core hypothesis with minimal cost and complexity. If users love the skateboard, we can migrate to AWS for the full car. If they don't, we've saved months of work and thousands of dollars."

---

## 📚 Next Steps After Success

### **If PythonAnywhere Prototype Succeeds:**
1. **Week 1-2**: Add Genesis Chapter 1 (second skateboard)
2. **Week 3-4**: Migrate to AWS for full features
3. **Week 5-8**: Build cloud generation pipeline
4. **Week 9-12**: Add user accounts and billing

### **Key Learnings to Document:**
- User behavior with audio features
- PythonAnywhere performance limits
- Cost optimization opportunities
- Daily Dew integration best practices
- Migration requirements to AWS

---

**This PythonAnywhere approach gives you the cheapest, fastest way to test your Bible Audio API hypothesis. Build the skateboard for $5-12/month, validate demand, then migrate to AWS for the full car!** 🛹→🚗
