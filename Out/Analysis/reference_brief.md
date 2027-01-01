# گزارش تحلیل رفرنس تدوین

تعداد فایل‌های تحلیل‌شده: **2**

> این گزارش برای فهم سبک تدوین و انتقال آن به مدل هوش مصنوعی است. متن OCR رفرنس نباید به‌عنوان زیرنویس ویدئوی اصلی استفاده شود.

## 1. IMG_4087.mp4

- وضعیت تحلیل: completed
- مدت: 33.3 ثانیه
- ابعاد: [1072, 1904]
- تعداد کات تخمینی: 6
- ریتم کات تخمینی: 10.811 کات در دقیقه
- OCR فعال: False
- مشاهده‌های متنی: 0

### نوشته‌ها و زیرنویس‌های شناسایی‌شده

متن قابل‌ردیابی شناسایی نشد؛ این به معنی نبود نوشته در تصویر نیست.
### محدودیت‌ها

- OCR depends on the local Tesseract installation and Persian language data.
- Text-motion tracks are estimates; animated typography should be visually reviewed.
- Optical flow measures overall frame motion and cannot by itself distinguish camera motion from subject motion.

## 2. video_2026-12-31_21-29-03.mp4

- وضعیت تحلیل: completed
- مدت: 9.514667 ثانیه
- ابعاد: [720, 1280]
- تعداد کات تخمینی: 0
- ریتم کات تخمینی: 0.0 کات در دقیقه
- OCR فعال: False
- مشاهده‌های متنی: 0

### نوشته‌ها و زیرنویس‌های شناسایی‌شده

متن قابل‌ردیابی شناسایی نشد؛ این به معنی نبود نوشته در تصویر نیست.
### محدودیت‌ها

- OCR depends on the local Tesseract installation and Persian language data.
- Text-motion tracks are estimates; animated typography should be visually reviewed.
- Optical flow measures overall frame motion and cannot by itself distinguish camera motion from subject motion.

## دستورالعمل استفاده توسط مدل تدوین

- Analyze every listed reference independently; do not silently ignore a file.
- Infer the intended role of each reference from its actual frames and content. If roles conflict or remain ambiguous, request clarification instead of guessing.
- Use reference typography, placement, scale, color, outline/shadow, animation, timing, shot rhythm, camera movement, transitions, and color treatment as separate style dimensions.
- OCR examples are evidence of text presence only. Never use reference OCR words as the new video's captions; captions must come from the source video's own transcript.
- Normalized x/y/width/height values are ratios of the reference frame, not pixels.
- Do not claim a font family, weight, outline, transition, or animation type unless directly measurable or visually verified. Mark uncertain properties as unknown and request visual review.
- Compare the generated edit against the reference and report which style properties were applied, not merely which analyses were run.

## محدودیت‌های کلی تحلیل

- OCR may miss Persian text or misread glyphs; use sampled frames/contact sheets for visual confirmation.
- Estimated text tracks can merge separate captions or split one animated caption.
- Optical flow is not a semantic understanding of camera movement or subject action.
- This report describes measurable evidence; a vision-language model or human visual review is still needed for nuanced style interpretation.
