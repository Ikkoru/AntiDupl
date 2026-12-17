"""Write the Options dialog's labels and tooltips from a review file into a
checkout's code.

    py -3 apply_option_texts.py <review.md> <checkout> [--check]

The review file holds one entry per option, under a heading naming the
option's control as its strings do (`### CheckOnEqualityCheckBox` for
`CoreOptionsForm_CheckOnEqualityCheckBox_Text`):

    ### CheckOnEqualityCheckBox
    Label: Search image dupls            (optional: the English label)
    Label (ru): ...                      (optional: the Russian label)
    Tooltip:
    ```
    lines of the English tooltip, broken where it should break
    ```
    Tooltip (ru):
    ```
    the Russian one
    ```

Any other line is a note for the reader and ignored. An entry whose control
the checkout's CoreOptionsForm.cs doesn't have is skipped and listed, so one
file serves the upstream branch and the personal one. Written, for each
entry: the `_ToolTip` field in Strings.cs, the English and Russian texts in
StringsDefaultEnglish.cs / StringsDefaultRussian.cs (a label replaces the
`_Text` value), and one SetToolTip call per option in CoreOptionsForm's
UpdateToolTips, after its ToolTip is created. A tooltip without a Russian
text gets the English one in the Russian file, so nothing shows empty.
English texts are written with \\uXXXX for any non-ASCII character, as the
file's other strings are; Russian ones as they are. Line endings and the
files' encodings are kept. --check writes nothing and exits 1 when a file
would change.
"""
import re
import sys
from pathlib import Path

WINFORMS = Path('src/AntiDupl.NET.WinForms')
PREFIX = 'CoreOptionsForm_'


def read_entries(path):
    entries, current, block, block_lines = {}, None, None, []
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        if block is not None:
            if line.strip() == '```':
                current[block] = '\n'.join(block_lines)
                block, block_lines = None, []
            else:
                block_lines.append(line)
            continue
        m = re.match(r'^###\s+`?(\w+)`?', line)
        if m:
            current = entries.setdefault(m.group(1), {})
            continue
        if current is None:
            continue
        m = re.match(r'^(Label|Label \(ru\)):\s*(.*\S)\s*$', line)
        if m:
            current['label' if m.group(1) == 'Label' else 'label_ru'] = m.group(2)
            continue
        m = re.match(r'^(Tooltip|Tooltip \(ru\)):\s*$', line)
        if m:
            pending = 'tooltip' if m.group(1) == 'Tooltip' else 'tooltip_ru'
            current['_pending'] = pending
            continue
        if line.strip().startswith('```') and current.get('_pending'):
            block = current.pop('_pending')
    for e in entries.values():
        e.pop('_pending', None)
    return entries


def cs_string(text, ascii_only):
    out = []
    for ch in text:
        if ch == '\\':
            out.append('\\\\')
        elif ch == '"':
            out.append('\\"')
        elif ch == '\n':
            out.append('\\n')
        elif ascii_only and ord(ch) > 127:
            out.append('\\u%04X' % ord(ch))
        else:
            out.append(ch)
    return '"' + ''.join(out) + '"'


def field_of(control):
    return 'm_' + control[0].lower() + control[1:]


class Source:
    """A file read as bytes and split into lines that keep their endings."""

    def __init__(self, path):
        self.path = path
        raw = path.read_bytes()
        self.bom = raw.startswith(b'\xef\xbb\xbf')
        self.text = raw[3:].decode('utf-8') if self.bom else raw.decode('utf-8')
        self.original = self.text
        self.eol = '\r\n' if '\r\n' in self.text else '\n'

    def lines(self):
        return self.text.splitlines(keepends=True)

    def set_lines(self, lines):
        self.text = ''.join(lines)

    def changed(self):
        return self.text != self.original

    def write(self):
        data = self.text.encode('utf-8')
        self.path.write_bytes((b'\xef\xbb\xbf' if self.bom else b'') + data)


def find_line(lines, needle):
    hits = [i for i, l in enumerate(lines) if needle in l]
    return hits


def anchor_of(lines, needle, path):
    """The line a new one follows: the option's own _Text line, or, for an
    option that borrows another's label (the scale marks' box shows the
    View menu's), the file's last line about the dialog."""
    hits = find_line(lines, needle)
    if len(hits) == 1:
        return hits[0]
    if hits:
        sys.exit('%s: %s more than once' % (path, needle))
    hits = find_line(lines, PREFIX)
    if not hits:
        sys.exit('%s: nothing about %s to follow' % (path, PREFIX))
    return hits[-1]


def set_assignment(src, key, value):
    """Replaces `s.<key> = ...;` or adds it after the option's _Text line."""
    lines = src.lines()
    hits = find_line(lines, 's.%s = ' % key)
    if len(hits) > 1:
        sys.exit('%s: %s set %d times' % (src.path, key, len(hits)))
    if hits:
        i = hits[0]
        indent = lines[i][:len(lines[i]) - len(lines[i].lstrip())]
        lines[i] = '%ss.%s = %s;%s' % (indent, key, value, src.eol)
    else:
        anchor_key = re.sub(r'_ToolTip$', '_Text', key)
        i = anchor_of(lines, 's.%s = ' % anchor_key, src.path)
        indent = lines[i][:len(lines[i]) - len(lines[i].lstrip())]
        lines.insert(i + 1, '%ss.%s = %s;%s' % (indent, key, value, src.eol))
    src.set_lines(lines)


def declare(src, key):
    lines = src.lines()
    if find_line(lines, 'public string %s;' % key):
        return
    anchor = re.sub(r'_ToolTip$', '_Text', key)
    i = anchor_of(lines, 'public string %s;' % anchor, src.path)
    indent = lines[i][:len(lines[i]) - len(lines[i].lstrip())]
    lines.insert(i + 1, '%spublic string %s;%s' % (indent, key, src.eol))
    src.set_lines(lines)


def write_calls(src, controls):
    lines = [l for l in src.lines() if not re.match(r'\s*SetToolTip\(m_\w+, s\.%s\w+_ToolTip\);' % PREFIX, l)]
    # After the block that creates the ToolTip in UpdateToolTips.
    starts = find_line(lines, 'private void UpdateToolTips(Strings s)')
    if len(starts) != 1:
        sys.exit('CoreOptionsForm.cs: no UpdateToolTips(Strings s)')
    hits = [i for i in find_line(lines, 'm_toolTip.AutoPopDelay') if i > starts[0]]
    if not hits:
        sys.exit('CoreOptionsForm.cs: no ToolTip creation in UpdateToolTips')
    i = hits[0]
    while lines[i].strip() != '}':
        i += 1
    indent = ' ' * 12
    calls = ['%sSetToolTip(%s, s.%s%s_ToolTip);%s' % (indent, field_of(c), PREFIX, c, src.eol) for c in controls]
    lines[i + 1:i + 1] = calls
    src.set_lines(lines)


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    entries = read_entries(sys.argv[1])
    root = Path(sys.argv[2]) / WINFORMS
    check = '--check' in sys.argv[3:]
    form = Source(root / 'Form' / 'CoreOptionsForm.cs')
    strings = Source(root / 'Strings.cs')
    english = Source(root / 'StringsDefaultEnglish.cs')
    russian = Source(root / 'StringsDefaultRussian.cs')
    applied, skipped = [], []
    for control, e in entries.items():
        if not re.search(r'\b%s\b' % field_of(control), form.text):
            skipped.append(control)
            continue
        applied.append(control)
        if 'label' in e:
            set_assignment(english, PREFIX + control + '_Text', cs_string(e['label'], True))
        if 'label_ru' in e:
            set_assignment(russian, PREFIX + control + '_Text', cs_string(e['label_ru'], False))
        if 'tooltip' in e:
            key = PREFIX + control + '_ToolTip'
            declare(strings, key)
            set_assignment(english, key, cs_string(e['tooltip'], True))
            set_assignment(russian, key, cs_string(e.get('tooltip_ru', e['tooltip']), False))
    write_calls(form, [c for c in applied if 'tooltip' in entries[c]])
    changed = [s for s in (form, strings, english, russian) if s.changed()]
    print('applied %d, skipped %d (not in this checkout): %s' % (len(applied), len(skipped), ', '.join(skipped) or '-'))
    print('would change' if check else 'changed', ', '.join(s.path.name for s in changed) or 'nothing')
    if check:
        sys.exit(1 if changed else 0)
    for s in changed:
        s.write()


if __name__ == '__main__':
    main()
