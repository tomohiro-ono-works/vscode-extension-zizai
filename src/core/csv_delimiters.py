"""Literal delimited-text support shared by the CSV connector and preview."""

INTERNAL_SEPARATOR = '\x1f'


def normalize_delimiter(value):
    text = str(value or ',')
    if text.lower() in (r'\t', 'tab', 'タブ'):
        return '\t'
    if '\r' in text or '\n' in text or (len(text) > 1 and '"' in text):
        raise ValueError('区切り文字には改行や、複数文字と組み合わせた引用符を使えません。')
    return text


def replace_separators(lines, source, target):
    """Replace literal separators outside quoted fields, preserving newlines."""
    in_quote = False
    field_start = True
    for line in lines:
        parts = []
        position = 0
        while position < len(line):
            character = line[position]
            if in_quote:
                if character == '"' and line[position + 1:position + 2] == '"':
                    parts.append('""')
                    position += 2
                    continue
                in_quote = character != '"'
            elif field_start and character == '"':
                in_quote = True
                field_start = False
            elif line.startswith(source, position):
                parts.append(target)
                field_start = True
                position += len(source)
                continue
            else:
                if character == target:
                    raise ValueError('区切り変換に使う制御文字を含む項目は引用符で囲んでください。')
                field_start = character in '\r\n'
            parts.append(character)
            position += 1
        yield ''.join(parts)
