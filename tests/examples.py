"""Generate two demonstrations with synthetic input. No audio devices used."""
from pathlib import Path
import wave
from engine.speech import Interpreter

engine = Interpreter()
engine.warmup()
directory = Path("examples")
directory.mkdir(exist_ok=True)
for code, name, reply in [("ml", "Malayalam", "എനിക്ക് സുഖമാണ്."), ("hi", "Hindi", "आप कैसे हैं?")]:
    with wave.open(str(directory / (name + ".wav")), "wb") as f:
        f.setparams((1, 2, 22050, 0, 'NONE', ''))
        for src, dst, text in [("en",code,"I will call you tomorrow."), (code,"en",reply)]:
            raw = engine.sample(text,src)
            result = engine.process(raw,src,dst)
            print(result.heard, "→", result.translated)
            f.writeframes(engine.speak(text,src))
            f.writeframes(bytes(22050))
            f.writeframes(result.audio)
            f.writeframes(bytes(35280))
