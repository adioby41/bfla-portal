from django.shortcuts import render

# Заглушка до появления модели Competition (этап 2).
PLACEHOLDER_COMPETITIONS = [
    {
        "name": "Чемпионат и первенство Республики Беларусь в помещении",
        "dates": "14-16 января 2027",
        "place": "Минск, легкоатлетический манеж",
        "deadline": "12.01.2027 18:00",
        "status": "Приём заявок",
    },
    {
        "name": "Открытое первенство Гомельской области",
        "dates": "16-18 января 2027",
        "place": "Гомель, легкоатлетический манеж",
        "deadline": "14.01.2027 18:00",
        "status": "Приём заявок",
    },
    {
        "name": "Чемпионат Республики Беларусь 2026",
        "dates": "июль 2026",
        "place": "Брест",
        "deadline": None,
        "status": "Завершено",
    },
]


def home(request):
    return render(request, "competitions/home.html", {"competitions": PLACEHOLDER_COMPETITIONS})
