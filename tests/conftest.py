import os
import tempfile
from pathlib import Path

# Must be set before book_visualizer modules are imported.
_tmp = Path(tempfile.mkdtemp(prefix="bv-test-"))
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ["OPENAI_API_KEY"] = "test-key"
