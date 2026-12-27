"""Generate short, synthetic microphone samples for the browser test."""
from pathlib import Path
from engine.speech import Interpreter

engine = Interpreter()
phrases = {"en":"I will call you tomorrow.", "ml":"എനിക്ക് സുഖമാണ്.", "hi":"आप कैसे हैं?"}
for lang, text in phrases.items():
    Path(".runtime", lang + ".pcm").write_bytes(engine.sample(text, lang))

# New sentences let the test distinguish speech during playback from a replay.
for lang, text in [("en", "Have you eaten breakfast?"), ("ml", "ഞാൻ നാളെ വിളിക്കാം.")]:
    Path(".runtime", lang + "-overlap.pcm").write_bytes(engine.sample(text, lang))
