from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"
RESUME_PATH = DATA_DIR / "resume" / "master.yaml"
SYNC_STATE_PATH = DATA_DIR / "sync_state.json"
APPLICATIONS_PATH = DATA_DIR / "applications.json"
PROFILES_PATH = CONFIG_DIR / "profiles.yaml"
PLATFORMS_PATH = CONFIG_DIR / "platforms.yaml"
