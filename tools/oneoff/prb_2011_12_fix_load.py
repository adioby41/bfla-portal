# ПРБ (юноши, девушки 2011-2012 гг.р.), Брест 16-17.06.2026: сверка архива с PDF и дозагрузка.
# В базе 663 строки из этого протокола (загружены раньше), но часть спортсменов не привязалась (даты «07 06 2011»
# у Гродненской, стипль-чез не разобран, ошибки раундов/результатов). Скрипт сверяет строки обычных видов (не многоборья)
# с итоговыми таблицами PDF: совпавшие оставляет (правит раунд/место/дату), недостающие добавляет, лишние удаляет.
# Многоборья не трогаем. Спортсмены только привязываются к существующим карточкам; при расхождении даты рождения верна база.
import base64, gzip, json, re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal

from django.db import transaction

from apps.athletes.models import Athlete, ArchiveCompetition, ProtocolResult
from apps.athletes.services import protocol_results as pr
from apps.competitions.models import Discipline

DRY = True

SRC = "2026__июнь__ПРБ 15-16.06.2026.pdf"
COMP = "Открытое первенство Республики Беларусь (юноши, девушки 2011-2012 гг.р.)"
ARCH = 45
DATA = """
H4sIAN7OE2sC/9V9W48et5nm/f4KIderb4tnUtdB7ibAYH6BN9aOM6vEhg/ZBQYDqKX4BHkj6+AZQ3Fiy7E3c7NxS1bHbbW69Rf6+0dLvvW1LL48FKuKZKsB
B7HZtrqep1jke3zef/3ZtdfeefdnVy797PTh9sbpwenz0/3TY/v/x6dPT09+9l8v/ex//Prt3b/w2ekR/GDfLb/+5n93i3Qg5PIgLxPtFt+5+r/d4i/c3//q
zdevun/4X69d+5+X6TAMbvGNq6+9fvXt8dfZX3WyvW5/6eHpY/enbm9f2r5/enL6ZPvJ6aPT/Uvuvzl9trl0et/+1sfbm9uP7CMduj/l7avvvHcNnslcEXRD
4Y/+3WvX3nO/UBi74v6lN9/77evu33E/fOvaa79yPyTuyV979+r46FTCoyv3b1z79W/hvx70v/2Xf/2JlDv29163D/V4RP0TGXdPD+AHx/bxn0Yo0ZcpOy9K
2EYRnxK3kuKETnNiPE7+0z6efZrTH8Mt8qnbItu97e2AD3OZiHPhgwxXBrUxHiESVlKEsElCyOAR8gB+87HbET4d30W/FnGZ8HOjQm8Y86lwKykq+DQVxKPi
C7svnton+NEn4qF9+N9vP8H7gro/byDnRQYRG+KTASspMsQ0GdQj42t3Qmxv2yeMHCD37WNfj1Jij45z2x/EbASixK2kKJHTlDCPki/d9bL9vX3KoxgpXzhS
Tg8jpLBz3CeUbbh/fsBKihQ1TQr3SPkGbpKj+DVjrxcL4CRGy3jzsvOihZPNQD1aYCVFi56mRXi0OINkHwwR+xQW/Yc+NV/bB7/hPqDwkLX7hVym53bfCLLR
yiMGVlLEmGlipE8MbIcT97vPsP9Ey5ewlQ6jpLDLhJ4bKXwjpE+KW0laasM0K8pj5Z7l5MA+kTVRtx/EvqVP7dPHWFGXiTwfVsgVpjdSeKwYt5JkZdqAJb4B
+9fTZ/YBjrafFN0+5DIZrK12XmzYHaG8PaKIW0myMW26Et90ves+ju0t2CEHhTvEckIvk3PihF4Z5EZ4h4mibiXJybT1Sn3r9U/2kHV7JGLOgzW33bMIngU3
D/O/mn8IOGELOGFnnPzNGU2WEcwHu2LRS/0yH3pwK8s9PulvkQdwuB7YDeKOV2THfmoffg+c4N2PPErsnaPPgxLr8BGfEuZWljt8akD3jd0A4OuexC7i+/aH
h/Yqvh4jxX47o3/elxR+xZ4c1DPatHAry50+5Xs639kHcSbbsd0QkZ2S+3T4ZarOgxIqNoN3lGjpVpY7f8r3d+5YzI9C52/0CfdH5xgTQc6DCG42zAsaaW1X
lvt9igVO8JF9sI+3N0+fBvcuHB7W/4l9Kedwogp360qPDeNWlrt8igdmfKu44ipGcveuuELIRhqPFViZdc/Il2iRyLtpF1lsSAqlG+adIAZWZt00Pimycfio
IRnMoOPUwMqsG8YnQ3UJH7WlhBhMCTGzbhifEt000tqMCnllYBvj7w7pVmZdMj4VPaLwDQkhesN9QpRbmXXPeIQgP6ZdaLEhKdQg/99ok/H/1TQppGMMrSEx
zDr+XiDaGLcyK7joE0O7xVwb0sL1hvGXaSGDS+DwWbFFnxfWKbbYkBUhNmrwWSF2aV5s0WeFd4otNmNFOw/YaJ8V45bmBRd9WkSXcFpDUviwkV5YgBDqlubF
GH1SZJd4mlhAipjw/ihzvrCf3CKcmkx2a3qTaN4xetSEFWvIyo30z1kBS8s9HS27hRmbcCJdJFoqnxPplpY7PFo3jh81YoIzlKcgcmCZRMW0n2OGbsHFJpyo
K4xuqPA5cbVZYrnDY2iXqFoTPrSz7P0YI1FDJsg47e4Y/1i9b2l4sv0DpsLduU/AWokdHJ7h6lHxxntvv37t6juXCUFk2IVL7j6DI9qe4Je2e//t9FEuoIgq
jGDhZdinP+y+8+/H//aMgt++d+3aFAuKmYvCgh9TdQsvkwCO6rHb0rMuV4z/Idye18fLNbxEXOT1WSwKMPRgwEjEgJHV9gEfLg4PWiAetJjeCnQuBV/C+bRn
n2EPrK1ja5ije+MBcOQCJEcxMvp8Fgp/FqrepiAXjxG5GXzz2y1Mbw82l4xvAefzXTQo+Eq+skvP3A8jjgmlPTaGwhtDVdwY9CJxYXcAw1uCTW8JPpeGhwD+
2Rjx2b6PbSrwP7Z7sQtUX/jrg10cJuRGaLQdhJ7eDmIuCRDd2950wWCfgHvAy5OoNaUz5nVNCphBFDBTbzPwi8MDinNKP8oZ3wlyLgMPrMn0h/FkjDug9yBl
/ygWxDLtWVD4fFTofFy3G8TF4oIoxAUp2BJqLg33HKNwbUI16fZDlySZE7WiXYxtidMjEiVH1m0NeRE5URum0RZhBfeHnkvHF2NCzdIQC3xbH+xx9OR0VRxd
vhOCvxNSsjHMNA0Kx6ngltiPF258BrHMG1DkcxitWqC7eqpYeuQFIThmZRfihGQLNjacIhuL01pfi2bs4vJCsTNCVYXoDabkOzA3P5qXfuaZRGttGpTGPpmu
tz34xeKC4ygOrxHFwTScORsfh5myB2c3SYQI5kf9GxIhNwSlPuxCvU0hLhYbYiNwmFdUCN5gHu7AsXgAj3AShrr3t3uuzsdlhCL1TeLy0O0jkfgj8WuZ1u0N
eTE58ZvxYaFCMAfT4RLKNyIGaAEV6RKV6lS0i/Fppi4gH0u2hphLxR+3t3aHZaT2vsDqEr3oQL6bqOi7aaYvJicKn6hKVIj4YDoeuD9he9PFxLfvY9M8c9WS
IVPLVd3wENjwqHi5mIvHB8cxUW4qRH4wFV/Z37+3q1TaHxEXGujU5dAG1ocOtRHYwRek2vZAudYLwwkqyVGoIGdh5AfT8QBc+7HBK1Li9120NNZVx/ahQePs
gS7MHphpIkjQg3AE8cDIvXIXWHo8chWrUyJd6KAD2hWwUELHdN20RhnGu6OVZY/SoETnrivmOn3i8mrwd49j2bXJZCvDjLBhXmCQDxvjJRNgYXE3uUHl9E0z
zVXAKwxeLe4bNxTHMvZhA0YPhbvj2w/LctzZwNtDpyggDAuLu8MNqox/APmij8JG10OwHcJCZ+LLbjQDjTY7zWx2Pg3ad0H/aJ/hUaIdDepV4+F/r8moEXCG
RDRgYXHDt6G+g/Wt3egfpDZ6Bj4Fe7HDd85RjT8sLO7wNlT3SvzUgO7LhcDCYukuQ3H95b69LU9m1B2GwadmwI1AwI1YLM5l2NCnSGI9cInynbCwWHzLMIK6
sl3fvrNYfsTNcfuw0Y8ili5R7WHrDfdC0W5hubqWYb4l9xVc19ED7nNn02IThuYr7+vBNkjDERaW62cZlKJrVGC+GvfP//Fl0DsfNoo55d/6qHlgvhzHj7XP
rFdwEunFYQW1cOtR//IXdWGHVtsPZ5/wZB+jaxyfdOTLIWdcNo4T9Rwn6mc5KdZrDN20j8fG+VnRcuIaXCntw4FEIr6wsNhXsRww1LbpDjeQXgkdlaMxGBwJ
5qiMXF5d/GpD/T3gFhY7LBZ/+Mm7lrNn21upbt4zO3Z/d/jtTx19bdmQmA252JOxbIigGuEZmDjB0T+RHoD7nnZiYc6dLwpIkH1zJHVIMJtBIAtgEIudG8uC
6pcKqMWAr/8HC4t9HCcpETDwg0X/4fYOWARPi+Oa1AU20hpetVnwW7ZhYbHDY1nonAepwoIYUKQDFhZ7P2QgWC0UVMl2N0Ckju/z5LHIe10OAsd0RTamOxSQ
QJCo7gH0Gka2QSbE/yJY3p4AgoIesLDcKbIEULQL4M3vhPui9TexO4EX5DhqEaAHRIBeLiNs8bOeeZ46HNCN9tJesLBcN9iSwAMFw49mmwajKE6fi9FNQvFs
ZlhIUlBgJoYijqdP4PqP6njc3d7efuik2BIZLqQ85vnM77x79epb165GpKXdSkjF87TXLN2kC+HdjUy5lcUaL2TQLJDuOAqDBS+SfGN7dkRhbGBdCHDKjN7H
wIxbWSznYgkQ6ERwmZ19CAklGoXGq/PQOdMRNzodC69KhODoVOCEZ44FVkCEioeOrLl4M/SdUsGjQXSAr0CE0Peimc6EUngBfIP2wQG8fXc/nuAdMNa4p04D
1YsEare+7zw7l0kuVmohgyGxWMLZoYxTBKmA8ZCR86lIQIUgIkLPcFsYeAF72xt49z+2+z/aDDY6SrQL+n+qjF5EboLDuJv0ebRYf0gGCs5wExFUvogU7pw9
4EaB+VNIGKwsvwgJap39FmyfRCoYdIyjYVSXHOtGAiXIU2awsvwyJKhZdGz1SpDwQoj1ckYgkHZkQ2wGxIZbWX4jEtQX+Y397U92spoRWdpDuA7idjI13Whg
eGogY7mpgbyABt8w+DNUgj2Pq2e61GJCWRT+6kcDx98GrCy/GwnXQdOwaxaOyoj+BX4UV+MVmRBSdRqCMBLLxpFkAQ0m2tm1F8+tHscjif32gfUUfRkzBiuL
hZmJfY4+GYb6VOCCCiZyFRW6gAqCpMz3wWI+mpF6G+uHeCcS5JWBoHEyTJLMOBlTQAJFhQbXIfv8ZIaCGU4xeDbj2+/9drpgONMxTzbcb/R0C7UK6ol9/lce
vsHwTYUe8AD5PesmH0OM5CiukBsVGBnl2WlD9AKjFxVfPr0IFKCGEoIaShZ2fAfoH0DppDvlvp9TPkn84Ra1sSuMXVV8/ewCEIAPPyErNHYH2L/M18hP90i0
/ACQhCnZ1Dz/+QXiAd8E0lTo4A44+MlR3A/TKony0tEOaomdY+y84iYQrz4BmiECNKvQox1gf1FRejbxqVDiehy9IdrhN3gDmJobQF4QErA1ZGp0YQf4H0Cl
0aO4EbSLqkXKCgbVEDm+B03NS0C92vApKi2DhQo91jHkLkkaZsxeCMiBmMWPsRFnpOHL1/jl64ovX7/6FFBUdAsLFTqoA/Rj28wjV2WXjIHEsZuGm3/Am79K
17QFbzB4ly+GDzw49D8fY6KxymvdEDp+7QOt0yJNKKqoc2GnZ/YZpsqtYy3CDff9oDEBRZ8+KQiAoGq6+zDF0GkHBDZf9N3DmU8bnvkEv3tS9u4LXH9Cg+6i
4+0nu3qB4MqLlks0tnUo6qeChSL4Bc4vwbLbY9bnMdSMHGw/SAT+YvlylzIlrx4JBV4fLqODYT43cZFEWnW87ZlPscFTqA1R4PEQPD1u3/4p+2WRPt0w2EPx
BDSKuqOToAssfIJV605gktBxYT/hmP9k7aBLiaDLIvueFNi4aJ7xnZdlkuNh/r1UdYzLeDV8/xp/7brsay+w80jUyoVo17JYF7QTtKKC4WE1DA2rSVJRYPWh
CcbfbT+IVQg6fn4YYz3RUkmWkW4shZ9TC7InHjZ7q2kiExYoAL+iHCBVeVqkKk9m4/8b2P2H5SUAbGiLW2LbT9Z8+fzVBs85vgZ5jYQXxv3ZWelDqntkutFU
Z3L/dbhQ2P+pJ31tCREXjxCODQVeJSGGuXghiRWrj8qJPptMd1WlLYHPBlXzbJAXhQaBaRC0RjYMM/DA7fPt3ugdz/wgKIQISFseND4hdM0TQl0sMiS2mWSN
JBmm4aeIQPSgdIJz16MBI+MHC1rsBuxCalJxN+iLQoPCdqOqMaAqYODO2TDg9I15mGhBTTch12CAodYaWKi4EczFoIFiP5IWDT1Vsxn4GkKIB6fPd+Kz+7ho
4CRXV04abwXsSw/1augY0uB9hYmgOIlMURJ5aRINc/BFTocxJ9VBGt+PDHWfwkKdXBqLSBA/BzojhuOUlhHhbVkg+IMglYSHLQ1Ir257+/RRXMjou2jP0eB3
4DYA79ePw0KljBpDkzzv2WeIzL7Iv33Z/O2joVoMDdVakVdjPBCzshbQ7bH5tPgoHA2kxruA4V3ASKXsGsOTK8EM/PBFQ3rQjflppr+EtKYBW0lMVsqvMdR+
99ApFu3EzaKiZtC4H8mx0saGoi/d5RYqJdoY6rxroNZSiQGKGaCV0m4Mdd3ZM98+xcfRMzGr2DOwV5OCAkuZ4yIbp8P/SSx4EDsCTOMUA9sIbBIJUynpxsQQ
2ESPx047+BTCSoPJqVCysefMNhLfjlJVSrwxgXutbkHAeT+Whc7LfYrm9yOKu7PCuDstMBFRxx3E1OyTfBg/Fj2xjvgdObSlwuA7sqz0lhYYjILhDkxrKgSJ
yKTLBGpuTc+HCZmKda6z4CjWfjDOLYgdDVmjGefiLxYLofjxo51FGLDwhUX/vv1lh5H2C5YRLnEc0IhmSWE9AsWOMy11nEvknwk3w6tPAd1o7xyAhYW5+Cn0
Ldrw1r1+v/0IFiq+fvLqE+AXYsDCwpx8FnuzFtx16BlGz1TF108vAgV+AwIsLMy7Z9Hfh4Tzo/GB4gJ230XmVJGmhz/Hr5/XfP3s1SeA4ZfPlubas9gbd9+u
vAI0vgJ0xU3ALxARBBOxdFpwloNmjVhr0HN8EXJ0Ea7cBuIiUIBsYY5s4RnJ9Sz6b5yG5VlXSmAHQSQ5KuHJG758jJzU9ALkqw4fDezkRWNc1WzkTfpvV754
jHzdzGcEX73S8Ce8//hbX4TcpcSe2IPNxbtcK9bx9ha2fR44AWewjY9iNYes3RZgA9oCbHHmHJGAxxiOMmRZ+eaTn0a/4Whgw4Of4a+ArcibIxLwQENQ6p4x
0HB8/0ND8BKDl8vz5h54MQy95CdWUqAxBXp55hxRQNq3Yq8DL/DmF2J5xhyB79KOuxI+tnvLlLgKphkIpEXlBjoky6fS8jvSz5RXhi/x11/YnygK4DduxF0H
3O82gIXlyXEE3Lf3/9OCPnLVMrMUCMaSoZYEMEwAW54aRwTI4NDblYfgbf81dGs62e74QNuWX77CW1/J5QlyRIDqo0GxjgCNLT+9PCOO8Ot+QgQrOcCbQMvl
+XBEgmmtw7EGukDyM25hefrbR44kWKoqEazDLBnCLIsOPVpg6SHZlQZKBOug+0JzsFAEvcDOQ7Ir9yCCt7ermI86++lcr/KHE9QmQWMSyspfCqw9wvrJMawh
QaImbFgoIqHA5iO8txzDGirURvvWv1sooqLACkRyLE0UuFdFv35Rs/YFYZc9ZBhK0Geqf9yNJ/AVWC/8KYW4ICRQTAKtUf+C8Tfusa3AA8E8kIqbQV4sMij+
MkpSInQ2Dx2kGSpwgY1GyipuDHXxCGH4xGBVamYwF9/ZD+T2aDVs/zAGiF5OmOwnh6OLiV6rtQzIDSHIhCI1zwp9MWiw1rPB5rSpUT+DGais5LP+9aPCKVmz
cEoK82qDR0aTLNJsFrNxN2u+X88A5YgBWq9qVsrhotDga9jCQo16GcxAM62eChsBnwO04jkgyYWhAZ8IdepnMAN3xjgirhw4azKNYVd++UgD7H6bHSxU3AL0
1SeA4cOQ8YXiE1nszUR51jOg8BZQpk4JjZSsl/jEehZ8kVdYqFREIyUPBho+t89xvbzZWjU/Aw3+DMrC6wVlNFKGnWQ/ZPrto/obZKKTrgIB+CswplIRjZSJ
MTbxoyA587dAiWYtDQpn1VRZVq2gmkZK1UeEYz0HBHNAKpXUSKn7KBJV4MBgDkylwhopTQ/xhfUUUI0ooLpSiY1UQw8RkvUU+HI0sFCpyEYq0kuOZj0Nvrgt
LFQqtZGKttdmWk+AwCeiqFRqIxVrK8y1HrvG2HWlChupULbZFdrZB/soVlkeS6IMjd+6wXdAmUlUUGIjlegtwbKWDr0ZfA/BLVQqvpFKBnQcp+yCpKvorALW
lgJkGekyy6igBkcqPA3kxP4pT0IRmruWkBtwGsYvA+U33DbgAEWLdOEInIIaHKl0Twma9VSgxgNd2HhQUIkjVVN5qvXQfWUuWKhUeSP1gPTZ9u3F8CyWRPkM
DKUbu/l/8XSK13vRggh8KvKyU7HARNS+ifhXZwbb57q9uySK7WTeOKekNwJ/CKLsQygwEDUN6rDARo71H8YiqFPyvevBG3wgmrIDscA61L51+Gf7RE/we0/G
S8bia94YvMLgi1IorMA81L55+DVocD2KnQN/g60fi543NQjYgNQXYKEIfoGJqEVUhCy0B06f2iPwJOEbmbbfvkWsCKJAFRlFrMAs1Hg63AG0H34UDxzn7WPR
9kpsWY8ptQpacY+gpiTgIadJ19g8bsuADoKnN+JFFVO7oGmspC0HJpNQjhbpZ+1jMrQ9Giqr8/lcIHG2BgqNrzR60keYj2MOeHF9uiAofgwLL1MwbzSeRnbg
bnvHi6uSrehjTT5ph9nvR4OFFGZagJnhRix3rI1xovniS+3eNUVFZbCQws0KcPMe2mPrEDOGEDOWQswLEKORd/bA/h5qzH+fkNmBjfAs4u3Qhph9iS1YSGEW
BZglbrDMiYvB7o702NAJaaE1iPFQBoGHMswb06QjdlwzSZV1uP1GS1hI4VYFuDU6x6C1ELbw0xjmw2grjUWsWyHmKI4DCynEugBx1FYb2+jib/uzXfgm1kgv
/SRPZeR+8AYWUsin1dQ1ls21VtkP209AN6e8jZSQhucYR7K5sJC0TIYCyKE59hhnsTKvFxf3VAar8OtVaTOswA5Dwqh/dLZnrtEltp/tLSXaATYEATbJW6pg
eI5GYqAPINDykQu5QDHf03IpZDPRFrwGttgQ3/R0C0nYBTYYkr1spoKyDrTf2yVwb9fM4TgaST3+0T5FqnA/KfclGl7MYiM4AizSR1eBDWY6Sb2sA42+aJH7
ogvMMCTv922uCi1zkEEIpZ2LIVH1ESwkYRdYYUjQ79vdu07IeScsbii7anddzQNdYIgFAn77pz+AjE1pG/8YOibtAPuZVFhIAp62vwwS7Wsq5rEGuEKyjbCQ
jJUMBcBDKwyk+sJQyYuMSeRN5xV71gH2JbtgIQmYFACmKD/mSuqPwv6ShDbd6EM2g6vx+9W590sL4LKI8xwVYowqEY4BId0QrsZwk3Y2ZQVweaBBe3SW+vfh
PoSCoONU7G/UG6DtgKNtrXPbmhcAF8h1dvdQ9Oj6HOb2HUeEmGgrd5lcGQakOiMHpDozXeqDAMugBPSHVKNgphAWYmE0m+4vAZ7JaQjcJSRwl9CsmL5dpH06
5dfi1qgtxC0sDuvbRTZHMyLXGzqlFbEeODUIODWLA/t2kYffdpjMeAhuRnzAHlVt8aLQkM6EhngBXhFYn86H2ts9zqyBo6bxJjc4eWUyyStRgF2iMr4DKGy+
jvFONT7mG9/Wo/arvGFhcYjfLqogPPZs9DdAPP5xWL2VKlxjfpCsNnK4yfx6ZnuTkcVRfruoI32OO7NzenuziX6mGnD9j1sOmY9bF+A17fs616MmSCBMEiQQ
Niu+Twc2hH1LrigRB7zT5ajG9yqbYJYCYZZieYTfgiY4qQHJ2Y/C+O9DkIj9e7x/daAdXrfCr1vR5fF+C9230f66vTlqIMa71CYrst3bV20poGgonKRoKNy8
DIClwLfXziKh78cDZ38Z1YCj71823/oWq8TgV+QBLHiOhwCkgKc1HMiElk0N2ALDFnJ5JsDCxg1aTv76OLRVJ4dCw1+twWuBwGuxPCtgwePBRy5oum+9sjvg
lZb3KUMHBmm85dlG+fDdwvL8gIWv+vRd1ICuKYKu6fIcgYWuW7Zk1gDsj/2WeOz3vPyABWzatpesh8zRmFfJ0ZjXeRkCOvAhGOz6Q7zrNH2iq8vUtIbNBwSb
L08PWNQEuaOwhXdSJJHP+vOkBcOb32YcJYUcdro8VWDB034tdTXgSwxf0uWpAwufBZnP5+Fuz1WLUz+/3QY0/sylWp5AsKA5usUOYHBZYLJPyYzkGybWA5fY
Y5EZj4UWmG5c9GgmXw8cC+1IlQ6/0AKrjcseDWPrcZsN9XL80i0kgRfYazwyrseijESWc74Za26oGlQ0Lk2maJwWWGtct+6QXA2aUNQHomimD4QWWGzcBMOJ
QFQwkkfIJ0bHwtps2ZLG8HX5dApnrPrQiRtPP68H5uW+H0okieojfBApZpmsy2MTOeF10K2NanzobmVWzgxBxzNqXJjtSWyr74aWRCYT5RsF1gIWFAMWdFaq
DAFmfTpC1sHG4rEkUI+dJR1uYfM+bV7rYGs0eZk4KRgxK1mGYEc0Ire3RmcU+95jMOZ6dMK6mZg1uhY21xg217OyZQi27FVbvQo4IRvtA2duZVauDAFX7QuN
10GmaEwEYRTNiZglCGwhdyo/XQebbbR/cTG3MitfhmCbKmWJsh1k3DFBWLZlYpjGjOQdv3I5o9isnGS316hW0BCzQKY4YSJji5MC2yym5wgyxzewbFNuVjBp
iFmhTi/CVKbVixQYZUi88SEAO4Ri+kh/W6ooc2iHmRI0IJpwgiZEz5PxtZhZv7rMddjFhiDsbmVeUgxh50FeaHS9Pgy1FyY60kf9iXb3l7VMFELvVuZlxRD6
YCCaRf08VtCTMFJcTKmddebEh/xzXAyZBm1SYJ4pGd5d4/0VG4UX/75ZOxd7QmNjniKvRRvpzh6dqlRh5vUxM5io7RkmCrhKkOfEt9yJToMTfU2AgaIkSdN6
xfXwNeqGI0xn2uFoAXyKzvYXzxIzUDNx1FGXQLSG71c5OfhSLA85UI7lRk5OfwRfLEiOfRYKCoWfegPIJnBKTMYp4QWQea/a+9Xg6bBh0r/R3MryoANFiZKG
dejrwROkyO8MOWKWhx4oypbcg4DKo7KjjbY+2ijdEP9k525lecCBohxJ9cr79ZAZPs05y5zmugCy7lO0WQO6GTD0FTEHyk3wsn+w59lJrnIzsdedzdr4xXM0
hItwjqZwzYw/UDHg6BporT2JyepPagZOSuyvZ0CgAQPOUxMrghFUkF4Vq+vBK6QhS7hCIrIzwxJU4FzRUbqHMHHiQZyRNH7t1loV2EUVYkVwggqGE8LuQ0/N
HMy6Ly5B2PiSM2gEJeEGzaCcGaCggqM3vw9b+4MY/uSuHzv+WWvsfMDY+YroBMXj2kfooRk3Vf8hOrx2zgPofEWcgoqg8uVsnNAMC36gzY1YszEMIzdsRcyC
iiBmAWP1EkoPuyLWy8nLnrY+7RnZMH/fC7syr4AXMaDj/UjxYu2Rg+93TMRU5qbKG2tQoAimQJF5Fb2IA9O+R2M9br6Rvp3nhNfMvJpeHzeaNPwlpI0jJ95B
aoJaW8uWCaSNQISYrfmBEJOg1A0SDPHGlHj5bn5AzGrU1ndBQRrJMkEaWmDQSdqv5IsITIBbKYxI8ytkQBkn64zkMk6T9W6Ms35FX2vBc1QXYw2yTF0MLQDP
W5d9rYesAshqufixhSzQtNQno8qNBQ2zQkvLQ8yEuM9a4MHoaIFnR88TS2AoIvfFqGeeqonZBSOjWnT5jPJa4NZJ8echCreyXCmBodjcv0Ov4ckYeZ+ZVB2m
tERXgrcmrESTkk2mi14WgNd9Kt9WAmcUDzlSNFM9oQqAm/ZFMmtBM1SqTxXL1OpPF28zFJn793HEXWqCBbSkbG/EInKsIWxON4M/+lG7leWiCQzF4+6AmOon
OfHvb2Cq06G1Z5/HZvw1hc/wFGzN0npHBfIJDAXkGteNrIRvrzFf/ZwamZE/L9BQYCgs16ROahVqAf1n3B/klJXFLrDdcDBu11GYiE5MKL+zttiVwdiVWaGa
wFA07g4Me7+Zmlz1BK672J1GdEPcRCB5LwYrK2QTWBCJO97+H/yFT83tFBM9SWWoMz6qPeLCMaY607cw/YnzQfYtHqpBgkEFglSbTIEgLSBB9aufqUCAG8+D
TnqSETRkBQTothU0NUBTPLbW0IxUKS8AbdA373b09+OsPny7JaJS1mfL6wnUAC5R/Yy719kKv42ToV0JSQ3ACn/fRmW+b1kAmPTMq6+mQDg5LD/FymBludfG
CUUX+6G92P+QUoaZHkfY+KoTrs18UD4FbmW5D8cJC+Tzb6SsunRB0VSepQ50v67GQV/hxnHCW+YbaiDW6JNnsLLCd+NE9CimqICdsI3xp/HCygq/jRPZJ6de
A73ccP/Nw8oK/40T1TezWoMFg1TnGays8OQ40bGuj3gNXVpNhLbf/5SgKYwMVlZ4c5x0rCOsw4CvocNgZYUSHqdDXAkPnLqYEl5GyphfpkNjBphGYjoMVlaI
4XEahi6fQII1Gr26u73tyElmX9nEKBU2YA7cSmFEw7hsHJpEKnjuG5hMPXPF+iSl1gI3wfwvkxkARguA8z5pyJXAKUOxO+HkH83yLhiucOhuf+xRT4SpYbLh
9VgejjWEzdmG+4OStFtZ3gnDUa9f0yTkSvCurxFJ1buV5Z0wXOHAFQh6nmlBpoezxg0d1fJbJ4MTfEVacbCyvBmGK90jLbcWNyFIqUDCyvKuGK5Mz7zcavwM
dfhKWFneIsP10CtFsxY7w5a9ZDnL3hRgJ0Gwem/n2pwE48VfTlnEvnfREjtXWNEcVlZ0yHBNI5fcaNMFFv3n0eEU+UB1GeScctzg9PL8JjgJK8uNOYGGczTJ
TtVAbj/rgeMPfVjR2SzQbI4mMfoayAVFiTkJK8vNOYGmdDQO2K7nAPTcia8TKd3KcttO4JkdbWIYNbAT3CIhVa5FQhRg94/5byBfcRLXfP4CLvf96O5XE60R
NdCzAeu5myEj6C4L0Pvn/J8hJf08vvefwJDQuOgznagaX4+ehpP1FM2N1lMF6Fm/6E0NBqhABp7iYpWBJxgPxlhEq64yBg70DNCkP/fu279+69rVy//y3m/e
8uFD96G1pIDqHy/Z8+b69tbp3x3vGWuHoZQ8LKy48pGF+5MJG4QwMlNDaTfwDCl65GamFoDH+drxcks6N9/hYZpjG6jsBt/PVMLCiqsfGbmjAvpTZ+cX64i6
TlDeCT7dKL81zi6suPR1MC8Xvu9M10hkwnlf/FgzOCMZXHDz60j94fbj8Oz7fGwEjkSx0pHL+tAphr7m2tcCNwQGdSkuYOsUMWJKqqYfbLzj2YrrXstIM+xh
XDs479GTTDSjMgcETbSBhRU3vsY+rv2qYxnrbAx33AZDPwoEpmBFZEdojUoWnESj/QJSSSsnMv2+JSF2/rNMLPc8aSgI8ght8PUPfYOJ0o0DSN/HypBpRmi4
OgeaIA40WaGEIgxO4Lrf+uxsbHiBhDrNCy1Xxy81wi/XSLQKE4wMOAt+xE3Ae2ANPIpNxzDdOGD4O2BrVFGEQWPG7Yu+CYWLx0HxQmrEOMwASrl/C/FnfcGN
YOhmFCvcIInmuoH8F3jC7npM1HEkZtZm9bAaUBHIJeTUEmgBFQYPnU/lO1KBUON3UbcnQOLvYY3Mo8Tz36A3JboHJmr0Xc+l6EvEgIlY7iBJToJR3Rbs9hae
dpiPC8lMFXMTDgS+INJdqKKABDwZ7gBCBAepto0HMJAjqhbV95vwm89hYbnDJJHIwkMI2R2CJODTsoJ++0cOXQkgeB+s0YeUSGjhIbx7p/t7M64e9icIFh+N
z4UrnVhHIgasKjNkRGV0AREiKAn43u6CH2fOvJVdKRCYArFCPlJyGY0c7c+cfTyOyhz6EkExEWvS5BIpM7hxuE9jIx3yMxSJ37DcngWkrzbk5NUKjEck0fCi
1m/7yaLGH5dE7csH0k3OySaTEgPKIHXNsSAqIsI0URQ/phWHV5aLAmsaCTp8uv39mD+1bCzZHWHgqT0jKOkwZJIOBRqUUpD2UZdrb/72n2MsfPkT7Eunjy9Z
Hw+cuO3NtLst0UwvmZnoNd0yI40OnQvra+/H5jvtjOoIdpGJNlTFTv1p4hsql7c/q2Fol3Coipog1OlCcVaAmkbe+FhJ8LS4ftD1u/MO2AXqCBTpfkBeAL15
iq0qdL+6QmRqK0QBdt42t1wVufLLxe0/L++CVoPokWaqi58h/Gx5C7QaZPsMU1X0HKHnbHn3sxpUfCZS+NWnJyKlVV3q4iYIN1ne+6yQtEX1Yoq6yNEhz1d0
QCukb9EsnXhODEwbdYoMQRXZ2AMRbYS7Dy1RNxKmnep15jN05s/1cxAFpHUhXV3wHIHnK3qgFaFtk6hVofutEiLXKFFg4hEWylPGTLz0UE/V65370rsiI7xb
0PmskNbFf4ydjjPeuNvsPU57jr50nvvSC8w70qh2qiLkX/5D6dzD3c+mIMuWKdElwHNd7kieUeTEGaexoxHk1YsD6qNHVp0kK0IWaA75fZia8Sj0YwJp8bh4
menGgkAXXHpSWMH9hmZ07/Q5w/khGTEv2Q05R148VysiGAqXRx1C8CY56PP7VI8IJP7SyZ76LKBbntMVsQw8u7t+mqc6fn/wq8iMfS248oI53k2Sv/U5QPcA
XRPVUKGh5+Z6P8HYE/1xoxh3v/fvT8MUmVmYBTENFXYJHW3/YH9x9By4O6ZuoGF4LxrKZf3OAaR6kgllF8Q4kPRH5SqQ+tjRGUjomjAHEgC5C3mr6/ExK8lG
yXFiYL8jYECfQVqlvSTOoVQwR+w5TA0tHnqteloCA7oDBr0mwoE0QGDIzq5VshQ+yUm81YePjv+BrYlxKNOjKrI+CegMGFZFO/TQuiSyMgEc9UzwXMtEgSWI
OiZdxvJ7F+kCW+glwxfVSYf34KiCRPrRwBANbE0MBMuD1C6Cqw5foxCQlvOmKiL4LCx4svbQ+zMsQdYPOkHQybxxigg671PbVJ0GhWiYO1ER0YCDgLctwqOU
ZkjcG+64B8rB0wJLEPVR/nmUfS2XyiCZQarVoftKaDyjg0YLLEAdm6f6kxhaIOL/FMSvD1KRQRcZUt2o8KuAc0PUaYE9qDtWfZ4nFQW2IWqk/AJ0oG9bEiJj
PXYSoOd9K8wgoMAuNEP7LpHqFPh1jTxT10gLLEPUSNm40LU+GchM5mldkQL7EHVUNuoQqE4CQ3cFS98VBVaiCQezRifx3rcPF78ou4KnaAekVdVogZ1oOGoo
PRkLAlKaoYd5Wb2eQcPy7CktsBQNHtf6otQz3AnfBbsAdKEz2lrnmDcrSx0bGX4EIByciBzli6NIUkfznTfefPfyW++9i8v+IWH5dFdzdnDJRezdzZNpL1fo
S4CF5QlkjYZTn81zs4ddrChwYkYzxNDSRaH1WJDIcIaF5YlkLf3D8EtIH91y7uGs4jjaBfmAkS/PHWvJg5Ffo4Ru5NUfQ4H0cSxiaHoAH9Bc9ky0kBcgF0HW
8AC85OiH/+KGiFRP0A6vHY8mJ7nJ5KIAvUToD1/SlQwuwGjLB+SMO2HnGPuKmc0aVY1AvUTqwL97JpMfmQmUngVRE/tAEPaBLM8Taxm4xXbX/370AcIA2Q0o
CvxxarphI+x4IlJ2IJIuwI7rZE7gnDsqrH0fJdJpD9yaYxFJvjwvrIMqGWdsPYuV/2Y6fUhQIdAMPcMSmoytyAxrVB7zcFf+7XTSo00vXzlL30lsJgdEUD8U
0oaIylWSGlXJ3IUH+vvZqRdGAKJBkLEuNpkknQ8+19uKp+GQ2cNwPAYMwXOsn+5uvEf2f9/DcRdkS3ftUZG7T2WmotXlgeH7j2XuP1rAg2/z/V9r6D5fEPxw
lo/swwDBNwHJ3ASsgAERVkvBAIVj6PGMfA2ZlPE4G5H2YkJjJvSK6bcmmBEI2OEaKK2fJnl18er4Kca/onbSoCmB93aXwn5cYX06KporHqjLxCy1EFnABJ4U
eBP6w05iFsJxNDhOeDfkBCNfYRMbEsxYOP1hVzv6NDIhNDpdYMhUS9RGz/F7T1cPT1vFBs0IvL+7EZ1N8r6blVieIaKZFFlVDsxGe4aB++fl9rFBMwKhKSh1
ArjB59/HGRhnhIpeDDDEwBob2dBYRiTRRDOdNs6NCq5Mgy8nZzJqcgUVlIYyHA2HTqn3iysnxvIB2gk8RV9BJhBcYBZSHpSPnhlF+8XNRA5+r3fvK9+YnPBN
gU1IRapVck7xiOxlCemN8t6+++cVtZOGhqppN6CNKBoWmz4DTGbcUmUifN19nZHdL6ihNGjKFigzubHgUE4cdpYlCRC+TkJLAnwZIJ2RASqonjQ0FNuNthN9
CU97mCokH7qArxwlMWje1mduAM4Y/I4Hi6bnhstMT1FVKn7+j3WpQGO3PoUgAfg/6VB52kU2vUyjn//ynyrzgBTRwDHajxXNfJ47DOQFRR+KJ1yHGdIR/A/H
kzLy9mmmWOgVx8/aJkhf//U7v3rvHYT9C0hFniHfyRA9zUWLOdZM4TnRlEkZQKM7FUbUgo9zJjyXM6EF+JvnCOshR8WSLFMtyQqQ41mb9kR3v9bu7k8K1TNI
UDzfBDndCL8izi0sV1Q3qE62SZ6sFvYBxYFhYbmQujFD67xwJeRMoVwALCzXTjeGtMwK10PtezmwsFww3RjaMylaiwWCvnhYWK6Wbkzjsq9KuNc7OQg2apiH
y/3ZzqA6Kdf4NX7V64WALoLJ4T/GlFIy5zsMk24Mu4IZi3DL9tVuryx21T7fPRd7xoVhuO6Bza57eBk/G/jQL9tdkweG5iu6hcUmvaWB9Cr/qEkCRS3isLDY
vLcsdCgDqovfH5ACC4uNfIuf9Uv41+XBj/LCwmKD3/LA26a6KmKnBtW8u4XFFr+FLtAnsJN7T/XJTp2GXT4EqpBoEiws9gAsC0gwZ3vLerq3zg6By/Z8HEPf
t+Pnwn84NyDWN+9Ohh5fBMVaqTQnlqoLCEGJH3jjTj/oRrxF0gmpjDfpjWjgPyerV5MHihojYGHx/CTLg0b983u7iGdEPiSroeECf10YIEg/BBaWD06yFJjW
ueC68P2rARaWT0xigwj6pe2zjGmwqKTQtJaGznRO16ViGBAVw/L5QJYJ0i8rXpEHYjbE7xKzC8tnRlkemmeBKqJfnwhF4LG2orMFn0Nc/GbYLZ1Tj89lQv7l
td9dtb8yz4C7ip+7bHRGSRunQkQuFTJZFMUG4x+G3+5Chc/OUl2l40J0JnRQCzzXqE8OFhbXyjOChiJV1hGvCNuXEoSFxQXyFjZpnQSqBl0iSWlYWFwRb6HT
UEgQzMBIHigZF6Z54fxq4ClWj6cZ+XhRAJ61bgeYDT2nCiE3lKN3T1ccdYThSnDn+++FY8AS4pG8B2gmN8qz92FhxRGHwoONS54qU8ElooLLFcceChFm5OPS
WupUdYEuUA08LKw49jiNuDwHztgqjYiSjIB+ZeiDRNCHNYceCgk2KHyuCn/YED8J6hYWN/5Y+LxH+0NNCijbGD/k4RYWdwBZCkTbDqCq4AlSToaFxQ1AFrzs
0QBUlYIBjY+HhcUdQJYC1VoN443XfvMbizmL/tlYduKW0iafIhvj2TywsDw7SDTugHy2vWWP/pPi4adOFm9ojlsyNPvULSzPBhKsD9lS96geCbj5T+aa/1gB
CyYyOim66RMTwsbYHmmOXBhUAAULy/OABBW8jZ7ccVjWmvNuSfttLzQqd4OF5Xk/goUgTx85Ezfe3PI5OH/HkZDGoNojx36OyPk5sgA5DYYF7Y35rcIRoKMI
Ku+BnBuEnK9I9ZGY1CN849EBoGdHYbziq8MV5+AKjF8sz+wRw4Oz/vDFSXew/WDWWQ9qjx3OesE3yt8FbmF5Xo+g0rdvIW3nCh4D53as+XBh3li5I+tw2pON
8k89t7Aio0cMnpN3bE3LvWida6zyjQYtPM2AS46AS74il0dMMBQGzvtoB8vd7W3X45As8e1z0w94OtSQKXQoSOIRo9vWfFaDXrny0SI3vdr653OQ03nVeEyk
zsT0pz8CiiI8jUoaanOALkGdU70u4ICn+xxSk4JydU80099clwmKyjtgYbnTQ4P6r/3tx7F5mX+Cvq6D07+fzY9ApiAxvfD78U5YWO76UBTwuQOv2EKEXx49
G5JBn4mgX10eBpzYHjKJbVnAQ0PFo6rIucQ9fjLT46cKkBs8MRG+gAVTc0VmZFptDmbk+qadAoqKnO6PJS2hO/j/xrBHIuuXE36vi1+guB8sLHcHKCptur+b
GvwkHv6ZLoSm3XYC3xA/4+8WVjgHVNBeBcG1ifAbRXi2UaTATkKVTn1qgutyMiCvGRZWeA9U8GCm3hgID6qAov2hcEOm+0Pf+PU/v1EyIeGxfRV7jgCYkZDS
zkUhcpKOkBdsBsPDfhn3IqDIKxgmN5oHezHwuhN4PyFOMvnwgtduknJQRXFxki8AqoxcIeRqRYcQRaGSL3f1fs/jNa/5gkflf/cXhwMVjlM9uxWKE2PWOMhE
i88LvShAr5Fp8BjGyd5Oi38kyx9d2Ez04gAdfmqFb4AiJ9/AyLBPYkGzF/USsc7wPq+/bpM0Y8MQVoSAcxSvAoRJw3D+R04AkdG+qUpC7eAZQzWwX0E0YB/y
ZMfxgMmnST00mqmNWsZCrvp/I9FpIFe0DzOm0GkwXvUfzwsTsExh3LkyQAsY0ChL7iygj+aN1eaZMVkN8AuEX6y4DRkL26GcDxBMVc2OFCavJPrpcBlD9bFf
75RQdr5h+iSYCp2YXOigASfodlxhIDBUJ/sAOmGcgfhjykRItRD3/ixKSZAFJOCogZMIGztGI9OmE22CY7yAvYoUqAIKWHut1POkQBdQwNsNW28AnaOTkYvl
IUSGEimfu7JBkEAsVZHIDpE9V/QFYUPGZdAXOKbWo2byd9Hzj+ZyqudKQIFlGJTNHsCHX34BjG0zPT99jj59viI0yFAC6Y8QBngMZ1zKT45bh05aqKd/wNA2
YGJFczBD2aSHkCQYa6dPrEVwY47PbDJVNm+9ee3q5d+95lCkmdjuXbKYxwHfJ6fPMmJyKF7A0vGC6c4xhspJH4Ah8ASMgQ9cpgA7C0ejZmiqWdaFjmgvHgTi
YUW/LEPlpXd2OdWDGSXFoUn0aqBnBejDNvm9sZEu/AaSZaYTRXa18SONrbTEFi/AzyLiUifW//kkPAyTgVNQWktHzs4NvyjAzyNKaydnpzDOF6XKq4dMmV1t
9AShJ8sbyVgkZfKiebi4xJjQjt9+MXpVgN63Bu9Zj/hJVCbceQjOUpoVKq+LnKJTj850gRBy1SMasJCBXCclEothGa2YSRY4Y4Go6smuoe3mbK3JbMCsPhN0
o9F+0MttAM78U/AvrmgArICIcFA6LJJzDc+VAVbAAJotbi1ztxuep9pq003VuchICxaQ0N5GLrcGOJP/9v8BKY9LhYNWAgA="""
want = [json.loads(l) for l in gzip.decompress(base64.b64decode("".join(DATA.split()))).decode().splitlines()]
print("строк в PDF (обычные виды):", len(want))

def norm(s):
    return (s or "").lower().replace("ё", "е").strip()

REGULAR = re.compile(r"\. (Юноши|Девушки)\.?$")
rows = list(ProtocolResult.objects.filter(source=SRC).select_related("athlete", "discipline"))
reg = [r for r in rows if REGULAR.search(r.event_label or "")]
print("в базе строк протокола:", len(rows), "из них обычные виды:", len(reg), "многоборья:", len(rows) - len(reg))

people = defaultdict(list)
by_last_dob, by_first_dob = defaultdict(list), defaultdict(list)
for a in Athlete.objects.exclude(status=Athlete.Status.GUEST).only("pk", "last_name", "first_name", "birth_date", "sex", "former_names"):
    for nm in {norm(a.last_name)} | {norm(x) for x in (a.former_names or "").split(",") if x.strip()}:
        people[(nm, norm(a.first_name))].append(a)
        by_last_dob[(nm, a.birth_date.isoformat())].append(a)
    by_first_dob[(norm(a.first_name), a.birth_date.isoformat())].append(a)
linked = defaultdict(set)          # кто уже привязан к этому протоколу под тем же именем
for r in rows:
    linked[(norm(r.athlete.last_name), norm(r.athlete.first_name))].add(r.athlete_id)

def show(a):
    return f"#{a.pk} {a.last_name} {a.first_name} {a.birth_date:%d.%m.%Y}"

# Опечатки в протоколе: та же дата рождения, фамилия/имя отличаются на букву — карточка уже есть
ALIAS = {("Макей", "Софья", "2012-06-01"): 50805, ("Бохон", "Андрей", "2012-12-13"): 52992,
         ("Юнчик", "Анна", "2012-11-30"): 47139, ("Багай", "Алисия", "2011-07-07"): 47791,
         ("Андреенко", "Милана", "2011-11-21"): 18817, ("Траянова", "Кристина", "2011-03-24"): 49799,
         ("Шингерей", "Анна", "2012-08-29"): 52819, ("Шершинь", "Максим", "2011-07-20"): 14807,
         ("Вычыкова-Смелякова", "Злата", "2012-11-26"): 15906}
resolved, unresolved = {}, {}
for w in want:
    key = (w["last"], w["first"], w["dob"])
    if key in resolved or key in unresolved:
        continue
    if key in ALIAS:
        resolved[key] = Athlete.objects.get(pk=ALIAS[key]); print("ОПЕЧАТКА", key, "->", show(resolved[key])); continue
    cands = people[(norm(w["last"]), norm(w["first"]))]
    exact = [a for a in cands if a.birth_date.isoformat() == w["dob"]]
    if len(exact) == 1:
        resolved[key] = exact[0]; continue
    y, md = int(w["dob"][:4]), w["dob"][5:]
    near = [a for a in cands if not exact and (a.pk in linked[(norm(w["last"]), norm(w["first"]))]
            or abs(a.birth_date.year - y) <= 1 and (a.birth_date.strftime("%m-%d") == md or a.birth_date.year == y)
            or a.birth_date.strftime("%d-%m") == md)]
    if len(near) == 1:
        resolved[key] = near[0]; print("ДАТА ИЗ БАЗЫ", key, "->", show(near[0])); continue
    hint = [("несколько: " if exact else "кандидат: ") + show(a) for a in (exact or cands)]
    hint += ["другое имя: " + show(a) for a in by_last_dob[(norm(w["last"]), w["dob"])]]
    hint += ["другая фамилия: " + show(a) for a in by_first_dob[(norm(w["first"]), w["dob"])]]
    unresolved[key] = hint
print(f"\nспортсменов: {len(resolved) + len(unresolved)}, найдено {len(resolved)}, не найдено {len(unresolved)}")
for k, h in unresolved.items():
    print("НЕТ |", *k, "|", " / ".join(h) or "-")
for key, a in resolved.items():
    w = next(x for x in want if (x["last"], x["first"], x["dob"]) == key)
    if a.sex != w["sex"]:
        print("ПОЛ НЕ СОВПАЛ", key, show(a), a.sex)

base = Discipline.objects.get(code="steeple-2000")
sp, made = Discipline.objects.get_or_create(code="steeple-1500", defaults=dict(
    name="1500 м с/п", short_name="1500сп", group=base.group, unit=base.unit, sex="", distance_m=1500,
    short_track=False, implement="", sort_order=max(base.sort_order - 1, 0)))
print("вид steeple-1500:", "создан" if made else "уже есть", sp.pk, sp.name, "| образец", base.name, base.sex, base.sort_order)
disc = {d.code: d for d in Discipline.objects.all()}
for c in {w["code"] for w in want}:
    if c not in disc:
        print("НЕТ ДИСЦИПЛИНЫ", c)

def same_result(r, w):
    if r.result == w["result"]:
        return True
    return w["value"] is not None and r.value is not None and abs(r.value - Decimal(str(w["value"]))) < Decimal("0.0005")

stats = Counter()
with transaction.atomic():
    free = list(reg)
    to_create, touched = [], set()
    for w in want:
        a = resolved.get((w["last"], w["first"], w["dob"]))
        if a is None or w["code"] not in disc:
            stats["пропущено: нет спортсмена/вида"] += 1
            continue
        d = disc[w["code"]]
        cand = [r for r in free if r.athlete_id == a.pk and r.discipline_id == d.pk and same_result(r, w)]
        cand.sort(key=lambda r: (r.round != w["round"], r.date.isoformat() != w["date"]))
        day = date.fromisoformat(w["date"])
        if cand:
            r = cand[0]; free.remove(r)
            ch = {}
            for f, v in (("round", w["round"]), ("place", w["place"]), ("date", day), ("result", w["result"])):
                if getattr(r, f) != v:
                    ch[f] = (getattr(r, f), v); setattr(r, f, v)
            if ch:
                r.save(update_fields=list(ch)); touched.add(a.pk); stats["исправлено"] += 1
                print("ПРАВКА", show(a), w["code"], w["result"], {k: (str(x), str(y)) for k, (x, y) in ch.items()})
            else:
                stats["совпало"] += 1
        else:
            to_create.append(ProtocolResult(
                athlete=a, discipline=d, result=w["result"],
                value=Decimal(str(w["value"])).quantize(Decimal("0.001")) if w["value"] is not None else None,
                wind=None, date=day, competition=COMP, event_label=w["header"], round=w["round"],
                implement=pr.implement_note(w["code"], a.sex, a.birth_date, day, "", adult=False),
                place=w["place"], source=SRC, archive_competition_id=ARCH))
            touched.add(a.pk); stats["добавлено"] += 1
            print("НОВАЯ", show(a), w["code"], w["result"], w["round"] or "-", w["place"], w["date"])
    keep_names = {(norm(k[0]), norm(k[1])) for k in unresolved}
    for r in free:
        if (norm(r.athlete.last_name), norm(r.athlete.first_name)) in keep_names:
            stats["оставлено (спортсмен не найден в PDF-сверке)"] += 1
            print("ОСТАВЛЕНО", show(r.athlete), r.discipline.code, r.result, r.round, r.event_label); continue
        print("УДАЛЕНО", show(r.athlete), r.discipline.code, r.result, r.round or "-", r.place, r.date, r.event_label)
        touched.add(r.athlete_id); r.delete(); stats["удалено лишних"] += 1
    ProtocolResult.objects.bulk_create(to_create)
    print("\nИТОГ:", dict(stats))
    qs = ProtocolResult.objects.filter(source=SRC)
    arch = ArchiveCompetition.objects.get(pk=ARCH)
    arch.results, arch.athletes = qs.count(), qs.values("athlete_id").distinct().count()
    arch.save(update_fields=["results", "athletes"])
    print("справочник:", arch.pk, "результатов", arch.results, "спортсменов", arch.athletes)
    print("ЛР/СБ:", dict(pr.rebuild_bests(athlete_ids=touched)))
    if DRY:
        transaction.set_rollback(True)
        print("\nПРОБНЫЙ ПРОГОН: откат")
    else:
        from apps.analytics.mart import build
        print("витрина аналитики:", build())
        print("\nЗАПИСАНО")
