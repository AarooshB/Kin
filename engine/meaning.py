"""Work out what was meant, then say it the way family would.

A local Gemma model reads the imperfect transcript together with the recent
conversation. Nothing leaves this Mac."""
import copy
import unicodedata

from .assets import MODELS

FOLDER = MODELS / "gemma"
UNCLEAR = "?"
NAMES = {"ml": "Malayalam", "hi": "Hindi"}
SCRIPTS = {"ml": (0x0D00, 0x0D80), "hi": (0x0900, 0x0980)}

TO_ENGLISH = """You interpret a live family phone call between a grandchild, who speaks English, and their grandmother, who speaks {speech}. You receive what a speech recognizer heard the grandmother say. It is often slightly wrong: letters swapped, words split, joined or cut short.
Work out what she most likely said from the sound of the words, the conversation so far and what people normally say on family calls. Then say it in short, natural spoken English with everyday contractions.
Keep every name, number, day, time and negation. {days}
Never add facts, explain or answer her. If a word makes no sense, choose the closest-sounding word that fits. The line can continue her previous one; give only the new part. If the whole line is meaningless noise, reply with only ?
Reply with the English only."""

FROM_ENGLISH = """You interpret a live family phone call between a grandchild, who speaks English, and their grandmother, who speaks {speech}. You receive what a speech recognizer heard the grandchild say. It may contain a misheard word; use the conversation to work out what was meant.
{style}
Keep every name, number, day, time and negation. Never add facts, greetings, explanations or answers, and never guess who he or she is. The line can continue the previous one; give only the new part. If the whole line is meaningless noise, reply with only ?
Reply with the {name} only."""

LANGUAGE = {
    "ml": dict(
        speech="everyday Kerala Malayalam with some English words mixed in",
        days="തിങ്കൾ Monday, ചൊവ്വ Tuesday, ബുധൻ Wednesday, വ്യാഴം Thursday, വെള്ളി Friday, ശനി Saturday, ഞായർ Sunday. പറമ്പ് is the yard or land around the house. Mention a day only if she did. മുട്ട് is a knee, മുട്ട is an egg.",
        style="Say it to her in warm, casual spoken Malayalam, the way a young Malayali talks to family at home. Use spoken forms (പറ്റില്ല, എന്താ, എവിടെയാ, കഴിച്ചോ, വരുവാ, ഇപ്പൊ) and the everyday English words Malayalis use (ഫോൺ, ഹോസ്പിറ്റൽ, ബസ്, ടിക്കറ്റ്), in Malayalam letters. Never use written, literary or news Malayalam. Never call her നീ, നിന്നെ or നിങ്ങൾ; leave the pronoun out, or say അമ്മമ്മ where a word is needed. A knee is കാൽമുട്ട് (മുട്ട is an egg). Write numbers as Malayalam words."),
    "hi": dict(
        speech="everyday Hindi with some English words mixed in",
        days="कल is yesterday or tomorrow; decide from the verb and the conversation.",
        style="Say it to her in warm, casual spoken Hindi, the way a young person talks to family at home. Use the everyday English words people use (फ़ोन, हॉस्पिटल, टिकट), in Devanagari, but keep Hindi day names. Never use formal, literary or news Hindi. Address her respectfully with आप verb forms. Do not guess the grandchild's gender when it can be avoided. Write numbers as Hindi words."),
}


def available():
    return (FOLDER / "model.safetensors.index.json").exists()


def allowed(text, lang):
    """Latin letters or the listener's script, never a stray third script."""
    for char in text:
        if not unicodedata.category(char)[0] in "LM":
            continue
        if lang == "en":
            if ord(char) > 0x24F:
                return False
        elif not SCRIPTS[lang][0] <= ord(char) < SCRIPTS[lang][1] and char not in "\u200c\u200d":
            return False
    return True


class Interpreter:
    def __init__(self):
        import mlx.core as mx
        import numpy as np
        from mlx_lm import load
        self.mx = mx
        self.model, self.tokenizer = load(str(FOLDER))
        self.stops = set(self.tokenizer.eos_token_ids)
        self.prefixes, self.masks = {}, {}
        vocabulary = [self.tokenizer.decode([i]) for i in range(len(self.tokenizer.get_vocab()))]
        for lang in ("en", "ml", "hi"):
            # '\ufffd' marks a partial byte, which could spell any script.
            mask = np.array([0 if allowed(t, lang) and "\ufffd" not in t else -np.inf for t in vocabulary], np.float32)
            mask[list(self.stops)] = 0
            self.masks[lang] = mx.array(mask)

    def prompt(self, src, dst, history, line):
        rules = LANGUAGE[dst if src == "en" else src]
        name = NAMES[dst if src == "en" else src]
        head = (FROM_ENGLISH if src == "en" else TO_ENGLISH).format(name=name, **rules)
        said = "\n".join(("Grandchild: " if t.speaker == "en" else "Grandmother: ") + t.english
                         for t in history) or "(just started)"
        return self.tokenizer.apply_chat_template(
            [{"role": "user", "content": f"{head}\n\nConversation so far:\n{said}\n\nHeard now: {line}"}],
            add_generation_prompt=True, enable_thinking=False)

    def prefix(self, src, dst):
        """Read the fixed instructions once and reuse them for every phrase."""
        if (src, dst) not in self.prefixes:
            from mlx_lm.models.cache import make_prompt_cache
            from .conversation import Turn
            a = self.prompt(src, dst, [Turn("en", "A", "", 0)], "x")
            b = self.prompt(src, dst, [Turn("ml", "B", "", 0)], "y")
            # Leave out the last shared token, which can merge with later text.
            size = next(i for i, pair in enumerate(zip(a, b)) if pair[0] != pair[1]) - 1
            cache = make_prompt_cache(self.model)
            self.model(self.mx.array(a[:size])[None], cache=cache)
            self.mx.eval([c.state for c in cache])
            self.prefixes[src, dst] = a[:size], cache
        return self.prefixes[src, dst]

    def translate(self, line, src, dst, history=(), cancelled=None):
        mx = self.mx
        shared, cache = self.prefix(src, dst)
        prompt = self.prompt(src, dst, history, line)
        if prompt[:len(shared)] == shared:
            cache, prompt = copy.deepcopy(cache), prompt[len(shared):]
        else:
            from mlx_lm.models.cache import make_prompt_cache
            cache = make_prompt_cache(self.model)
        mask, tokens = self.masks[dst], []

        def step(inputs):
            logits = self.model(inputs[None], cache=cache)[0, -1]
            return mx.argmax(logits[:mask.size] + mask)
        # Compute the next token while Python handles the current one.
        current = step(mx.array(prompt))
        mx.async_eval(current)
        for _ in range(min(200, 30 + 6 * len(line.split()))):
            if cancelled and cancelled():
                return ""
            following = step(current[None])
            mx.async_eval(following)
            token = current.item()
            if token in self.stops:
                break
            tokens.append(token)
            current = following
        text = " ".join(self.tokenizer.decode(tokens).split()).strip('"“” ')
        return "" if not any(c.isalnum() for c in text) else text
