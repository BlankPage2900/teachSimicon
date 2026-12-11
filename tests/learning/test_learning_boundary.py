import subprocess
import sys
import unittest


class LearningBoundaryTests(unittest.TestCase):
    def test_frank_and_learning_prediction_do_not_use_engineering_entry_points(self):
        subprocess.run([sys.executable, "-c", """
import sys
from learning_main import WELCOME_PROMPT
from learning_predictor import predict_bandgap_varshni

assert "Frank" in WELCOME_PROMPT
assert abs(predict_bandgap_varshni("AlN", 300) - 4.8407) < 1e-9
assert not any(name.startswith(("engineer_", "engineering_")) for name in sys.modules)
"""], check=True)
