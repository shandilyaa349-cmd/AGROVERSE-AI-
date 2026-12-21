import type { Locale } from "./core";
const phrases: Record<string, [string, string]> = {
  "AGROVERSE AI": ["AGROVERSE AI", "AGROVERSE AI"],
  "Agricultural trade workspace": ["कृषि व्यापार कार्यक्षेत्र", "مساحة عمل التجارة الزراعية"],
  "Source with confidence": ["विश्वास के साथ खरीदें", "توريد بثقة"],
  "Home": ["होम", "الرئيسية"], "Marketplace": ["बाज़ार", "السوق"], "ASK AI": ["ASK AI", "ASK AI"],
  "RFQs": ["RFQ", "طلبات العروض"], "More": ["और", "المزيد"], "Search": ["खोजें", "بحث"],
  "Settings": ["सेटिंग्स", "الإعدادات"], "Sign in": ["साइन इन", "تسجيل الدخول"], "Sign out": ["साइन आउट", "تسجيل الخروج"],
  "Orders": ["ऑर्डर", "الطلبات"], "Shipments": ["शिपमेंट", "الشحنات"], "Shortlist": ["शॉर्टलिस्ट", "القائمة المختصرة"],
  "Trade intelligence": ["व्यापार जानकारी", "ذكاء التجارة"], "Notifications": ["सूचनाएँ", "الإشعارات"],
  "Profile": ["प्रोफ़ाइल", "الملف الشخصي"], "Document library": ["दस्तावेज़ पुस्तकालय", "مكتبة المستندات"],
  "Explore marketplace": ["बाज़ार देखें", "استكشف السوق"], "Open ASK AI": ["ASK AI खोलें", "افتح ASK AI"],
  "Welcome back": ["वापसी पर स्वागत है", "مرحباً بعودتك"], "Create your workspace": ["अपना कार्यक्षेत्र बनाएँ", "أنشئ مساحة العمل"],
  "Email": ["ईमेल", "البريد الإلكتروني"], "Password": ["पासवर्ड", "كلمة المرور"],
  "Full name": ["पूरा नाम", "الاسم الكامل"], "Organization name": ["संस्था का नाम", "اسم المؤسسة"],
  "Create account": ["खाता बनाएँ", "إنشاء حساب"], "Show password": ["पासवर्ड दिखाएँ", "إظهار كلمة المرور"],
  "Hide password": ["पासवर्ड छिपाएँ", "إخفاء كلمة المرور"], "Forgot password?": ["पासवर्ड भूल गए?", "نسيت كلمة المرور؟"],
  "History": ["इतिहास", "السجل"], "New chat": ["नई चैट", "محادثة جديدة"], "Message": ["संदेश", "الرسالة"],
  "Send": ["भेजें", "إرسال"], "Attach file": ["फ़ाइल जोड़ें", "إرفاق ملف"],
  "Research agricultural trade": ["कृषि व्यापार पर शोध करें", "ابحث في التجارة الزراعية"],
  "Prepare an RFQ": ["RFQ तैयार करें", "إعداد طلب عرض"], "Prepare RFQ": ["RFQ तैयार करें", "إعداد طلب عرض"],
  "My RFQs": ["मेरे RFQ", "طلبات عروضي"], "Public RFQs": ["सार्वजनिक RFQ", "طلبات العروض العامة"],
  "View RFQ": ["RFQ देखें", "عرض الطلب"], "Save draft": ["ड्राफ़्ट सहेजें", "حفظ المسودة"],
  "Review requirements": ["आवश्यकताएँ जाँचें", "مراجعة المتطلبات"], "Publish RFQ": ["RFQ प्रकाशित करें", "نشر الطلب"],
  "Quantity": ["मात्रा", "الكمية"], "Country": ["देश", "الدولة"], "Origin code": ["मूल देश कोड", "رمز المنشأ"],
  "Destination code": ["गंतव्य कोड", "رمز الوجهة"], "Apply filters": ["फ़िल्टर लागू करें", "تطبيق المرشحات"],
  "Show filters": ["फ़िल्टर दिखाएँ", "إظهار المرشحات"], "Hide filters": ["फ़िल्टर छिपाएँ", "إخفاء المرشحات"],
  "View supplier": ["आपूर्तिकर्ता देखें", "عرض المورد"], "Save supplier": ["आपूर्तिकर्ता सहेजें", "حفظ المورد"],
  "Previous": ["पिछला", "السابق"], "Next": ["अगला", "التالي"], "Retry": ["फिर कोशिश करें", "إعادة المحاولة"],
  "Appearance": ["रूप", "المظهر"], "Language": ["भाषा", "اللغة"], "Choose document": ["दस्तावेज़ चुनें", "اختر مستنداً"],
  "Choose image": ["चित्र चुनें", "اختر صورة"], "Mark read": ["पढ़ा हुआ चिह्नित करें", "تحديد كمقروء"],
  "View order": ["ऑर्डर देखें", "عرض الطلب"], "View timeline": ["समयरेखा देखें", "عرض التسلسل"],
  "Record details": ["रिकॉर्ड विवरण", "تفاصيل السجل"], "Sign in to your workspace": ["अपने कार्यक्षेत्र में साइन इन करें", "سجل الدخول إلى مساحة العمل"]
};
export function translate(value: string, locale: Locale): string {
  const pair = phrases[value];
  return !pair || locale === "en" ? value : pair[locale === "hi" ? 0 : 1];
}
export function deviceLocale(): Locale {
  const language = Intl.DateTimeFormat().resolvedOptions().locale.toLowerCase().split("-")[0];
  return language === "hi" || language === "ar" ? language : "en";
}
