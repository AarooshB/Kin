"""Rank alternate translations against the original utterance."""
import re
import unicodedata

# The two IndicTrans directions share SentencePiece models with source and
# target reversed. The candidate tokens are already in the shared script.
def choose(model, reverse, pieces, decode, original, src, dst, previous, prefix):
    sources, prefixes = [pieces], [[]]
    if previous and prefix:
        sources.append(pieces[:2] + previous + pieces[2:])
        prefixes.append(prefix)
    results = model.translate_batch(
        sources, target_prefix=prefixes, beam_size=3, num_hypotheses=3,
        return_scores=True, max_decoding_length=128 + len(prefix), no_repeat_ngram_size=4)
    options = []
    for result, forced in zip(results, prefixes):
        for seq, score in zip(result.hypotheses, result.scores):
            if seq[:len(forced)] != forced:
                continue
            tokens = seq[len(forced):]
            if not tokens or '<unk>' in tokens:
                continue
            line = decode(tokens)
            if not any(c.isalnum() for c in line):
                continue
            if forced and len(tokens) > max(12, 3 * len(pieces)):
                continue
            options.append((tokens, line, score, bool(forced)))
    if not options:
        return ""
    # Score only the new utterance against what was actually said. A fluent
    # continuation that ignores this speaker should lose to the isolated line.
    checks = reverse.score_batch([[pieces[1], pieces[0], *c[0]] for c in options],
                                 [pieces[2:]] * len(options))
    rated = []
    for (tokens, line, forward, contextual), check in zip(options, checks):
        backward = sum(check.log_probs) / max(1, len(check.log_probs))
        # Garbled CTC fragments can decode into fluent unrelated sentences.
        # Reject candidates that explain almost none of the source tokens.
        if backward < -4.5:
            continue
        # Forced prefix tokens count toward CT2 length normalization.
        if contextual:
            forward *= (len(prefix) + len(tokens) + 1) / (len(tokens) + 1)
        score = forward + 0.45 * backward - omissions(original, line, src, dst)
        # Let context break close ties, but keep a strong isolated translation.
        rated.append((score + (0.35 if contextual else 0), line))
    return max(rated, default=(0, ""))[1]


def digits(text):
    return re.findall(r'\d+', ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text))


# Only prefer an alternative when it preserves an explicit detail. Never
# invent missing dates, subjects or quantities by appending them to output.
def omissions(original, line, src, dst):
    cost = 0
    a, b = original.lower(), line.lower()
    if digits(a) and digits(a) != digits(b):
        cost += 1
    for forms in [
        {'ml':'നാളെ', 'en':r'\btomorrow\b', 'hi':r'(?:^| )कल(?: |$|[।.?!])'},
        {'ml':'ഇന്നലെ', 'en':r'\byesterday\b', 'hi':r'(?:^| )कल(?: |$|[।.?!])'},
        {'ml':'ഇന്ന്|ഇന്നത്തെ', 'en':r'\btoday\b', 'hi':'आज'},
        {'ml':'രാവിലെ|രാവിലേ', 'en':r'\bmorning\b', 'hi':'सुबह'},
        {'ml':'വൈകുന്നേരം|വൈകിട്ട്', 'en':r'\bevening\b', 'hi':'शाम'},
        {'ml':'ഇല്ല|ല്ല[.?! ]*$|വേണ്ട|രുത്|പറ്റില്ല', 'hi':'नहीं|नही |मत ',
         'en':r"\b(no|not|never|nothing|cannot|nobody|neither)\b|n['’]t\b"},
    ]:
        if src == 'hi' and forms['ml'] in ('നാളെ','ഇന്നലെ'):
            continue  # कल on its own does not specify past or future.
        if re.search(forms[src], a) and not re.search(forms[dst], b):
            cost += 0.75
    if dst == 'en':
        if re.search(r'^(അവൾ |वो .*गी[।.?! ]*$|वह .*गी[।.?! ]*$)', a) and b.startswith(('he ', "he'")):
            cost += 1
        if re.search(r'\b(u|ur|pls)\b', b):
            cost += 0.4
    return cost
