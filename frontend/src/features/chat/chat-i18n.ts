// Assistant screen wording in English, Telugu and Hindi. The rest of the portal stays in English.
// Quick actions send ordinary questions through the normal chat path, so no answer is written here.

import type { Language, Role } from "../../types/api";

/** Every role that has the assistant. The claims processor has none (no chat:use permission). */
export type ChatRole = Exclude<Role, "CLAIMS_PROCESSOR">;

export const ANSWER_LANGUAGES: { code: Language; name: string; action: string }[] = [
  { code: "en", name: "English", action: "Show in English" },
  { code: "te", name: "తెలుగు", action: "తెలుగులో చూపించు" },
  { code: "hi", name: "हिन्दी", action: "हिन्दी में दिखाएँ" },
];

export const WELCOME: Record<ChatRole, Record<Language, string>> = {
  MEMBER: {
    en: "Hello! Welcome to your healthcare support portal. I'm your virtual healthcare assistant. I can help you understand your health plan, check claim information, find required documents, and answer your questions.\n\nHow can I help you today?",
    te: "నమస్కారం! మీ హెల్త్‌కేర్ సపోర్ట్ పోర్టల్‌కు స్వాగతం. మీ హెల్త్ ప్లాన్, క్లెయిమ్ వివరాలు, అవసరమైన డాక్యుమెంట్లు మరియు ఇతర సందేహాల గురించి తెలుసుకోవడానికి నేను సహాయం చేస్తాను.\n\nఈరోజు మీకు ఎలా సహాయం చేయగలను?",
    hi: "नमस्ते! आपके हेल्थकेयर सपोर्ट पोर्टल में आपका स्वागत है। मैं आपकी हेल्थ प्लान, क्लेम की जानकारी, ज़रूरी दस्तावेज़ और अन्य सवालों को समझने में मदद कर सकता हूँ।\n\nआज मैं आपकी कैसे सहायता कर सकता हूँ?",
  },
  PROVIDER: {
    en: "Hello! I'm your provider assistant. I can help with prior authorization paperwork, plan benefits and the documents you've uploaded.\n\nWhat do you need today?",
    te: "నమస్కారం! నేను మీ ప్రొవైడర్ అసిస్టెంట్. ప్రియర్ ఆథరైజేషన్ పత్రాలు, ప్లాన్ ప్రయోజనాలు, మీరు అప్‌లోడ్ చేసిన డాక్యుమెంట్ల విషయంలో సహాయం చేస్తాను.\n\nఈరోజు మీకు ఏమి కావాలి?",
    hi: "नमस्ते! मैं आपका प्रोवाइडर असिस्टेंट हूँ। मैं प्रायर ऑथराइज़ेशन के काग़ज़ात, प्लान के लाभ और आपके अपलोड किए दस्तावेज़ों में मदद कर सकता हूँ।\n\nआज आपको क्या चाहिए?",
  },
  SUPPORT_AGENT: {
    en: "Hello! I'm your support assistant. I can help with support procedures, plan details and what the documents say.\n\nWhat do you need to look up?",
    te: "నమస్కారం! నేను మీ సపోర్ట్ అసిస్టెంట్. సపోర్ట్ విధానాలు, ప్లాన్ వివరాలు, డాక్యుమెంట్ల సమాచారం విషయంలో సహాయం చేస్తాను.\n\nమీరు ఏమి చూడాలనుకుంటున్నారు?",
    hi: "नमस्ते! मैं आपका सपोर्ट असिस्टेंट हूँ। मैं सपोर्ट प्रक्रियाओं, प्लान की जानकारी और दस्तावेज़ों में मदद कर सकता हूँ।\n\nआप क्या देखना चाहते हैं?",
  },
  ADMIN: {
    en: "Hello! I can answer questions about plans and documents. Numbers and logs are on the Admin dashboard, and accounts are on the Users screen.\n\nWhat would you like to do?",
    te: "నమస్కారం! ప్లాన్లు, డాక్యుమెంట్ల గురించి సమాధానం ఇవ్వగలను. గణాంకాలు, లాగ్‌లు Admin dashboard లో, ఖాతాలు Users స్క్రీన్‌లో ఉన్నాయి.\n\nమీరు ఏమి చేయాలనుకుంటున్నారు?",
    hi: "नमस्ते! मैं प्लान और दस्तावेज़ों के सवालों के जवाब दे सकता हूँ। आँकड़े और लॉग Admin dashboard पर हैं, और खाते Users स्क्रीन पर हैं।\n\nआप क्या करना चाहते हैं?",
  },
};

export interface QuickAction {
  id: string;
  label: Record<Language, string>;
  message?: string; // sent to the assistant
  path?: string; // or opens a screen
}

const PLAN_BENEFITS: QuickAction = { id: "plan", message: "Show benefits for SYN-PLAN-GOLD-01", label: { en: "Gold Plan Benefits", te: "గోల్డ్ ప్లాన్ ప్రయోజనాలు", hi: "गोल्ड प्लान के लाभ" } };
const DOCUMENTS: QuickAction = { id: "documents", message: "Which documents do I need?", label: { en: "Required Documents", te: "అవసరమైన డాక్యుమెంట్లు", hi: "ज़रूरी दस्तावेज़" } };
const AUTHORIZATION: QuickAction = { id: "authorization", message: "How does prior authorization work?", label: { en: "Authorization Process", te: "అనుమతి ప్రక్రియ", hi: "अनुमति की प्रक्रिया" } };
const UPLOAD: QuickAction = { id: "upload", path: "/documents", label: { en: "Upload Medical Documents", te: "వైద్య డాక్యుమెంట్లు అప్‌లోడ్ చేయాలి", hi: "मेडिकल दस्तावेज़ अपलोड करें" } };
const PERSON: QuickAction = { id: "person", message: "I want to talk to a person", label: { en: "Talk to a Support Representative", te: "సపోర్ట్ ప్రతినిధితో మాట్లాడాలి", hi: "सपोर्ट प्रतिनिधि से बात करें" } };
const APPEALS: QuickAction = { id: "appeals", message: "How do I appeal a denied claim?", label: { en: "How Claim Appeals Work", te: "క్లెయిమ్ అప్పీల్ ఎలా పనిచేస్తుంది", hi: "क्लेम अपील कैसे होती है" } };

export const QUICK_ACTIONS: Record<ChatRole, QuickAction[]> = {
  MEMBER: [
    { id: "benefits", message: "Show my plan benefits", label: { en: "Understand My Health Benefits", te: "నా హెల్త్ ప్రయోజనాలు తెలుసుకోవాలి", hi: "मेरे हेल्थ लाभ समझें" } },
    { id: "claims", message: "Show my claims", label: { en: "Check My Claim Status", te: "నా క్లెయిమ్ స్థితి చూడాలి", hi: "मेरे क्लेम की स्थिति देखें" } },
    DOCUMENTS,
    AUTHORIZATION,
    UPLOAD,
    { id: "request", message: "Please create a support case", label: { en: "Create a Support Request", te: "సపోర్ట్ రిక్వెస్ట్ సృష్టించాలి", hi: "सपोर्ट रिक्वेस्ट बनाएँ" } },
    PERSON,
  ],
  PROVIDER: [
    { id: "readiness", path: "/readiness", label: { en: "Check Paperwork Readiness", te: "పత్రాలు సిద్ధమా చూడాలి", hi: "काग़ज़ात की तैयारी जाँचें" } },
    DOCUMENTS,
    AUTHORIZATION,
    UPLOAD,
    PLAN_BENEFITS,
    PERSON,
  ],
  SUPPORT_AGENT: [
    { id: "queue", path: "/agent", label: { en: "Open Case Queue", te: "కేస్ క్యూ తెరవాలి", hi: "केस क्यू खोलें" } },
    { id: "escalate", message: "When do I escalate a case?", label: { en: "When to Escalate a Case", te: "కేసును ఎప్పుడు ఎస్కలేట్ చేయాలి", hi: "केस कब एस्केलेट करें" } },
    { id: "first", message: "Which cases do I take first?", label: { en: "Which Cases Come First", te: "ముందుగా ఏ కేసులు తీసుకోవాలి", hi: "पहले कौन से केस लें" } },
    PLAN_BENEFITS,
    APPEALS,
  ],
  ADMIN: [
    { id: "dashboard", path: "/admin", label: { en: "Open Admin Dashboard", te: "అడ్మిన్ డాష్‌బోర్డ్ తెరవాలి", hi: "एडमिन डैशबोर्ड खोलें" } },
    { id: "users", path: "/users", label: { en: "Manage Users", te: "వినియోగదారులను నిర్వహించాలి", hi: "उपयोगकर्ता प्रबंधित करें" } },
    PLAN_BENEFITS,
    APPEALS,
  ],
};

export interface ChatText {
  title: string; description: string; newConversation: string; conversation: string; you: string; assistant: string;
  typing: string; placeholder: string; send: string; composerHelp: string; clearTitle: string; clearConfirm: string;
  clearBody: string; copy: string; copied: string; answerTools: string; toolFailed: string; partlyEnglish: string;
  languageLabel: string; why: string; workflow: { title: string; confidence: string; missing: string; next: string; plan: string; stopped: string };
}

export const CHAT_TEXT: Record<Language, ChatText> = {
  en: {
    title: "Assistant", description: "Your first stop for help with your plan, claims, documents and support. Answers show their sources.",
    newConversation: "New conversation", conversation: "Conversation", you: "You", assistant: "Assistant", typing: "The assistant is working on your answer…",
    placeholder: "Type your question…", send: "Send", composerHelp: "Enter to send · Shift+Enter for a new line",
    clearTitle: "Start a new conversation?", clearConfirm: "Start new", clearBody: "The current conversation is cleared from this screen. It stays available under Recent conversations.",
    copy: "Copy", copied: "Copied", answerTools: "Answer options", toolFailed: "That didn't work. Please try again.",
    partlyEnglish: "Part of this answer is still in English because a translation service isn't available.", languageLabel: "Language",
    why: "Why this answer?",
    workflow: { title: "How this answer was made", confidence: "Routing confidence", missing: "Still missing or unclear", next: "Next steps", plan: "Multi-step plan", stopped: "Stopped early" },
  },
  te: {
    title: "అసిస్టెంట్", description: "మీ ప్లాన్, క్లెయిమ్‌లు, డాక్యుమెంట్లు, సపోర్ట్ విషయంలో సహాయం ఇక్కడ పొందండి.",
    newConversation: "కొత్త సంభాషణ", conversation: "సంభాషణ", you: "మీరు", assistant: "అసిస్టెంట్", typing: "మీ సమాధానం సిద్ధమవుతోంది…",
    placeholder: "మీ ప్రశ్న టైప్ చేయండి…", send: "పంపండి", composerHelp: "పంపడానికి Enter · కొత్త లైన్‌కు Shift+Enter",
    clearTitle: "కొత్త సంభాషణ మొదలుపెట్టాలా?", clearConfirm: "మొదలుపెట్టండి", clearBody: "ప్రస్తుత సంభాషణ ఈ స్క్రీన్ నుండి తొలగించబడుతుంది. ఇది Recent conversations లో అందుబాటులో ఉంటుంది.",
    copy: "కాపీ", copied: "కాపీ అయింది", answerTools: "సమాధాన ఎంపికలు", toolFailed: "అది పని చేయలేదు. దయచేసి మళ్లీ ప్రయత్నించండి.",
    partlyEnglish: "అనువాద సేవ అందుబాటులో లేనందున ఈ సమాధానంలో కొంత భాగం ఇంగ్లీష్‌లోనే ఉంది.", languageLabel: "భాష",
    why: "ఈ సమాధానం ఎందుకు? (వివరాలు ఆంగ్లంలో)",
    workflow: { title: "ఈ సమాధానం ఎలా తయారైంది", confidence: "రూటింగ్ నమ్మకం", missing: "ఇంకా లేనివి లేదా అస్పష్టమైనవి", next: "తదుపరి దశలు", plan: "బహుళ-దశల ప్రణాళిక", stopped: "ముందుగానే ఆగింది" },
  },
  hi: {
    title: "असिस्टेंट", description: "अपने प्लान, क्लेम, दस्तावेज़ और सपोर्ट के लिए यहाँ मदद लें।",
    newConversation: "नई बातचीत", conversation: "बातचीत", you: "आप", assistant: "असिस्टेंट", typing: "आपका जवाब तैयार हो रहा है…",
    placeholder: "अपना सवाल लिखें…", send: "भेजें", composerHelp: "भेजने के लिए Enter · नई लाइन के लिए Shift+Enter",
    clearTitle: "नई बातचीत शुरू करें?", clearConfirm: "शुरू करें", clearBody: "मौजूदा बातचीत इस स्क्रीन से हट जाएगी। यह Recent conversations में उपलब्ध रहेगी।",
    copy: "कॉपी", copied: "कॉपी हो गया", answerTools: "जवाब के विकल्प", toolFailed: "यह नहीं हो सका। कृपया दोबारा कोशिश करें।",
    partlyEnglish: "अनुवाद सेवा उपलब्ध न होने से इस जवाब का कुछ हिस्सा अंग्रेज़ी में है।", languageLabel: "भाषा",
    why: "यह जवाब क्यों? (विवरण अंग्रेज़ी में)",
    workflow: { title: "यह जवाब कैसे बना", confidence: "रूटिंग भरोसा", missing: "अभी भी कमी या अस्पष्ट", next: "अगले कदम", plan: "कई चरणों वाली योजना", stopped: "बीच में रुका" },
  },
};

/** IHSA 2.0 Phase 12: voice input and read-aloud. `{s}` and `{max}` are seconds. */
export interface VoiceText {
  speak: string; stop: string; cancel: string; listening: string; working: string; check: string;
  speakAnswers: string; readAloud: string; stopReading: string;
  errors: Record<"denied" | "no_mic" | "too_short" | "not_understood" | "unavailable" | "failed" | "rate_limited", string>;
}

export const VOICE_TEXT: Record<Language, VoiceText> = {
  en: {
    speak: "Speak", stop: "Stop", cancel: "Cancel", listening: "Listening… {s}s of {max}s", working: "Turning your speech into text…",
    check: "Heard by voice. Check the text, especially names, numbers and IDs, then press Send.",
    speakAnswers: "Read answers aloud", readAloud: "Read aloud", stopReading: "Stop reading",
    errors: {
      denied: "Microphone access is blocked. Allow it in your browser, or type your question.",
      no_mic: "No microphone was found. Please type your question.",
      too_short: "Nothing was heard. Speak a little longer, then press Stop.",
      not_understood: "No words were recognised. Speak clearly and close to the microphone, in English, Hindi or Telugu.",
      unavailable: "Voice input isn't available right now. Please type your question.",
      failed: "Voice input didn't work. Please try again or type your question.",
      rate_limited: "Too many voice messages in a minute. Please wait a moment.",
    },
  },
  te: {
    speak: "మాట్లాడండి", stop: "ఆపండి", cancel: "రద్దు", listening: "వింటోంది… {s}సె / {max}సె", working: "మీ మాటలను టెక్స్ట్‌గా మారుస్తోంది…",
    check: "వాయిస్ ద్వారా విన్నది. పేర్లు, సంఖ్యలు, IDలు సరిగ్గా ఉన్నాయో చూసి, తర్వాత పంపండి నొక్కండి.",
    speakAnswers: "సమాధానాలు చదివి వినిపించు", readAloud: "చదివి వినిపించు", stopReading: "ఆపండి",
    errors: {
      denied: "మైక్రోఫోన్ అనుమతి లేదు. బ్రౌజర్‌లో అనుమతించండి, లేదా ప్రశ్న టైప్ చేయండి.",
      no_mic: "మైక్రోఫోన్ కనిపించలేదు. దయచేసి ప్రశ్న టైప్ చేయండి.",
      too_short: "ఏమీ వినిపించలేదు. కొంచెం ఎక్కువసేపు మాట్లాడి, ఆపండి నొక్కండి.",
      not_understood: "మాటలు గుర్తించలేకపోయాం. మైక్రోఫోన్‌కు దగ్గరగా, స్పష్టంగా ఇంగ్లీష్, హిందీ లేదా తెలుగులో మాట్లాడండి.",
      unavailable: "ప్రస్తుతం వాయిస్ ఇన్‌పుట్ అందుబాటులో లేదు. దయచేసి ప్రశ్న టైప్ చేయండి.",
      failed: "వాయిస్ ఇన్‌పుట్ పని చేయలేదు. మళ్లీ ప్రయత్నించండి లేదా టైప్ చేయండి.",
      rate_limited: "ఒక నిమిషంలో చాలా వాయిస్ సందేశాలు. కొద్దిసేపు ఆగండి.",
    },
  },
  hi: {
    speak: "बोलें", stop: "रोकें", cancel: "रद्द करें", listening: "सुन रहा है… {s} से. / {max} से.", working: "आपकी बात को टेक्स्ट में बदला जा रहा है…",
    check: "आवाज़ से सुना गया। नाम, नंबर और ID जाँच लें, फिर भेजें दबाएँ।",
    speakAnswers: "जवाब पढ़कर सुनाएँ", readAloud: "पढ़कर सुनाएँ", stopReading: "रोकें",
    errors: {
      denied: "माइक्रोफ़ोन की अनुमति नहीं है। ब्राउज़र में अनुमति दें, या सवाल लिखें।",
      no_mic: "कोई माइक्रोफ़ोन नहीं मिला। कृपया सवाल लिखें।",
      too_short: "कुछ सुनाई नहीं दिया। थोड़ा ज़्यादा बोलें, फिर रोकें दबाएँ।",
      not_understood: "कोई शब्द पहचान में नहीं आया। माइक्रोफ़ोन के पास, साफ़ अंग्रेज़ी, हिंदी या तेलुगु में बोलें।",
      unavailable: "अभी आवाज़ से इनपुट उपलब्ध नहीं है। कृपया सवाल लिखें।",
      failed: "आवाज़ से इनपुट नहीं हो सका। दोबारा कोशिश करें या सवाल लिखें।",
      rate_limited: "एक मिनट में बहुत ज़्यादा आवाज़ संदेश। कृपया थोड़ा रुकें।",
    },
  },
};
