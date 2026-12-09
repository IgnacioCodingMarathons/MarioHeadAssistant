SMALL = (
    'zero', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine',
    'ten', 'eleven', 'twelve', 'thirteen', 'fourteen', 'fifteen', 'sixteen',
    'seventeen', 'eighteen', 'nineteen',
)
TENS = ('', '', 'twenty', 'thirty', 'forty', 'fifty', 'sixty', 'seventy', 'eighty', 'ninety')
SCALES = ('', 'thousand', 'million', 'billion', 'trillion', 'quadrillion')
ORDINALS = {
    1: 'first', 2: 'second', 3: 'third', 4: 'fourth', 5: 'fifth', 6: 'sixth',
    7: 'seventh', 8: 'eighth', 9: 'ninth', 10: 'tenth', 11: 'eleventh',
    12: 'twelfth', 13: 'thirteenth', 14: 'fourteenth', 15: 'fifteenth',
    16: 'sixteenth', 17: 'seventeenth', 18: 'eighteenth', 19: 'nineteenth',
    20: 'twentieth', 30: 'thirtieth', 40: 'fortieth', 50: 'fiftieth',
    60: 'sixtieth', 70: 'seventieth', 80: 'eightieth', 90: 'ninetieth',
}


def _under_thousand(value):
    parts = []
    hundreds, remainder = divmod(value, 100)
    if hundreds:
        parts.extend((SMALL[hundreds], 'hundred'))
    if remainder:
        if remainder < 20:
            parts.append(SMALL[remainder])
        else:
            tens, ones = divmod(remainder, 10)
            parts.append(TENS[tens])
            if ones:
                parts.append(SMALL[ones])
    return ' '.join(parts) or 'zero'


def number_to_words(value, ordinal=False):
    value = int(value)
    if ordinal and value in ORDINALS:
        return ORDINALS[value]
    if value < 0:
        return 'minus ' + number_to_words(-value, ordinal)
    if value < 1000:
        if not ordinal:
            return _under_thousand(value)
        if value in ORDINALS:
            return ORDINALS[value]
        hundreds, remainder = divmod(value, 100)
        if not hundreds:
            tens, ones = divmod(value, 10)
            return f'{TENS[tens]} {number_to_words(ones, ordinal=True)}'
        prefix = f'{SMALL[hundreds]} hundred ' if hundreds else ''
        if remainder == 0:
            return prefix.strip() + 'th'
        return prefix + number_to_words(remainder, ordinal=True)
    original = value
    groups = []
    while value:
        value, group = divmod(value, 1000)
        groups.append(group)
    parts = []
    for index in range(len(groups) - 1, -1, -1):
        if groups[index]:
            suffix = SCALES[index] if index < len(SCALES) else f'10^{index * 3}'
            parts.extend((_under_thousand(groups[index]), suffix))
    cardinal = ' '.join(parts)
    if not ordinal:
        return cardinal
    remainder = groups[0]
    if remainder:
        return f'{number_to_words(original - remainder)} {number_to_words(remainder, ordinal=True)}'
    scale = cardinal.rsplit(' ', 1)[-1]
    return cardinal.rsplit(' ', 1)[0] + ' ' + {
        'thousand': 'thousandth', 'million': 'millionth',
        'billion': 'billionth', 'trillion': 'trillionth',
        'quadrillion': 'quadrillionth',
    }.get(scale, scale + 'th')
