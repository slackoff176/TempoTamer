import os

# The tests check the Chinese wording; run them in Chinese unless a language is forced.
os.environ.setdefault("TEMPOTAMER_LANG", "zh")
