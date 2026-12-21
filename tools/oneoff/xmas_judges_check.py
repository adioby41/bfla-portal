# Рождественские старты (№27): только чтение — ГСК на протоколах и в разделе «Судейство».
from apps.competitions.models import Competition
from apps.judging.models import CompetitionJudging
from apps.judging.services.staffing import chiefs
from apps.protocols.views import _chiefs

DRY = True
c = Competition.objects.get(pk=27)
print("ГСК_ПРОТОКОЛ", _chiefs(c))
cj = CompetitionJudging.objects.filter(competition=c).first()
print("ГСК_СУДЕЙСТВО", {k: (v.get_full_name() or v.get_username()) for k, v in (chiefs(cj) if cj else {}).items()})
