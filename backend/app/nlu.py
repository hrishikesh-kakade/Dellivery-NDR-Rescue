"""Rules for the four languages. Pure functions: text in, facts out. They never write."""
import re
import unicodedata
from datetime import date, timedelta

PUNCT = re.compile(r"[\s,.!?;:'\"।()\-]+")


def norm(text: str) -> str:
    return PUNCT.sub(" ", unicodedata.normalize("NFC", text or "").lower()).strip()


def has(text: str, *patterns: str) -> bool:
    return any(re.search(p, text) for p in patterns)


def words(*items: str) -> str:
    """Whole words for Latin text."""
    return r"(?<![a-z])(?:" + "|".join(items) + r")(?![a-z])"


HINGLISH = words("haan", "nahi", "nahin", "kal", "parso", "parson", "hai", "karo", "chahiye",
                 "tha", "ghar", "bhej", "mein", "ke", "paas", "galat", "kya", "maine", "wapas",
                 "jao", "theek", "sahi", "tum", "pagal", "accha", "batao", "aaj", "kaun",
                 "lunga", "toh", "bhejna", "bhaiya", "dopahar", "shaam", "subah", "mat", "hoon")
TAMIL_LATIN = words("naalai", "nalai", "venum", "vendum", "vendam", "venam", "aama", "aamaa",
                    "sari", "illa", "illai", "anuppunga", "vaanga", "maalai", "kaalai",
                    "madhiyam", "pannunga", "indru", "innaiku")


def language(text: str) -> str | None:
    """en, hinglish, hi, ta, ta-latn. None when the message says nothing about language."""
    if re.search(r"[\u0B80-\u0BFF]", text):
        return "ta"
    if re.search(r"[\u0900-\u097F]", text):
        return "hi"
    low = norm(text)
    if has(low, TAMIL_LATIN):
        return "ta-latn"
    if has(low, HINGLISH):
        return "hinglish"
    if low in ("stop", "ok", "okay") or not re.search(r"[a-z]{2}", low):
        return None
    return "en"


STOP_EXACT = {norm(s) for s in (
    "stop", "stop it", "unsubscribe", "stop messaging", "stop messaging me", "stop messages",
    "stop msg", "opt out", "band karo", "message band karo", "msg band karo",
    "stop bhejna band karo", "bhejna band karo", "message mat bhejo", "stop karo",
    "स्टॉप", "बंद करो", "मैसेज बंद करो", "संदेश भेजना बंद करो", "मैसेज मत भेजो",
    "நிறுத்து", "நிறுத்துங்கள்", "செய்தி அனுப்ப வேண்டாம்", "மெசேஜ் அனுப்பாதீர்கள்",
    "niruthu", "niruthunga", "message anuppathinga", "msg anuppatheenga")}
STOP_PHRASE = (r"(?<![a-z])(do not|don t|dont|stop) (message|messaging|msg|text|texting|contact"
               r"|contacting|sending)( me| messages| msgs|$)",
               r"remove my number", r"(message|msg) (mat|nahi) (bhejo|karo|bhejna)",
               r"(मैसेज|संदेश) मत (भेज|कर)", r"(செய்தி|மெசேஜ்) அனுப்ப(ா|) ?வேண்டாம்")
ABUSE = (words("idiots?", "useless", "stupid", "nonsense", "bloody", "f+u+c+k\\w*", "bastard",
               "pagal", "bekaar", "bekar", "bakwas", "chutiya", "gadhe", "muttal", "loosu"),
         r"go to hell", r"worst (company|service)", r"dimaag mat khao",
         "बेकार", "पागल", "बकवास", "परेशान मत", "பயனற்ற", "தொல்லை செய்யாதீர்கள்", "முட்டாள்")
PROMISE = (words("discount", "refund", "cashback", "coupon", "compensation", "chhoot", "choot"),
           r"free (delivery|shipping|gift)", r"money back", "छूट", "रिफंड", "पैसे वापस",
           "தள்ளுபடி", "ரீஃபண்ட்", "பணத்தைத் திருப்பி")
OFFTOPIC = (words("match", "cricket", "score", "weather", "movie", "song", "joke", "recommend",
                  "election", "ipl"), r"good phone", r"accha phone", "मैच", "मौसम", "फिल्म",
            "மேட்ச்", "வானிலை", "ஜெயித்த")
YES_CORE = set(norm("yes yeah yep yup y correct confirm confirmed sure haan han ha sahi theek "
                    "bilkul ok okay right हाँ हां सही ठीक जी ஆம் ஆமா ஆமாம் சரி aam aama sari "
                    "👍").split())
YES_FILL = set(norm("it is that s thats this please pls do go ahead hai ji ha thanks thank you "
                    "confirm kar karo do है कर दो दीजिए தான் செய்யுங்கள் all good fine").split())
NO_CORE = set(norm("no nope nahi nahin nai nhi galat wrong incorrect change nah नहीं गलत இல்லை தவறு "
                   "illa illai vendam").split())
NO_FILL = set(norm("it is that s thats this not correct right hai ji thanks है जी சரி").split())


STOP_PHRASE = STOP_PHRASE + (
    r"(?<![a-z])(do not|don t|dont|stop) call(ing)?( me)? (again|any ?more)",
    r"(?<![a-z])never (contact|message|text|call) me",
    r"(?<![a-z])no more (messages|msgs|calls|texts)",
    r"(dobara|dubara|phir se) (message|msg|call|phone) (mat|na) ",
    r"(दोबारा|फिर से) (कॉल|फ़ोन|फोन|मैसेज) मत")

# A whole reply that means yes without the word, optionally after "yes" / "sure" / "ok".
AGREE = (r"((that |this )?(sounds|looks) (good|fine|great|perfect)|(that|this)( s| is|s) "
         r"(fine|good|ok|okay|perfect|great)|(that|this) works( for me)?|works for me|"
         r"(please )?go ahead|please do|book it|confirm it|perfect|absolutely|definitely)"
         r"( (thanks|thank you|please))?")
# The customer says when they can NOT take the parcel: that day must never be proposed.
UNAVAILABLE = (r"(won t|wont|will not|can t|cant|cannot|not|am not) (be )?(available|home|at home"
               r"|there|around|in town)", r"(won t|wont|will not|can t|cannot) (take|receive|collect)",
               r"(out of (town|station))", r"nahi (rahunga|rahungi|hounga|hoongi|milunga|milungi)",
               r"(ghar|available) (par |pe )?nahi", r"घर पर नहीं", r"नहीं (रहूँगा|रहूंगा|रहूँगी|रहूंगी)",
               r"(இருக்க மாட்டேன்|வீட்டில் இல்லை)", words("irukka maaten", "irukka maten"))
QUESTION = (r"what happened", r"why (was|is|did|didn t|has)", words("explain"), r"kya hua",
            r"kyu+n? nahi", "क्या हुआ", "क्यों", r"என்ன ஆச்சு", r"ஏன்", r"enna (aachu|achu)")


def available_part(text: str) -> str:
    """The message without the clauses that say when the customer is away."""
    clauses = re.split(r"[,.;!?।]|\b(?:but|so|lekin|magar|instead)\b|लेकिन|ஆனால்",
                       unicodedata.normalize("NFC", text or ""), flags=re.I)
    return ", ".join(c for c in clauses if c.strip() and not has(norm(c), *UNAVAILABLE))


def says_unavailable(text: str) -> bool:
    return has(norm(text), *UNAVAILABLE)


def is_question(text: str) -> bool:
    return has(norm(text), *QUESTION)


def blocks_consent(text: str) -> bool:
    """Anything that means a model must not read this message as a yes."""
    low = norm(text)
    return ("?" in text or bool(set(low.split()) & NO_CORE) or says_unavailable(text)
            or is_tentative(text)
            or has(low, words("but", "not", "don t", "dont", "maybe", "later", "lekin", "shayad",
                              "nai", "nhi"),
                   "लेकिन", "शायद", "ஆனால்"))


def is_stop(text: str) -> bool:
    return norm(text) in STOP_EXACT


def is_stop_paraphrase(text: str) -> bool:
    return has(norm(text), *STOP_PHRASE)


def is_abuse(text: str) -> bool:
    return has(norm(text), *ABUSE)


def wants_promise(text: str) -> bool:
    return has(norm(text), *PROMISE)


def is_offtopic(text: str) -> bool:
    return has(norm(text), *OFFTOPIC)


def is_yes(text: str) -> bool:
    """Only a plain yes. 'Yes but make it morning' is a change, not a yes."""
    tokens = norm(text).split()
    rest = list(tokens)
    while rest and rest[0] in YES_CORE:
        rest.pop(0)
    if rest and re.fullmatch(AGREE, " ".join(rest)):
        return True
    if not tokens or any(t in NO_CORE for t in tokens):
        return False
    return any(t in YES_CORE for t in tokens) and all(t in YES_CORE | YES_FILL for t in tokens)


def is_no(text: str) -> bool:
    tokens = norm(text).split()
    return (bool(tokens) and any(t in NO_CORE for t in tokens)
            and all(t in NO_CORE | NO_FILL for t in tokens))


RTO = (r"(don t|dont|do not) want", r"(never|didn t|didnt|did not|not) order",
       words("cancel", "cancelled", "return", "wapas", "vaapas"), r"nahi chahiye",
       r"order (hi )?(nahi|nahin)", r"send it back", "नहीं चाहिए", "वापस", "रद्द", "कैंसल",
       "ऑर्डर नहीं", r"வேண்டாம்", "திருப்பி", "ரத்து", "ஆர்டர் செய்யவில்லை",
       words("vendam", "venam", "thiruppi"))
PREPAID = (words("upi", "online", "prepaid", "gpay", "phonepe", "paytm"),
           r"(payment|pay) link", r"pay (by|with|using) (card|net)", "ऑनलाइन", "ஆன்லைன")
WANT = (words("deliver", "delivery", "redeliver", "reschedule", "chahiye", "venum", "vendum"),
        r"(i )?(still )?want (it|the)", r"send (it )?again", r"bhej (do|dijiye)", "चाहिए",
        "भेज", "डिलीवर", "வேண்டும்", "அனுப்புங்கள்", "வாருங்கள்")


def wants_return(text: str) -> bool:
    return has(norm(text), *RTO)


def wants_prepaid(text: str) -> bool:
    return has(norm(text), *PREPAID)


def wants_delivery(text: str) -> bool:
    low = norm(text)
    return not has(low, *RTO) and (is_yes(text) or has(low, *WANT))


WEEKDAYS = [("monday", "somvar", "somwar", "सोमवार", "திங்கள்"), ("tuesday", "mangalvar", "मंगलवार",
            "செவ்வாய்"), ("wednesday", "budhvar", "बुधवार", "புதன்"),
            ("thursday", "guruvar", "गुरुवार", "வியாழன்"),
            ("friday", "shukravar", "शुक्रवार", "வெள்ளி"),
            ("saturday", "shanivar", "शनिवार", "சனி"),
            ("sunday", "ravivar", "रविवार", "ஞாயிறு")]
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


IN_TWO = (r"(after|in) (two|2) days", r"(two|2) days (later|after)", r"(?<!\d)(do|2) din (ke )?(baad|bad)",
          "दो दिन (के )?बाद", r"(இரண்டு|2) நாள் (கழித்து|பிறகு)", r"(rendu|2) naal (kazhichu|apparam)")
IN_THREE = (r"(after|in) (three|3) days", r"(three|3) days (later|after)",
            r"(?<!\d)(teen|3) din (ke )?(baad|bad)", "तीन दिन (के )?बाद", r"(மூன்று|3) நாள் (கழித்து|பிறகு)")


def day(text: str, today: date) -> date | None:
    """The day asked for, even if policy will refuse it."""
    low = norm(text)
    if has(low, *IN_TWO):
        return today + timedelta(days=2)
    if has(low, *IN_THREE):
        return today + timedelta(days=3)
    if has(low, r"day after (tomorrow|tmrw)", r"day after( morning| afternoon| evening)?$", words("parso", "parson", "overmorrow"), "परसों",
           "நாளை மறுநாள்", r"na+lai maru ?na+l"):
        return today + timedelta(days=2)
    if has(low, words("tomorrow", "tmrw", "tmr", "kal", "naalai", "nalai", "nalaiku"),
           "कल", "நாளை"):
        return today + timedelta(days=1)
    if has(low, words("today", "aaj", "indru", "innaiku"), "आज", "இன்று", "இன்னைக்கு"):
        return today
    if m := re.search(r"(?<!\d)(\d{1,2})(?:st|nd|rd|th)?\s*(?:of )?(" + "|".join(MONTHS)
                      + r")[a-z]*", low):
        month = MONTHS.index(m[2]) + 1
        try:
            found = date(today.year, month, int(m[1]))
        except ValueError:
            return None
        return found if found >= today else found.replace(year=today.year + 1)
    for index, names in enumerate(WEEKDAYS):
        if any(n in low for n in names):
            return today + timedelta(days=(index - today.weekday()) % 7)
    if m := re.search(r"(?<!\d)(\d{1,2})(st|nd|rd|th)(?![a-z])(?! (cross|floor|main|block))", low):
        try:
            found = today.replace(day=int(m[1]))
        except ValueError:
            return None
        return found if found >= today else found + timedelta(days=31)
    return None


def slot(text: str) -> str | None:
    low = norm(text)
    if has(low, words("morning", "subah", "kaalai", "kalai"), "सुबह", "காலை"):
        return "morning"
    if has(low, words("afternoon", "noon", "dopahar", "dupahar", "madhiyam", "mathiyam"),
           "दोपहर", "மதியம்"):
        return "afternoon"
    if has(low, words("evening", "shaam", "sham", "maalai", "malai"), "शाम", "மாலை"):
        return "evening"
    if m := re.search(r"(?<!\d)(\d{1,2})\s*(am|pm|baje)(?![a-z])", low):
        hour = int(m[1]) % 12 + (12 if m[2] == "pm" or (m[2] == "baje" and int(m[1]) < 8) else 0)
        return "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
    if m := re.search(r"after (\d{1,2})(?![\d]| ?(days?|st|nd|rd|th))", low):
        hour = int(m[1]) % 12 + (12 if int(m[1]) < 9 or int(m[1]) == 12 else 0)
        return "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
    return None


PIN = re.compile(r"(?<!\d)(\d{3}\s?\d{3}|\d{4,7})(?!\d)")
LEAD = [r"^[^.:।]{0,60}?(address|house n|ghar ka|पता|முகவரி|number)[^.:।]{0,40}?"
        r"(wrong|missing|galat|incorrect|गलत|தவறு|change)[^.:।]{0,20}[.:।]\s*",
        r"^(it is|it s|full address|new address|correct address( is)?|address|my address is"
        r"|the address is|पूरा पता|सही पता)\s*[:\-]?\s*"]
LANDMARK = [r"^(?:near|opposite|opp\.?|behind|beside|next to|landmark)\s*[:\-]?\s*(?P<v>.+)$",
            r"^(?P<v>.+?)\s*(?:ke paas|ke pass|ke samne|के पास|के सामने|அருகில்|அருகே)$"]
FILLER = (r"(sorry|oh|no|actually|it is|it s|correct one is|pincode is|माफ़ कीजिए|"
          r"மன்னிக்கவும்|hai|है)( it is| hai| है)?")
PIN_WORD = r"(pin ?code|pin|पिन ?कोड|பின் ?கோடு)"


def address(text: str) -> dict:
    """line1 / landmark / pincode, whichever can be read. Parsed here, never by an LLM."""
    out, body = {}, unicodedata.normalize("NFC", text).strip()
    if pins := PIN.findall(body):
        out["pincode"] = pins[-1].replace(" ", "")
        at = body.rfind(pins[-1])
        head = re.sub(PIN_WORD + r"\s*(is)?\s*[:\-]?\s*$", "", body[:at], flags=re.I)
        tail = re.sub(r"^\s*(है|hai)?[.।]?", "", body[at + len(pins[-1]):])
        body = head + tail
    for pattern in LEAD * 2:
        body = re.sub(pattern, "", body, flags=re.I)
    rest = []
    for part in (p.strip(" .।-") for p in re.split(r"[,\n]", body)):
        if not part or re.fullmatch(FILLER, part, re.I):
            continue
        match = next((m for p in LANDMARK if (m := re.match(p, part, re.I))), None)
        if match:
            out["landmark"] = match["v"].strip(" .।")
        else:
            rest.append(part)
    line1 = ", ".join(rest)
    # A bare "sorry, it is" around a corrected pincode is not an address.
    if re.search(r"\d", line1) or len(rest) >= 2 or (pins and line1 and has(norm(line1), *STREET)):
        out["line1"] = line1
    return out


# ---- corrections, hedging and requests outside the window ----

_DAY = (r"(?:day after tomorrow|tomorrow|tmrw|today|parson|parso|kal|aaj|naalai maru ?naal|naalai|"
        r"nalai|indru|innaiku|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
        r"morning|afternoon|evening|subah|dopahar|shaam|sham|kaalai|maalai|"
        r"परसों|कल|आज|सुबह|दोपहर|शाम|நாளை மறுநாள்|நாளை|இன்று|காலை|மதியம்|மாலை)")
_NOT_BEFORE = re.compile(r"(?<![a-z])(?:not|except)\s+(?:on\s+|in the\s+)?" + _DAY + r"(?![a-z])")
_NOT_AFTER = re.compile(
    r"(?<![a-z])" + _DAY + r"(?:\s+(?:ko|को|hi|bhi|to|तो))?(?:\s+" + _DAY + r")?(?:\s+(?:ko|को))?"
    r"\s+(?:nahi|nahin|nai|nhi|nope|illa|illai|venam|venaam|vendam|vendaam|नहीं|इல்லை|இல்லை|வேண்டாம்)"
    r"(?![a-z])(?!\s+(?:tha|thi|the|था|थी)(?![a-z]))")


def drop_negated(text: str) -> tuple[str, bool]:
    """Remove the days and times the customer rejects: 'kal nahi, parso' leaves 'parso'.
    Returns the remaining text and whether anything was removed."""
    low = norm(text)
    out = _NOT_AFTER.sub(" ", _NOT_BEFORE.sub(" ", low))
    return (" ".join(out.split()), True) if out != low else (text, False)


BEYOND = (r"next (week|month)", r"(agle|agla|next) (hafte|hafta|week|mahine|mahina)",
          r"(after|in) (a|one|two|2|1) weeks?", r"(ek|do) hafte (baad|bad)",
          r"अगले (हफ्ते|हफ़्ते|सप्ताह|महीने)", r"அடுத்த (வாரம்|மாதம்)",
          r"(adutha|aduththa) (vaaram|varam|maasam)",
          r"(in|after) ([4-9]|[1-9]\d) days", r"([4-9]|[1-9]\d) din (baad|bad|ke baad)")
TENTATIVE = (words("maybe", "may be", "probably", "perhaps", "might", "possibly", "shayad", "shyd"),
             r"i (think|guess|suppose)", r"not (sure|confirm|certain)", r"ho sakta", r"lagta hai",
             r"dekh(te|ta|ti) (hai|hain|hoon)", "शायद", "हो सकता", "लगता है", "இருக்கலாம்",
             words("irukkalam", "irukalam"), "ஒருவேளை")
AFTER_WORK = (r"after (my |the )?(work|office|shift|duty|job)",
              r"after (i |my )?.{0,25}(work|shift|duty|office) (is |gets )?(over|ends|done|finish\w*)",
              r"(office|duty|kaam|shift) (se )?(aane |khatam |khatm )?(ke )?(baad|bad)",
              r"(ऑफिस|ड्यूटी|काम) .{0,15}बाद", r"(வேலை|ஆபீஸ்) .{0,20}(பிறகு|அப்புறம்)",
              r"(velai|office) .{0,20}(apparam|piragu)")
HUMAN = (r"(talk|speak|connect|transfer)( me)? (to|with) (a |an |your |the )?(human|person|agent|someone|team|"
         r"executive)", r"(human|insaan|agent|executive|team) se (baat|connect)", r"customer (care|support)",
         "ग्राहक (सेवा|सहायता)", "इंसान से", r"வாடிக்கையாளர் (சேவை|ஆதரவு)", r"(?<![a-z])not (satisfied|happy)", r"(speak|talk) to (a |an )?(human|agent|person)",
         r"(santusht|khush) nahi", "संतुष्ट नहीं", r"திருப்தி இல்லை", r"(human|agent|insaan) (chahiye|bulao)",
         "किसी से बात", r"ஒருவரிடம் பேச")
HELP = (r"(?<![a-z])(need|want) (some |your )?(help|support)", r"help me", r"(call|phone|ring) me",
        r"(some ?one|any ?one) .{0,12}(call|help)", r"(connect|contact) .{0,10}support",
        r"who (do|should|can) (i|we) (contact|call|talk to|speak to|speak with)",
        r"(madad|help) (chahiye|karo|venum)", "मदद", "உதவி")
CASH = (r"(?<![a-z])(cod|cash)(?![a-z])", "कैश", "नकद", "ரொக்க", "கேஷ்")
ADDRESS_CHANGE = (r"(change|update|correct|wrong|new) .{0,15}address",
                  r"address .{0,15}(change|update|badal|galat|wrong)", r"पता (बदल|गलत)",
                  r"முகவரி (மாற்ற|தவறு)")
PLACE_WORDS = (words("flat", "house", "plot", "nagar", "road", "street", "gali", "colony", "sector",
                     "lane", "cross", "apartments?", "society", "temple", "school", "near", "opposite",
                     "floor", "block", "phase", "village", "landmark", "mandir", "chowk", "bazaar"),
               "नगर", "गली", "मकान", "मंदिर", "के पास", "தெரு", "நகர்", "அருகில்")


def beyond_window(text: str) -> bool:
    return has(norm(text), *BEYOND)


def is_tentative(text: str) -> bool:
    return has(norm(text), *TENTATIVE)


def after_work(text: str) -> bool:
    return has(norm(text), *AFTER_WORK)


STREET = (words("society", "nagar", "road", "street", "gali", "colony", "sector", "lane", "apartments?",
                "residency", "towers?", "enclave", "vihar", "layout", "village", "chawl", "phase"),
          "नगर", "गली", "सोसाइटी", "கார்", "தெரு", "நகர்")
COMPLETE = (r"(this|that)( s| is|s)? (all|it)(?![a-z])", r"(this|that) much( only)?", r"only this( much)?",
            r"(complete|full) address( only)?", r"address is (complete|full|this)", r"no (other )?landmark",
            r"(do not|don t|dont) have (a |any )?(landmark|more|anything else|house|flat)",
            r"nothing (else|more)", r"(itna|yahi|yehi|bas yahi|bas itna) hi( hai)?",
            r"(bas|sirf) (yahi|itna)", r"(pura|poora) (address|pata) (yahi|hai)", "बस (इतना|यही)",
            "इतना ही", "यही (पूरा )?पता", r"(இவ்வளவு|அவ்வளவு) தான்", r"(ivlo|avlo|ivvalavu) (dhaan|than)")
GREETING = re.compile(
    r"(?:(?:hello+|hi+|hey+|namaste|namaskar|vanakkam|are (?:you|u) there|(?:you|u) there|anyone there|"
    r"koi hai|aap (?:wahan )?ho(?: kya)?|sun rahe ho|reply (?:karo|please|pls)|please reply|"
    r"हेलो|हैलो|नमस्ते|वணக்கம்|வணக்கம்|ஹலோ|irukk?ingala)\s*)+")
THANKS = re.compile(r"(?:(?:thanks|thank you|thank u|thx|dhanyavad|shukriya|nandri|धन्यवाद|நன்றி)\s*)+")
PAID = (r"(i|i have|i ve|ive) (already )?paid", r"payment (done|completed|ho gaya|kar diya)",
        r"(pay|paisa) kar diya", "भुगतान कर दिया", r"பணம் செலுத்திவிட்டேன்")


# "Full address: B-17, ..." introduces an address; it does not say that nothing else exists.
LABEL = re.compile(r"(full|complete|new|correct) address( is)?\s*[:\-]", re.I)
SAID_ALL = re.compile(
    r"\b(this|that)('?s| is)? (all|it)\b|\b(this|that) much( only)?\b|\bonly this( much)?\b|"
    r"\b(bas )?(itna|yahi|yehi) hi( hai)?\b|\b(bas|sirf) (itna|yahi)\b", re.I)


def says_complete(text: str) -> bool:
    return has(norm(LABEL.sub(" ", text or "")), *COMPLETE)


def drop_complete(text: str) -> str:
    """The message without what only says 'that is everything'. A clause holding a number is
    part of the address, so only the phrase is removed from it."""
    kept = []
    for part in re.split(r"(?<=[,.;।\n])", text or ""):
        if not says_complete(part):
            kept.append(part)
        elif re.search(r"\d", part):
            kept.append(SAID_ALL.sub("", part))
    return "".join(kept).strip(" ,.;।")


def is_greeting(text: str) -> bool:
    return bool(GREETING.fullmatch(norm(text)))


def is_thanks(text: str) -> bool:
    return bool(THANKS.fullmatch(norm(text)))


def claims_paid(text: str) -> bool:
    return has(norm(text), *PAID)


def names_street(text: str) -> bool:
    return has(norm(text), *STREET)


def wants_team(text: str) -> bool:
    """The one explicit request for a person: the whole message is TEAM."""
    return norm(text) == "team"


def wants_help(text: str) -> bool:
    """Asks for support in other words: they are told about TEAM, nothing is escalated."""
    low = norm(text)
    return low in ("agent", "human", "help", "support") or has(low, *HUMAN, *HELP)


STATUS = (r"when (do|will|can|would|is|are|shall) .{0,25}(deliver|delivery|delivered|order|parcel|"
          r"package|receive|arrive|get it)", r"where( s| is)? (is )?my (order|parcel|package|delivery)",
          r"(delivery|order|parcel|shipment) status", r"status of (my )?(order|delivery|parcel)",
          r"(order|parcel|delivery) kab", r"kab (aayega|aaega|ayega|milega|aaegi|aayegi)",
          r"(order|parcel) kahan", "कब आएगा", "कब मिलेगा", "எப்போது வரும்", "எப்போ வரும்",
          r"eppo (varum|kidaikkum)")


def asks_status(text: str) -> bool:
    low = norm(text)
    return low in ("delivery", "order", "status", "my order", "my delivery") or has(low, *STATUS)


def wants_cod(text: str) -> bool:
    return has(norm(text), *CASH)


def wants_address_change(text: str) -> bool:
    return has(norm(text), *ADDRESS_CHANGE)


def looks_like_address(text: str) -> bool:
    """Such text is never sent to a model, even when it could not be parsed."""
    return bool(re.search(r"\d|,", text or "")) or has(norm(text), *PLACE_WORDS)
