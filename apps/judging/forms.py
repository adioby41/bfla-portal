from django import forms

from apps.accounts.models import Region

from .models import SPECIALIZATIONS, JudgeCategory, Kind, Level, PastCompetition, Position, Unavailability

DATE = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")


class BecomeForm(forms.Form):
    last = forms.CharField(label="Фамилия", max_length=100)
    first = forms.CharField(label="Имя", max_length=100)
    middle = forms.CharField(label="Отчество", max_length=100, required=False)
    birth = forms.DateField(label="Дата рождения", widget=DATE)
    sex = forms.ChoiceField(label="Пол", choices=[("M", "Мужской"), ("F", "Женский")])
    region = forms.ModelChoiceField(Region.objects.exclude(kind=Region.Kind.COUNTRY), label="Регион",
                                    empty_label="Выберите область или г. Минск")
    email = forms.EmailField(label="Email", help_text="Сюда придёт ответ коллегии и назначения")
    phone = forms.CharField(label="Телефон", max_length=30)
    password = forms.CharField(label="Пароль для входа", widget=forms.PasswordInput, min_length=8, required=False,
                               help_text="Не меньше 8 символов")
    workplace = forms.CharField(label="Где учитесь или работаете", max_length=200, required=False)
    specializations = forms.MultipleChoiceField(label="Чем хотите заниматься", choices=SPECIALIZATIONS,
                                                widget=forms.CheckboxSelectMultiple, required=False)
    category = forms.ModelChoiceField(JudgeCategory.objects.all(), label="Судейская категория, если есть",
                                      required=False, empty_label="Нет категории")
    category_date = forms.DateField(label="Дата присвоения", widget=DATE, required=False)
    document = forms.CharField(label="Номер билета или удостоверения", max_length=50, required=False)
    public = forms.BooleanField(label="Показывать моё ФИО, регион и категорию в публичном реестре", required=False,
                                initial=True)
    consent = forms.BooleanField(label="Согласен на обработку персональных данных по Закону № 99-З. Согласие можно "
                                       "отозвать, записи в судейской книжке при этом сохраняются.")

    def __init__(self, *args, logged_in=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.logged_in = logged_in
        if logged_in:
            del self.fields["password"]
            del self.fields["email"]

    def clean(self):
        d = super().clean()
        if not self.logged_in and not d.get("password"):
            self.add_error("password", "Придумайте пароль для входа")
        if d.get("category") and not d.get("category_date"):
            self.add_error("category_date", "Укажите дату присвоения категории")
        return d


class PastForm(forms.ModelForm):
    class Meta:
        model = PastCompetition
        fields = ["competition", "name", "date_from", "date_to", "place", "level", "kind", "official", "position",
                  "proof"]
        widgets = {"date_from": DATE, "date_to": DATE, "competition": forms.HiddenInput}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["position"].queryset = Position.objects.filter(active=True)

    def clean(self):
        d = super().clean()
        if d.get("date_from") and d.get("date_to") and d["date_to"] < d["date_from"]:
            self.add_error("date_to", "Окончание раньше начала")
        return d


class CheckForm(forms.Form):
    level = forms.ChoiceField(label="Уровень", choices=Level.choices)
    kind = forms.ChoiceField(label="Тип", choices=Kind.choices)
    official = forms.BooleanField(label="Официальное", required=False)
    comment = forms.CharField(label="Комментарий", required=False, max_length=255)


class BusyForm(forms.ModelForm):
    class Meta:
        model = Unavailability
        fields = ["date_from", "date_to", "reason"]
        widgets = {"date_from": DATE, "date_to": DATE}
