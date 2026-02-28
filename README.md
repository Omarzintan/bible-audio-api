# Bible Audio API

A system for synthesizing verse-level audio Bible with precise timestamp mapping.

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

4. **Run the pilot**
   ```bash
   python pilot.py
   ```

## Project Structure

```
bible-audio-api/
├── src/
│   ├── database.py          # SQLAlchemy models
│   ├── config.py            # Settings management
│   ├── bible_ingestion.py   # Bible XML parsing
│   └── audio_synthesis.py   # ElevenLabs integration
├── docs/
│   └── design.txt           # Detailed design document
├── data/                    # Bible XML files
├── audio/                   # Generated audio files
├── pilot.py                 # Pilot script for John Chapter 1
└── requirements.txt
```

## Pilot Phase

The pilot synthesizes **John Chapter 1** to validate:
- Bible text ingestion using `bible-xml-parser`
- ElevenLabs audio synthesis
- Character-to-timestamp mapping
- Database storage of verse timestamps

## Next Steps

After pilot validation:
1. Implement proper ElevenLabs alignment extraction
2. Add quality control with Whisper transcription
3. Create pronunciation dictionary system
4. Build human-in-the-loop dashboard
5. Scale to full Bible synthesis

## Configuration

Key environment variables:
- `ELEVENLABS_API_KEY`: Your ElevenLabs API key
- `ELEVENLABS_VOICE_ID`: Voice ID for synthesis
- `DATABASE_URL`: SQLite database path
- `MAX_CONCURRENT_REQUESTS`: Rate limiting (default: 5)
