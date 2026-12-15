import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from advisor.core import run


class StudentWorkflows(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, FAA_DB=str(Path(directory) / "data.db")))

    def test_correct_older_cv_without_triggering_other_tasks(self):
        run("profile.update", {"school": "江南大学", "grade": "大二", "source": "旧简历"})
        run("profile.update", {"grade": "大三"})
        state = run("state", {})
        self.assertEqual((state["profile"]["school"], state["profile"]["grade"]), ("江南大学", "大三"))
        self.assertFalse(state["teachers"] or state["drafts"] or state["materials"])
