import tempfile
import unittest
from pathlib import Path

from blankpage_shared.accounts import load_memory, register_user, save_learning_memory, save_memory
from engineer_memory import add_engineering_private_memory, list_engineering_private_memory


class AccountBoundaryTests(unittest.TestCase):
    def test_learning_save_preserves_private_engineering_notes(self):
        with tempfile.TemporaryDirectory() as folder:
            filename = Path(folder) / "accounts.json"
            database = load_memory(filename)
            user_id = register_user(database, "Engineer", "password123")
            save_memory(database, filename)
            memory = database["users"][user_id]
            note = add_engineering_private_memory(user_id, "Private engineering note", filename=filename)
            memory["knowledge_feedback"].append("Learning feedback")
            save_learning_memory(filename, user_id, memory)
            updated = load_memory(filename)["users"][user_id]
            self.assertEqual(updated["knowledge_feedback"], ["Learning feedback"])
            self.assertEqual(list_engineering_private_memory(user_id, filename=filename), [note])
