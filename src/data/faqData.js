// src/data/faqData.js
// Multilingual Frequently Asked Questions (Agronomic & Technical)

export const LOCALIZED_FAQS = {
  en: [
    {
      q: "What is AI plant disease detection and how does FloraScan AI work?",
      a: "AI plant disease detection uses advanced computer vision and deep learning models to inspect leaf photographs for symptoms of fungal, bacterial, viral, and oomycete pathogens. FloraScan AI employs a two-tier architecture: it first verifies the botanical host species (e.g. Solanaceae vs. Rosaceae) to prevent cross-species misdiagnosis, then analyzes lesion color and texture using OpenCV HSV segmentation and MobileNetV2 classification to identify the exact pathogen and calculate affected leaf area."
    },
    {
      q: "Can I identify a plant disease accurately from a single leaf photo?",
      a: "Yes. When leaf photos show distinct diagnostic symptoms—such as the concentric bullseye rings of Early Blight, water-soaked dark patches of Late Blight, or feathery black spots of Rose Black Spot—AI models achieve over 90% diagnostic accuracy. For ambiguous field samples, FloraScan AI provides a Human-in-the-Loop clarification system and multimodal Krishi Sakha visual inspection to guarantee biological precision."
    },
    {
      q: "What crops and plant diseases does FloraScan AI support?",
      a: "FloraScan AI provides verified diagnostic protocols for major agricultural crops and ornamentals including Tomatoes, Potatoes, Bell Peppers, Apples, Citrus, Cucumbers, Melons, and Roses. Calibrated pathologies include Early Blight (Alternaria solani), Late Blight (Phytophthora infestans), Bacterial Spot (Xanthomonas), Rose Black Spot (Diplocarpon rosae), Apple Scab (Venturia inaequalis), Apple Black Rot (Botryosphaeria obtusa), Citrus Greening/HLB, Powdery Mildew, Downy Mildew, and Healthy foliage."
    },
    {
      q: "How does FloraScan AI help prevent fungicide resistance?",
      a: "Indiscriminate spraying of single-site fungicides often leads to rapid pathogen resistance. FloraScan AI aligns its chemical recommendations with FRAC (Fungicide Resistance Action Committee) codes, explicitly providing multi-site tank mix options (such as FRAC M05 or M01), rotation intervals, and mandatory organic bio-controls to safeguard chemical efficacy for future cropping cycles."
    },
    {
      q: "Can FloraScan AI replace a certified agricultural extension officer or agronomist?",
      a: "No. FloraScan AI is an assistive decision-support platform built to empower growers with immediate foliar diagnosis in the field. Large-scale agrochemical applications or critical acreage management decisions should always be verified with your regional university extension service, certified crop advisor (CCA), or government agricultural department."
    },
    {
      q: "Are my uploaded crop photos private and protected?",
      a: "Yes. Your privacy is paramount. FloraScan AI processes image diagnosis in the browser and across secure temporary inference sessions. User-uploaded leaf photos and scan history remain strictly local on your device and are never published to public search engine indexes."
    }
  ],
  kn: [
    {
      q: "AI ಸಸ್ಯ ರೋಗ ಪತ್ತೆ ಎಂದರೇನು ಮತ್ತು ಫ್ಲೋರಾಸ್ಕ್ಯಾನ್ AI ಹೇಗೆ ಕೆಲಸ ಮಾಡುತ್ತದೆ?",
      a: "AI ಸಸ್ಯ ರೋಗ ಪತ್ತೆಯು ಎಲೆಯ ಫೋಟೋಗಳಲ್ಲಿ ಶಿಲೀಂಧ್ರ, ಬ್ಯಾಕ್ಟೀರಿಯಾ ಮತ್ತು ವೈರಸ್ ರೋಗಲಕ್ಷಣಗಳನ್ನು ಪತ್ತೆಹಚ್ಚಲು ಕಂಪ್ಯೂಟರ್ ದೃಷ್ಟಿ ಮತ್ತು ಡೀಪ್ ಲರ್ನಿಂಗ್ ಬಳಸುತ್ತದೆ. ಫ್ಲೋರಾಸ್ಕ್ಯಾನ್ AI ಮೊದಲು ಸಸ್ಯ ತಳಿಯನ್ನು ದೃಢಪಡಿಸಿ, ನಂತರ ಓಪನ್‌ಸಿವಿ ಮತ್ತು ಮೊಬೈಲ್‌ನೆಟ್‌ವಿ2 ಮೂಲಕ ಗಾಯದ ವಿಸ್ತೀರ್ಣ ಮತ್ತು ರೋಗವನ್ನು ನಿಖರವಾಗಿ ಗುರುತಿಸುತ್ತದೆ."
    },
    {
      q: "ಕೇವಲ ಒಂದು ಎಲೆಯ ಫೋಟೋದಿಂದ ಸಸ್ಯ ರೋಗವನ್ನು ನಿಖರವಾಗಿ ಪತ್ತೆಹಚ್ಚಬಹುದೇ?",
      a: "ಹೌದು. ಎಲೆಯ ಫೋಟೋ ಸ್ಪಷ್ಟ ಲಕ್ಷಣಗಳನ್ನು ತೋರಿಸಿದಾಗ AI ಮಾದರಿಗಳು 90% ಕ್ಕಿಂತ ಹೆಚ್ಚು ನಿಖರತೆಯನ್ನು ಸಾಧಿಸುತ್ತವೆ. ಸಂದೇಹಾಸ್ಪದ ಮಾದರಿಗಳಿಗಾಗಿ ಕೃಷಿ ಸಖ ಮತ್ತು ಮಾನವ ಪರಿಶೀಲನಾ ವ್ಯವಸ್ಥೆಯು ಲಭ್ಯವಿದೆ."
    },
    {
      q: "ಫ್ಲೋರಾಸ್ಕ್ಯಾನ್ AI ಯಾವ ಬೆಳೆಗಳು ಮತ್ತು ಸಸ್ಯ ರೋಗಗಳನ್ನು ಬೆಂಬಲಿಸುತ್ತದೆ?",
      a: "ಟೊಮ್ಯಾಟೊ, ಆಲೂಗಡ್ಡೆ, ಮೆಣಸಿನಕಾಯಿ, ಸೇಬು, ನಿಂಬೆ, ಸೌತೆಕಾಯಿ ಮತ್ತು ಗುಲಾಬಿ ಸೇರಿದಂತೆ ಪ್ರಮುಖ ಬೆಳೆಗಳ ಆರಂಭಿಕ ಬ್ಲೈಟ್, ತಡವಾದ ಬ್ಲೈಟ್, ಬ್ಯಾಕ್ಟೀರಿಯಾದ ಚುಕ್ಕೆ, ಕಪ್ಪು ಚುಕ್ಕೆ ಮತ್ತು ಆರೋಗ್ಯಕರ ಎಲೆಗಳನ್ನು ಬೆಂಬಲಿಸುತ್ತದೆ."
    },
    {
      q: "ಫ್ಲೋರಾಸ್ಕ್ಯಾನ್ AI ಶಿಲೀಂಧ್ರನಾಶಕ ಪ್ರತಿರೋಧವನ್ನು ತಡೆಯಲು ಹೇಗೆ ಸಹಾಯ ಮಾಡುತ್ತದೆ?",
      a: "ಒಂದೇ ರಾಸಾಯನಿಕವನ್ನು ಪದೇ ಪದೇ ಸಿಂಪಡಿಸುವುದರಿಂದ ರೋಗಕಾರಕಗಳು ಪ್ರತಿರೋಧ ಬೆಳೆಸಿಕೊಳ್ಳುತ್ತವೆ. ಫ್ಲೋರಾಸ್ಕ್ಯಾನ್ AI FRAC ಕೋಡ್‌ಗಳ ಆಧಾರದ ಮೇಲೆ ಔಷಧ ಬದಲಾವಣೆ ಮತ್ತು ಸಾವಯವ ಪರ್ಯಾಯಗಳನ್ನು ಕಡ್ಡಾಯವಾಗಿ ಶಿಫಾರಸು ಮಾಡುತ್ತದೆ."
    },
    {
      q: "ಫ್ಲೋರಾಸ್ಕ್ಯಾನ್ AI ಪ್ರಮಾಣೀಕೃತ ಕೃಷಿ ಅಧಿಕಾರಿಯ ಸ್ಥಾನವನ್ನು ತುಂಬಬಹುದೇ?",
      a: "ಇಲ್ಲ. ಫ್ಲೋರಾಸ್ಕ್ಯಾನ್ AI ಹೊಲದಲ್ಲೇ ತ್ವರಿತ ಮಾರ್ಗದರ್ಶನ ನೀಡುವ ನಿರ್ಧಾರ ಬೆಂಬಲ ವ್ಯವಸ್ಥೆಯಾಗಿದೆ. ದೊಡ್ಡ ಪ್ರಮಾಣದ ಔಷಧ ಸಿಂಪಡಣೆಗೆ ಮುನ್ನ ನಿಮ್ಮ ಪ್ರಾದೇಶಿಕ ಕೃಷಿ ಅಧಿಕಾರಿಗಳನ್ನು ಸಂಪರ್ಕಿಸುವುದು ಸೂಕ್ತ."
    },
    {
      q: "ನಾನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ಬೆಳೆಗಳ ಫೋಟೋಗಳು ಸುರಕ್ಷಿತವಾಗಿವೆಯೇ?",
      a: "ಹೌದು. ನಿಮ್ಮ ಗೌಪ್ಯತೆಯು ಸುರಕ್ಷಿತವಾಗಿದೆ. ಫೋಟೋಗಳು ನಿಮ್ಮ ಸಾಧನದಲ್ಲೇ ಸುರಕ್ಷಿತವಾಗಿ ಪರಿಶೀಲಿಸಲ್ಪಡುತ್ತವೆ ಮತ್ತು ಯಾವುದೇ ಸಾರ್ವಜನಿಕ ಸರ್ಚ್ ಎಂಜಿನ್‌ಗಳಲ್ಲಿ ಪ್ರಕಟವಾಗುವುದಿಲ್ಲ."
    }
  ],
  hi: [
    {
      q: "एआई पादप रोग पहचान क्या है और फ्लोरास्कैन AI कैसे काम करता है?",
      a: "एआई पादप रोग पहचान पत्तियों की तस्वीरों में कवक, बैक्टीरिया और वायरस के लक्षणों का पता लगाने के लिए कंप्यूटर विज़न और डीप लर्निंग का उपयोग करती है। फ्लोरास्कैन AI पौधे की प्रजाति की पुष्टि करके घाव क्षेत्र और सटीक रोग का निर्धारण करता है।"
    },
    {
      q: "क्या एक पत्ती की तस्वीर से पादप रोग की सटीक पहचान की जा सकती है?",
      a: "हाँ। जब पत्ती की तस्वीर स्पष्ट नैदानिक लक्षण दिखाती है तो एआई मॉडल 90% से अधिक सटीकता प्राप्त करते हैं। संदिग्ध नमूनों के लिए कृषि सखा और मानवीय सत्यापन उपलब्ध है।"
    },
    {
      q: "फ्लोरास्कैन AI किन फसलों और रोगों का समर्थन करता है?",
      a: "टमाटर, आलू, मिर्च, सेब, नींबू, खीरा और गुलाब सहित प्रमुख फसलों के अगेती झुलसा, पछेती झुलसा, जीवाणु धब्बा, काला धब्बा और स्वस्थ पत्तियों का समर्थन करता है।"
    },
    {
      q: "फ्लोरास्कैन AI कवकनाशी प्रतिरोध को रोकने में कैसे मदद करता है?",
      a: "एक ही रसायन का बार-बार छिड़काव रोग प्रतिरोध पैदा करता है। फ्लोरास्कैन AI एफआरएसी कोड के अनुसार रसायनों के चक्रीय उपयोग और जैविक विकल्पों की सिफारिश करता है।"
    },
    {
      q: "क्या फ्लोरास्कैन AI प्रमाणित कृषि अधिकारी का स्थान ले सकता है?",
      a: "नहीं। फ्लोरास्कैन AI खेत में त्वरित सहायता के लिए निर्णय समर्थन मंच है। बड़े पैमाने पर रासायनिक छिड़काव से पहले हमेशा स्थानीय कृषि अधिकारियों से परामर्श करें।"
    },
    {
      q: "क्या मेरी अपलोड की गई तस्वीरें सुरक्षित और निजी हैं?",
      a: "हाँ। आपकी गोपनीयता पूर्णतः सुरक्षित है। तस्वीरें आपके डिवाइस और सुरक्षित सत्रों में संसाधित होती हैं और कभी सार्वजनिक रूप से प्रकाशित नहीं होती हैं।"
    }
  ]
};

export function getLocalizedFaqs(lang = 'en') {
  return LOCALIZED_FAQS[lang] || LOCALIZED_FAQS.en;
}
