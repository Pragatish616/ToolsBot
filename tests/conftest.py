import os
import sys
import tempfile
from pathlib import Path

# Isolate every test run: its own data folder, console output instead of Slack, a known approver.
os.environ["TOOLSBOT_DATA"] = tempfile.mkdtemp(prefix="toolsbot-test-")
os.environ["SLACK_BOT_TOKEN"] = ""
os.environ["APPROVER_SLACK_IDS"] = "UAPPROVER"
os.environ["TOOLSBOT_CONFIG"] = str(Path(os.environ["TOOLSBOT_DATA"]) / "none.yaml")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
