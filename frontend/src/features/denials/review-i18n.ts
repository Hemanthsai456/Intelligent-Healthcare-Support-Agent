// What people found about a notice, in English, Telugu and Hindi. The words a reviewer wrote and quotes from the notice
// are shown as they are.
import type { Language } from "../../types/api";

interface Texts {
  title: string; intro: string; written: (who: string, when: string) => string; label: string; older: string; unconfirmed: string;
  asked: string; askedBy: (who: string, when: string) => string; answer: string; answerLink: string; document: string; information: string;
  findings: string; corrected: string; confirmed: string; absent: string; read: string; reviewer: string; why: string;
  page: (n: number) => string; notMachine: string; unchanged: string;
}

export const REVIEW_TEXT: Record<Language, Texts> = {
  en: {
    title: "Checked by a person", intro: "A support agent looked at this notice. They can explain it and correct what was read. They can't change the insurer's decision.",
    label: "Written by a person", written: (who, when) => `${who}, ${when}`, older: "Written before the document was read again.",
    unconfirmed: "Includes details that aren't in your notice. The agent confirmed them.",
    asked: "The support agent needs something from you", askedBy: (who, when) => `Asked by ${who}, ${when}`, answer: "Add the answer as a note in your support case.",
    answerLink: "Open the support case", document: "Document", information: "Information",
    findings: "Details the agent checked", corrected: "Corrected", confirmed: "Checked", absent: "Not in the notice", read: "Read from the notice", reviewer: "Agent's value", why: "Why",
    page: (n) => `page ${n}`, notMachine: "read by the agent; the page can't be checked automatically", unchanged: "The original document and what was read from it stay as they were.",
  },
  te: {
    title: "ఒక వ్యక్తి చూశారు", intro: "సపోర్ట్ ఏజెంట్ ఈ నోటీసును చూశారు. వారు దాన్ని వివరించగలరు, చదివిన వివరాలను సరిచేయగలరు. బీమా సంస్థ నిర్ణయాన్ని మార్చలేరు.",
    label: "ఒక వ్యక్తి రాసినది", written: (who, when) => `${who}, ${when}`, older: "పత్రాన్ని మళ్లీ చదవడానికి ముందు రాసినది.",
    unconfirmed: "మీ నోటీసులో లేని వివరాలు ఇందులో ఉన్నాయి. వాటిని ఏజెంట్ నిర్ధారించారు.",
    asked: "సపోర్ట్ ఏజెంట్‌కు మీ నుండి కొంత సమాచారం కావాలి", askedBy: (who, when) => `అడిగినవారు ${who}, ${when}`, answer: "మీ సపోర్ట్ కేసులో జవాబును నోట్‌గా రాయండి.",
    answerLink: "సపోర్ట్ కేసు తెరవండి", document: "పత్రం", information: "సమాచారం",
    findings: "ఏజెంట్ చూసిన వివరాలు", corrected: "సరిచేశారు", confirmed: "సరిచూశారు", absent: "నోటీసులో లేదు", read: "నోటీసు నుండి చదివినది", reviewer: "ఏజెంట్ ఇచ్చిన విలువ", why: "ఎందుకు",
    page: (n) => `పేజీ ${n}`, notMachine: "ఏజెంట్ చదివారు; ఈ పేజీని ఆటోమేటిక్‌గా సరిచూడలేము", unchanged: "అసలు పత్రం, దాని నుండి చదివిన వివరాలు మారలేదు.",
  },
  hi: {
    title: "एक व्यक्ति ने जाँचा", intro: "सपोर्ट एजेंट ने यह नोटिस देखा है। वे इसे समझा सकते हैं और पढ़ी गई जानकारी ठीक कर सकते हैं। वे बीमा कंपनी का फ़ैसला नहीं बदल सकते।",
    label: "एक व्यक्ति ने लिखा", written: (who, when) => `${who}, ${when}`, older: "दस्तावेज़ दोबारा पढ़े जाने से पहले लिखा गया।",
    unconfirmed: "इसमें ऐसी जानकारी है जो आपके नोटिस में नहीं है। एजेंट ने उसकी पुष्टि की है।",
    asked: "सपोर्ट एजेंट को आपसे कुछ चाहिए", askedBy: (who, when) => `${who} ने पूछा, ${when}`, answer: "अपने सपोर्ट केस में जवाब नोट के रूप में लिखें।",
    answerLink: "सपोर्ट केस खोलें", document: "दस्तावेज़", information: "जानकारी",
    findings: "एजेंट ने जो जानकारी जाँची", corrected: "ठीक किया", confirmed: "जाँचा", absent: "नोटिस में नहीं है", read: "नोटिस से पढ़ा गया", reviewer: "एजेंट का मान", why: "क्यों",
    page: (n) => `पेज ${n}`, notMachine: "एजेंट ने पढ़ा; इस पेज की अपने-आप जाँच नहीं हो सकती", unchanged: "मूल दस्तावेज़ और उससे पढ़ी गई जानकारी वैसी ही है।",
  },
};
