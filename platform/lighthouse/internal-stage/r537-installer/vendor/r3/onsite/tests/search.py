from core import *
from r5_pinyin import keys
assert keys('教父')==('jiaofu','jf')
assert keys('莫吉托')==('mojituo','mjt')
assert keys('龙舌兰')==('longshelan','lsl')
assert keys('A-12 酒')==('a12jiu','a12j')
assert not keys(None)
