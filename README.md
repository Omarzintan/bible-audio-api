# Bible Audio API

A production-ready system for synthesizing Bible audio with **word-level precision timing** using ElevenLabs forced alignment. Features **parallel batch processing** for efficient large-scale Bible audio generation.

## 🎯 Key Features

- **🔊 High-Quality Audio Synthesis** - ElevenLabs TTS with natural voice
- **⏱️ Word-Level Precision** - Individual word timestamps for real-time highlighting
- **� Parallel Batch Processing** - Process multiple chapters simultaneously
- **📊 Quality Tracking** - Confidence scoring and processing metrics
- **�️ Versioned Database Storage** - Multi-Bible translation support
- **🔄 Persistent Tracking** - JSON-based logging of batch runs and failures
- **�️ CLI Interface** - Command-line tools for batch management
- **📱 API Ready** - FastAPI endpoints for Bible study applications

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

3. **Process a single chapter**
   ```bash
   python tricycle_alignment.py --book john --chapters 1
   ```

4. **Run batch processing with parallel execution**
   ```bash
   # Process multiple chapters in parallel
   python batch_processor.py --book john --chapters 1-10 --parallel --max-concurrent 3

   # Skip existing files
   python batch_processor.py --book john --chapters 1-20 --parallel --skip-existing

   # Regenerate failed chapters only
   python batch_processor.py --regenerate-failed
   ```

5. **View processing results**
   ```bash
   # View latest run summary
   python batch_processor.py --summary

   # View specific run summary
   python batch_processor.py --summary <run_id>

   # List failed chapters
   python batch_processor.py --failed
   ```

6. **Run the API server**
   ```bash
   # Start FastAPI server with uvicorn
   python -m uvicorn src.api:app --reload --host 0.0.0.0 --port 8000
   
   # Or use the simple startup script
   python src/api.py
   # Visit http://localhost:8000/docs for API documentation
   ```

## 🚀 Batch Processing Commands

### **Basic Usage**
```bash
# Process specific chapters
python batch_processor.py --book john --chapters 1-5

# Process with parallel execution (recommended)
python batch_processor.py --book john --chapters 1-20 --parallel --max-concurrent 4

# Skip already processed chapters
python batch_processor.py --book john --chapters 1-50 --parallel --skip-existing
```

### **Advanced Options**
```bash
# Custom voice and quality settings
python batch_processor.py --book john --chapters 1-10 \
  --parallel --max-concurrent 2 \
  --voice-id <custom-voice-id> \
  --quality-threshold 0.9

# Regenerate only failed chapters
python batch_processor.py --regenerate-failed

# Process with retry logic
python batch_processor.py --book john --chapters 1-20 \
  --parallel --max-retries 3 --retry-delay 5
```

### **Monitoring and Management**
```bash
# View processing summary
python batch_processor.py --summary 3363b99a

# List all failed chapters across runs
python batch_processor.py --failed

# Regenerate specific failed chapters
python batch_processor.py --regenerate-failed --run-id 3363b99a
```

## 📊 Parallel Processing Performance

The system achieves significant speedup with parallel processing:

- **Sequential Processing**: ~50s per chapter
- **Parallel Processing** (4 concurrent): ~15s per chapter
- **Speedup**: ~70% faster for batch operations

### **Example Output**
```
🚲 TRICYCLE ALIGNMENT DASHBOARD
==================================================
📊 Overall Progress: 8/20 chapters (40.0%)
⏱️  Elapsed Time: 2.1m
🔄 Active: 4 | ✅ Completed: 8 | ❌ Failed: 0

📋 Chapter Status:
  ✅ Chapter 1: ✅ 808 words, 315.1s audio 🟢1.00
  ✅ Chapter 2: ✅ 652 words, 284.3s audio 🟢1.00
  🎤 Chapter 9: Synthesizing...
  🎤 Chapter 10: Synthesizing...
  🎤 Chapter 11: Synthesizing...
  🎤 Chapter 12: Synthesizing...
==================================================
```

## 🗄️ Database Structure

### **Versioned Bible Support**
```
data/
├── kjv/
│   ├── bible.db              # Bible text database
│   └── default/
│       └── audio_timestamps.db  # Verse + word timestamps
├── esv/
│   ├── bible.db
│   └── default/
│       └── audio_timestamps.db
```

### **Schema**
```python
class VerseTimestamp(Base):
    verse_ref = Column(String, primary_key=True)
    book_id = Column(String, nullable=False)
    chapter_num = Column(Integer, nullable=False)
    verse_num = Column(Integer, nullable=False)
    start_ms = Column(Integer, nullable=False)
    end_ms = Column(Integer, nullable=False)
    word_count = Column(Integer, default=0)
    file_path = Column(String, nullable=False)
    words = relationship("WordTimestamp", back_populates="verse")

class WordTimestamp(Base):
    id = Column(Integer, primary_key=True)
    verse_ref = Column(String, ForeignKey('verse_timestamps.verse_ref'))
    word = Column(String, nullable=False)
    start_ms = Column(Integer, nullable=False)
    end_ms = Column(Integer, nullable=False)
    word_index = Column(Integer, nullable=False)
    confidence_score = Column(Float, nullable=True)
    verse = relationship("VerseTimestamp", back_populates="words")
```

## 🧪 Testing

### **Run All Tests**
```bash
# Install test dependencies
pip install -r requirements-test.txt

# Run complete test suite
python -m pytest tests/ -v

# Run with coverage
python -m pytest tests/ --cov=src --cov-report=html
```

### **Test Categories**
```bash
# Core functionality tests
python -m pytest tests/test_tricycle.py -v

# API endpoint tests
python -m pytest tests/test_api.py -v

# Verse range tests
python -m pytest tests/test_verse_range.py -v

# Complete workflow tests
python -m pytest tests/test_word_timestamps_complete.py -v
```

### **Test Results**
- **20 tests passing** - 100% success rate
- **Comprehensive coverage** - All major functionality tested
- **Parallel processing** - ThreadPoolExecutor implementation tested
- **Database operations** - Verse and word timestamp storage validated

## � API Endpoints

### **Verse Information**
```bash
# Basic verse info (backward compatible)
GET /api/verses/john/1/1-3/info

# Verse info with word timestamps
GET /api/verses/john/1/1-3/info?include_words=true

# Audio streaming
GET /api/audio/john/1
GET /api/audio/john/1-3
```

### **Sample Response with Words**
```json
{
  "verses": [
    {
      "verse_ref": "john.1.1",
      "start_ms": 80,
      "end_ms": 5700,
      "word_count": 17,
      "words": [
        {"word": "In", "start_ms": 80, "end_ms": 160, "word_index": 0},
        {"word": "the", "start_ms": 200, "end_ms": 260, "word_index": 1},
        {"word": "beginning", "start_ms": 280, "end_ms": 420, "word_index": 2}
      ]
    }
  ]
}
```

## 📁 Project Structure

```
bible-audio-api/
├── src/
│   ├── database.py              # SQLAlchemy models and database ops
│   ├── config.py                # Settings and environment management
│   ├── bible_ingestion.py       # Bible text ingestion with version support
│   ├── audio_synthesis.py       # ElevenLabs API + forced alignment
│   ├── tricycle_processor.py    # Main batch processing engine
│   ├── tricycle_progress.py     # Progress tracking and dashboard
│   └── api.py                   # FastAPI implementation
├── tests/
│   ├── test_tricycle.py         # Core functionality tests
│   ├── test_api.py              # API endpoint tests
│   ├── test_verse_range.py      # Verse range query tests
│   └── test_word_timestamps_complete.py  # Integration tests
├── data/                        # Bible databases and audio storage
├── audio/                       # Generated audio files (versioned)
├── processing_log.json          # Batch processing tracking
├── tricycle_alignment.py        # Core processing script
├── batch_processor.py          # CLI interface and batch management
├── requirements.txt             # Production dependencies
└── requirements-test.txt        # Testing dependencies
```

## ⚙️ Configuration

### **Environment Variables**
```bash
# Required
ELEVENLABS_API_KEY=your_api_key_here

# Optional
ELEVENLABS_VOICE_ID=premade-voice-id
BIBLE_VERSION=kjv
MAX_CONCURRENT_REQUESTS=5
QUALITY_THRESHOLD=0.8
```

### **Default Configuration**
```python
DEFAULT_CONFIG = {
    "parallel_processing": True,
    "max_concurrent": 4,
    "skip_existing": True,
    "quality_threshold": 0.8,
    "max_retries": 3,
    "retry_delay": 2,
    "elevenlabs_voice_id": "premade-voice-id",
    "audio_format": "m4a",
    "bible_version": "kjv"
}
```

## 🎯 Production Features

### **Quality Assurance**
- **Confidence Scoring** - Word-level quality metrics
- **Retry Logic** - Automatic retry for failed chapters
- **Progress Tracking** - Real-time processing dashboard
- **Error Handling** - Comprehensive error recovery

### **Scalability**
- **Parallel Processing** - Multiple chapters simultaneously
- **Version Support** - Multiple Bible translations
- **Batch Management** - Large-scale processing capabilities
- **Persistent Logging** - Track processing history and failures

### **API Integration**
- **Word-Level Timing** - Perfect for real-time highlighting
- **Verse Ranges** - Flexible chapter/verse selection
- **Audio Streaming** - Direct audio file serving
- **Backward Compatibility** - Existing integrations supported

## 🚀 Deployment

### **Local Development**
```bash
# Start API server with uvicorn (recommended)
python -m uvicorn src.api:app --reload --host 0.0.0.0 --port 8000

# Or use simple startup
python src/api.py

# Process Bible chapters
python batch_processor.py --book john --chapters 1-20 --parallel
```

### **Production Considerations**
- **Database Storage** - SQLite for development, PostgreSQL for production
- **Audio Storage** - Local filesystem or cloud storage (S3, etc.)
- **Rate Limiting** - ElevenLabs API quota management
- **Monitoring** - Processing logs and quality metrics

## 🎊 Current Status

**✅ PRODUCTION READY: Complete Bible audio processing system with parallel batch processing**

The system provides enterprise-grade batch processing capabilities with:
- **Parallel execution** for 70% faster processing
- **Word-level precision** timing for real-time applications
- **Quality tracking** and error recovery
- **Comprehensive testing** (20/20 tests passing)
- **CLI tools** for batch management
- **API endpoints** for integration

Ready for large-scale Bible audio generation and deployment in production environments.
