# После выкладки PR 165: numpy в образе, расчёт отбора на ЧМ-2027 и ОИ-2028 считается и ложится в кэш (как при
# первом открытии вкладки). База не меняется.
import time

import numpy

from apps.analytics import olympics, qualify

DRY = True

print("NUMPY", numpy.__version__, numpy.__file__)
for target in qualify.TARGETS:
    t = time.time()
    d = qualify.qualify(target)
    print("ЦЕЛЬ", target, round(time.time() - t, 1), "с", len(d["rows"]), "ожидаемо", d["expected"], d["expected_open"])
t = time.time()
olympics.olympics()
print("ПРОГРЕСС", round(time.time() - t, 1), "с")
