"""Re-exports backend/app/vitals/sim.py (the simulator moved there so the backend's live demo stream
can use it; the Docker image holds only backend/). train.py, make_dataset.py and replay.py keep
`import sim`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))
from app.vitals.sim import *  # noqa: E402,F401,F403
