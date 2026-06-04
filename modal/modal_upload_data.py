"""
One-time script: upload local bible.db files to the 'bible-data' Modal Volume.

Run this before your first Modal generation run:
    python modal_upload_data.py
"""

import modal
import os
import sys

VOLUME_NAME = "bible-data"
LOCAL_DATA_DIR = "./data"


def main():
    volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)

    uploaded = 0
    for version in os.listdir(LOCAL_DATA_DIR):
        db_path = os.path.join(LOCAL_DATA_DIR, version, "bible.db")
        if not os.path.exists(db_path):
            continue

        remote_path = f"/{version}/bible.db"
        print(f"⬆️  Uploading {db_path} → {VOLUME_NAME}:{remote_path}")
        with volume.batch_upload(force=True) as batch:
            batch.put_file(db_path, remote_path)
        uploaded += 1

    if uploaded == 0:
        print("⚠️  No bible.db files found under ./data/<version>/bible.db")
        sys.exit(1)

    print(
        f"\n✅ Uploaded {uploaded} bible.db file(s) to '{VOLUME_NAME}' volume.")
    print("You can now run:  modal run modal/modal_generate_kokoro.py")


if __name__ == "__main__":
    main()
