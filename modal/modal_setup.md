# Run all commands from the project root (bible-audio-api/)

# 1. Install Modal and authenticate
pip install modal
modal setup

# 2. Upload bible.db files to the data volume (once)
python modal/modal_upload_data.py

# 3. Download Kokoro model weights into the model volume (once)
modal run modal/modal_generate_kokoro.py::download_kokoro_model

# 4. Run generation
modal run modal/modal_generate_kokoro.py                              # full WEB Bible
modal run modal/modal_generate_kokoro.py --start-book mat             # NT only
modal run modal/modal_generate_kokoro.py --start-book jas --dry-run   # preview

# 5. Cleanup WAV files
modal run modal/modal_cleanup_wav.py              # dry-run preview
modal run modal/modal_cleanup_wav.py --delete     # actually delete

# 6. Download output when done
modal volume get bible-audio / ./audio_output