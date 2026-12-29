"""Bounded first-difference windows for canonical JSON text."""

DIFF_CONTEXT = 80
DIFF_SPAN = 160
DIFF_NOTE = '差异窗口按对象键排序后的紧凑JSON（数组保持原顺序）定位和显示，只显示首处不同附近的有限片段；位置按该JSON文本的Unicode字符计，不是原文件偏移；不是逐项修改统计，不同片段内部也可能含相同内容；省略部分请核对完整原文。'


def diff_window(old_text, new_text):
    old_len, new_len = len(old_text), len(new_text)
    limit = min(old_len, new_len)
    prefix = 0
    while prefix < limit and old_text[prefix] == new_text[prefix]: prefix += 1
    suffix = 0
    tail = min(old_len - prefix, new_len - prefix)
    while suffix < tail and old_text[old_len - 1 - suffix] == new_text[new_len - 1 - suffix]: suffix += 1
    def side(text, length):
        end = length - suffix
        middle = end - prefix
        start = max(0, prefix - DIFF_CONTEXT)
        stop = min(length, end + DIFF_CONTEXT)
        return {'prefix': text[start:prefix], 'prefix_omitted': start > 0,
                'different': text[prefix:min(end, prefix + DIFF_SPAN)], 'middle_length': middle,
                'different_omitted': middle > DIFF_SPAN,
                'suffix': text[end:stop], 'suffix_omitted': stop < length}
    return {'before_length': old_len, 'after_length': new_len, 'common_prefix': prefix, 'common_suffix': suffix,
            'first_difference': prefix, 'context_limit': DIFF_CONTEXT, 'different_limit': DIFF_SPAN,
            'before': side(old_text, old_len), 'after': side(new_text, new_len), 'note': DIFF_NOTE}
