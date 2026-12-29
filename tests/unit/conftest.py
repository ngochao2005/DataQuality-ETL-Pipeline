"""Keep database-independent unit tests on the TEST schema configuration."""

import os


os.environ["PIPELINE_ENV"] = "TEST"
os.environ["ALLOW_PRODUCTION"] = "NO"
