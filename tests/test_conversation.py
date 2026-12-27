import unittest
from engine.conversation import conversational, everyday, topic


class TestConversation(unittest.TestCase):
    def test_daily_speech(self):
        for text, lang, expected in [
            ("Have you eaten breakfast?", "ml", "രാവിലെ വല്ലതും കഴിച്ചോ?"),
            ("Can you hear me?", "hi", "मेरी आवाज़ आ रही है?"),
            ("Have you taken your medicine?", "hi", "दवा ले ली?"),
            ("I'm fine.", "ml", "സുഖമാണ്."),
        ]:
            self.assertEqual(conversational(text, "en", lang, None), expected)
        self.assertEqual(everyday("भोजन जल्दी करना।", "hi"), "खाना जल्दी करना।")
        self.assertEqual(everyday("ഔഷധം കഴിച്ചോ?", "ml"), "മരുന്ന് കഴിച്ചോ?")

    def test_hindi_spacing_and_negation(self):
        for sentence, expected in [
            ("खाना खालिया", "Have you eaten?"), ("दवा लेली", "Did you take your medicine?"),
            ("कल फोन करना", "Call me tomorrow."), ("खाना खा लिया?", "Have you eaten?"), ("नहीं।", "No."),
            ("मुझे सनाई नहीं दे रहा है।", "I can't hear you."),
        ]:
            self.assertEqual(conversational(sentence, "hi", "en", None), expected)
        self.assertEqual(conversational("अग", "hi", "en", None), "")
        self.assertIsNone(conversational("मैं ठीक हूँ?", "hi", "en", None))
        for line in ["खाना खा लिया।", "दवा ले ली।", "खाना नहीं खाया", "कल फोन मत करना", "दवा ले ली लेकिन दर्द है"]:
            self.assertIsNone(conversational(line, "hi", "en", None))

    def test_followups(self):
        for question, expected in [("When did you arrive?", "Yesterday."),
                                   ("When will you arrive?", "Tomorrow.")]:
            self.assertEqual(conversational("कल।", "hi", "en", topic(question)), expected)
        self.assertEqual(conversational("कल", "hi", "en", None), "")
        for question, expected in [("Did you have breakfast?", "I've eaten."),
                                   ("Did you take your medicine?", "I took it.")]:
            self.assertEqual(conversational("കഴിച്ചു", "ml", "en", topic(question)), expected)
        self.assertIsNone(conversational("കഴിച്ചു", "ml", "en", topic("How are you?")))
        self.assertEqual(conversational("Yes, I did.", "en", "hi", "food"), "खा लिया।")

    def test_prefer_preserved_details(self):
        from engine.quality import omissions
        for line, src, dst, full, incomplete in [
            ('നാളെ രാവിലെ', 'ml', 'en', 'tomorrow morning', 'morning'),
            ('Call at 7', 'en', 'hi', '७ बजे फोन करना', '८ बजे फोन करना'),
            ('Do not wait', 'en', 'ml', 'കാത്തിരിക്കരുത്', 'കാത്തിരിക്കൂ'),
            ('वह नहीं आएगी', 'hi', 'en', "She won't come.", "He won't come."),
        ]:
            self.assertLess(omissions(line,full,src,dst), omissions(line,incomplete,src,dst))
