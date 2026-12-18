"""Bilingual UI strings (English + Urdu). Medicine names, doses and numbers always stay in English / Latin digits."""
from __future__ import annotations

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "app_name": "MediFact AI",
        "tagline": "Your Medical History. Your Medication. Your Health Journey.",
        "value_1": "Turn paper prescriptions and lab reports into one organised, private health record.",
        "value_2": "Verified medicine schedules, reminders and adherence tracking.",
        "value_3": "Ask questions about your own records — in English or Urdu.",
        "login": "Log in", "register": "Create account", "email": "Email", "password": "Password",
        "full_name": "Full name", "confirm_password": "Confirm password", "load_demo": "Load demo patient",
        "demo_hint": "Explore with synthetic data — Ayesha Khan, no real patient information.",
        "logout": "Log out", "language": "Language",
        "nav_dashboard": "Dashboard", "nav_prescriptions": "Prescriptions", "nav_medications": "Medications",
        "nav_labs": "Lab Reports", "nav_timeline": "Health Timeline", "nav_assistant": "AI Assistant",
        "nav_summary": "Doctor Summary", "nav_profile": "Profile & Security",
        "demo_mode": "Demo mode: AI responses are simulated",
        "good_morning": "Good morning", "good_afternoon": "Good afternoon", "good_evening": "Good evening",
        "active_medicines": "Active medicines", "todays_doses": "Today's doses", "adherence_7": "7-day adherence",
        "last_lab": "Last lab report", "doses_today_title": "Today's doses", "needs_attention": "Needs your attention",
        "recent_activity": "Recent activity", "quick_actions": "Quick actions",
        "upload_rx": "Upload prescription", "upload_lab": "Upload lab report", "ask_assistant": "Ask assistant",
        "generate_summary": "Generate summary",
        "taken": "Taken", "missed": "Missed", "skipped": "Skipped", "pending": "Pending", "overdue": "Overdue",
        "no_doses_today": "No doses scheduled today.",
        "nothing_needs_attention": "All clear — nothing needs your attention.",
        "rx_title": "Prescriptions", "rx_sub": "Upload, verify and keep every prescription in one vault.",
        "upload_label": "Upload a prescription photo (JPG/PNG) or PDF — max 10 MB",
        "step_reading": "Reading document", "step_extracting": "Extracting details", "step_safety": "Safety check",
        "review_title": "Review every field against your paper prescription",
        "verify_checkbox": "I have verified this against my paper prescription",
        "save": "Save", "discard": "Discard", "start_date": "Start reminders from",
        "vault": "Your prescription vault", "manual_entry": "Enter details manually",
        "weak_read": "We couldn't read this clearly. Try a brighter, straight photo, or enter the details manually.",
        "meds_title": "Medications", "meds_sub": "Your verified schedule, reminders and adherence.",
        "weekly": "This week", "clarification": "Needs clarification from your doctor",
        "as_needed": "Take only when needed (as written)", "adherence_chart": "Adherence — last 14 days",
        "download_ics": "Download calendar (.ics)", "enable_notifications": "Enable browser notifications",
        "days_left": "days left",
        "labs_title": "Lab Reports", "labs_sub": "Results exactly as printed on your reports, with trends.",
        "lab_upload_label": "Upload a lab report (PDF/JPG/PNG) — max 10 MB",
        "lab_verify_checkbox": "I have verified these values against my paper lab report",
        "what_is_test": "What is this test?", "trends": "Trends",
        "lab_what_measures": "What it measures:", "lab_why_done": "Why it is usually done:",
        "lab_your_result": "Your result:", "lab_printed_range": "printed range",
        "range_not_on_report": "Not provided on report",
        "lab_info_ur_unavailable": "Urdu explanation of this test is unavailable right now.",
        "lab_general_info": "General information only — please discuss your results with your doctor.",
        "timeline_title": "Health Timeline", "timeline_sub": "Every verified record, newest first.",
        "assistant_title": "AI Assistant", "assistant_sub": "Answers come only from your saved records, with sources.",
        "can_help": "What I can help with", "suggested": "Suggested questions", "ask_placeholder": "Ask about your records…",
        "agent_trace": "Agent trace", "safety_status": "Safety status", "clear_chat": "Clear conversation",
        "reply_language": "Reply language", "auto": "Auto",
        "summary_title": "Doctor Consultation Summary", "summary_sub": "A printable summary to show a new doctor.",
        "generate_pdf": "Generate PDF", "download_pdf": "Download PDF", "preview": "Preview",
        "profile_title": "Profile & Security", "profile_sub": "Your details, reminder times and data controls.",
        "save_profile": "Save profile", "change_password": "Change password", "export_data": "Download my data",
        "delete_account": "Delete my account", "audit_log": "Account activity",
    },
    "ur": {
        "app_name": "میڈی فیکٹ اے آئی",
        "tagline": "آپ کی طبی تاریخ۔ آپ کی دوائیں۔ آپ کا صحت کا سفر۔",
        "value_1": "کاغذی نسخوں اور لیب رپورٹس کو ایک منظم اور محفوظ ریکارڈ میں بدلیں۔",
        "value_2": "تصدیق شدہ دوائیوں کا شیڈول، یاد دہانیاں اور باقاعدگی کا ریکارڈ۔",
        "value_3": "اپنے ریکارڈ کے بارے میں سوال پوچھیں — انگریزی یا اردو میں۔",
        "login": "لاگ اِن", "register": "اکاؤنٹ بنائیں", "email": "ای میل", "password": "پاس ورڈ",
        "full_name": "پورا نام", "confirm_password": "پاس ورڈ دوبارہ", "load_demo": "ڈیمو مریض کھولیں",
        "demo_hint": "مصنوعی ڈیٹا کے ساتھ دیکھیں — عائشہ خان، کوئی حقیقی مریض نہیں۔",
        "logout": "لاگ آؤٹ", "language": "زبان",
        "nav_dashboard": "ڈیش بورڈ", "nav_prescriptions": "نسخے", "nav_medications": "دوائیں",
        "nav_labs": "لیب رپورٹس", "nav_timeline": "صحت کی ٹائم لائن", "nav_assistant": "اے آئی معاون",
        "nav_summary": "ڈاکٹر کے لیے خلاصہ", "nav_profile": "پروفائل اور سیکیورٹی",
        "demo_mode": "ڈیمو موڈ: اے آئی کے جوابات مصنوعی ہیں",
        "good_morning": "صبح بخیر", "good_afternoon": "سلام", "good_evening": "شام بخیر",
        "active_medicines": "جاری دوائیں", "todays_doses": "آج کی خوراکیں", "adherence_7": "7 دن کی باقاعدگی",
        "last_lab": "آخری لیب رپورٹ", "doses_today_title": "آج کی خوراکیں", "needs_attention": "توجہ طلب",
        "recent_activity": "حالیہ سرگرمی", "quick_actions": "فوری اقدامات",
        "upload_rx": "نسخہ اپ لوڈ کریں", "upload_lab": "لیب رپورٹ اپ لوڈ کریں", "ask_assistant": "معاون سے پوچھیں",
        "generate_summary": "خلاصہ بنائیں",
        "taken": "لے لی", "missed": "رہ گئی", "skipped": "چھوڑ دی", "pending": "باقی", "overdue": "تاخیر",
        "no_doses_today": "آج کوئی خوراک شیڈول نہیں۔",
        "nothing_needs_attention": "سب ٹھیک ہے — کوئی چیز توجہ طلب نہیں۔",
        "rx_title": "نسخے", "rx_sub": "ہر نسخہ اپ لوڈ کریں، تصدیق کریں اور ایک جگہ محفوظ رکھیں۔",
        "upload_label": "نسخے کی تصویر (JPG/PNG) یا PDF اپ لوڈ کریں — زیادہ سے زیادہ 10 MB",
        "step_reading": "دستاویز پڑھی جا رہی ہے", "step_extracting": "تفصیلات نکالی جا رہی ہیں", "step_safety": "حفاظتی جانچ",
        "review_title": "ہر خانے کو اپنے کاغذی نسخے سے ملا کر دیکھیں",
        "verify_checkbox": "میں نے اسے اپنے کاغذی نسخے سے ملا کر تصدیق کر لی ہے",
        "save": "محفوظ کریں", "discard": "منسوخ کریں", "start_date": "یاد دہانیاں اس تاریخ سے",
        "vault": "آپ کے نسخوں کا خزانہ", "manual_entry": "تفصیلات خود درج کریں",
        "weak_read": "ہم اسے صاف نہیں پڑھ سکے۔ روشن اور سیدھی تصویر لیں، یا تفصیلات خود درج کریں۔",
        "meds_title": "دوائیں", "meds_sub": "آپ کا تصدیق شدہ شیڈول، یاد دہانیاں اور باقاعدگی۔",
        "weekly": "اس ہفتے", "clarification": "ڈاکٹر سے وضاحت درکار ہے",
        "as_needed": "صرف ضرورت کے وقت لیں (جیسا لکھا ہے)", "adherence_chart": "باقاعدگی — پچھلے 14 دن",
        "download_ics": "کیلنڈر ڈاؤن لوڈ کریں (.ics)", "enable_notifications": "براؤزر نوٹیفیکیشن فعال کریں",
        "days_left": "دن باقی",
        "labs_title": "لیب رپورٹس", "labs_sub": "نتائج بالکل ویسے جیسے رپورٹ پر چھپے ہیں، رجحانات کے ساتھ۔",
        "lab_upload_label": "لیب رپورٹ اپ لوڈ کریں (PDF/JPG/PNG) — زیادہ سے زیادہ 10 MB",
        "lab_verify_checkbox": "میں نے یہ ویلیوز اپنی کاغذی رپورٹ سے ملا کر تصدیق کر لی ہیں",
        "what_is_test": "یہ ٹیسٹ کیا ہے؟", "trends": "رجحانات",
        "lab_what_measures": "یہ کیا ناپتا ہے:", "lab_why_done": "یہ عام طور پر کیوں کیا جاتا ہے:",
        "lab_your_result": "آپ کا نتیجہ:", "lab_printed_range": "چھپی ہوئی رینج",
        "range_not_on_report": "رپورٹ پر درج نہیں",
        "lab_info_ur_unavailable": "اس ٹیسٹ کی اردو وضاحت اس وقت دستیاب نہیں ہے۔",
        "lab_general_info": "صرف عمومی معلومات — براہ کرم اپنے نتائج پر اپنے ڈاکٹر سے بات کریں۔",
        "timeline_title": "صحت کی ٹائم لائن", "timeline_sub": "ہر تصدیق شدہ ریکارڈ، تازہ ترین پہلے۔",
        "assistant_title": "اے آئی معاون", "assistant_sub": "جوابات صرف آپ کے محفوظ ریکارڈ سے، حوالوں کے ساتھ۔",
        "can_help": "میں کس چیز میں مدد کر سکتا ہوں", "suggested": "تجویز کردہ سوالات",
        "ask_placeholder": "اپنے ریکارڈ کے بارے میں پوچھیں…",
        "agent_trace": "ایجنٹ ٹریس", "safety_status": "حفاظتی حیثیت", "clear_chat": "گفتگو صاف کریں",
        "reply_language": "جواب کی زبان", "auto": "خودکار",
        "summary_title": "ڈاکٹر کے لیے خلاصہ", "summary_sub": "نئے ڈاکٹر کو دکھانے کے لیے پرنٹ ہونے والا خلاصہ۔",
        "generate_pdf": "PDF بنائیں", "download_pdf": "PDF ڈاؤن لوڈ کریں", "preview": "پیش منظر",
        "profile_title": "پروفائل اور سیکیورٹی", "profile_sub": "آپ کی تفصیلات، یاد دہانی کے اوقات اور ڈیٹا کنٹرول۔",
        "save_profile": "پروفائل محفوظ کریں", "change_password": "پاس ورڈ تبدیل کریں", "export_data": "میرا ڈیٹا ڈاؤن لوڈ کریں",
        "delete_account": "میرا اکاؤنٹ حذف کریں", "audit_log": "اکاؤنٹ کی سرگرمی",
    },
}

PDF_HEADINGS = {
    "patient": ("Patient details", "مریض کی تفصیلات"),
    "active": ("Active medications", "جاری دوائیں"),
    "clarify": ("Medicines needing clarification", "وضاحت طلب دوائیں"),
    "adherence": ("Adherence (last 30 days)", "باقاعدگی (پچھلے 30 دن)"),
    "labs": ("Recent lab results", "حالیہ لیب نتائج"),
    "timeline": ("Medical history timeline", "طبی تاریخ"),
}


def get_lang() -> str:
    try:
        import streamlit as st

        return st.session_state.get("lang", "en")
    except Exception:
        return "en"


def t(key: str, lang: str | None = None) -> str:
    lang = lang or get_lang()
    return STRINGS.get(lang, STRINGS["en"]).get(key) or STRINGS["en"].get(key, key)


def rtl(html: str) -> str:
    return f'<div dir="rtl" class="urdu">{html}</div>'


def missing_keys() -> dict[str, list[str]]:
    en, ur = set(STRINGS["en"]), set(STRINGS["ur"])
    return {"missing_in_ur": sorted(en - ur), "missing_in_en": sorted(ur - en)}
