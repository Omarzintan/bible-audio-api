# PythonAnywhere Setup Instructions

## 📁 Files to Upload to PythonAnywhere

Upload these 5 files to your PythonAnywhere `/home/yourusername/mysite/` directory:

### 1. api.py
- Your FastAPI application with PythonAnywhere-specific modifications
- Uses SQLite database (john1.db)
- Includes CORS middleware for Daily Dew
- Has both new endpoints and legacy compatibility

### 2. wsgi.py
- PythonAnywhere WSGI configuration
- Points to your FastAPI app

### 3. requirements.txt
- FastAPI and uvicorn dependencies
- sqlite3 is built-in (no installation needed)

### 4. john_1.mp3
- Your audio file (already have this)
- Place in the same directory as api.py

### 5. john1.db
- Your SQLite database (already have this)
- Place in the same directory as api.py

## 🚀 PythonAnywhere Setup Steps

### 1. Create Web App
1. Go to PythonAnywhere dashboard
2. Click "Web" tab
3. Click "Add a new web app"
4. Choose "Manual configuration"
5. Select Python 3.9 or newer
6. Set domain: yourusername.pythonanywhere.com

### 2. Configure Web App
1. Set working directory to `/home/yourusername/mysite`
2. Set WSGI configuration file to `/home/yourusername/mysite/wsgi.py`
3. Add virtualenv path: `/home/yourusername/.virtualenvs/mysite/bin/python`
4. Set startup command: `uvicorn api:app --host 0.0.0.0 --port 5000`

### 3. Install Dependencies
1. Open PythonAnywhere Bash console
2. Run: `cd /home/yourusername/mysite`
3. Run: `pip install -r requirements.txt`

### 4. Upload Files
1. Go to "Files" tab
2. Upload all 5 files to `/home/yourusername/mysite/`
3. Verify files are in the correct location

### 5. Test Deployment
1. Go back to "Web" tab
2. Click "Reload" button
3. Test your API:
   - https://yourusername.pythonanywhere.com/api/health
   - https://yourusername.pythonanywhere.com/api/verses/john/1/1/audio
   - https://yourusername.pythonanywhere.com/docs (FastAPI docs)

## 🧪 Testing Commands

```bash
# Test health check
curl https://yourusername.pythonanywhere.com/api/health

# Test single verse
curl https://yourusername.pythonanywhere.com/api/verses/john/1/1/audio

# Test verse range
curl https://yourusername.pythonanywhere.com/api/verses/john/1/1-5/audio

# Test verse info
curl https://yourusername.pythonanywhere.com/api/verses/john/1/1-5/info

# Test chapter audio
curl https://yourusername.pythonanywhere.com/api/chapters/john/1/audio

# Test audio file
curl -I https://yourusername.pythonanywhere.com/audio/john_1.mp3
```

## 🎯 Key Features

### New PythonAnywhere Endpoints:
- `/api/verses/john/1/{verse_range}/audio` - John Chapter 1 specific
- `/api/verses/john/1/{verse_range}/info` - John Chapter 1 specific
- `/api/chapters/john/1/audio` - Full chapter audio
- `/api/chapters/john/1/verses` - All verses in chapter
- `/audio/john_1.mp3` - Direct audio file serving

### Legacy Compatibility Endpoints:
- `/api/verses/{book}/{chapter}/{verse_range}/audio` - Redirects to John 1
- `/api/verses/{book}/{chapter}/{verse_range}/info` - Redirects to John 1
- `/api/chapters/{book}/{chapter}/audio` - Redirects to John 1
- `/api/chapters/{book}/{chapter}/verses` - Redirects to John 1

### FastAPI Features:
- Automatic API documentation at `/docs`
- Pydantic models for validation
- CORS middleware for Daily Dew
- Proper error handling
- Type hints throughout

## 🔄 Migration Notes

### From Original API:
- **Database**: SQLAlchemy → SQLite (direct)
- **Audio files**: Settings path → Local path
- **Imports**: Simplified structure
- **CORS**: Added for Daily Dew

### To DigitalOcean (Future):
- Keep same FastAPI code structure
- Replace SQLite with PostgreSQL
- Replace local paths with Spaces URLs
- Add authentication and rate limiting

## 📊 Success Metrics

### Technical Success:
- [ ] All endpoints return 200 status
- [ ] Audio files serve correctly
- [ ] Response time <5 seconds
- [ ] FastAPI docs accessible
- [ ] Monthly cost < $15

### User Success:
- [ ] 10+ Daily Dew users try it
- [ ] 3+ star average rating
- [ ] Users request more chapters
- [ ] No major complaints
- [ ] Daily Dew session duration increases

## 🚨 Troubleshooting

### Common Issues:
1. **502 Bad Gateway**: Reload web app
2. **Module not found**: Install requirements in virtualenv
3. **Database locked**: Close connections properly
4. **CORS errors**: Check CORS middleware
5. **Audio not playing**: Verify file path and permissions

### Debug Mode:
```python
# Add to api.py for debugging
import logging
logging.basicConfig(level=logging.INFO)

@app.middleware("http")
async def log_requests(request, call_next):
    logging.info(f"Request: {request.method} {request.url}")
    response = await call_next(request)
    logging.info(f"Response: {response.status_code}")
    return response
```

## 🎯 Next Steps

### After Deployment:
1. Test all endpoints
2. Verify audio playback
3. Integrate with Daily Dew
4. Release to users
5. Collect feedback
6. Plan migration to DigitalOcean if successful

This setup gives you a working FastAPI prototype on PythonAnywhere with minimal changes from your original code!
