export const locales = ["en", "hi", "ar", "fr", "es", "pt"] as const;
export type Locale = typeof locales[number];
export const languageNames: Record<Locale, string> = {
  en: "English", hi: "हिन्दी", ar: "العربية", fr: "Français", es: "Español", pt: "Português",
};
export const currencies = ["INR", "USD", "AED", "EUR", "GBP"] as const;
export type Currency = typeof currencies[number];
export const localeTag: Record<Locale, string> = {
  en: "en-IN", hi: "hi-IN", ar: "ar", fr: "fr", es: "es", pt: "pt",
};
export function isLocale(value: unknown): value is Locale {
  return typeof value === "string" && (locales as readonly string[]).includes(value);
}
export function detectLocale(languages: readonly string[]): Locale {
  for (const language of languages) {
    const base = language.toLowerCase().split(/[-_]/)[0];
    if (isLocale(base)) return base;
  }
  return "en";
}
export const localeStorageKey = "agroverse:locale";
export function storedLocale(): Locale | null {
  if (typeof window === "undefined") return null;
  try { const value = localStorage.getItem(localeStorageKey); return isLocale(value) ? value : null; }
  catch { return null; }
}

// Each row follows the locale order above. Missing translations fall back to English.
const messages = {
  "Agricultural products": ["Agricultural products", "कृषि उत्पाद", "المنتجات الزراعية", "Produits agricoles", "Productos agrícolas", "Produtos agrícolas"],
  "Buyer Finder": ["Buyer Finder", "खरीदार खोजें", "البحث عن مشترين", "Recherche d’acheteurs", "Buscar compradores", "Busca de compradores"],
  "Supplier Finder": ["Supplier Finder", "आपूर्तिकर्ता खोजें", "البحث عن موردين", "Recherche de fournisseurs", "Buscar proveedores", "Busca de fornecedores"],
  "Agricultural market research": ["Agricultural market research", "कृषि बाज़ार अनुसंधान", "أبحاث السوق الزراعي", "Étude du marché agricole", "Investigación del mercado agrícola", "Pesquisa de mercado agrícola"],
  "Define your market": ["Define your market", "अपना बाज़ार चुनें", "حدد سوقك", "Définir votre marché", "Defina su mercado", "Defina seu mercado"],
  "Trade statistics": ["Trade statistics", "व्यापार आँकड़े", "إحصاءات التجارة", "Statistiques commerciales", "Estadísticas comerciales", "Estatísticas comerciais"],
  "Official requirements": ["Official requirements", "आधिकारिक आवश्यकताएँ", "المتطلبات الرسمية", "Exigences officielles", "Requisitos oficiales", "Requisitos oficiais"],
  "AI market research": ["AI market research", "AI बाज़ार अनुसंधान", "أبحاث السوق بالذكاء الاصطناعي", "Étude de marché par IA", "Investigación de mercado con IA", "Pesquisa de mercado com IA"],
  "Origin country": ["Origin country", "मूल देश", "بلد المنشأ", "Pays d’origine", "País de origen", "País de origem"],
  "Agreed orders": ["Agreed orders", "सहमत ऑर्डर", "الطلبات المتفق عليها", "Commandes convenues", "Pedidos acordados", "Pedidos acordados"],
  "Favorites & Shortlist": ["Favorites & Shortlist", "पसंदीदा और चयन सूची", "المفضلة والقائمة المختصرة", "Favoris et sélection", "Favoritos y lista corta", "Favoritos e lista salva"],
  "RFQ & Sourcing Workspace": ["RFQ & Sourcing Workspace", "कोटेशन और सोर्सिंग कार्यक्षेत्र", "مساحة طلبات الأسعار والتوريد", "Espace devis et approvisionnement", "Espacio de solicitudes y abastecimiento", "Área de cotações e suprimentos"],
  "My Submitted Quotations": ["My Submitted Quotations", "मेरे भेजे गए कोटेशन", "عروض الأسعار المقدمة", "Mes devis soumis", "Mis cotizaciones enviadas", "Minhas cotações enviadas"],
  "Public Agricultural Buying Leads": ["Public Agricultural Buying Leads", "सार्वजनिक कृषि खरीद अनुरोध", "طلبات الشراء الزراعية العامة", "Demandes d’achat agricoles publiques", "Solicitudes públicas de compra agrícola", "Solicitações públicas de compra agrícola"],
  "Find UAE buyers for Indian basmati rice.": ["Find UAE buyers for Indian basmati rice.", "भारतीय बासमती चावल के लिए UAE में खरीदार खोजें।", "ابحث عن مشترين في الإمارات لأرز بسمتي الهندي.", "Trouvez des acheteurs aux Émirats pour le riz basmati indien.", "Busque compradores en EAU para arroz basmati indio.", "Encontre compradores nos Emirados para arroz basmati indiano."],
  "Compare turmeric suppliers in India.": ["Compare turmeric suppliers in India.", "भारत में हल्दी आपूर्तिकर्ताओं की तुलना करें।", "قارن موردي الكركم في الهند.", "Comparez les fournisseurs de curcuma en Inde.", "Compare proveedores de cúrcuma en India.", "Compare fornecedores de cúrcuma na Índia."],
  "Research agricultural export requirements.": ["Research agricultural export requirements.", "कृषि निर्यात की आवश्यकताओं पर शोध करें।", "ابحث في متطلبات تصدير المنتجات الزراعية.", "Étudiez les exigences d’exportation agricole.", "Investigue los requisitos de exportación agrícola.", "Pesquise os requisitos de exportação agrícola."],
  "Analyze this supplier document.": ["Analyze this supplier document.", "इस आपूर्तिकर्ता दस्तावेज़ का विश्लेषण करें।", "حلل وثيقة المورد هذه.", "Analysez ce document fournisseur.", "Analice este documento del proveedor.", "Analise este documento do fornecedor."],
  "Agricultural trade intelligence, connected to sourcing.": ["Agricultural trade intelligence, connected to sourcing.", "कृषि व्यापार की जानकारी और सोर्सिंग एक साथ।", "معلومات التجارة الزراعية متصلة بعمليات التوريد.", "La veille commerciale agricole au service de l’approvisionnement.", "Inteligencia comercial agrícola conectada con el abastecimiento.", "Inteligência de comércio agrícola conectada ao abastecimento."],
  "Research trade markets, discover agricultural suppliers and coordinate bulk quotations in one workspace.": ["Research trade markets, discover agricultural suppliers and coordinate bulk quotations in one workspace.", "एक ही कार्यक्षेत्र में व्यापार बाज़ारों पर शोध करें, कृषि आपूर्तिकर्ता खोजें और थोक कोटेशन का समन्वय करें।", "ابحث في أسواق التجارة واكتشف الموردين الزراعيين ونسّق عروض أسعار الجملة في مساحة عمل واحدة.", "Étudiez les marchés, trouvez des fournisseurs agricoles et coordonnez les devis en volume dans un seul espace.", "Investigue mercados, descubra proveedores agrícolas y coordine cotizaciones a granel en un solo espacio.", "Pesquise mercados, descubra fornecedores agrícolas e coordene cotações em volume em um só espaço."],
  "Marketplace search": ["Marketplace search", "बाज़ार में खोजें", "البحث في السوق", "Recherche sur le marché", "Buscar en el mercado", "Buscar no mercado"],
  "Explore a research question": ["Explore a research question", "अनुसंधान प्रश्न देखें", "استكشف سؤالاً بحثياً", "Explorer une question", "Explore una pregunta", "Explore uma pergunta"],
  Rice: ["Rice", "चावल", "الأرز", "Riz", "Arroz", "Arroz"],
  Spices: ["Spices", "मसाले", "التوابل", "Épices", "Especias", "Especiarias"],
  Pulses: ["Pulses", "दालें", "البقول", "Légumineuses", "Legumbres", "Leguminosas"],
  "Grains & cereals": ["Grains & cereals", "अनाज", "الحبوب", "Céréales", "Cereales", "Cereais"],
  Fruit: ["Fruit", "फल", "الفاكهة", "Fruits", "Frutas", "Frutas"],
  Vegetables: ["Vegetables", "सब्ज़ियाँ", "الخضروات", "Légumes", "Verduras", "Vegetais"],
  Oilseeds: ["Oilseeds", "तिलहन", "البذور الزيتية", "Oléagineux", "Oleaginosas", "Oleaginosas"],
  Nuts: ["Nuts", "मेवे", "المكسرات", "Fruits à coque", "Frutos secos", "Castanhas"],
  Seeds: ["Seeds", "बीज", "البذور", "Semences", "Semillas", "Sementes"],
  "Indicative price": ["Indicative price", "संकेतात्मक कीमत", "السعر الإرشادي", "Prix indicatif", "Precio indicativo", "Preço indicativo"],
  "Quote on RFQ": ["Quote on RFQ", "अनुरोध पर कोटेशन", "السعر عند طلب العرض", "Prix sur demande", "Precio bajo solicitud", "Preço sob consulta"],
  "View Product": ["View Product", "उत्पाद देखें", "عرض المنتج", "Voir le produit", "Ver producto", "Ver produto"],
  Save: ["Save", "सहेजें", "حفظ", "Enregistrer", "Guardar", "Salvar"],
  Saved: ["Saved", "सहेजा गया", "تم الحفظ", "Enregistré", "Guardado", "Salvo"],
  Marketplace: ["Marketplace", "बाज़ार", "السوق", "Place de marché", "Mercado", "Mercado"],
  Buyers: ["Buyers", "खरीदार", "المشترون", "Acheteurs", "Compradores", "Compradores"],
  Suppliers: ["Suppliers", "आपूर्तिकर्ता", "الموردون", "Fournisseurs", "Proveedores", "Fornecedores"],
  "Trade Intelligence": ["Trade Intelligence", "व्यापार जानकारी", "معلومات التجارة", "Veille commerciale", "Inteligencia comercial", "Inteligência comercial"],
  "ASK AI": ["ASK AI", "AI से पूछें", "اسأل الذكاء الاصطناعي", "Interroger l’IA", "Consultar IA", "Consultar IA"],
  Dashboard: ["Dashboard", "डैशबोर्ड", "لوحة التحكم", "Tableau de bord", "Panel", "Painel"],
  Home: ["Home", "मुखपृष्ठ", "الرئيسية", "Accueil", "Inicio", "Início"],
  RFQs: ["RFQs", "कोटेशन अनुरोध", "طلبات عروض الأسعار", "Demandes de devis", "Solicitudes de cotización", "Pedidos de cotação"],
  Orders: ["Orders", "ऑर्डर", "الطلبات", "Commandes", "Pedidos", "Pedidos"],
  Shortlist: ["Shortlist", "चयन सूची", "القائمة المختصرة", "Sélection", "Lista guardada", "Lista salva"],
  Settings: ["Settings", "सेटिंग्स", "الإعدادات", "Paramètres", "Configuración", "Configurações"],
  More: ["More", "अधिक", "المزيد", "Plus", "Más", "Mais"],
  "Sign in": ["Sign in", "साइन इन", "تسجيل الدخول", "Connexion", "Iniciar sesión", "Entrar"],
  "Join free": ["Join free", "निःशुल्क जुड़ें", "انضم مجاناً", "Inscription gratuite", "Registrarse gratis", "Cadastre-se grátis"],
  Language: ["Language", "भाषा", "اللغة", "Langue", "Idioma", "Idioma"],
  "Regional settings": ["Regional settings", "क्षेत्रीय सेटिंग्स", "الإعدادات الإقليمية", "Paramètres régionaux", "Configuración regional", "Configurações regionais"],
  Currency: ["Currency", "मुद्रा", "العملة", "Devise", "Moneda", "Moeda"],
  "Time zone": ["Time zone", "समय क्षेत्र", "المنطقة الزمنية", "Fuseau horaire", "Zona horaria", "Fuso horário"],
  "Save preferences": ["Save preferences", "पसंद सहेजें", "حفظ التفضيلات", "Enregistrer les préférences", "Guardar preferencias", "Salvar preferências"],
  Search: ["Search", "खोजें", "بحث", "Rechercher", "Buscar", "Pesquisar"],
  Products: ["Products", "उत्पाद", "المنتجات", "Produits", "Productos", "Produtos"],
  "Post RFQ": ["Post RFQ", "कोटेशन अनुरोध पोस्ट करें", "انشر طلب عرض سعر", "Publier une demande", "Publicar solicitud", "Publicar cotação"],
  "RFQ title": ["RFQ title", "अनुरोध का शीर्षक", "عنوان طلب عرض السعر", "Titre de la demande", "Título de solicitud", "Título da cotação"],
  "Commodity category": ["Commodity category", "वस्तु श्रेणी", "فئة السلعة", "Catégorie de produit", "Categoría de producto", "Categoria do produto"],
  "HS code": ["HS code", "HS कोड", "رمز HS", "Code SH", "Código SA", "Código HS"],
  Specifications: ["Specifications", "विनिर्देश", "المواصفات", "Spécifications", "Especificaciones", "Especificações"],
  Quantity: ["Quantity", "मात्रा", "الكمية", "Quantité", "Cantidad", "Quantidade"],
  Unit: ["Unit", "इकाई", "الوحدة", "Unité", "Unidad", "Unidade"],
  "Destination country": ["Destination country", "गंतव्य देश", "بلد الوجهة", "Pays de destination", "País de destino", "País de destino"],
  "Preferred origin": ["Preferred origin", "पसंदीदा मूल देश", "بلد المنشأ المفضل", "Origine préférée", "Origen preferido", "Origem preferida"],
  "Delivery date": ["Delivery date", "डिलीवरी की तारीख", "تاريخ التسليم", "Date de livraison", "Fecha de entrega", "Data de entrega"],
  "Trade term": ["Trade term", "व्यापार शर्त", "شرط التجارة", "Condition commerciale", "Término comercial", "Termo comercial"],
  "Trade terms": ["Trade terms", "व्यापार शर्तें", "الشروط التجارية", "Conditions commerciales", "Términos comerciales", "Termos comerciais"],
  Commodity: ["Commodity", "कृषि वस्तु", "السلعة", "Produit", "Producto", "Produto"],
  Review: ["Review", "समीक्षा", "مراجعة", "Vérifier", "Revisar", "Revisar"],
  Continue: ["Continue", "आगे बढ़ें", "متابعة", "Continuer", "Continuar", "Continuar"],
  Back: ["Back", "वापस", "رجوع", "Retour", "Atrás", "Voltar"],
  "Save draft": ["Save draft", "ड्राफ्ट सहेजें", "حفظ المسودة", "Enregistrer le brouillon", "Guardar borrador", "Salvar rascunho"],
  "Publish RFQ": ["Publish RFQ", "अनुरोध प्रकाशित करें", "نشر طلب عرض السعر", "Publier la demande", "Publicar solicitud", "Publicar cotação"],
  Close: ["Close", "बंद करें", "إغلاق", "Fermer", "Cerrar", "Fechar"],
  Origin: ["Origin", "मूल देश", "المنشأ", "Origine", "Origen", "Origem"],
  "Trade research": ["Trade research", "व्यापार अनुसंधान", "بحث التجارة", "Recherche commerciale", "Investigación comercial", "Pesquisa comercial"],
  "Original content": ["Original content", "मूल सामग्री", "المحتوى الأصلي", "Contenu original", "Contenido original", "Conteúdo original"],
  "English fallback": ["Untranslated content is shown in English.", "अनुवाद उपलब्ध न होने पर सामग्री अंग्रेज़ी में दिखाई जाती है।", "يظهر المحتوى غير المترجم باللغة الإنجليزية.", "Le contenu non traduit est affiché en anglais.", "El contenido sin traducir se muestra en inglés.", "O conteúdo não traduzido aparece em inglês."],
  "Required field": ["This field is required.", "यह फ़ील्ड आवश्यक है।", "هذا الحقل مطلوب.", "Ce champ est obligatoire.", "Este campo es obligatorio.", "Este campo é obrigatório."],
  "Invalid quantity": ["Enter a positive quantity.", "धनात्मक मात्रा दर्ज करें।", "أدخل كمية موجبة.", "Saisissez une quantité positive.", "Ingrese una cantidad positiva.", "Insira uma quantidade positiva."],
} satisfies Record<string, readonly string[]>;
export type MessageKey = keyof typeof messages;
export function translationInventory(): { key: string; missing: Locale[] }[] {
  return Object.entries(messages).map(([key, values]) => ({
    key, missing: locales.filter((_, index) => !values[index]),
  }));
}
export function translate(locale: Locale, key: MessageKey): string {
  return messages[key][locales.indexOf(locale)] || messages[key][0];
}
export function hasMessage(key: string): key is MessageKey {
  return Object.prototype.hasOwnProperty.call(messages, key);
}
const categoryKeys: Record<string, MessageKey> = {
  rice: "Rice", spices: "Spices", pulses: "Pulses", grains: "Grains & cereals",
  fruits: "Fruit", vegetables: "Vegetables", oilseeds: "Oilseeds", nuts: "Nuts", seeds: "Seeds",
};
const commodityNames: Record<string, readonly string[]> = {
  rice: ["Rice", "चावल", "الأرز", "Riz", "Arroz", "Arroz"],
  basmati: ["Basmati rice", "बासमती चावल", "أرز بسمتي", "Riz basmati", "Arroz basmati", "Arroz basmati"],
  wheat: ["Wheat", "गेहूँ", "القمح", "Blé", "Trigo", "Trigo"],
  turmeric: ["Turmeric", "हल्दी", "الكركم", "Curcuma", "Cúrcuma", "Cúrcuma"],
  ginger: ["Ginger", "अदरक", "الزنجبيل", "Gingembre", "Jengibre", "Gengibre"],
  cumin: ["Cumin", "जीरा", "الكمون", "Cumin", "Comino", "Cominho"],
  maize: ["Maize", "मक्का", "الذرة", "Maïs", "Maíz", "Milho"],
  chickpea: ["Chickpea", "चना", "الحمص", "Pois chiche", "Garbanzo", "Grão-de-bico"],
  mango: ["Mango", "आम", "المانجو", "Mangue", "Mango", "Manga"],
  sesame: ["Sesame", "तिल", "السمسم", "Sésame", "Sésamo", "Gergelim"],
  lentil: ["Lentil", "मसूर", "العدس", "Lentille", "Lenteja", "Lentilha"],
  cashew: ["Cashew", "काजू", "الكاجو", "Noix de cajou", "Anacardo", "Castanha de caju"],
  onion: ["Onion", "प्याज", "البصل", "Oignon", "Cebolla", "Cebola"],
  garlic: ["Garlic", "लहसुन", "الثوم", "Ail", "Ajo", "Alho"],
};
export function commodityName(id: string, locale: Locale): string | undefined {
  return commodityNames[id]?.[locales.indexOf(locale)];
}
const commodityDescriptions: Record<string, readonly string[]> = {
  basmati: ["An aromatic rice variety used in bulk food sourcing.", "थोक खाद्य व्यापार में प्रयुक्त सुगंधित चावल की एक किस्म।", "صنف من الأرز العطري يُستخدم في توريد الأغذية بالجملة.", "Une variété de riz aromatique utilisée dans l’approvisionnement alimentaire en volume.", "Una variedad de arroz aromático utilizada en el abastecimiento de alimentos a granel.", "Uma variedade de arroz aromático usada no abastecimento de alimentos a granel."],
  wheat: ["A cereal grain traded for milling and other food uses.", "पिसाई और अन्य खाद्य उपयोगों के लिए व्यापार किया जाने वाला अनाज।", "حبوب تُتداول للطحن والاستخدامات الغذائية الأخرى.", "Une céréale commercialisée pour la mouture et d’autres usages alimentaires.", "Un cereal comercializado para molienda y otros usos alimentarios.", "Um cereal comercializado para moagem e outros usos alimentares."],
  turmeric: ["A spice commonly traded as dried roots or powder.", "सूखी गांठों या पाउडर के रूप में व्यापार किया जाने वाला मसाला।", "من التوابل التي تُتداول مجففة أو مطحونة.", "Une épice commercialisée sous forme de racines séchées ou de poudre.", "Una especia comercializada en forma seca o molida.", "Uma especiaria comercializada seca ou em pó."],
};
export function commodityDescription(id: string, locale: Locale): string | undefined {
  return commodityDescriptions[id]?.[locales.indexOf(locale)];
}
export function categoryName(slug: string, locale: Locale): string {
  return categoryKeys[slug] ? translate(locale, categoryKeys[slug]) : slug.replaceAll("_", " ");
}
export function countryName(code: string, locale: Locale): string {
  if (!/^[A-Z]{2}$/.test(code)) return code;
  try { return new Intl.DisplayNames([localeTag[locale]], { type: "region" }).of(code) || code; }
  catch { return code; }
}
export function formatMoney(amount: number, currency: Currency, locale: Locale): string {
  return new Intl.NumberFormat(localeTag[locale], { style: "currency", currency, currencyDisplay: "code" }).format(amount);
}
export function formatDate(value: string | Date, locale: Locale, timeZone: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat(localeTag[locale], { dateStyle: "medium", timeStyle: "short", timeZone }).format(date);
}
export type MassUnit = "kg" | "mt" | "g" | "lb";
const kilograms: Record<MassUnit, number> = { kg: 1, mt: 1000, g: 0.001, lb: 0.45359237 };
export function convertMass(value: number, from: MassUnit, to: MassUnit): number {
  if (!Number.isFinite(value) || value < 0) throw new RangeError("Invalid quantity");
  return value * kilograms[from] / kilograms[to];
}
