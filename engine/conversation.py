"""Spoken family-call phrases. Match whole turns so qualifiers survive."""
import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Turn:
    speaker: str
    english: str
    family: str
    expires: float

    def text(self, language):
        return self.english if language == 'en' else self.family


# English, Hindi, Malayalam. Keep respectful forms where a pronoun is needed.
PHRASES = [
    ("How was your day?", "आज का दिन कैसा रहा?", "ഇന്ന് എങ്ങനെയുണ്ടായിരുന്നു?"),
    ("What's new?", "और क्या चल रहा है?", "എന്തൊക്കെയുണ്ട് വിശേഷം?"),
    ("What's new today?", "आज क्या नया है?", "ഇന്ന് എന്തൊക്കെയുണ്ട് വിശേഷം?"),
    ("How is everyone at home?", "घर पर सब कैसे हैं?", "വീട്ടിൽ എല്ലാവർക്കും സുഖമാണോ?"),
    ("Can you see me?", "मैं दिखाई दे रहा हूँ?", "എന്നെ കാണാമോ?"),
    ("Can you see me now?", "अब दिख रहा है?", "ഇപ്പൊ എന്നെ കാണാമോ?"),
    ("I can't hear anything.", "कुछ सुनाई नहीं दे रहा।", "എനിക്ക് ഒന്നും കേൾക്കുന്നില്ല."),
    ("I didn't understand.", "मुझे समझ नहीं आया।", "എനിക്ക് മനസ്സിലായില്ല."),
    ("What did you eat for lunch?", "दोपहर में क्या खाया?", "ഉച്ചയ്ക്ക് എന്താ കഴിച്ചത്?"),
    ("I'm on my way home.", "मैं घर के रास्ते में हूँ।", "ഞാൻ വീട്ടിലേക്കുള്ള വഴിയിലാ."),
    ("How are you?", "कैसे हैं आप?", "സുഖമാണോ?"),
    ("I'm fine.", "मैं ठीक हूँ।", "സുഖമാണ്."),
    ("Are you at home?", "घर पर हैं?", "വീട്ടിലാണോ?"),
    ("Where are you?", "आप कहाँ हैं?", "എവിടെയാ?"),
    ("When are you coming home?", "घर कब आएँगे?", "എപ്പോഴാ വീട്ടിൽ വരുന്നത്?"),
    ("What are you doing?", "क्या कर रहे हैं आप?", "എന്താ ചെയ്യുന്നത്?"),
    ("Have you eaten?", "खाना खा लिया?", "ഭക്ഷണം കഴിച്ചോ?"),
    ("Have you eaten breakfast?", "नाश्ता कर लिया?", "രാവിലെ വല്ലതും കഴിച്ചോ?"),
    ("Did you take your medicine?", "दवा ले ली?", "മരുന്ന് കഴിച്ചോ?"),
    ("Can you hear me?", "मेरी आवाज़ आ रही है?", "പറയുന്നത് കേൾക്കാമോ?"),
    ("I can't hear you.", "आपकी आवाज़ नहीं आ रही।", "പറയുന്നത് കേൾക്കുന്നില്ല."),
    ("Can you say that again?", "फिर से बोलेंगे?", "ഒന്നുകൂടി പറയാമോ?"),
    ("Call me tomorrow.", "कल फ़ोन करना।", "നാളെ വിളിക്കണേ."),
    ("I miss you.", "आपकी याद आ रही है।", "ഒരുപാട് മിസ് ചെയ്യുന്നു."),
    ("Take care.", "अपना ख्याल रखना।", "ശ്രദ്ധിക്കണേ."),
    ("See you tomorrow.", "कल मिलते हैं।", "നാളെ കാണാം."),
    ("Not yet.", "अभी तक नहीं।", "ഇതുവരെ ഇല്ല."),
    ("Not now.", "अभी नहीं।", "ഇപ്പൊ വേണ്ട."),
    ("Yes.", "हाँ।", "അതെ."),
    ("No.", "नहीं।", "ഇല്ല."),
    ("Okay.", "ठीक है।", "ശരി."),
]

def key(text):
    text = unicodedata.normalize("NFC", text)
    return ' '.join(text.lower().replace('’', "'").strip(" .।!?…").split())

SPOKEN = {}
for en, hi, ml in PHRASES:
    SPOKEN['en', key(en)] = {'hi':hi, 'ml':ml}
    for lang, phrase in [('hi', hi), ('ml', ml)]:
        SPOKEN[lang, key(phrase)] = {'en':en}

for lang, variants, canonical in [
    ('ml', ["നീ എന്താണ് ചെയ്യുന്നത്", "എന്താണ് ചെയ്യുന്നത്", "നീ എന്താ ചെയ്യുന്നത്", "എന്താ ചെയ്യുന്നേ"], "എന്താ ചെയ്യുന്നത്"),
    ('ml', ["നിനക്ക് എന്നെ കാണാമോ", "എന്നെ കാണുന്നുണ്ടോ"], "എന്നെ കാണാമോ"),
    ('ml', ["എന്താ വിശേഷം", "എന്തൊക്കെ വിശേഷം", "എന്തുണ്ട് വിശേഷം"], "എന്തൊക്കെയുണ്ട് വിശേഷം"),
    ('en', ["what did you have for lunch"], "What did you eat for lunch"),
    ('en', ["how's everyone at home"], "How is everyone at home"),
    ('en', ["i am fine"], "I'm fine"),
    ('en', ["i cannot hear you"], "I can't hear you"),
    ('en', ["did you eat", "have you had food", "did you have food"], "Have you eaten"),
    ('en', ["did you eat breakfast", "have you had breakfast", "did you have breakfast"], "Have you eaten breakfast"),
    ('en', ["have you taken your medicine", "did you take the medicine", "have you taken the medicine"], "Did you take your medicine"),
    ('hi', ["खाना खालिया", "आपने खाना खाया", "खाना खाया", "खाना खा लिया आपने"], "खाना खा लिया"),
    ('hi', ["दवा लेली", "दवाई ले ली", "दवाई लेली"], "दवा ले ली"),
    ('hi', ["कल फोन करना", "कल कॉल करना"], "कल फ़ोन करना"),
    ('hi', ["मुझे सनाई नहीं दे रहा है", "मुझे सुनाई नहीं दे रहा है"], "आपकी आवाज़ नहीं आ रही"),
    ('hi', ["मैं ठीक हूं", "मैं ठीक हूँ"], "मैं ठीक हूँ"),
    ('hi', ["हां", "हाँ जी", "जी हाँ"], "हाँ"),
    ('hi', ["आप कैसे हैं", "कैसे हो", "कैसे हैं"], "कैसे हैं आप"),
    ('ml', ["എനിക്ക് സുഖമാണ്"], "സുഖമാണ്"),
    ('ml', ["കഴിച്ചോ", "ഊണ് കഴിച്ചോ"], "ഭക്ഷണം കഴിച്ചോ"),
    ('ml', ["കേൾക്കാമോ", "കേൾക്കുന്നുണ്ടോ"], "പറയുന്നത് കേൾക്കാമോ"),
]:
    for variant in variants:
        SPOKEN[lang, key(variant)] = SPOKEN[lang, key(canonical)]

def topic(english):
    """Classify short answers that have a reliable conversational form."""
    line = key(english)
    if re.match(r"when (did|was|were) ", line):
        return "past"
    if re.match(r"when (will|are you going to|is .* going to) ", line) or line == "when are you coming home":
        return "future"
    standard = SPOKEN.get(('en',line), {}).get("hi")
    if standard in ("खाना खा लिया?", "नाश्ता कर लिया?"):
        return "food"
    if standard == "दवा ले ली?":
        return "medicine"
    return None

def conversational(text, src, dst, context):
    turn = key(text)
    # Whisper sometimes emits a fragment for a very short Hindi acknowledgement.
    # Request a repeat instead of translating that fragment as “And then”.
    if src == "ml" and turn == "ചോറ്":
        return "Rice."
    if src == 'hi' and turn == 'अग':
        return ""
    if src == 'hi' and turn == 'कल':
        return {"past":"Yesterday.", "future":"Tomorrow."}.get(context, "")
    if context in ('food', 'medicine'):
        ate = context == 'food'
        if src == 'en' and turn in ("i did", "i have", "yes i did", "yes, i did"):
            return {'hi': "खा लिया।" if ate else "ले ली।",
                    'ml': "കഴിച്ചു." if ate else "മരുന്ന് കഴിച്ചു."}[dst]
        if ((src == 'ml' and turn == 'കഴിച്ചു') or
            (src == 'hi' and turn in (('खा लिया', 'खालिया') if ate else ('ले ली', 'लेली')))):
            return "I've eaten." if ate else "I took it."
        if src == 'hi' and turn == 'अब ही नहीं':
            return "Not yet."
    phrase = SPOKEN.get((src,turn), {}).get(dst)
    if phrase and text.rstrip().endswith('?') and not phrase.endswith('?'):
        return None
    # "खाना खा लिया।" answers a question. Only the same words with a rising
    # tone ask one, and Whisper marks that with a question mark.
    if phrase and src == 'hi' and phrase.endswith('?') and text.rstrip().endswith(('।', '.')):
        return None
    return phrase


# Only replace complete words. Python's \b can split Indic combining marks.
VOCABULARY = {
    'hi': {'दूरभाष':'फ़ोन', 'कृपया':'प्लीज़',
           'शीघ्र':'जल्दी', 'औषधि':'दवा', 'भोजन':'खाना',
           'प्रातः':'सुबह', 'अत्यंत':'बहुत'},
    'ml': {'പ്രഭാതഭക്ഷണം':'രാവിലത്തെ ഭക്ഷണം', 'ടെലിഫോൺ':'ഫോൺ',
           'ഇപ്പോൾ':'ഇപ്പൊ', 'വളരെയധികം':'ഒരുപാട്', 'ഔഷധം':'മരുന്ന്',
           'സുഖമായിരിക്കുന്നു':'സുഖമാണ്', 'ദയവായി':'പ്ലീസ്'},
}

def everyday(text, lang):
    if lang == "ml":
        text = re.sub(r"([ാിീുൂെേൈൊോൗ])\1+", r"\1", text)
        text = spoken_malayalam(text)
    if lang not in VOCABULARY:
        return text
    return re.sub(r"[^\s.,!?।;:]+", lambda m: VOCABULARY[lang].get(m[0], m[0]), text)


def normalize_speech(text, lang):
    """Normalize conversational spellings before matching or tokenizing."""
    text = unicodedata.normalize("NFC", text).replace("’", "'").strip()
    if lang == "ml":
        # The CTC model sometimes emits an extra virama after a negative
        # or repeats a dependent vowel. Keep ordinary doubled consonants.
        text = re.sub(r"([ാിീുൂെേൈൊോൗ])\1+", r"\1", text)
        text = re.sub(r"ില്ല്(?=\s|[.!?]|$)", "ില്ല", text)
        text = re.sub(r"ാൻ പട്ടില്ല(?=\s|[.!?]|$)", "ാൻ പറ്റില്ല", text)
        text = re.sub(r"(?<!\S)എവടെ(?=\s|$)", "എവിടെ", text)
        text = text.replace("കേള്ക്ക", "കേൾക്ക")
        text = re.sub(r"(?<!\S)എപ്പോഴാ(?=\s)", "എപ്പോഴാണ്", text)
        text = re.sub(r"(?<!\S)എന്തെടുക്കുവാ(?=\s|[?!.]|$)", "എന്താണ് ചെയ്യുന്നത്", text)
    return ' '.join(text.split())


def spoken_malayalam(text):
    # Work on phrases that preserve subject and tense. Avoid converting
    # pronouns globally since a sentence can refer to someone else.
    for formal, spoken in (
        ("ഉച്ചഭക്ഷണത്തിന്", "ഉച്ചയ്ക്ക്"),
        ("എന്താണ് കഴിച്ചത്", "എന്താ കഴിച്ചത്"),
        ("എത്ര മണിക്കാണ്", "എത്ര മണിക്കാ"),
        ("എന്തുകൊണ്ടാണ്", "എന്തുകൊണ്ടാ"),
        ("വരാൻ കഴിയില്ല", "വരാൻ പറ്റില്ല"),
        ("ചെയ്യാൻ കഴിയില്ല", "ചെയ്യാൻ പറ്റില്ല"),
        ("കാണാൻ കഴിയുന്നുണ്ടോ", "കാണാമോ"),
        ("കേൾക്കാൻ കഴിയുന്നുണ്ടോ", "കേൾക്കാമോ"),
        ("ഭക്ഷണം കഴിക്കുക", "കഴിച്ചോളൂ"),
        ("ജോലിയിൽ നിന്ന് മടങ്ങിയെത്തുമ്പോൾ", "ജോലി കഴിഞ്ഞ് തിരിച്ചെത്തുമ്പോൾ"),
        ("വീട്ടിലേക്കുള്ള യാത്രയിലാണ്", "വീട്ടിലേക്കുള്ള വഴിയിലാണ്"),
    ):
        text = re.sub(r"(?<!\S)" + formal + r"(?=$|[\s,.!?])", spoken, text)
    return re.sub(r"(?<!\S)പറയുക([.!]?)$", r"പറയൂ\1", text)
