# wsgi.py - PythonAnywhere WSGI configuration
import os
import sys

# Add the current directory to Python path
current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path = [current_dir] + sys.path

# Import the FastAPI app
from api import app

# Set the application for PythonAnywhere
application = app
