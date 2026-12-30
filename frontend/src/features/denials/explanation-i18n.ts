// Labels around a denial explanation in English, Telugu and Hindi. The explanation itself, its headings and the
// suggested questions come from the backend; quotes from documents are never translated.
import type { DenialExplanation, ExplanationBasis, Language } from "../../types/api";
import type { BadgeTone } from "../../components/ui";

type Meta = { label: string; tone: BadgeTone; icon: string };
interface Texts {
  title: string; intro: string; explain: string; writing: string; language: string; shortly: string; reason: string;
  original: string; sources: string; sourceCount: (n: number) => string; page: (n: number) => string; showPage: string; hidePage: string;
  pageLoading: string; pageUnreadable: string; notOnPage: string; version: string; section: string; fromRecord: string; noPages: string;
  changed: string; update: string; checks: string; checked: (n: number, found: number, records: number) => string; removed: string;
  model: string; modelDown: string; askTitle: string; askLabel: string; askHint: string; send: string; thinking: string; noQuestions: string; you: string;
  answer: string; person: string; personTitle: string; personText: string; personNote: string; personShare: string; personSend: string;
  personOpen: (n: string) => string; personAlready: (n: string) => string; cancelled: string;
  basis: Record<ExplanationBasis, string>;
  status: Record<DenialExplanation["status"], string>;
  review: Record<DenialExplanation["human_review"], string>;
}

export const EXPLANATION_TEXT: Record<Language, Texts> = {
  en: {
    title: "What this notice means", intro: "Explained only from your notice, your plan's documents and your own records. It doesn't decide whether the denial is right.",
    explain: "Explain this notice", writing: "Checking the evidence and writing the explanation…", language: "Language", shortly: "In short",
    reason: "Reason as written in the notice", original: "Original wording", sources: "Sources", sourceCount: (n) => `Sources (${n})`, page: (n) => `page ${n}`,
    showPage: "Show this page of the document", hidePage: "Hide the page", pageLoading: "Opening the page…",
    pageUnreadable: "This page has no text that can be shown. Download the original to see it.", notOnPage: "The quoted words couldn't be marked on this page.",
    version: "version", section: "Section", fromRecord: "Your plan record", noPages: "this document has no page numbers",
    changed: "Something changed since this was written, for example a corrected detail or a plan document.", update: "Update the explanation",
    checks: "How this was checked", checked: (n, found, records) => `${n} statements were compared with their sources. ${found} quoted passages were found again in the documents${records ? `, and ${records} come from your records` : ""}. These are automatic checks and can miss mistakes.`,
    removed: "One or more statements didn't pass and were left out.", model: "A language model reworded some sentences. Each one was checked against the original.",
    modelDown: "The language model wasn't available or its wording didn't pass, so standard wording is shown.",
    askTitle: "Ask about this notice", askLabel: "Your question", askHint: "For example: why was it denied?", send: "Ask", thinking: "Looking in your notice and plan documents…",
    noQuestions: "Pick a question or write your own.", you: "You asked", answer: "Answer", person: "Send to a support person", personTitle: "Send this to a support person?",
    personText: "This opens a support case. The assigned support agent can see the notice, what was read from it and this explanation. Nothing is sent to the insurer, and no appeal is filed.",
    personNote: "What should they know? (optional)", personShare: "Also share my questions and the answers", personSend: "Send request",
    personOpen: (n) => `Support case ${n} was created.`, personAlready: (n) => `Support case ${n} is already open for this notice.`, cancelled: "Cancel",
    basis: { NOTICE: "Stated in the notice", POLICY: "Stated in a plan document", RECORD: "From your plan record", INFERRED: "Worked out from several sources, not the insurer's words", UNAVAILABLE: "Not available", NEEDS_VERIFICATION: "Needs checking", GUIDANCE: "General guidance" },
    status: { READY: "Evidence found", LIMITED: "Some evidence is missing", NEEDS_REVIEW: "Needs a person's check" },
    review: { NOT_NEEDED: "No review needed", RECOMMENDED: "Review by a person recommended", REQUESTED: "A person was asked to review" },
  },
  te: {
    title: "ఈ నోటీసు అర్థం ఏమిటి", intro: "మీ నోటీసు, ప్లాన్ పత్రాలు, మీ రికార్డుల ఆధారంగా మాత్రమే వివరించాము. తిరస్కరణ సరైనదా కాదా అని ఇది నిర్ణయించదు.",
    explain: "ఈ నోటీసును వివరించండి", writing: "ఆధారాలు చూసి వివరణ రాస్తున్నాము…", language: "భాష", shortly: "క్లుప్తంగా",
    reason: "నోటీసులో రాసిన కారణం", original: "అసలు పదాలు", sources: "మూలాలు", sourceCount: (n) => `మూలాలు (${n})`, page: (n) => `పేజీ ${n}`,
    showPage: "పత్రంలోని ఈ పేజీని చూపించు", hidePage: "పేజీని దాచు", pageLoading: "పేజీ తెరుస్తున్నాము…",
    pageUnreadable: "ఈ పేజీలో చూపించగల వచనం లేదు. చూడటానికి అసలు పత్రాన్ని డౌన్‌లోడ్ చేయండి.", notOnPage: "ఈ పేజీలో ఆ పదాలను గుర్తించలేకపోయాము.",
    version: "వెర్షన్", section: "విభాగం", fromRecord: "మీ ప్లాన్ రికార్డు", noPages: "ఈ పత్రానికి పేజీ సంఖ్యలు లేవు",
    changed: "ఇది రాసిన తర్వాత ఏదో మారింది. ఉదాహరణకు, సరిచేసిన వివరం లేదా ప్లాన్ పత్రం.", update: "వివరణను తాజా చేయండి",
    checks: "దీన్ని ఎలా సరిచూశాము", checked: (n, found, records) => `${n} వాక్యాలను వాటి మూలాలతో పోల్చాము. ${found} ఉల్లేఖనలు పత్రాల్లో మళ్లీ దొరికాయి${records ? `, ${records} మీ రికార్డుల నుండి వచ్చాయి` : ""}. ఇవి ఆటోమేటిక్ తనిఖీలు, తప్పులు మిగిలి ఉండవచ్చు.`,
    removed: "కొన్ని వాక్యాలు తనిఖీ దాటలేదు, అందుకే తీసివేశాము.", model: "కొన్ని వాక్యాలను భాషా మోడల్ మార్చి రాసింది. ప్రతి వాక్యాన్ని అసలుతో పోల్చాము.",
    modelDown: "భాషా మోడల్ అందుబాటులో లేదు లేదా దాని పదాలు తనిఖీ దాటలేదు. అందుకే ప్రామాణిక పదాలు చూపిస్తున్నాము.",
    askTitle: "ఈ నోటీసు గురించి అడగండి", askLabel: "మీ ప్రశ్న", askHint: "ఉదాహరణకు: ఎందుకు తిరస్కరించారు?", send: "అడగండి", thinking: "మీ నోటీసు, ప్లాన్ పత్రాలు చూస్తున్నాము…",
    noQuestions: "ఒక ప్రశ్నను ఎంచుకోండి లేదా మీరే రాయండి.", you: "మీరు అడిగినది", answer: "సమాధానం", person: "సపోర్ట్ ప్రతినిధికి పంపండి", personTitle: "దీన్ని సపోర్ట్ ప్రతినిధికి పంపాలా?",
    personText: "ఇది సపోర్ట్ కేసును తెరుస్తుంది. కేటాయించిన ప్రతినిధి నోటీసును, అందులో చదివిన వివరాలను, ఈ వివరణను చూడగలరు. ఇన్సూరెన్స్ సంస్థకు ఏదీ పంపము, అప్పీల్ దాఖలు చేయము.",
    personNote: "వారు ఏమి తెలుసుకోవాలి? (ఐచ్ఛికం)", personShare: "నా ప్రశ్నలు, సమాధానాలు కూడా పంపండి", personSend: "అభ్యర్థన పంపండి",
    personOpen: (n) => `సపోర్ట్ కేసు ${n} సృష్టించబడింది.`, personAlready: (n) => `ఈ నోటీసుకు సపోర్ట్ కేసు ${n} ఇప్పటికే తెరిచి ఉంది.`, cancelled: "రద్దు",
    basis: { NOTICE: "నోటీసులో ఉంది", POLICY: "ప్లాన్ పత్రంలో ఉంది", RECORD: "మీ ప్లాన్ రికార్డు నుండి", INFERRED: "పలు మూలాల నుండి గ్రహించినది, ఇన్సూరెన్స్ సంస్థ మాటలు కావు", UNAVAILABLE: "అందుబాటులో లేదు", NEEDS_VERIFICATION: "సరిచూడాలి", GUIDANCE: "సాధారణ సూచన" },
    status: { READY: "ఆధారాలు దొరికాయి", LIMITED: "కొన్ని ఆధారాలు లేవు", NEEDS_REVIEW: "ఒక వ్యక్తి సరిచూడాలి" },
    review: { NOT_NEEDED: "సమీక్ష అవసరం లేదు", RECOMMENDED: "ఒక వ్యక్తి సమీక్ష మంచిది", REQUESTED: "సమీక్ష కోసం ఒక వ్యక్తిని కోరారు" },
  },
  hi: {
    title: "इस नोटिस का मतलब", intro: "यह सिर्फ़ आपके नोटिस, प्लान के दस्तावेज़ों और आपके रिकॉर्ड से समझाया गया है। यह तय नहीं करता कि अस्वीकृति सही है या नहीं।",
    explain: "यह नोटिस समझाएँ", writing: "सबूत देखकर जवाब लिखा जा रहा है…", language: "भाषा", shortly: "संक्षेप में",
    reason: "नोटिस में लिखा कारण", original: "मूल शब्द", sources: "स्रोत", sourceCount: (n) => `स्रोत (${n})`, page: (n) => `पेज ${n}`,
    showPage: "दस्तावेज़ का यह पेज दिखाएँ", hidePage: "पेज छिपाएँ", pageLoading: "पेज खुल रहा है…",
    pageUnreadable: "इस पेज पर दिखाने लायक टेक्स्ट नहीं है। देखने के लिए मूल दस्तावेज़ डाउनलोड करें।", notOnPage: "इस पेज पर वे शब्द चिह्नित नहीं हो सके।",
    version: "संस्करण", section: "भाग", fromRecord: "आपका प्लान रिकॉर्ड", noPages: "इस दस्तावेज़ में पेज नंबर नहीं हैं",
    changed: "इसके लिखे जाने के बाद कुछ बदला है, जैसे कोई सुधारी गई जानकारी या प्लान का दस्तावेज़।", update: "जानकारी अपडेट करें",
    checks: "इसकी जाँच कैसे हुई", checked: (n, found, records) => `${n} वाक्यों का उनके स्रोतों से मिलान किया गया। ${found} उद्धरण दस्तावेज़ों में दोबारा मिले${records ? `, और ${records} आपके रिकॉर्ड से हैं` : ""}। ये अपने-आप होने वाली जाँचें हैं और इनसे ग़लती छूट सकती है।`,
    removed: "कुछ वाक्य जाँच में सफल नहीं हुए, इसलिए हटा दिए गए।", model: "कुछ वाक्य भाषा मॉडल ने दोबारा लिखे। हर वाक्य का मूल से मिलान किया गया।",
    modelDown: "भाषा मॉडल उपलब्ध नहीं था या उसके शब्द जाँच में सफल नहीं हुए, इसलिए मानक शब्द दिखाए गए हैं।",
    askTitle: "इस नोटिस के बारे में पूछें", askLabel: "आपका सवाल", askHint: "जैसे: इसे क्यों अस्वीकार किया गया?", send: "पूछें", thinking: "आपका नोटिस और प्लान के दस्तावेज़ देखे जा रहे हैं…",
    noQuestions: "कोई सवाल चुनें या अपना लिखें।", you: "आपने पूछा", answer: "जवाब", person: "सपोर्ट प्रतिनिधि को भेजें", personTitle: "इसे सपोर्ट प्रतिनिधि को भेजें?",
    personText: "इससे एक सपोर्ट केस खुलता है। नियुक्त प्रतिनिधि नोटिस, उससे पढ़ी गई जानकारी और यह विवरण देख सकते हैं। बीमा कंपनी को कुछ नहीं भेजा जाता और कोई अपील दाखिल नहीं होती।",
    personNote: "उन्हें क्या पता होना चाहिए? (वैकल्पिक)", personShare: "मेरे सवाल और जवाब भी भेजें", personSend: "अनुरोध भेजें",
    personOpen: (n) => `सपोर्ट केस ${n} बनाया गया।`, personAlready: (n) => `इस नोटिस के लिए सपोर्ट केस ${n} पहले से खुला है।`, cancelled: "रद्द करें",
    basis: { NOTICE: "नोटिस में लिखा है", POLICY: "प्लान के दस्तावेज़ में लिखा है", RECORD: "आपके प्लान रिकॉर्ड से", INFERRED: "कई स्रोतों से निकाला गया, बीमा कंपनी के शब्द नहीं", UNAVAILABLE: "उपलब्ध नहीं", NEEDS_VERIFICATION: "जाँच ज़रूरी", GUIDANCE: "सामान्य सलाह" },
    status: { READY: "सबूत मिले", LIMITED: "कुछ सबूत नहीं मिले", NEEDS_REVIEW: "किसी व्यक्ति की जाँच ज़रूरी" },
    review: { NOT_NEEDED: "समीक्षा ज़रूरी नहीं", RECOMMENDED: "किसी व्यक्ति से समीक्षा की सलाह", REQUESTED: "समीक्षा के लिए कहा गया है" },
  },
};

const STATUS_LOOK: Record<DenialExplanation["status"], Omit<Meta, "label">> = {
  READY: { tone: "success", icon: "✔" }, LIMITED: { tone: "warning", icon: "⚠" }, NEEDS_REVIEW: { tone: "warning", icon: "⚠" },
};
export const statusMeta = (s: DenialExplanation["status"], lang: Language): Meta => ({ label: EXPLANATION_TEXT[lang].status[s], ...STATUS_LOOK[s] });
export const reviewMeta = (r: DenialExplanation["human_review"], lang: Language): Meta => ({
  label: EXPLANATION_TEXT[lang].review[r], tone: r === "NOT_NEEDED" ? "neutral" : "info", icon: r === "NOT_NEEDED" ? "–" : "👤",
});
