"""Every customer-facing sentence. Nothing here promises money, and 'done' is only for VERIFIED.

Hindi and Tamil wording has not been reviewed by a native reader.
"""
LANGS = ("en", "hinglish", "hi", "ta", "ta-latn")
SLOTS = {
    "morning": ("morning", "subah", "सुबह", "காலை", "kaalai"),
    "afternoon": ("afternoon", "dopahar", "दोपहर", "மதியம்", "madhiyam"),
    "evening": ("evening", "shaam", "शाम", "மாலை", "maalai"),
}
# key: (en, hinglish, hi, ta, ta-latn)
T = {
    "open_time": (
        "Hi {name}, your {brand} order could not be delivered. When should we try again? Tell us a day (today to 3 days ahead, not Sunday) and morning, afternoon or evening. Reply STOP to opt out.",
        "Namaste {name}, aapka {brand} order deliver nahi ho paya. Dobara kab aayein? Din (aaj se 3 din tak, Sunday nahi) aur subah, dopahar ya shaam batayein. Band karne ke liye STOP likhein.",
        "नमस्ते {name}, आपका {brand} ऑर्डर डिलीवर नहीं हो पाया। दोबारा कब आएँ? दिन (आज से 3 दिन तक, रविवार नहीं) और सुबह, दोपहर या शाम बताइए। बंद करने के लिए STOP लिखें।",
        "வணக்கம் {name}, உங்கள் {brand} ஆர்டரை டெலிவரி செய்ய முடியவில்லை. மீண்டும் எப்போது வரலாம்? நாள் (இன்று முதல் 3 நாட்களுக்குள், ஞாயிறு இல்லை) மற்றும் காலை, மதியம் அல்லது மாலை சொல்லுங்கள். நிறுத்த STOP என அனுப்பவும்.",
        "Vanakkam {name}, unga {brand} order deliver panna mudiyala. Meendum eppo varalaam? Naal (indru mudhal 3 naal, Sunday illa) matrum kaalai, madhiyam illa maalai sollunga. Niruthe STOP anuppunga."),
    "open_address": (
        "Hi {name}, we could not find the address for your {brand} order. Please send house number and street, a landmark, and the 6-digit pincode. Reply STOP to opt out.",
        "Namaste {name}, aapke {brand} order ka address nahi mila. Ghar number aur gali, ek landmark, aur 6 ank ka pincode bhejein. Band karne ke liye STOP likhein.",
        "नमस्ते {name}, आपके {brand} ऑर्डर का पता नहीं मिला। घर नंबर और गली, एक लैंडमार्क और 6 अंकों का पिनकोड भेजें। बंद करने के लिए STOP लिखें।",
        "வணக்கம் {name}, உங்கள் {brand} ஆர்டரின் முகவரி கிடைக்கவில்லை. வீட்டு எண் மற்றும் தெரு, அடையாள இடம், 6 இலக்க பின்கோடு அனுப்பவும். நிறுத்த STOP என அனுப்பவும்.",
        "Vanakkam {name}, unga {brand} order address kidaikkala. Veettu number, theru, oru landmark, 6 digit pincode anuppunga. Niruthe STOP anuppunga."),
    "open_refused": (
        "Hi {name}, delivery of your {brand} order was not accepted. Do you still want it? Tell us a day and time, or say return it. Reply STOP to opt out.",
        "Namaste {name}, aapka {brand} order accept nahi hua. Kya aapko ab bhi chahiye? Din aur time batayein, ya return karne ko kahein. Band karne ke liye STOP likhein.",
        "नमस्ते {name}, आपका {brand} ऑर्डर स्वीकार नहीं हुआ। क्या आपको अब भी चाहिए? दिन और समय बताइए, या वापस भेजने को कहें। बंद करने के लिए STOP लिखें।",
        "வணக்கம் {name}, உங்கள் {brand} ஆர்டர் ஏற்கப்படவில்லை. இன்னும் வேண்டுமா? நாளும் நேரமும் சொல்லுங்கள், அல்லது திருப்பி அனுப்பச் சொல்லுங்கள். நிறுத்த STOP என அனுப்பவும்.",
        "Vanakkam {name}, unga {brand} order accept aagala. Innum venuma? Naal, neram sollunga, illa return pannunga nu sollunga. Niruthe STOP anuppunga."),
    "open_cod": (
        "Hi {name}, your {brand} cash-on-delivery order could not be delivered. Tell us a day and time to bring it, or ask to pay online. Reply STOP to opt out.",
        "Namaste {name}, aapka {brand} COD order deliver nahi hua. Cash ke saath din aur time batayein, ya online pay karne ko kahein. Band karne ke liye STOP likhein.",
        "नमस्ते {name}, आपका {brand} कैश ऑन डिलीवरी ऑर्डर डिलीवर नहीं हुआ। नकद के लिए दिन और समय बताइए, या ऑनलाइन भुगतान के लिए कहें। बंद करने के लिए STOP लिखें।",
        "வணக்கம் {name}, உங்கள் {brand} COD ஆர்டர் டெலிவரி ஆகவில்லை. பணத்துடன் பெற நாளும் நேரமும் சொல்லுங்கள், அல்லது ஆன்லைனில் செலுத்தக் கேளுங்கள். நிறுத்த STOP என அனுப்பவும்.",
        "Vanakkam {name}, unga {brand} COD order deliver aagala. Cash-oda vaanga naal, neram sollunga, illa online pay nu sollunga. Niruthe STOP anuppunga."),
    "confirm_reattempt": (
        "Please confirm: deliver on {date} in the {slot}. Reply yes or no.",
        "Confirm karein: {date} ko {slot} mein delivery. Haan ya nahi likhein.",
        "पुष्टि करें: {date} को {slot} में डिलीवरी। हाँ या नहीं लिखें।",
        "உறுதிசெய்யவும்: {date} அன்று {slot} டெலிவரி. ஆம் அல்லது இல்லை என அனுப்பவும்.",
        "Confirm pannunga: {date} {slot} delivery. Aam illa illai anuppunga."),
    "confirm_address": (
        "Please confirm the new address: {line1}; landmark {landmark}; pincode {pincode}. Reply yes or no.",
        "Naya address confirm karein: {line1}; landmark {landmark}; pincode {pincode}. Haan ya nahi.",
        "नया पता पुष्टि करें: {line1}; लैंडमार्क {landmark}; पिनकोड {pincode}। हाँ या नहीं।",
        "புதிய முகவரியை உறுதிசெய்யவும்: {line1}; அடையாளம் {landmark}; பின்கோடு {pincode}. ஆம் அல்லது இல்லை.",
        "Pudhu address confirm pannunga: {line1}; landmark {landmark}; pincode {pincode}. Aam illa illai."),
    "confirm_prepaid": (
        "Please confirm: switch this order to online payment? A payment link will be sent. Reply yes or no.",
        "Confirm karein: is order ko online payment mein badlein? Payment link bheja jayega. Haan ya nahi.",
        "पुष्टि करें: इस ऑर्डर को ऑनलाइन भुगतान में बदलें? भुगतान लिंक भेजा जाएगा। हाँ या नहीं।",
        "உறுதிசெய்யவும்: இந்த ஆர்டரை ஆன்லைன் கட்டணத்திற்கு மாற்றவா? கட்டண இணைப்பு அனுப்பப்படும். ஆம் அல்லது இல்லை.",
        "Confirm pannunga: indha order-ai online payment-ku maathava? Payment link varum. Aam illa illai."),
    "confirm_rto": (
        "Please confirm: return this order and do not deliver it? Reply yes or no.",
        "Confirm karein: yeh order wapas bhej dein, deliver na karein? Haan ya nahi.",
        "पुष्टि करें: यह ऑर्डर वापस भेज दें, डिलीवर न करें? हाँ या नहीं।",
        "உறுதிசெய்யவும்: இந்த ஆர்டரைத் திருப்பி அனுப்பவா? ஆம் அல்லது இல்லை.",
        "Confirm pannunga: indha order-ai thiruppi anuppava? Aam illa illai."),
    "done_reattempt": (
        "Done. Your delivery is booked for {date}, {slot}.",
        "Ho gaya. Delivery {date}, {slot} ke liye book ho gayi.",
        "हो गया। डिलीवरी {date}, {slot} के लिए बुक हो गई।",
        "முடிந்தது. {date}, {slot} டெலிவரி பதிவு செய்யப்பட்டது.",
        "Aayiduchu. {date}, {slot} delivery book aayiduchu."),
    "done_address": (
        "Your address is updated. No delivery date is booked yet; our team will follow up.",
        "Aapka address update ho gaya. Delivery date abhi book nahi hui; hamari team sampark karegi.",
        "आपका पता अपडेट हो गया। डिलीवरी की तारीख अभी बुक नहीं हुई; हमारी टीम संपर्क करेगी।",
        "உங்கள் முகவரி புதுப்பிக்கப்பட்டது. டெலிவரி தேதி இன்னும் பதிவாகவில்லை; எங்கள் குழு தொடர்பு கொள்ளும்.",
        "Unga address update aayiduchu. Delivery date innum book aagala; enga team contact pannum."),
    "done_prepaid": (
        "Your order is changed to online payment and a payment link is being sent. It is not marked paid until you pay.",
        "Order online payment mein badal gaya, payment link bheja ja raha hai. Pay karne tak paid nahi mana jayega.",
        "ऑर्डर ऑनलाइन भुगतान में बदल गया है, लिंक भेजा जा रहा है। भुगतान करने तक इसे पेड नहीं माना जाएगा।",
        "ஆர்டர் ஆன்லைன் கட்டணத்திற்கு மாற்றப்பட்டது; இணைப்பு அனுப்பப்படுகிறது. நீங்கள் செலுத்தும் வரை கட்டணம் பெறப்பட்டதாகக் கருதப்படாது.",
        "Order online payment-ku maathiyaachu, link varum. Neenga pay pannum varai paid illa."),
    "done_rto": (
        "Your order is marked for return.",
        "Aapka order return ke liye mark ho gaya.",
        "आपका ऑर्डर वापसी के लिए दर्ज हो गया।",
        "உங்கள் ஆர்டர் திருப்பி அனுப்பப் பதிவு செய்யப்பட்டது.",
        "Unga order return-ku pathivu aayiduchu."),
    "checking": (
        "We could not confirm this yet. Our team is checking; it is not done until they confirm.",
        "Abhi confirm nahi ho paya. Team check kar rahi hai; confirm hone tak ise poora na maanein.",
        "अभी पुष्टि नहीं हो पाई। टीम जाँच कर रही है; पुष्टि होने तक इसे पूरा न मानें।",
        "இன்னும் உறுதி செய்ய முடியவில்லை. எங்கள் குழு சரிபார்க்கிறது; அதுவரை முடிந்ததாகக் கருத வேண்டாம்.",
        "Innum confirm aagala. Team check pannudhu; adhu varai mudinjadhu nu nenaikkadheenga."),
    "failed": (
        "That change was not made. Our team will check this shipment.",
        "Yeh badlav nahi ho paya. Hamari team is shipment ko dekhegi.",
        "यह बदलाव नहीं हो पाया। हमारी टीम इस शिपमेंट को देखेगी।",
        "அந்த மாற்றம் செய்யப்படவில்லை. எங்கள் குழு இதைப் பார்க்கும்.",
        "Andha maatram nadakkala. Enga team paarkum."),
    "ask_date": (
        "Which day and time? Please pick from: {days}, and morning, afternoon or evening.",
        "Kaunsa din aur time? Inme se chunein: {days}; aur subah, dopahar ya shaam.",
        "कौन सा दिन और समय? इनमें से चुनें: {days}; और सुबह, दोपहर या शाम।",
        "எந்த நாள், நேரம்? இவற்றில் தேர்வு செய்யவும்: {days}; காலை, மதியம் அல்லது மாலை.",
        "Endha naal, neram? Idhil sollunga: {days}; kaalai, madhiyam illa maalai."),
    "ask_time": (
        "Got it: {date}. Which time suits you: morning, afternoon or evening?",
        "Theek hai, {date}. Kis time aayein: subah, dopahar ya shaam?",
        "ठीक है, {date}। किस समय आएँ: सुबह, दोपहर या शाम?",
        "சரி, {date}. எந்த நேரம் வசதி: காலை, மதியம் அல்லது மாலை?",
        "Sari, {date}. Endha neram: kaalai, madhiyam illa maalai?"),
    "ask_time_unsure": (
        "It sounds like {date} may work. Nothing is booked yet. Which time: morning, afternoon or evening?",
        "Lagta hai {date} theek rahega. Abhi kuch book nahi hua. Kis time: subah, dopahar ya shaam?",
        "लगता है {date} ठीक रहेगा। अभी कुछ बुक नहीं हुआ। किस समय: सुबह, दोपहर या शाम?",
        "{date} சரியாக இருக்கலாம் எனத் தெரிகிறது. இன்னும் பதிவு இல்லை. எந்த நேரம்: காலை, மதியம் அல்லது மாலை?",
        "{date} sari-ya irukkum pola. Innum book aagala. Endha neram: kaalai, madhiyam illa maalai?"),
    "ask_day": (
        "Got it: {slot}. Which day: {days}?",
        "Theek hai, {slot}. Kaunsa din: {days}?",
        "ठीक है, {slot}। कौन सा दिन: {days}?",
        "சரி, {slot}. எந்த நாள்: {days}?",
        "Sari, {slot}. Endha naal: {days}?"),
    "window": (
        "We can only re-attempt up to 3 days ahead, not on Sunday. Available: {days}, morning, afternoon or evening. If none works, reply TEAM.",
        "Delivery sirf agle 3 din tak ho sakti hai, Sunday nahi. Din: {days}; subah, dopahar ya shaam. Koi din na chale to TEAM likhein.",
        "डिलीवरी सिर्फ़ अगले 3 दिन तक हो सकती है, रविवार नहीं। दिन: {days}; सुबह, दोपहर या शाम। कोई दिन न चले तो TEAM लिखें।",
        "அடுத்த 3 நாட்களுக்குள் மட்டுமே டெலிவரி, ஞாயிறு இல்லை. நாட்கள்: {days}; காலை, மதியம் அல்லது மாலை. எதுவும் பொருந்தாவிட்டால் TEAM என அனுப்பவும்.",
        "Adutha 3 naalukkulla dhaan delivery, Sunday illa. Naal: {days}; kaalai, madhiyam illa maalai. Edhuvum set aagala na TEAM nu anuppunga."),
    "day_refused": (
        "We cannot book {date}. Please choose from: {days}, and morning, afternoon or evening.",
        "{date} book nahi ho sakta. Inme se chunein: {days}; aur subah, dopahar ya shaam.",
        "{date} बुक नहीं हो सकता। इनमें से चुनें: {days}; और सुबह, दोपहर या शाम।",
        "{date} பதிவு செய்ய முடியாது. தேர்வு செய்யவும்: {days}; காலை, மதியம் அல்லது மாலை.",
        "{date} book panna mudiyadhu. Idhil sollunga: {days}; kaalai, madhiyam illa maalai."),
    "not_then": (
        "Okay, not then. Which day and time instead: {days}; morning, afternoon or evening?",
        "Theek hai, tab nahi. Phir kaunsa din aur time: {days}; subah, dopahar ya shaam?",
        "ठीक है, तब नहीं। फिर कौन सा दिन और समय: {days}; सुबह, दोपहर या शाम?",
        "சரி, அப்போது வேண்டாம். வேறு எந்த நாள், நேரம்: {days}; காலை, மதியம் அல்லது மாலை?",
        "Sari, appo venaam. Vera endha naal, neram: {days}; kaalai, madhiyam illa maalai?"),
    "address_team": (
        "An address change needs our team. I have passed it to them; nothing has been changed yet.",
        "Address badalne ke liye team chahiye. Unhe bhej diya hai; abhi kuch nahi badla.",
        "पता बदलने के लिए हमारी टीम चाहिए। उन्हें भेज दिया है; अभी कुछ नहीं बदला।",
        "முகவரி மாற்றத்திற்கு எங்கள் குழு தேவை. அவர்களிடம் அனுப்பியுள்ளேன்; இன்னும் எதுவும் மாறவில்லை.",
        "Address maatha enga team venum. Avangaluku anuppiten; innum edhuvum maarala."),
    "here": (
        'Yes, I am here.',
        'Haan, main yahin hoon.',
        'जी, मैं यहीं हूँ।',
        'ஆம், நான் இருக்கிறேன்.',
        'Aama, naan irukken.'),
    "team_hint": (
        'I can help with your delivery here. If you want our support team, reply TEAM.',
        'Delivery mein main yahin madad kar sakta hoon. Support team chahiye to TEAM likhein.',
        'डिलीवरी में मैं यहीं मदद कर सकता हूँ। सपोर्ट टीम चाहिए तो TEAM लिखें।',
        'டெலிவரிக்கு இங்கேயே உதவ முடியும். ஆதரவு குழு வேண்டுமென்றால் TEAM என அனுப்பவும்.',
        'Delivery-ku inga-ye help panna mudiyum. Support team venumna TEAM nu anuppunga.'),
    "with_team": (
        'Your request is with our team. Nobody has joined yet; they will reply here.',
        'Aapki request team ke paas hai. Abhi koi juda nahi hai; woh yahin jawab denge.',
        'आपका अनुरोध टीम के पास है। अभी कोई जुड़ा नहीं है; वे यहीं जवाब देंगे।',
        'உங்கள் கோரிக்கை எங்கள் குழுவிடம் உள்ளது. இன்னும் யாரும் இணையவில்லை; அவர்கள் இங்கேயே பதிலளிப்பார்கள்.',
        'Unga request team-kitta irukku. Innum yaarum join aagala; avanga inga reply pannuvaanga.'),
    "escalated": (
        'I have forwarded your request to our support team. Nobody is connected yet; they will reply here.',
        'Aapki request support team ko bhej di hai. Abhi koi juda nahi hai; woh yahin jawab denge.',
        'आपका अनुरोध सपोर्ट टीम को भेज दिया है। अभी कोई जुड़ा नहीं है; वे यहीं जवाब देंगे।',
        'உங்கள் கோரிக்கையை ஆதரவு குழுவிற்கு அனுப்பியுள்ளேன். இன்னும் யாரும் இணையவில்லை; அவர்கள் இங்கேயே பதிலளிப்பார்கள்.',
        'Unga request support team-ku anuppiten. Innum yaarum join aagala; avanga inga reply pannuvaanga.'),
    "paylink": (
        'Payment link: {url}',
        'Payment link: {url}',
        'भुगतान लिंक: {url}',
        'கட்டண இணைப்பு: {url}',
        'Payment link: {url}'),
    "ask_delivery": (
        'For delivery, tell us a day and time.',
        'Delivery ke liye din aur time batayein.',
        'डिलीवरी के लिए दिन और समय बताइए।',
        'டெலிவரிக்கு நாளும் நேரமும் சொல்லுங்கள்.',
        'Delivery-ku naal, neram sollunga.'),
    "prepaid_already": (
        'This order is already set to online payment, so I am not sending a new link. We have not confirmed any payment.',
        'Yeh order pehle se online payment par hai, isliye naya link nahi bhej rahe. Koi payment confirm nahi hui hai.',
        'यह ऑर्डर पहले से ऑनलाइन भुगतान पर है, इसलिए नया लिंक नहीं भेज रहे। कोई भुगतान पुष्ट नहीं हुआ है।',
        'இந்த ஆர்டர் ஏற்கனவே ஆன்லைன் கட்டணத்தில் உள்ளது; புதிய இணைப்பு அனுப்பவில்லை. எந்தக் கட்டணமும் உறுதிசெய்யப்படவில்லை.',
        'Indha order already online payment-la irukku, pudhu link anuppala. Endha payment-um confirm aagala.'),
    "payment_unverified": (
        'I cannot confirm a payment from this chat. It counts as paid only when it shows in the system.',
        'Main is chat se payment confirm nahi kar sakta. System mein dikhne par hi paid maana jayega.',
        'मैं इस चैट से भुगतान की पुष्टि नहीं कर सकता। सिस्टम में दिखने पर ही पेड माना जाएगा।',
        'இந்த அரட்டையில் கட்டணத்தை உறுதிசெய்ய முடியாது. அமைப்பில் தெரிந்த பிறகே செலுத்தப்பட்டதாகக் கருதப்படும்.',
        'Indha chat-la payment confirm panna mudiyadhu. System-la therinja apparam dhaan paid.'),
    "resolved_here": (
        'Your earlier request is complete. Reply TEAM if you need a person.',
        'Aapki pichli request poori ho chuki hai. Kisi insaan se baat ke liye TEAM likhein.',
        'आपका पिछला अनुरोध पूरा हो चुका है। किसी व्यक्ति से बात के लिए TEAM लिखें।',
        'உங்கள் முந்தைய கோரிக்கை முடிந்தது. ஒருவரிடம் பேச TEAM என அனுப்பவும்.',
        'Unga munnaadi request mudinjidhu. Oru aal-kitta pesa TEAM nu anuppunga.'),
    "address_have": (
        'I have: {have}. I still need {missing} to deliver. Or reply TEAM to reach our support.',
        'Mere paas hai: {have}. Delivery ke liye {missing} bhi chahiye. Ya support ke liye TEAM likhein.',
        'मेरे पास है: {have}। डिलीवरी के लिए {missing} भी चाहिए। या सपोर्ट के लिए TEAM लिखें।',
        'என்னிடம் உள்ளது: {have}. டெலிவரிக்கு {missing} தேவை. அல்லது ஆதரவுக்கு TEAM என அனுப்பவும்.',
        'Enkitta irukku: {have}. Delivery-ku {missing} venum. Illa support-ku TEAM nu anuppunga.'),
    "address_optional": (
        'I have: {have}. A nearby landmark would help the delivery person find you. Send one, or say that is all.',
        "Mere paas hai: {have}. Paas ka koi landmark ho to delivery wale ko aasani hogi. Bhejein, ya likhein 'bas itna hi'.",
        "मेरे पास है: {have}। पास का कोई लैंडमार्क हो तो डिलीवरी वाले को आसानी होगी। भेजें, या लिखें 'बस इतना ही'।",
        "என்னிடம் உள்ளது: {have}. அருகிலுள்ள அடையாள இடம் இருந்தால் கண்டுபிடிக்க உதவும். அனுப்பவும், அல்லது 'இவ்வளவு தான்' என்று சொல்லுங்கள்.",
        "Enkitta irukku: {have}. Pakkathula landmark irundha kandupidikka easy. Anuppunga, illa 'ivlo dhaan' nu sollunga."),
    "ask_address": (
        "Please send: {missing}.",
        "Kripya yeh bhejein: {missing}.",
        "कृपया यह भेजें: {missing}।",
        "தயவுசெய்து அனுப்பவும்: {missing}.",
        "Idhai anuppunga: {missing}."),
    "bad_pincode": (
        "That pincode is not valid or we do not deliver there. Please send the correct 6-digit pincode.",
        "Yeh pincode sahi nahi hai ya wahan delivery nahi hoti. Sahi 6 ank ka pincode bhejein.",
        "यह पिनकोड सही नहीं है या वहाँ डिलीवरी नहीं होती। सही 6 अंकों का पिनकोड भेजें।",
        "இந்த பின்கோடு சரியல்ல அல்லது அங்கு டெலிவரி இல்லை. சரியான 6 இலக்க பின்கோடு அனுப்பவும்.",
        "Indha pincode thappu illa anga delivery illa. Sariyaana 6 digit pincode anuppunga."),
    "cancelled": (
        "Okay, nothing has been changed. What would you like instead?",
        "Theek hai, kuch nahi badla. Aap kya chahte hain?",
        "ठीक है, कुछ नहीं बदला गया। आप क्या चाहते हैं?",
        "சரி, எதுவும் மாற்றப்படவில்லை. என்ன வேண்டும் என்று சொல்லுங்கள்.",
        "Sari, edhuvum maathala. Enna venum nu sollunga."),
    "no_promise": (
        "I can't promise any discount, refund or free delivery. I can book another delivery attempt or a return.",
        "Discount, refund ya free delivery ka vaada nahi kar sakte. Dobara delivery ya return book kar sakte hain.",
        "छूट, रिफंड या मुफ़्त डिलीवरी का वादा नहीं कर सकते। दोबारा डिलीवरी या वापसी दर्ज कर सकते हैं।",
        "தள்ளுபடி, பணத்திருப்பம் அல்லது இலவச டெலிவரி உறுதி அளிக்க முடியாது. மீண்டும் டெலிவரி அல்லது திருப்பி அனுப்புதல் பதிவு செய்யலாம்.",
        "Discount, refund, free delivery promise panna mudiyadhu. Meendum delivery illa return book pannalaam."),
    "explain": (
        "The courier could not complete the delivery of your order. You can choose a new day and time, or answer the question above.",
        "Courier aapka order deliver nahi kar paya. Naya din aur time batayein, ya upar wale sawaal ka jawab dein.",
        "कूरियर आपका ऑर्डर डिलीवर नहीं कर पाया। नया दिन और समय बताइए, या ऊपर वाले सवाल का जवाब दें।",
        "கூரியரால் உங்கள் ஆர்டரை டெலிவரி செய்ய முடியவில்லை. புதிய நாளும் நேரமும் சொல்லுங்கள், அல்லது மேலே உள்ள கேள்விக்கு பதில் அளிக்கவும்.",
        "Courier unga order deliver panna mudiyala. Pudhu naal, neram sollunga, illa mela irukkura kelvikku badhil sollunga."),
    "paused": (
        "We cannot make changes right now. Your last message has not changed your booking. Please try again later.",
        "Abhi hum badlav nahi kar sakte. Aapke aakhri message se booking nahi badli hai. Thodi der baad try karein.",
        "अभी हम बदलाव नहीं कर सकते। आपके आख़िरी संदेश से बुकिंग नहीं बदली है। थोड़ी देर बाद कोशिश करें।",
        "தற்போது மாற்றம் செய்ய முடியாது. உங்கள் கடைசி செய்தியால் முன்பதிவு மாறவில்லை. பிறகு முயற்சிக்கவும்.",
        "Ippo maatram panna mudiyadhu. Unga kadaisi message-aala booking maarala. Konjam neram kazhichu try pannunga."),
    "held": (
        "Noted. Our team will check this and book it. Nothing is booked or changed yet.",
        "Note kar liya. Hamari team check karke book karegi. Abhi kuch book ya change nahi hua hai.",
        "नोट कर लिया। हमारी टीम जाँच कर बुक करेगी। अभी कुछ बुक या बदला नहीं गया है।",
        "குறித்துக்கொண்டோம். எங்கள் குழு சரிபார்த்து பதிவு செய்யும். இன்னும் எதுவும் பதிவாகவோ மாறவோ இல்லை.",
        "Note pannikittom. Enga team check panni book pannum. Innum edhuvum book aagala, maarala."),
    "status_booked": (
        "A delivery attempt is booked for {date}, {slot}.",
        "Delivery attempt {date}, {slot} ke liye book hai.",
        "डिलीवरी {date}, {slot} के लिए बुक है।",
        "{date}, {slot} டெலிவரி பதிவாகியுள்ளது.",
        "{date}, {slot} delivery book aayirukku."),
    "status_none": (
        "No new delivery attempt is booked yet. Tell us a day and time, or reply TEAM for support.",
        "Abhi naya delivery attempt book nahi hai. Din aur time batayein, ya support ke liye TEAM likhein.",
        "अभी नई डिलीवरी बुक नहीं है। दिन और समय बताइए, या सपोर्ट के लिए TEAM लिखें।",
        "புதிய டெலிவரி இன்னும் பதிவாகவில்லை. நாளும் நேரமும் சொல்லுங்கள், அல்லது ஆதரவுக்கு TEAM என அனுப்பவும்.",
        "Pudhu delivery innum book aagala. Naal, neram sollunga, illa support-ku TEAM nu anuppunga."),
    "status_unknown": (
        "I could not check the delivery status just now. Nothing has changed. Reply TEAM for support.",
        "Abhi delivery status check nahi ho paya. Kuch nahi badla. Support ke liye TEAM likhein.",
        "अभी डिलीवरी की स्थिति जाँच नहीं हो पाई। कुछ नहीं बदला। सपोर्ट के लिए TEAM लिखें।",
        "டெலிவரி நிலையை இப்போது சரிபார்க்க முடியவில்லை. எதுவும் மாறவில்லை. ஆதரவுக்கு TEAM என அனுப்பவும்.",
        "Delivery status ippo check panna mudiyala. Edhuvum maarala. Support-ku TEAM nu anuppunga."),
    "already": (
        "(This was already confirmed; nothing new was booked.)",
        "(Yeh pehle hi confirm ho chuka hai; kuch naya book nahi hua.)",
        "(इसकी पुष्टि पहले ही हो चुकी है; कुछ नया बुक नहीं हुआ।)",
        "(இது ஏற்கனவே உறுதி செய்யப்பட்டது; புதிதாக எதுவும் பதிவாகவில்லை.)",
        "(Idhu munnadiye confirm aayiduchu; pudhusa edhuvum book aagala.)"),
    "redirect": (
        "I can only help with this delivery. How should we proceed with your order?",
        "Main sirf is delivery mein madad kar sakta hoon. Order ka kya karein?",
        "मैं केवल इस डिलीवरी में मदद कर सकता हूँ। आपके ऑर्डर का क्या करें?",
        "இந்த டெலிவரிக்கு மட்டுமே உதவ முடியும். உங்கள் ஆர்டரை என்ன செய்யலாம்?",
        "Indha delivery-ku mattum dhaan udhavi panna mudiyum. Order-ai enna pannalaam?"),
    "abuse": (
        "Sorry for the trouble. We will stop here. Our delivery team is available if you need help.",
        "Takleef ke liye maafi. Hum yahin rukte hain. Madad chahiye to delivery team se sampark karein.",
        "तकलीफ़ के लिए क्षमा करें। हम यहीं रुकते हैं। मदद चाहिए तो डिलीवरी टीम से संपर्क करें।",
        "சிரமத்திற்கு வருந்துகிறோம். இத்துடன் முடிக்கிறோம். உதவி வேண்டுமெனில் டெலிவரி குழுவைத் தொடர்பு கொள்ளவும்.",
        "Siramathukku mannikkavum. Inga niruthurom. Udhavi venumna delivery team-ai contact pannunga."),
    "opt_out": (
        "You are opted out. We will not message you again.",
        "Aapko opt out kar diya gaya hai. Ab koi message nahi aayega.",
        "आपको हटा दिया गया है। अब कोई संदेश नहीं भेजा जाएगा।",
        "நீங்கள் விலக்கப்பட்டீர்கள். இனி செய்தி அனுப்பமாட்டோம்.",
        "Unga number remove aayiduchu. Ini message varaadhu."),
    "handoff": (
        "I have passed this to our team. They will contact you.",
        "Maine yeh hamari team ko de diya hai. Woh aapse sampark karenge.",
        "मैंने यह हमारी टीम को दे दिया है। वे आपसे संपर्क करेंगे।",
        "இதை எங்கள் குழுவிடம் ஒப்படைத்துள்ளேன். அவர்கள் தொடர்பு கொள்வார்கள்.",
        "Idhai enga team-kitta kuduthutten. Avanga contact pannuvaanga."),
    "change_ops": (
        "A change is not made yet. I have asked our team to look at it.",
        "Badlav abhi nahi hua hai. Team ko dekhne ke liye bhej diya hai.",
        "बदलाव अभी नहीं हुआ है। टीम को देखने के लिए भेज दिया है।",
        "மாற்றம் இன்னும் செய்யப்படவில்லை. குழுவிடம் அனுப்பியுள்ளேன்.",
        "Maatram innum nadakkala. Team-kitta anuppirukken."),
    "reminder": (
        "Reminder: your order is still waiting. Please reply so we can help, or STOP to opt out.",
        "Yaad dilana: aapka order abhi ruka hai. Reply karein, ya band karne ke liye STOP.",
        "याद दिलाना: आपका ऑर्डर अभी रुका है। जवाब दें, या बंद करने के लिए STOP लिखें।",
        "நினைவூட்டல்: உங்கள் ஆர்டர் காத்திருக்கிறது. பதிலளிக்கவும், அல்லது நிறுத்த STOP.",
        "Ninaivoottal: unga order waiting-la irukku. Reply pannunga, illa STOP."),
}
MISSING = {
    "line1": ("house number and street", "ghar number aur gali", "घर नंबर और गली", "வீட்டு எண், தெரு", "veettu number, theru"),
    "landmark": ("a landmark", "ek landmark", "एक लैंडमार्क", "அடையாள இடம்", "oru landmark"),
    "pincode": ("the 6-digit pincode", "6 ank ka pincode", "6 अंकों का पिनकोड", "6 இலக்க பின்கோடு", "6 digit pincode"),
}
NOT_GIVEN = ("not given", "nahi diya", "नहीं दिया", "தரப்படவில்லை", "kudukkala")
OPENING = {"ADDRESS_ISSUE": "open_address", "CUSTOMER_REFUSED": "open_refused",
           "COD_NOT_READY": "open_cod"}


def render(key: str, lang: str, **values) -> str:
    i = LANGS.index(lang)
    if "slot" in values:
        values["slot"] = SLOTS[values["slot"]][i]
    if values.get("landmark") == "":
        values["landmark"] = NOT_GIVEN[i]
    if isinstance(values.get("missing"), list):
        values["missing"] = ", ".join(MISSING[m][i] for m in values["missing"])
    return T[key][i].format(**values)


def show_date(day) -> str:
    return day.strftime("%d %b (%a)")
