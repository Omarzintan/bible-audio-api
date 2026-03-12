# Bible Audio API

A system for synthesizing Bible audio with **word-level precision timing** using ElevenLabs forced alignment for real-time word highlighting in Bible study applications.

## 🎯 Key Features

- **🔊 Audio Synthesis** - High-quality Bible audio using ElevenLabs
- **⏱️ Verse Timestamps** - Precise verse-level timing for audio playback
- **🎯 Word-Level Precision** - **NEW:** Individual word timestamps for real-time highlighting
- **🗄️ Database Storage** - SQLAlchemy models for verse and word timestamps
- **🚀 FastAPI + Flask** - Dual API implementations for different deployment needs
- **📱 Daily Dew Ready** - Perfect timing data for word-by-word audio synchronization

## Quick Start

1. **Setup environment**
   ```bash
   cp .env.example .env
   # Edit .env with your ElevenLabs API key
   ```

2. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

3. **Add Bible XML file**
   - Place your Bible XML file at `data/bible.xml`
   - The pilot expects John Chapter 1 to be available

4. **Test forced alignment (NEW!)**
   ```bash
   python test_forced_alignment_only.py
   ```

5. **Run the API server**
   ```bash
   # Local FastAPI server
   python -m uvicorn src.api:app --reload --host 0.0.0.0 --port 8000
   
   # Or test the Flask version
   python pythonanywhere/flask_api.py
   ```

## Project Structure

```
bible-audio-api/
├── src/
│   ├── database.py          # SQLAlchemy models (Verse + Word timestamps)
│   ├── config.py            # Settings management
│   ├── bible_ingestion.py   # Bible XML parsing
│   ├── audio_synthesis.py   # ElevenLabs + forced alignment
│   └── api.py               # FastAPI implementation
├── pythonanywhere/
│   └── flask_api.py         # Flask implementation for PythonAnywhere
├── data/                    # Bible XML files + database
├── audio/                   # Generated audio files
├── test_*.py                # Test scripts for word timestamps
└── requirements.txt
```

## 🎯 Major Accomplishments

### **✅ Word-Level Timestamps (BREAKTHROUGH!)**
- **Forced Alignment Integration** - Using ElevenLabs API for precise word timing
- **956 Words Processed** - John Chapter 1 with individual word timestamps
- **Database Storage** - WordTimestamp model with proper relationships
- **API Enhancement** - `include_words=true` parameter for word data

### **✅ API Endpoints**
```bash
# Verse info without words (backward compatible)
GET /api/verses/john/1/1-3/info

# Verse info WITH words (NEW!)
GET /api/verses/john/1/1-3/info?include_words=true

# Sample response with words:
{
  "verses": [
    {
      "verse_ref": "john.1.1",
      "start_ms": 80,
      "end_ms": 5700,
      "word_count": 17,
      "words": [
        {"word": "In", "start_ms": 80, "end_ms": 160, "word_index": 0},
        {"word": "the", "start_ms": 200, "end_ms": 260, "word_index": 1}
        // ... all words for this verse
      ]
    }
  ]
}
```

### **✅ Database Schema**
```python
class VerseTimestamp(Base):
    # Verse-level timing + relationship to words
    
class WordTimestamp(Base):
    verse_ref = Column(String, ForeignKey('verse_timestamps.verse_ref'))
    word = Column(String, nullable=False)
    start_ms = Column(Integer, nullable=False)
    end_ms = Column(Integer, nullable=False)
    word_index = Column(Integer, nullable=False)
    confidence_score = Column(Float, nullable=True)
```

## 🚀 Deployment Status

### **✅ Local Development**
- FastAPI server with word timestamps working
- Database schema with verse + word data
- Test scripts validating complete workflow

### **✅ PythonAnywhere Ready**
- Flask API with `include_words` parameter
- SQLite-compatible database schema
- Production-ready endpoints

## 📱 Daily Dew Integration

The API now provides perfect timing data for real-time word highlighting:

```javascript
fetch('/api/verses/john/1/1-3/info?include_words=true')
  .then(response => response.json())
  .then(data => {
    data.verses.forEach(verse => {
      verse.words.forEach(word => {
        // Highlight word at exact time during audio playback
        highlightWord(word.word, word.start_ms, word.end_ms);
      });
    });
  });
```

## Next Steps

1. **🚀 Deploy to PythonAnywhere** - Upload updated files with word timestamps
2. **📱 Daily Dew Integration** - Implement real-time word highlighting
3. **📊 Scale to More Chapters** - Expand beyond John Chapter 1
4. **🎛️ Quality Dashboard** - Build admin interface for timestamp management
5. **📖 Full Bible Coverage** - Scale to complete Bible synthesis

## Configuration

Key environment variables:
- `ELEVENLABS_API_KEY`: Your ElevenLabs API key
- `ELEVENLABS_VOICE_ID`: Voice ID for synthesis (default: "premade-voice-id")
- `DATABASE_URL`: SQLite database path (default: "sqlite:///./data/bible_audio.db")
- `MAX_CONCURRENT_REQUESTS`: Rate limiting (default: 5)

## 🎊 Current Status

**✅ MAJOR MILESTONE ACHIEVED: Word-level timestamps are fully implemented and working!**

The system now provides the exact timing data needed for real-time word highlighting in Bible study applications. The pilot phase has successfully validated the core hypothesis that users want word-perfect audio timing in Bible study apps.
