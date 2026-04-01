# Long Chapter Audio Processing Design

## Problem
ElevenLabs API has a 10,000 character limit. Some Bible chapters exceed this:
- 1 Kings 8
- Lamentations 1, 3, 5  
- Psalm 119 (12,991 characters)

## Solution: Two-Segment Splitting

### Processing Phase

#### 1. Detection
- Check chapter character count before synthesis
- If > 10,000 chars, split into two segments

#### 2. Split Logic
- Start with simple 50% verse count split
- Example: Psalm 119 (176 verses) → verses 1-88, verses 89-176
- If one half still > 10,000 chars, fall back to 3-segment split

#### 3. Audio Generation
- Generate two separate audio files
- Naming convention: `psalm_119_part1_v1-88.m4a`, `psalm_119_part2_v89-176.m4a`
- Apply forced alignment to each segment separately

#### 4. Database Storage
- **No schema changes needed**
- Update verse `file_path` to point to correct segment
- Store raw timestamps (no offsets)
- Example: Verse 89 → file_path = `psalm_119_part2_v89-176.m4a`

### API Phase

#### 1. Request Detection
- Check if requested verse range spans segment boundary
- Example: Psalm 119:85-95 spans verses 88-89 boundary

#### 2. Single Segment Requests
- Serve audio file directly (no changes)
- Return timestamps as stored in database

#### 3. Cross-Boundary Requests
- Load both segments
- Extract relevant portions from each segment
- Merge with 100ms pause between segments
- Apply timing offset to segment 2 timestamps only

#### 4. Timing Offset Calculation
```
segment2_timestamp = segment1_duration + pause_ms + stored_timestamp
```

#### 5. Error Handling
- If merging fails, return 500 error
- No partial failures

## Implementation Flow

### Processing (batch_processor.py)
```python
if chapter_length > 10000:
    split_point = find_optimal_split(chapter_verses)
    segment1_verses = verses[0:split_point]
    segment2_verses = verses[split_point:]
    
    # Generate both segments
    audio1 = synthesize_segment(segment1_verses)
    audio2 = synthesize_segment(segment2_verses)
    
    # Store with correct file paths
    update_database_paths(segment1_verses, "part1_v1-X.m4a")
    update_database_paths(segment2_verses, "part2_vX-Y.m4a")
```

### API (src/api.py)
```python
def get_audio(book, chapter, start_verse, end_verse):
    segments = find_segments_needed(book, chapter, start_verse, end_verse)
    
    if len(segments) == 1:
        return serve_single_segment(segments[0])
    else:
        return merge_and_serve_segments(segments, start_verse, end_verse)
```

## Key Benefits

- ✅ Minimal database changes (just file paths)
- ✅ Only 4 chapters need special handling
- ✅ API handles complexity transparently
- ✅ Backward compatible for normal chapters
- ✅ Easy to adjust pause timing
- ✅ Clean separation of concerns

## Notes

- Pause timing: Start with 100ms, adjust based on testing
- No caching initially (add later if needed)
- Fail fast on merge errors
- Only apply offsets during cross-boundary requests
