from pathlib import Path

from django.templatetags.static import static

MATERIALS = Path(__file__).with_name("materials") / "photo-course"
LESSONS = [
    {
        "title": "Свет у окна",
        "summary": "Где поставить товар, чтобы он был хорошо виден.",
        "file": MATERIALS / "lesson-01.mp4",
        "seconds": 32,
    },
    {
        "title": "Чистый фон",
        "summary": "Как убрать лишнее из кадра и показать сам товар.",
        "file": MATERIALS / "lesson-02.mp4",
        "seconds": 32,
    },
    {
        "title": "Кадр для объявления",
        "summary": "Какие снимки помогут рассмотреть товар перед покупкой.",
        "file": MATERIALS / "lesson-03.mp4",
        "seconds": 32,
    },
]


def describe(sku):
    if sku != "photo-course":
        return None
    return {
        "cover": static("shop/course-cover.webp"),
        "preview": static("shop/course-preview.mp4"),
        "preview_captions": static("shop/course-preview.vtt"),
        "lessons": [
            {"title": item["title"], "summary": item["summary"], "seconds": item["seconds"]} for item in LESSONS
        ],
        "notice": "Три коротких демонстрационных видеоурока с текстовыми пояснениями.",
    }
