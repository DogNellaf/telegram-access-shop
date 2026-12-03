from pathlib import Path

from django.templatetags.static import static

MATERIALS = Path(__file__).with_name("materials")
LESSONS = [
    {
        "title": "Свет у окна",
        "summary": "Где поставить товар, чтобы он был хорошо виден.",
        "file": MATERIALS / "photo-course" / "lesson-01.mp4",
        "seconds": 32,
    },
    {
        "title": "Чистый фон",
        "summary": "Как убрать лишнее из кадра и показать сам товар.",
        "file": MATERIALS / "photo-course" / "lesson-02.mp4",
        "seconds": 32,
    },
    {
        "title": "Кадр для объявления",
        "summary": "Какие снимки помогут рассмотреть товар перед покупкой.",
        "file": MATERIALS / "photo-course" / "lesson-03.mp4",
        "seconds": 32,
    },
]

COURSES = {
    "photo-course": {
        "asset": "course",
        "alt": "Съёмка кружки на телефон у окна",
        "summary": "Снимите товар при естественном свете без фотостудии.",
        "lessons": LESSONS,
    },
    "video-course": {
        "asset": "video-course",
        "alt": "Съёмка флакона на телефон со штатива",
        "summary": "Снимите короткий ролик о товаре из трёх кадров.",
        "lessons": [
            {
                "title": "Ролик из трёх кадров",
                "summary": "Общий план, деталь и товар в действии.",
                "file": MATERIALS / "video-course" / "lesson-01.mp4",
                "seconds": 32,
            }
        ],
    },
    "listing-course": {
        "asset": "listing-course",
        "alt": "Холщовый пенал и его карточка на экране планшета",
        "summary": "Соберите карточку, по которой легко понять, что покупаешь.",
        "lessons": [
            {
                "title": "Карточка, которая отвечает на вопросы",
                "summary": "Название, размеры, фотографии и комплектация.",
                "file": MATERIALS / "listing-course" / "lesson-01.mp4",
                "seconds": 32,
            }
        ],
    },
}


def describe(sku):
    course = COURSES.get(sku)
    if course is None:
        return None
    asset = course["asset"]
    return {
        "cover": static(f"shop/{asset}-cover.webp"),
        "preview": static(f"shop/{asset}-preview.mp4"),
        "preview_captions": static(f"shop/{asset}-preview.vtt"),
        "alt": course["alt"],
        "summary": course["summary"],
        "lessons": [
            {"title": item["title"], "summary": item["summary"], "seconds": item["seconds"]}
            for item in course["lessons"]
        ],
    }
