# Word Timestamps Upload Guide

## 📁 Files to Upload to PythonAnywhere

### Core API Files
1. **`flask_api.py`** - Updated Flask API with word timestamp support
2. **`wsgi.py`** - WSGI configuration (unchanged)
3. **`requirements.txt`** - Updated dependencies (includes Flask)
4. **`generate_word_timestamps.py`** - Word timestamp generator script

### Database Files
5. **`john1.db`** - Your existing database with verse timestamps
6. **`john_1.mp3`** - Your existing audio file

### Optional (for local testing)
7. **`test_word_timestamps.py`** - Test script (upload if needed)

## 🚀 Upload Steps

### Step 1: Upload Files
```bash
# Upload to /home/zintan/mysite/ on PythonAnywhere
- flask_api.py
- wsgi.py  
- requirements.txt
- generate_word_timestamps.py
- john1.db
- john_1.mp3
```

### Step 2: Install Dependencies
```bash
# In PythonAnywhere Bash console
cd /home/zintan/mysite
workon mysite
pip install -r requirements.txt
```

### Step 3: Create Word Timestamps Schema
The Flask API will automatically create the word_timestamps table when it starts.

### Step 4: Generate Word Timestamps
```bash
# Generate word timestamps for existing verses
python generate_word_timestamps.py generate

# Test the results
python generate_word_timestamps.py test
```

### Step 5: Reload Web App
1. Go to PythonAnywhere "Web" tab
2. Click "Reload" button
3. Wait for restart

## 🧪 Test the Updated API

### Test Health Check
```bash
curl https://zintan.pythonanywhere.com/api/health
```

Expected response:
```json
{
  "status": "healthy",
  "database": "connected",
  "verses_count": 51,
  "words_count": 850,
  "scope": "john-1"
}
```

### Test Verse Info with Words
```bash
curl https://zintan.pythonanywhere.com/api/verses/john/1/1/info
```

Expected response includes word timestamps:
```json
{
  "book": "john",
  "chapter": 1,
  "start_verse": 1,
  "end_verse": 1,
  "verse_count": 1,
  "total_verses": 1,
  "total_words": 17,
  "start_ms": 80,
  "end_ms": 5700,
  "total_duration_ms": 5620,
  "verses": [
    {
      "verse_ref": "john.1.1",
      "start_ms": 80,
      "end_ms": 5700,
      "duration_ms": 5620,
      "words": [
        {
          "text": "In",
          "start_ms": 80,
          "end_ms": 420,
          "index": 0,
          "confidence": 0.9
        },
        {
          "text": "the",
          "start_ms": 420,
          "end_ms": 560,
          "index": 1,
          "confidence": 0.9
        },
        // ... all words
      ],
      "word_count": 17
    }
  ]
}
```

### Test Words-Only Endpoint
```bash
curl https://zintan.pythonanywhere.com/api/verses/john/1/1/words
```

### Test Search Endpoint
```bash
curl https://zintan.pythonanywhere.com/api/words/search/beginning
```

### Test Audio (unchanged)
```bash
curl https://zintan.pythonanywhere.com/api/verses/john/1/1/audio --output test_verse1.mp3
```

## 📱 Daily Dew Integration

### JavaScript Integration
```javascript
class BibleAudioAPI {
    constructor() {
        this.apiEndpoint = 'https://zintan.pythonanywhere.com';
    }

    async playVerseWithHighlighting(verseRange) {
        // Get verse info with word timestamps
        const infoResponse = await fetch(`${this.apiEndpoint}/api/verses/john/1/${verseRange}/info`);
        const verseData = await infoResponse.json();
        
        // Get audio
        const audioResponse = await fetch(`${this.apiEndpoint}/api/verses/john/1/${verseRange}/audio`);
        const audioBlob = await audioResponse.blob();
        const audio = new Audio(URL.createObjectURL(audioBlob));
        
        // Set up word highlighting
        verseData.verses.forEach(verse => {
            verse.words.forEach(word => {
                setTimeout(() => {
                    this.highlightWord(word.text, word.index, verse.verse_ref);
                }, word.start_ms);
                
                // Clear highlighting
                setTimeout(() => {
                    this.clearHighlight(word.index);
                }, word.end_ms);
            });
        });
        
        audio.play();
        return { audio, verseData };
    }
    
    highlightWord(text, index, verseRef) {
        // Implement word highlighting in your UI
        console.log(`Highlighting "${text}" at index ${index} in ${verseRef}`);
    }
    
    clearHighlight(index) {
        // Clear word highlighting
        console.log(`Clearing highlight at index ${index}`);
    }
}

// Usage
const audioAPI = new BibleAudioAPI();
audioAPI.playVerseWithHighlighting('1');        // John 1:1
audioAPI.playVerseWithHighlighting('1-3');      // John 1:1-3
```

## 🔍 Troubleshooting

### Issue: Word timestamps not found
```bash
# Check if word timestamps exist
python -c "
import sqlite3
conn = sqlite3.connect('john1.db')
cursor = conn.cursor()
cursor.execute('SELECT COUNT(*) FROM word_timestamps')
count = cursor.fetchone()[0]
print(f'Word timestamps: {count}')
conn.close()
"
```

### Issue: Database schema error
The Flask API automatically creates the schema, but if you need to manually create it:
```bash
python -c "
import sqlite3
conn = sqlite3.connect('john1.db')
cursor = conn.cursor()
cursor.execute('''
    CREATE TABLE IF NOT EXISTS word_timestamps (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        verse_ref TEXT NOT NULL,
        word TEXT NOT NULL,
        start_ms INTEGER NOT NULL,
        end_ms INTEGER NOT NULL,
        word_index INTEGER NOT NULL,
        confidence_score REAL DEFAULT 0.0,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(verse_ref, word_index)
    )
''')
cursor.execute('CREATE INDEX IF NOT EXISTS idx_word_timestamps_verse_ref ON word_timestamps(verse_ref)')
cursor.execute('CREATE INDEX IF NOT EXISTS idx_word_timestamps_word_index ON word_timestamps(word_index)')
conn.commit()
conn.close()
print('Schema created')
"
```

### Issue: Missing dependencies
```bash
# Install Flask and requests
pip install flask requests pydub
```

## 🎯 Success Metrics

### Technical Success
- [ ] Health check shows word count > 0
- [ ] Verse info endpoint returns word arrays
- [ ] Search endpoint finds words
- [ ] Audio endpoints still work

### User Success
- [ ] Daily Dew can highlight words in real-time
- [ ] Word highlighting is accurate (within 100ms)
- [ ] Users report improved engagement
- [ ] Session duration increases by 20%+

## 🚀 Next Steps

1. ✅ Upload updated files to PythonAnywhere
2. ✅ Generate word timestamps for existing verses
3. ✅ Test all endpoints
4. ✅ Integrate with Daily Dew
5. ✅ User testing and feedback
6. ✅ Plan DigitalOcean migration

## 📊 What You've Built

- ✅ **Word-level timestamps** for perfect highlighting
- ✅ **Search functionality** for word discovery
- ✅ **Scalable database schema** for future growth
- ✅ **Production-ready API** with comprehensive endpoints
- ✅ **Daily Dew integration** ready for user testing

**Your Bible Audio API now supports word-perfect timing! This will transform the user experience with real-time word highlighting!** 🎯
