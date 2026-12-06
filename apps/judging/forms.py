from django import forms

from apps.accounts.models import Region

from .models import (SPECIALIZATIONS, CompetitionJudging, JudgeCategory, Kind, Level, PastCompetition, Position,
                     Unavailability)

DATE = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
PROOF_EXT = ["pdf", "jpg", "jpeg", "png", "webp", "heic"]
PROOF_MAX = 10 * 1024 * 1024


def check_proof(f):
    """Документ или фото: pdf или картинка не больше 10 МБ."""
    if f and f.size > PROOF_MAX:
        raise forms.ValidationError("Файл больше 10 МБ")
    return f


def proof_field(label):
    from django.core.validators import FileExtensionValidator
    return forms.FileField(label=label, required=False, validators=[FileExtensionValidator(PROOF_EXT), check_proof],
                           help_text="PDF или фото, до 10 МБ",
                           widget=forms.ClearableFileInput(attrs={"accept": ".pdf,image/*"}))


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
    category_file = proof_field("Документ или фото, подтверждающие категорию")
    warecs_at = forms.DateField(label="Курс WARECS пройден (дата)", widget=DATE, required=False)
    warecs_file = proof_field("Сертификат WARECS")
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


class AwardFileForm(forms.Form):
    award = forms.IntegerField(widget=forms.HiddenInput)
    file = proof_field("Документ или фото")

    def clean_file(self):
        f = self.cleaned_data.get("file")
        if not f:
            raise forms.ValidationError("Выберите файл")
        return f


class WarecsForm(forms.Form):
    warecs_at = forms.DateField(label="Дата прохождения курса", widget=DATE)
    warecs_file = proof_field("Сертификат (PDF или фото)")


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


# ───── этап 2 ─────

class SetupForm(forms.ModelForm):
    class Meta:
        model = CompetitionJudging
        fields = ["region", "level", "kind", "official", "reply_by", "show_college"]
        widgets = {"reply_by": DATE}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["region"].queryset = Region.objects.exclude(kind=Region.Kind.COUNTRY)

    def clean_reply_by(self):
        d = self.cleaned_data.get("reply_by")
        start = getattr(getattr(self.instance, "competition", None), "start_date", None)
        if d and start and (start - d).days < 5:
            raise forms.ValidationError("Срок ответа не позже чем за 5 суток до начала соревнования.")
        return d


class NeedForm(forms.Form):
    position = forms.ModelChoiceField(Position.objects.filter(active=True), label="Должность")
    count = forms.IntegerField(label="Сколько", min_value=1, max_value=50, initial=1)
    min_category = forms.ModelChoiceField(JudgeCategory.objects.all(), label="Мин. категория", required=False,
                                          empty_label="Любая")


class RespondForm(forms.Form):
    groups = forms.MultipleChoiceField(label="Где можете работать", widget=forms.CheckboxSelectMultiple)
    days = forms.MultipleChoiceField(label="Дни", widget=forms.CheckboxSelectMultiple, required=False)
    comment = forms.CharField(label="Комментарий", max_length=255, required=False,
                              widget=forms.TextInput(attrs={"class": "field"}))

    def __init__(self, *args, days=(), **kwargs):
        from .models import RESPONSE_GROUPS
        super().__init__(*args, **kwargs)
        self.fields["groups"].choices = RESPONSE_GROUPS
        self.fields["days"].choices = [(d.isoformat(), f"{d:%d.%m}") for d in days]
