"""Work out what was meant, then say it the way people talk.

A local Gemma model reads the imperfect transcript together with the recent
conversation. It also works on a line that is still being spoken, so finished
thoughts can be passed on early. Nothing leaves this Mac."""
import copy
import re
import unicodedata
from difflib import SequenceMatcher

from .assets import MODELS

FOLDER = MODELS / "gemma"
UNCLEAR = "?"
NAMES = {"ml": "Malayalam", "hi": "Hindi"}
SCRIPTS = {"ml": (0x0D00, 0x0D80), "hi": (0x0900, 0x0980)}

TO_ENGLISH = """You interpret a live phone call between two people. One speaks English, the other speaks {speech}. You receive what a speech recognizer has heard the {name} speaker say so far. It is often slightly wrong: letters swapped, words split, joined or cut short.
Work out what was most likely said from the sound of the words, the conversation so far and what people normally say on calls. Then say it in short, natural spoken English with everyday contractions.
{shared}
{days}
Reply with the English only."""

FROM_ENGLISH = """You interpret a live phone call between two people. One speaks English, the other speaks {speech}. You receive what a speech recognizer has heard the English speaker say so far. It may contain a misheard word; use the conversation to work out what was meant.
{style}
{shared}
Reply with the {name} only."""

SHARED = """Give each thing said its own short sentence, in the order it was said. Say nothing twice.
The speaker may still be talking. If the line stops before the thought is complete, end your reply with … instead of a full stop, and do not guess the rest.
Keep every name, relative, number, day, time and negation. Never add facts, greetings, explanations or answers. You are not told who the two people are, so do not guess their age, gender or relationship. If a word makes no sense, choose the closest-sounding word that fits. The line can continue the previous one; give only the new part. If the whole line is meaningless noise, reply with only ?"""

LANGUAGE = {
    "ml": dict(
        speech="everyday Kerala Malayalam with some English words mixed in",
        days="തിങ്കൾ Monday, ചൊവ്വ Tuesday, ബുധൻ Wednesday, വ്യാഴം Thursday, വെള്ളി Friday, ശനി Saturday, ഞായർ Sunday. പറമ്പ് is the yard or land around the house. Mention a day only if the speaker did. മുട്ട് is a knee, മുട്ട is an egg. കറന്റ് is the electricity. ചേട്ടൻ is an older brother, ചേച്ചി an older sister, അമ്മായി an aunt. എന്തെടുക്കുവാ asks what someone is doing.",
        style="Say it in warm, casual spoken Malayalam, the way Malayalis chat on the phone. Use spoken forms (പറ്റില്ല, എന്താ, എവിടെയാ, കഴിച്ചോ, വരുവാ, ഇപ്പൊ) and the everyday English words Malayalis use (ഫോൺ, ഹോസ്പിറ്റൽ, ബസ്, ടിക്കറ്റ്), in Malayalam letters. Never use written, literary or news Malayalam. Never say നീ, നിന്നെ or നിങ്ങൾ to the listener; leave the pronoun out. A knee is കാൽമുട്ട് (മുട്ട is an egg). Write every number in digits (20, 7:30, 500), exactly as heard."),
    "hi": dict(
        speech="everyday Hindi with some English words mixed in",
        days="कल is yesterday or tomorrow; decide from the verb and the conversation.",
        style="Say it in warm, casual spoken Hindi, the way people chat on the phone. Use the everyday English words people use (फ़ोन, हॉस्पिटल, टिकट), in Devanagari, but keep Hindi day names. Never use formal, literary or news Hindi. Address the listener with आप verb forms. Avoid showing the speaker's gender when possible. Write every number in digits (20, 7:30, 500), exactly as heard."),
}


def available():
    return (FOLDER / "model.safetensors.index.json").exists()


def allowed(text, lang):
    """Something to say in the listener's script. Never a stray third script,
    an emoji, or the brackets and markup of a written note."""
    for char in text:
        kind = unicodedata.category(char)
        if kind in ("So", "Sk", "Ps", "Pe") or char in "*_#`~|\\<>\ufe0f":
            return False
        if not kind[0] in "LM":
            continue
        if lang == "en":
            if ord(char) > 0x24F:
                return False
        elif not SCRIPTS[lang][0] <= ord(char) < SCRIPTS[lang][1] and char not in "\u200c\u200d":
            return False
    return True


class Interpreter:
    NOTE = 5        # How much likelier a forbidden word must be to count as a note

    def __init__(self):
        import mlx.core as mx
        import numpy as np
        from mlx_lm import load
        self.mx = mx
        self.model, self.tokenizer = load(str(FOLDER))
        self.stops = set(self.tokenizer.eos_token_ids)
        self.stop = min(self.stops)
        self.prefixes, self.masks = {}, {}
        vocabulary = [self.tokenizer.decode([i]) for i in range(len(self.tokenizer.get_vocab()))]
        # Where a reply can end: after a full stop, or on a new line.
        self.ends = mx.array(np.array([t.rstrip(" ").endswith((".", "!", "?", "।", "…", "\n")) for t in vocabulary]))
        for lang in ("en", "ml", "hi"):
            # '\ufffd' marks a partial byte, which could spell any script.
            mask = np.array([0 if allowed(t, lang) and "\ufffd" not in t else -np.inf for t in vocabulary], np.float32)
            mask[list(self.stops)] = 0
            self.masks[lang] = mx.array(mask)

    def prompt(self, src, dst, history, line):
        lang = dst if src == "en" else src
        head = (FROM_ENGLISH if src == "en" else TO_ENGLISH).format(name=NAMES[lang], shared=SHARED, **LANGUAGE[lang])
        said = "\n".join(("English speaker: " if t.speaker == "en" else NAMES[lang] + " speaker: ") + t.english
                         for t in history) or "(just started)"
        who = "English" if src == "en" else NAMES[lang]
        # Without a clear border the conversation was sometimes taken for the
        # line itself and interpreted again.
        return self.tokenizer.apply_chat_template(
            [{"role": "user", "content": f"{head}\n\nEarlier in the call, already interpreted, for understanding only:\n<earlier>\n{said}\n</earlier>\n\nThe {who} speaker now says this new line. Interpret this line and nothing else:\n<line>{line}</line>"}],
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

    def translate(self, line, src, dst, history=(), cancelled=None, said="", draft=""):
        """The rest of the reply after `said`, which the listener already heard.

        `draft` is the reply to an earlier, shorter version of this line. The
        model checks all of it in one step, so only what changed costs time."""
        mx = self.mx
        from mlx_lm.models.cache import make_prompt_cache, trim_prompt_cache
        shared, cache = self.prefix(src, dst)
        prompt = self.prompt(src, dst, history, line)
        if prompt[:len(shared)] == shared:
            cache, prompt = copy.deepcopy(cache), prompt[len(shared):]
        else:
            cache = make_prompt_cache(self.model)
        def encode(text):
            return self.tokenizer.encode(text, add_special_tokens=False) if text else []
        spoken = encode(said)
        ahead = encode(" ".join(filter(None, (said, draft))))
        ahead = ahead[len(spoken):] if ahead[:len(spoken)] == spoken else []
        mask = self.masks[dst]

        def choose(logits, ended):
            """The next word. A model that has finished may want to add a note
            about its reply. The mask forbids that, and the best allowed word
            would start the reply again, so it stops there instead."""
            logits = logits[..., :mask.size]
            fits = logits + mask
            note = mx.max(logits, axis=-1) - mx.max(fits, axis=-1) > self.NOTE
            return mx.where(ended & note, self.stop, mx.argmax(fits, axis=-1))
        # Nothing has ended yet before the first word of a reply.
        ended = self.ends[mx.array((spoken or [0]) + ahead)[-len(ahead) - 1:]]
        if not spoken:
            ended = mx.concatenate([mx.array([False]), ended[1:]])
        picks = choose(self.model(mx.array(prompt + spoken + ahead)[None], cache=cache)[0, -len(ahead) - 1:], ended).tolist()
        agreed = next((i for i, token in enumerate(ahead) if picks[i] != token), len(ahead))
        tokens, following = ahead[:agreed], picks[agreed]
        if agreed < len(ahead):
            trim_prompt_cache(cache, len(ahead) - agreed)

        def step(token):
            return choose(self.model(token.reshape(1, 1), cache=cache)[0, -1], self.ends[token])
        # Compute the next token while Python handles the current one.
        current = mx.array(following)
        for _ in range(min(200, 30 + 6 * len(line.split()))):
            if cancelled and cancelled():
                return ""
            upcoming = step(current)
            mx.async_eval(upcoming)
            token = current.item()
            if token in self.stops:
                break
            tokens.append(token)
            current = upcoming
        text = " ".join(self.tokenizer.decode(tokens).split()).strip('"“” ')
        return "" if not any(c.isalnum() for c in text) else text


def repeats(thought, earlier):
    """The model sometimes returns to what it already said when a line has
    nothing new yet. Small differences in wording still count."""
    def plain(text):
        return "".join(c for c in text.casefold() if c.isalnum() or unicodedata.category(c)[0] == "M")
    new = plain(thought)
    return any(SequenceMatcher(None, new, plain(old)).ratio() > 0.75 for old in earlier)


def sentences(text):
    """Split a reply into the thoughts that can be spoken on their own."""
    return [part for part in re.split(r"(?<=[.!?।…])\s+", text.strip()) if any(c.isalnum() for c in part)]
